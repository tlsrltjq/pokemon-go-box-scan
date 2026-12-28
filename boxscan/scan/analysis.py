"""Experimental local analysis: OCR on review frames plus IV bars from the source video.

The result is written to analysis.json in the scan folder as candidates for review.
It does not create or change approved box entries.
"""
import difflib
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from . import hangul, ivbars, megaicons, ocr, phone
from ..gamedata import level, reference, species
from . import moves as move_dictionary
from .fields import CODE as CODE_PK, nickname_code, parse_frame
from .grouping import fill_moves, group_frames, needs_moves
from ..files import replace_file
from ..store import JobStore
from .video import MAX_VIDEO_SECONDS, SAMPLE_SECONDS

RESULT = "analysis.json"
LIVE_FILE = "live.json"  # appraisal windows read during a live capture (no video is kept)
# Moves missing from the one-per-second frames are read again from the video, only over that
# individual's stretch: 10 frames a second catch a moves screen that was on for about one second.
RECOVER_FPS = 10
RECOVER_MAX_SECONDS = 15  # a longer stretch is probably two Pokémon; it is left for the user
RECOVER_DIR = "recover"

Recover = Callable[[float, float], list[dict]]


def analyze_scan(store: JobStore, scan_id: str, ffmpeg: str, tool: Path | None = None) -> dict:
    job = store.get(scan_id)
    if job is None or job["status"] != "ready":
        raise ValueError("프레임 추출을 마친 스캔만 분석할 수 있습니다.")
    folder = store.root / scan_id
    images = store.frames(scan_id)
    on_phone = phone.load(folder)
    recognized = ({path: on_phone["text"].get(frame_number(path), {}) for path in images} if on_phone
                  else ocr.recognize(images, tool))
    frames = [frame_entry(path, recognized.get(path, {})) for path in images]
    megaicons.attach(ffmpeg, frames, {frame["frame"]: path for frame, path in zip(frames, images)})
    live = folder / LIVE_FILE
    recover = None
    if on_phone:
        windows, iv = on_phone["windows"], f"ivbars/{ivbars.REFERENCE_WIDTH}px-{phone.FPS}fps-phone"
        frame_evidence(folder, windows, frames)
    elif not (folder / "source").exists() and live.is_file():
        # A live capture has no video: reuse the appraisal windows it read while capturing.
        saved = json.loads(live.read_text(encoding="utf-8"))
        windows, iv = saved["windows"], saved["recognizer"]
    else:
        windows = ivbars.read_video(ffmpeg, folder / "source", MAX_VIDEO_SECONDS)
        iv = f"ivbars/{ivbars.REFERENCE_WIDTH}px-{ivbars.FPS}fps"
        for number, window in enumerate(windows, 1):
            if window["evidence_seconds"] is not None:
                window["evidence"] = _save_evidence(ffmpeg, folder, window["evidence_seconds"], number)
        read_evidence(folder, windows, tool)
        recover = dense_reader(ffmpeg, folder, tool)
    result = assemble(scan_id, frames, windows, load_reference(store.root), iv, recover,
                      all_shiny=job["options"].get("all_shiny") is True,
                      recognizer=on_phone["recognizer"] if on_phone else None)
    write_result(folder, result)
    return result


def frame_evidence(folder: Path, windows: list[dict], frames: list[dict]) -> None:
    """The evidence of a scan without a video: the last frame saved before a window's settled bars changed. A second
    is only saved when its screen changed, so that frame shows them, unless they settled after it was taken; then it is
    a picture for the user but no check of whose bars they are (read_evidence)."""
    for number, window in enumerate(windows, 1):
        if window["evidence_seconds"] is None:
            continue
        half = window["stable_seconds"] / 2
        frame = max((f for f in frames if f["seconds"] < window["evidence_seconds"] + half),
                    key=lambda f: f["seconds"], default=None)
        if frame is None:
            continue
        window["evidence"] = f"iv-{number:02d}.jpg"
        shutil.copyfile(folder / f"frame-{frame['frame']:03d}.jpg", folder / window["evidence"])
        if frame["seconds"] >= window["evidence_seconds"] - half:
            window["evidence_reading"] = evidence_reading(frame)


