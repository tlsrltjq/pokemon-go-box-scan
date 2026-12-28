"""Scans: uploading a recording, the live capture, the list and clean-up, a scan's candidates with the
suggested entry and the automatic-save check, saving a candidate into the box, and the frames."""
import json
from pathlib import Path
from uuid import UUID, uuid4

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse

from ...box import autosave, boxlist, evolution, profiles, review
from ...scan import cleanup, live, phone
from ...gamedata import reference
from ...scan.analysis import LIVE_FILE, RESULT, detail_frame
from ...box.box import Conflict
from ...files import read_file
from ...scan.video import MAX_FRAMES
from .context import Context, json_body
from ..routing import Routes


MAX_UPLOAD_BYTES = 2 * 1024 ** 3  # an iPhone's original screen recording of up to ten minutes


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    store = ctx.store
    capture = ctx.capture
    profile_id = ctx.profile_id
    profile_root = ctx.profile_root
    box_of = ctx.box_of
    scan_box = ctx.scan_box

    @routes.post("/api/scans", status_code=202)
    async def upload(request: Request, filename: str, all_shiny: bool = False):
        # all_shiny: the recording was made with the box searched for 이로치, so every Pokémon in it is shiny.
        if (
            not filename or len(filename) > 255
            or any(ord(char) < 32 for char in filename)
            or "/" in filename or chr(92) in filename
            or Path(filename).suffix.lower() not in {".mp4", ".mov", phone.SUFFIX}
        ):
            raise HTTPException(422, "화면 녹화(MOV, MP4)나 휴대폰 앱의 스캔 파일(.boxscan)을 선택하세요.")
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "파일 바이너리 요청만 지원합니다.")
        scan_id = str(uuid4())
        folder = store.root / scan_id
        folder.mkdir()
        source = folder / "source"
        try:
            size = 0
            with source.open("xb") as output:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(413, "영상은 2 GiB 이하로 잘라서 올려 주세요.")
                    output.write(chunk)
            if not size:
                raise HTTPException(422, "빈 파일입니다.")
            store.create(scan_id, filename, options={"all_shiny": True} if all_shiny else None,
                         profile=profile_id())
        except BaseException:
            source.unlink(missing_ok=True)
            folder.rmdir()
            raise
        return {"id": scan_id, "status": "queued"}

    @routes.get("/api/live")
    def live_status():
        return {"session": capture.status(), "max_seconds": live.MAX_SECONDS, "unavailable": live.unavailable()}

    @routes.get("/api/live/windows")
    def live_windows():
        try:
            return {"windows": capture.windows()}
        except live.LiveError as error:
            raise HTTPException(409, str(error)) from None

    @routes.post("/api/live/start", status_code=202)
    async def live_start(request: Request):
        payload = await json_body(request)
        window = payload.get("window_id")
        if not isinstance(window, int) or isinstance(window, bool) or window <= 0:
            raise HTTPException(422, "캡처할 창을 선택하세요.")
        label = payload.get("label")
        label = label.strip()[:40] or None if isinstance(label, str) else None
        try:
            return {"id": capture.start(window, label, payload.get("all_shiny") is True, profile=profile_id())}
        except live.LiveError as error:
            raise HTTPException(409, str(error)) from None

    @routes.post("/api/live/stop")
    def live_stop():
        session = capture.stop()
        if session is None:
            raise HTTPException(409, "실행 중인 실시간 캡처가 없습니다.")
        return session

    @routes.get("/api/scans")
    def scan_list():
        rows = cleanup.scans(store, box_of().saved_counts(), profile=profile_id())
        versions = cleanup.reference_versions(store.root)
        return {"scans": rows, "bytes": sum(row["bytes"] for row in rows),
                "reference": {"versions": versions, "bytes": sum(v["bytes"] for v in versions),
                              "prunable": sum(v["bytes"] for v in versions if not v["keep"])}}

    @routes.post("/api/scans/{scan_id}/trim")
    def scan_trim(scan_id: UUID):
        try:
            return {"freed": cleanup.trim(store, str(scan_id))}
        except cleanup.CleanupError as error:
            raise HTTPException(409, str(error)) from None

    @routes.delete("/api/scans/{scan_id}")
    def scan_delete(scan_id: UUID):
        try:
            return {"freed": cleanup.delete(store, str(scan_id))}
        except cleanup.CleanupError as error:
            raise HTTPException(409, str(error)) from None

    @routes.post("/api/reference/prune")
    def reference_prune():
        return {"freed": cleanup.prune_reference(store.root)}

    @routes.get("/api/scans/{scan_id}")
    def scan(scan_id: UUID):
        job = store.get(str(scan_id))
        if job is None:
            raise HTTPException(404, "스캔을 찾을 수 없습니다.")
        current = capture.status()
        job["live"] = ((current if current and current["scan_id"] == str(scan_id) else {"running": False})
                       if (store.root / str(scan_id) / LIVE_FILE).is_file()
                       or job["analysis_status"] == "live" else None)
        job["frames"] = []
        job["notice"] = None
        if job["status"] == "ready":
            job["notice"], job["error"] = job["error"], None
            job["frames"] = [
                f"/api/scans/{scan_id}/frames/{int(path.stem.split('-')[-1])}"
                for path in store.frames(str(scan_id))
            ]
        job["analysis"] = _analysis(store.root / str(scan_id), str(scan_id),
                                    job.pop("analysis_status"), job.pop("analysis_error"))
        owner = profiles.of_job(job)
        box = box_of(owner)
        job["profile"] = profiles.get(store.root, owner) or {"id": owner, "name": owner}
        data = reference.load_or_none(store.root)
        entries = box.list() if job["analysis"]["individuals"] else []
        job["auto_save"] = None
        normalized = {}
        if job["analysis"]["status"] == "done" and job["analysis"]["individuals"]:
            # Which candidates the automatic-save rules would save, and why the others need a look.
            result = json.loads(read_file(store.root / str(scan_id) / RESULT))
            items, normalized = autosave.plan(str(scan_id), result["individuals"], box, data)
            for item, individual in zip(items, job["analysis"]["individuals"]):
                individual["auto"] = None if item["status"] == "saved" else {
                    k: item.get(k) for k in ("status", "reasons", "action", "target")}
            job["auto_save"] = {"enabled": autosave.enabled(profile_root(owner)),
                                "rule": autosave.RULE_VERSION,
                                "reference": data is not None}
        for index, individual in enumerate(job["analysis"]["individuals"]):
            individual["approval"] = box.approval(str(scan_id), index)
            # The same rule as the automatic save, with the same normalized species and IV (autosave.match_target).
            individual["code_match"] = _code_match(
                autosave.match_target(individual, box, normalized.get(index), entries))
            individual["evolution"] = None
            if (individual["approval"] is None
                    and (individual["code_match"] or {}).get("status") not in ("match", "sole")):
                # Saved before as the pre-evolution (the nickname still says 미뇽01 on a 신뇽).
                individual["evolution"] = evolution.find(individual, autosave.raw_values(individual)["iv"],
                                                         box, data, entries)
        return job

    @routes.get("/api/scans/{scan_id}/box-list")
    def scan_box_list(scan_id: UUID):
        """Tiles of the game's box list (searched for 이로치 …) in this scan, matched to box entries."""
        job = store.get(str(scan_id))
        result_path = store.root / str(scan_id) / RESULT
        if job is None or not result_path.is_file():
            raise HTTPException(404, "분석을 마친 스캔을 찾을 수 없습니다.")
        frames = json.loads(read_file(result_path)).get("frames") or []
        data = reference.load_or_none(store.root)
        tiles = boxlist.read_frames(frames)
        box = scan_box(scan_id)
        return {"tiles": boxlist.match(tiles, box.list(), set(data.korean_names) if data else set()),
                "flags": boxlist.FLAGS, "search_count": boxlist.search_count(frames)}

    @routes.post("/api/scans/{scan_id}/box-list/apply")
    async def scan_box_list_apply(scan_id: UUID, request: Request):
        payload = await json_body(request)
        ids, flag = payload.get("pokemon_ids"), payload.get("flag")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or not ids:
            raise HTTPException(422, "표시할 개체를 고르세요.")
        if flag not in boxlist.FLAGS:
            raise HTTPException(422, "표시할 항목이 올바르지 않습니다.")
        if store.get(str(scan_id)) is None:
            raise HTTPException(404, "스캔을 찾을 수 없습니다.")
        source = {"kind": "box_list", "scan_id": str(scan_id), "flag": flag}
        try:
            changed = scan_box(scan_id).set_flags(ids, flag, True, source)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return {"changed": [{"id": e["id"], "species": e.get("species"), "code": e.get("code")} for e in changed]}

    @routes.post("/api/scans/{scan_id}/auto-save")
    def scan_auto_save(scan_id: UUID):
        """Save every candidate of the scan that passes the rules (the user pressed the button)."""
        data = reference.load_or_none(store.root)
        if data is None:
            raise HTTPException(409, "기준 데이터가 없어 레벨을 확인할 수 없습니다. 스캔 화면 위쪽에서 '기준 데이터 받기'를 눌러 주세요.")
        try:
            return autosave.run(store, scan_box(scan_id), str(scan_id), data)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None

    @routes.delete("/api/scans/{scan_id}/individuals/{index}/approval")
    def approval_undo(scan_id: UUID, index: int):
        try:
            return scan_box(scan_id).undo_approval(str(scan_id), index)
        except Conflict as error:
            raise HTTPException(409, str(error)) from None

    def _code_match(match: dict | None) -> dict | None:
        """The review card's suggestion of the entry to update (spec 6.3), from autosave.match_target. A removed
        entry is shown, not selected."""
        if match is None:
            return None
        if match["status"] == "species_unknown":
            return {"code": match["code"], "status": "species_unknown"}
        if match["status"] == "not_found":
            return {"code": match["code"], "status": "not_found", "species": match["species"], "free": match["free"]}
        entry = match["entry"]
        return {"code": match["code"], "status": match["status"], "pokemon_id": entry["id"],
                "species": entry.get("species"), "cp": entry.get("cp"), "revision": entry["revision"]}

    @routes.post("/api/scans/{scan_id}/individuals/{index}/approve")
    async def approve(scan_id: UUID, index: int, request: Request):
        payload = await json_body(request)
        job = store.get(str(scan_id))
        result_path = store.root / str(scan_id) / RESULT
        if job is None or job["status"] != "ready" or not result_path.is_file():
            raise HTTPException(404, "분석을 마친 스캔을 찾을 수 없습니다.")
        box = box_of(profiles.of_job(job))
        result = json.loads(read_file(result_path))
        if not 0 <= index < len(result["individuals"]):
            raise HTTPException(404, "판독 후보를 찾을 수 없습니다.")
        data = reference.load_or_none(store.root)
        try:
            values = review.normalize(payload.get("values"), data)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        target = payload.get("target")
        if target is not None:
            try:
                target = str(UUID(str(target)))
            except ValueError:
                raise HTTPException(422, "갱신할 개체를 다시 선택하세요.") from None
            existing = box.get(target)
            if existing is None:
                raise HTTPException(409, "갱신할 개체가 박스에 없습니다.")
            found = review.warnings(existing, values)
            if evolution.same_family(data, existing.get("species"), values.get("species")):
                # Evolved since saved: the species changes on purpose and the box gives the next number.
                found = [w for w in found if not w.startswith("종이 다릅니다")]
            read_code = (result["individuals"][index].get("code") or {}).get("value")
            if read_code and read_code != existing["code"]:
                found.append(f"별명에서 읽은 관리번호는 {read_code}인데 {existing.get('species') or ''} "
                             f"{existing['code']}을(를) 갱신하려고 합니다.")
            if found and payload.get("acknowledge") is not True:
                return JSONResponse({"detail": "기존 개체와 다른 점이 있습니다.", "warnings": found},
                                    status_code=409)
        candidate = result["individuals"][index]
        source = autosave.source(job, result, index)
        try:
            entry = box.approve(str(scan_id), index, values, source, target,
                                payload.get("expected_revision"))
        except Conflict as error:
            raise HTTPException(409, str(error)) from None
        if not entry.get("duplicate"):
            autosave.record_resources(box, candidate, values, data, str(scan_id), index)
        return entry

    @routes.get("/api/scans/{scan_id}/evidence/{number}")
    def evidence(scan_id: UUID, number: int):
        job = store.get(str(scan_id))
        path = store.root / str(scan_id) / f"iv-{number:02d}.jpg"
        if not job or job["status"] != "ready" or not 1 <= number <= 999 or not path.is_file():
            raise HTTPException(404, "판독 근거 프레임을 찾을 수 없습니다.")
        return FileResponse(path, media_type="image/jpeg")

    @routes.get("/api/scans/{scan_id}/frames/{number}")
    def frame(scan_id: UUID, number: int):
        job = store.get(str(scan_id))
        path = store.root / str(scan_id) / f"frame-{number:03d}.jpg"
        if (not job or job["status"] != "ready" or not 1 <= number <= max(MAX_FRAMES, live.MAX_FRAMES)
                or not path.is_file()):
            raise HTTPException(404, "프레임을 찾을 수 없습니다.")
        return FileResponse(path, media_type="image/jpeg")

    return routes