def read_evidence(folder: Path, windows: list[dict], tool: Path | None) -> None:
    """Read the CP, max HP, code and species on each IV evidence frame (the frame the bars were read
    from), so the window can be checked against the individual it is attached to. Swiping to the next
    Pokémon and back with the appraisal open shows the other Pokémon's bars for a moment (2026-11-29:
    글레이시아01 got 멜메탈01's IV)."""
    paths = {folder / w["evidence"]: w for w in windows if w.get("evidence")}
    try:
        recognized = ocr.recognize(list(paths), tool)
    except (OSError, subprocess.SubprocessError, ValueError):
        return  # without readings the windows are attached by time alone, as before
    for path, window in paths.items():
        item = recognized.get(path, {})
        window["evidence_reading"] = evidence_reading(parse_frame(item.get("lines", []), item.get("width")))


def evidence_reading(found: dict) -> dict:
    reading = {"cp": found.get("cp"), "max_hp": (found.get("hp") or {}).get("max"),
               "code": found.get("code"), "species": found.get("species")}
    return {key: value for key, value in reading.items() if value is not None}


def dense_reader(ffmpeg: str, folder: Path, tool: Path | None) -> Recover:
    """Read the video again at RECOVER_FPS between two times; the frames are deleted afterwards."""
    def read(start: float, end: float) -> list[dict]:
        work = folder / RECOVER_DIR
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir()
        try:
            subprocess.run(
                [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file",
                 "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(folder / "source"),
                 "-map", "0:v:0", "-an", "-sn", "-dn",
                 "-vf", f"fps={RECOVER_FPS},{ocr.frame_scale()}",
                 "-q:v", "3", str(work / "r-%03d.jpg")],
                check=True, capture_output=True, timeout=120,
            )
            images = sorted(work.glob("r-*.jpg"))
            recognized = ocr.recognize(images, tool)
        except (OSError, subprocess.SubprocessError, ValueError):
            return []  # recovery is a bonus: the candidate keeps what the one-second frames gave
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return [{"frame": None, "seconds": start + index / RECOVER_FPS, "duration": 1 / RECOVER_FPS,
                 **parse_frame((item := recognized.get(path, {})).get("lines", []), item.get("width"))}
                for index, path in enumerate(images)]
    return read


def frame_number(path: Path) -> int:
    return int(path.stem.split("-")[-1])


def frame_entry(path: Path, item: dict) -> dict:
    """One sampled frame (frame-NNN.jpg, one per second) with the fields parsed from its OCR lines."""
    number = frame_number(path)
    lines = item.get("lines", [])
    return {
        "frame": number,
        "seconds": (number - 1) * SAMPLE_SECONDS,
        "duration": SAMPLE_SECONDS,
        **parse_frame(lines, item.get("width")),
        "ocr": lines,
    }


def assemble(scan_id: str, frames: list[dict], windows: list[dict], data: reference.Reference | None,
             iv_recognizer: str, recover: Recover | None = None, all_shiny: bool = False,
             recognizer: str | None = None) -> dict:
    """Group frames into individuals, attach appraisal windows, and resolve species and level.
    With `recover`, moves missing from the one-per-second frames are read again from the video.
    With `all_shiny` (the user filmed the box searched for 이로치), every candidate is shiny.
    `recognizer` is what read the text when it was not this computer's OCR engine."""
    correct_species_names(frames, windows, data)
    # Drop stretches without a Pokémon of their own: transitions, other screens, and the box list,
    # whose grid shows many CPs but no HP or species. A detail screen always shows the max HP.
    individuals = [group for group in group_frames(frames) if group["max_hp"] or group["species"]]
    if recover is not None:
        by_number = {frame["frame"]: frame for frame in frames}
        for individual in individuals:
            start, end = individual["start_seconds"], individual["end_seconds"]
            if needs_moves(individual) and end - start <= RECOVER_MAX_SECONDS:
                fill_moves(individual, [by_number[n] for n in individual["frames"] if n in by_number],
                           recover(start, end))
    for window in windows:
        target = _overlapping(individuals, window)
        if target is not None:
            target.setdefault("appraisals", []).append(window)
    by_number = {frame["frame"]: frame for frame in frames}
    for individual in individuals:
        # A species no frame read as written is a guess from similar letters: kept for the check.
        group = [by_number[n] for n in individual["frames"] if n in by_number]
        read_as = sorted({f["species_read_as"] for f in group if "species_read_as" in f})
        if read_as and individual["species"] and not any(
                f.get("species") == individual["species"]["value"] and "species_read_as" not in f for f in group):
            individual["species"]["read_as"] = read_as
        apply_reference(individual, data)
        if all_shiny:
            individual["shiny"] = {"value": True, "source": "all_shiny"}
    return {
        "scan_id": scan_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "recognizer": {
            "ocr": recognizer or ocr.recognizer_version(),
            "iv": iv_recognizer,
            "moves_recovery": f"dense/{RECOVER_FPS}fps" if recover is not None else None,
            "reference": data.version if data else None,
        },
        "status": "candidate",
        "individuals": individuals,
        "unassigned_appraisals": [w for w in windows if not any(
            w in individual.get("appraisals", []) for individual in individuals)],
        "frames": frames,
    }


def species_name(name: str | None, data: reference.Reference | None) -> str | None:
    """A species name read on screen, or the game name it is one or two letters (자모) away from:
    Windows OCR read 뮤츠 as 유츠 and 샹델라 as 상텔라 (2026-12-03). Names the game knows, with their
    메가·원시 prefix or fused name, are kept as read, and so is a name with no single close game name
    (a species newer than the reference data stays visible as 종 미확인)."""
    if not name or data is None:
        return name
    if species.resolve(name, data)["species"] in data.korean_names:
        return name
    if found := hangul.closest(name, data.korean_names):
        return found
    for prefix in ("메가", "원시"):
        if name.startswith(prefix) and (found := hangul.closest(name[len(prefix):], data.korean_names)):
            return prefix + found
    return name


def correct_species_names(frames: list[dict], windows: list[dict], data: reference.Reference | None) -> None:
    """Replace species names misread by a letter on each frame and IV evidence frame, before frames are
    grouped (one Pokémon read as 상텔라 and 상델라 would otherwise split) and appraisals attached.
    The frame keeps what was read in `species_read_as`."""
    for frame in frames:
        read = frame.get("species")
        if read and (fixed := species_name(read, data)) != read:
            frame["species_read_as"] = read
            frame["species"] = fixed
    for window in windows:
        reading = window.get("evidence_reading") or {}
        if reading.get("species"):
            reading["species"] = species_name(reading["species"], data)


def detail_frame(individual: dict, readings: dict[int, dict]) -> int:
    """The frame the candidate card shows: the first with both CP and HP, else the first frame."""
    frames = individual["frames"]
    return next((n for n in frames if "cp" in readings.get(n, {}) and "hp" in readings.get(n, {})), frames[0])


def moves_shown(individual: dict) -> bool:
    """Whether the user scrolled down to the moves: any move was read. A Pokémon passed with only
    the top of its detail screen and the appraisal has none, and needs none (README "IV만 보고
    넘기기", user decision 2026-12-01: no mode to switch, the screens shown tell it)."""
    moves = individual.get("moves") or {}
    return bool(moves.get("fast") or moves.get("charged"))


def write_result(folder: Path, result: dict, name: str = RESULT) -> None:
    output = folder / name
    partial = output.with_suffix(".partial")
    partial.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    replace_file(partial, output)  # the server may be reading the old one for the scan page