def _analysis(folder: Path, scan_id: str, status: str | None, error: str | None) -> dict:
    """Summarize analysis.json for the browser. Raw OCR text stays on disk."""
    result_path = folder / RESULT
    if status is None:  # scans from before automatic analysis
        status = "done" if result_path.is_file() else "none"
    summary = {"status": status, "error": error, "individuals": [], "unassigned": 0}
    # A live capture shows its partial result while it runs.
    if status not in ("done", "live") or not result_path.is_file():
        return summary
    result = json.loads(read_file(result_path))
    readings = {frame["frame"]: frame for frame in result.get("frames", [])}
    base = f"/api/scans/{scan_id}"

    def appraisal(window: dict) -> dict:
        evidence = window.get("evidence")
        return {
            "iv": window["iv"],
            "stable_seconds": window["stable_seconds"],
            "other_pokemon": bool(window.get("other_pokemon")),
            "start_seconds": window["start_seconds"],
            "evidence": f"{base}/evidence/{int(evidence[3:-4])}" if evidence else None,
        }

    for individual in result["individuals"]:
        frames = individual["frames"]
        detail = detail_frame(individual, readings)
        summary["individuals"].append({
            "frames": [frames[0], frames[-1]],
            "seconds": [individual["start_seconds"], individual["end_seconds"]],
            "detail_frame": f"{base}/frames/{detail}",
            "species": individual["species"],
            "cp": individual["cp"],
            "max_hp": individual["max_hp"],
            "lucky": individual.get("lucky"),
            "shadow": individual.get("shadow"),
            "background": individual.get("background"),
            "max_state": individual.get("max_state"),
            "max_moves": individual.get("max_moves") or [],
            "mega_level": individual.get("mega_level"),
            "state": individual.get("state"),
            "appraisals": [appraisal(w) for w in individual.get("appraisals", [])],
            "level": individual.get("level"),
            "moves": individual.get("moves"),
            "code": individual.get("code"),
            "nickname": individual.get("nickname"),
            "resources": individual.get("resources"),
            "shiny": individual.get("shiny"),  # set when the recording was marked all shiny
            "types": individual.get("types"),
            "form_from_types": individual.get("form_from_types"),
        })
    summary["unassigned"] = len(result.get("unassigned_appraisals", []))
    summary["recognizer"] = result.get("recognizer")
    return summary