def known_max_moves(moves: list[dict], data: reference.Reference | None) -> list[dict]:
    """Garbled 맥스기술 names ("다이액스포") replaced by the closest name in the game master. Names the
    game master has no Korean name for (G-Max moves such as 거다이회심격) are kept as read."""
    names = sorted({m["name"] for m in ((data.max_moves or {}).values() if data else []) if m.get("name")})
    if not names:
        return moves
    fixed = []
    for move in moves:
        name = move.get("name")
        if name and name not in names and not name.startswith("거다이"):
            match = difflib.get_close_matches(name, names, n=1, cutoff=0.6)
            if match:
                move = {**move, "name": match[0], "read_as": name}
        fixed.append(move)
    return fixed


def _same_family_name(read: str, expected: str, data: reference.Reference) -> bool:
    """Whether a candy label's name is the expected one misread (물미기 for 울머기, 제당 for 메탕). A name
    that is a species by itself is a neighbour's candy, not a misreading, unless nearly the same."""
    if difflib.SequenceMatcher(None, read, expected).ratio() >= 0.5:
        return True
    return hangul.similarity(read, expected) >= (hangul.NAME_SIMILARITY if read in data.korean_names else 0.6)


def apply_reference(individual: dict, data: reference.Reference | None) -> None:
    """Resolve the on-screen species into base species and state, then level and move marks."""
    if not individual.get("species"):
        individual["species"] = species_from_nickname(individual.get("nickname"), data)
    screen_name = (individual["species"] or {}).get("value")
    resolved = species.resolve(screen_name, data)
    if resolved["form"] is None:
        by_types = form_from_types(data, resolved["species"], (individual.get("types") or {}).get("value"))
        if by_types:
            resolved = {**resolved, "form": by_types}
            individual["form_from_types"] = by_types
    if individual["species"] and resolved["species"] != screen_name:
        individual["species"] = {**individual["species"], "value": resolved["species"]}
    temp = resolved["temp_evolution"]
    # 남은 시간 means Mega Evolved only when the 메가진화 button (shown while not evolved) was not seen.
    timer = bool((individual.get("mega_timer") or {}).get("value")) and \
        not (individual.get("mega_button") or {}).get("value")
    if temp is None and timer:
        temp = species.single_mega(data, resolved["species"])  # timer seen, name not changed
    if individual.get("mega_level") and data and data.temp_stats and resolved["species"] \
            and not species.mega_kinds(data, resolved["species"]):
        individual["mega_level"] = None  # a frame still showing the previous Pokémon
    # With the species known, read the nickname's number again so that only what follows the
    # species name counts (폴리곤2 is a name, 폴리곤201 is number 01).
    nickname = (individual.get("nickname") or {}).get("value")
    if nickname and resolved["species"] and not CODE_PK.search(nickname):
        number = nickname_code(nickname, resolved["species"])
        individual["code"] = ({**(individual.get("code") or {"votes": 1, "observations": 1}), "value": f"{number:02d}"}
                              if number else None)
    # The candy label names the family ("애버라스의 사탕" on 마기라스); OCR may garble it, so prefer the
    # family of the species read elsewhere when the two look alike.
    resources = individual.get("resources")
    if resources and resources.get("family") and data:
        expected = data.candy_name(resolved["species"])
        read = resources["family"]
        if expected and (data.candy_name(read) == expected or _same_family_name(read, expected, data)):
            resources["family"] = expected
        elif read not in data.korean_names:
            resources["family"] = None
    individual["state"] = {
        "screen_name": screen_name,
        "temp_evolution": temp,
        "temp_name": species.TEMP_NAMES.get(temp),
        "mega_active": bool(temp) or timer,
        "form": resolved["form"],
        "fusion": species.fusion_options(data, resolved["species"]),
    }
    max_hp = (individual["max_hp"] or {}).get("value")
    iv = _choose_iv(individual, data, resolved, temp, max_hp)
    individual["level"] = level.estimate(data, resolved["species"], iv, (individual["cp"] or {}).get("value"),
                                         max_hp, temp, resolved["form"])
    if individual["level"]["status"] in (level.CONFLICT, level.MISSING_INPUT) and iv and max_hp:
        # A glitchy CP reading can win the vote ("CP349" for 3492 behind a bright background). Use the
        # most often read candidate that is consistent with the species, IV and max HP instead.
        voted = (individual["cp"] or {}).get("value")
        for candidate in individual.get("cp_candidates", []):
            if candidate == voted:
                continue
            found = level.estimate(data, resolved["species"], iv, candidate, max_hp, temp, resolved["form"])
            if found["status"] == level.RESOLVED:
                individual["cp"] = {**(individual["cp"] or {"votes": 0, "observations": 0}), "value": candidate,
                                    "corrected_from": voted}
                individual["level"] = found
                break
    if individual["level"]["status"] in (level.CONFLICT, level.MISSING_INPUT) and iv and max_hp and not temp:
        # The CP number is often hidden behind the Pokémon ("CP167" for 1675). The power-up cost on the
        # same screen, max HP and IV can still fix the level, and with it the CP.
        voted = (individual.get("cp") or {}).get("value")
        fit = level.from_power_up(data, resolved["species"], iv, max_hp, individual.get("power_up"),
                                  resolved["form"], individual.get("cp_candidates"))
        if fit:
            individual["cp"] = {**(individual.get("cp") or {"votes": 0, "observations": 0}), "value": fit["cp"],
                                "corrected_from": voted, "source": "power_up"}
            individual["level"] = level.estimate(data, resolved["species"], iv, fit["cp"], max_hp, temp,
                                                 resolved["form"])
    form = resolved["form"] or individual["level"].get("form")
    fill_from_names(individual["moves"], data, resolved["species"], form)
    move_dictionary.annotate(individual["moves"], data, resolved["species"], form)
    individual["max_moves"] = known_max_moves(individual.get("max_moves") or [], data)
    # Two readings of one move ("러스터캐뇐" and "러스터캐논") become the same move once corrected: keep
    # one, with both readings' votes (2026-12-01: 메타그로스 saved with 러스터캐논 twice).
    merged: dict = {}
    for move in individual["moves"].get("charged") or []:
        key = move.get("move_id") or move.get("name") or move.get("value")
        if key in merged:
            merged[key]["votes"] = merged[key].get("votes", 0) + move.get("votes", 0)
        else:
            merged[key] = move
    if individual["moves"].get("charged"):
        individual["moves"]["charged"] = list(merged.values())
    # A charged move the species cannot learn, or a name not in the dictionary ("히푸이"), is usually
    # a misread or a neighbouring Pokémon's move; drop it when a valid one was read at least as often.
    # A mega evolution requirement (레쿠쟈의 화룡점정) is shown locked on the moves screen whether or not
    # the Pokémon knows it, so the screen cannot tell; never take it as a learned move.
    charged = individual["moves"].get("charged") or []
    locked = [move for move in charged if move.get("marker_kind") == "mega_required"]
    if locked:
        individual["moves"]["locked"] = [{"name": move.get("name") or move["value"], "reason": move.get("reason")}
                                         for move in locked]
        charged = individual["moves"]["charged"] = [move for move in charged if move not in locked]
    valid = [move for move in charged if not suspect_move(move)]
    if valid:
        best = max(move["votes"] for move in valid)
        individual["moves"]["charged"] = [move for move in charged if not suspect_move(move) or move["votes"] > best]
    # Shadow candidate: the purify button, or the shadow-only charged attack (화풀이).
    moves = individual["moves"]
    evidence = []
    if (individual.get("purify_button") or {}).get("votes"):
        evidence.append("정화 버튼")
    if any(m and m.get("marker_kind") == "shadow" for m in [moves.get("fast"), *moves.get("charged", [])]):
        evidence.append("그림자 전용 기술")
    individual["shadow"] = {"value": True if evidence else None, "evidence": evidence}


def _choose_iv(individual: dict, data, resolved: dict, temp, max_hp) -> dict | None:
    """The IV of this individual when several appraisal windows were attached. Swiping to the next
    Pokémon with the appraisal open shows its bars while this one's frames still run (2026-12-01 live
    captures: 묘두기 15/15/13 for 3.7 s, then the next one's for 1.4 s, and the last one was used).
    Prefer the one IV that fits the CP and max HP for a level, otherwise the one held longest. The
    chosen window goes last (the form and the save read the last one); the others are marked."""
    windows = [a for a in individual.get("appraisals", []) if a["iv"]]
    if len({tuple(sorted(w["iv"].items())) for w in windows}) <= 1:
        return windows[-1]["iv"] if windows else None
    cp = (individual.get("cp") or {}).get("value")
    fits = [w for w in windows if level.estimate(data, resolved["species"], w["iv"], cp, max_hp, temp,
                                                 resolved["form"])["status"] == level.RESOLVED]
    if len({tuple(sorted(w["iv"].items())) for w in fits}) == 1:
        chosen = max(fits, key=lambda w: w.get("stable_seconds") or 0)
    else:
        chosen = max(windows, key=lambda w: w.get("stable_seconds") or 0)
    for window in windows:
        window["other_pokemon"] = window["iv"] != chosen["iv"]
    individual["appraisals"] = [a for a in individual["appraisals"] if a is not chosen] + [chosen]
    return chosen["iv"]


def form_from_types(data: reference.Reference | None, species_name: str | None, read: str | None) -> str | None:
    """The one form of the species whose types are the ones read on the detail screen ("FIRE" ->
    캐스퐁 Sunny, "ICE" -> 가라르 불비달마, "ELECTRIC/PSYCHIC" -> 알로라 라이츄). None when the species has one
    form, when several forms share those types (테오키스, 볼트로스: the stats decide) or none has them."""
    if data is None or not species_name or not read or not data.types:
        return None
    names = data.form_names(species_name)
    if len(names) < 2:
        return None
    pokemon_id = data.forms(species_name)[0].pokemon_id
    wanted = set(read.split("/"))
    matching = [name for name in names if set(data.types.get(f"{pokemon_id}|{name}") or []) == wanted]
    return matching[0] if len(matching) == 1 else None


def species_from_nickname(nickname: dict | None, data: reference.Reference | None) -> dict | None:
    """The species when the appraisal caption was never read but the nickname is a species name and a
    management number (`노보청01`). Only an exact game name followed by 2-3 digits counts; the level
    check against CP, HP and IV still has to agree before the candidate passes the save rules."""
    text = (nickname or {}).get("value")
    if not text or data is None:
        return None
    text = re.sub(r"^[^가-힣A-Za-z0-9]*R?(?=[가-힣])", "", text.strip())
    match = re.fullmatch(r"(.+?)\s*\d{2,3}", text)
    if not match or match[1] not in data.korean_names:
        return None
    return {"value": match[1], "votes": nickname["votes"], "observations": nickname["observations"],
            "source": "nickname"}


def fill_from_names(moves: dict, data, species: str | None, form: str | None) -> list[str]:
    """Fill an empty move slot from the names read without a power (fields.parse_moves name_only),
    taking only a name the species can learn in that slot letter for letter: without the power
    there is nothing else to check a reading against. The options are dropped afterwards.
    Returns the filled slots."""
    options = moves.pop("name_only", None) or {}
    filled = []
    if not moves.get("fast"):
        learnable = move_dictionary.learnable_names(data, species, form, "fast")
        if pick := next((o for o in options.get("fast", []) if o["value"] in learnable), None):
            moves["fast"] = {"value": pick["value"], "votes": pick["votes"], "observations": pick["observations"],
                             "power": None, "boost": None, "boost_kind": None, "read": "name_only"}
            filled.append("fast")
    if not moves.get("charged"):
        learnable = move_dictionary.learnable_names(data, species, form, "charged")
        fast_name = (moves.get("fast") or {}).get("value")
        found = [o for o in options.get("charged", []) if o["value"] in learnable and o["value"] != fast_name]
        top = found[0]["votes"] if found else 0
        picked = [o for o in found if o["votes"] * 2 >= top or o["together"]][:2]
        if picked:
            moves["charged"] = [{"value": o["value"], "votes": o["votes"], "observations": o["observations"],
                                 "power": None, "boost": None, "boost_kind": None, "read": "name_only"}
                                for o in picked]
            filled.append("charged")
    return filled


SUSPECT_KINDS = ("not_in_learnset", "other_slot")


def suspect_move(move: dict | None) -> bool:
    return bool(move) and (move.get("match") == "none" or move.get("marker_kind") in SUSPECT_KINDS)


def load_reference(data_dir: Path) -> reference.Reference | None:
    try:
        return reference.load(data_dir)
    except (OSError, ValueError, KeyError) as error:
        print(f"기준 데이터를 읽지 못해 레벨 계산을 건너뜁니다: {error}", flush=True)
        return None


def make_analyzer(store: JobStore, ffmpeg: str) -> tuple[Callable[[str], dict] | None, str]:
    """Prepare the worker's analyzer once. Returns (analyzer or None, message for the log)."""
    engine = ocr.engine()
    if reason := engine.unavailable():
        return None, f"OCR을 사용할 수 없어 프레임 추출만 실행합니다. {reason}"
    try:
        tool = engine.prepare()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        return None, f"{engine.label} 도구를 준비하지 못해 프레임 추출만 실행합니다: {error}"
    return (lambda scan_id: analyze_scan(store, scan_id, ffmpeg, tool)), f"{engine.label}·IV 분석을 함께 실행합니다."


EVIDENCE_NEIGHBOUR_SECONDS = 5


def _overlapping(individuals: list[dict], window: dict) -> dict | None:
    """The individual a window belongs to: the one it overlaps most in time, unless the frame the bars
    were read from shows another Pokémon; then a nearby individual that matches that frame, or none."""
    def overlap(individual: dict) -> float:
        return (min(individual["end_seconds"], window["end_seconds"])
                - max(individual["start_seconds"], window["start_seconds"]))
    ranked = sorted((i for i in individuals if overlap(i) > 0), key=overlap, reverse=True)
    reading = window.get("evidence_reading")
    if not reading:
        return ranked[0] if ranked else None
    nearby = [i for i in individuals if i not in ranked and overlap(i) > -EVIDENCE_NEIGHBOUR_SECONDS]
    for individual in ranked + sorted(nearby, key=overlap, reverse=True):
        if _matches_evidence(individual, reading):
            return individual
    window["evidence_mismatch"] = True
    return None


def _matches_evidence(individual: dict, reading: dict) -> bool:
    """False when the evidence frame shows another Pokémon. The code, species and max HP are read
    reliably; the CP (often hidden behind the Pokémon or glitched) counts only without a max HP."""
    def value(key):
        return (individual.get(key) or {}).get("value")
    keys = ["code", "species", "max_hp"] + ([] if "max_hp" in reading else ["cp"])
    return not any(key in reading and value(key) is not None and reading[key] != value(key) for key in keys)


def _save_evidence(ffmpeg: str, folder: Path, seconds: float, number: int) -> str:
    name = f"iv-{number:02d}.jpg"
    subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-protocol_whitelist", "file", "-ss", f"{seconds:.3f}", "-i", str(folder / "source"),
         "-frames:v", "1", "-q:v", "3", str(folder / name)],
        check=True, capture_output=True, timeout=60,
    )
    return name


def summary_lines(result: dict) -> list[str]:
    lines = []
    for number, individual in enumerate(result["individuals"], 1):
        def show(field):
            item = individual[field]
            return f"{item['value']} ({item['votes']}/{item['observations']})" if item else "-"
        ivs = [a["iv"] for a in individual.get("appraisals", []) if a["iv"]]
        iv = "/".join(str(v) for v in ivs[-1].values()) if ivs else "-"
        frames = individual["frames"]
        found = individual.get("level") or {}
        levels = ", ".join(f"{value:g}" for value in found.get("levels", []))
        lines.append(
            f"{number}. 프레임 {frames[0]}-{frames[-1]} · 종 {show('species')} · CP {show('cp')} "
            f"· 최대 HP {show('max_hp')} · IV 공/방/체 {iv} · 레벨 {levels or '-'} "
            f"({found.get('status', '-')})"
        )
    return lines
