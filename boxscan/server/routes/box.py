"""내 박스: the saved entries, candies and items, editing, numbers, and the exports."""
from uuid import UUID

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ...box import ai_export, export, review
from ...battle import boss_recommend, boxview, common, max_battle, raid
from ...gamedata import reference
from ...box.box import CodeTaken, Conflict
from .context import Context, json_body
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    store = ctx.store
    box_of = ctx.box_of
    raid_listing = ctx.raid_listing
    attachment = ctx.attachment

    @routes.get("/api/pokemon")
    def pokemon_list(species: str | None = None):
        # Already plain JSON values, sent as they are. (2026-12-09: FastAPI's encoder, which walked every value
        # of a returned dict first, was most of the 3.3-3.9 s for a box of 13,500. routing.Json does not walk.)
        entries = boxview.with_details(box_of().list(species), reference.load_or_none(store.root))
        return JSONResponse({"pokemon": entries})

    @routes.get("/api/candies")
    def candy_list():
        return box_of().candies()

    @routes.patch("/api/candies/{family}")
    async def candy_edit(family: str, request: Request):
        payload = await json_body(request)
        try:
            return box_of().set_candy(family, payload)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @routes.patch("/api/items")
    async def items_edit(request: Request):
        payload = await json_body(request)
        try:
            return {"items": box_of().set_items(payload)}
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @routes.post("/api/pokemon", status_code=201)
    async def pokemon_add(request: Request):
        payload = await json_body(request)
        data = reference.load_or_none(store.root)
        try:
            values = review.normalize(payload.get("values"), data)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if not values.get("species"):
            raise HTTPException(422, "종 이름을 입력하세요.")
        note = payload.get("note")
        if note is not None and (not isinstance(note, str) or len(note) > 200):
            raise HTTPException(422, "메모는 200자 이하로 적어 주세요.")
        values["cp_source"] = "manual" if values.get("cp") else None
        return box_of().add(values, note or None)

    @routes.get("/api/pokemon/{pokemon_id}")
    def pokemon_detail(pokemon_id: UUID):
        entry = box_of().get(str(pokemon_id))
        if entry is None:
            raise HTTPException(404, "박스에서 개체를 찾을 수 없습니다.")
        return entry

    @routes.get("/api/exports/box.xlsx")
    def export_box():
        data = reference.load_or_none(store.root)
        content = export.workbook_bytes(box_of().list(), data, export.app_version(), box_of().candies())
        return Response(content, media_type=export.MEDIA_TYPE, headers={
            "Content-Disposition": attachment(export.filename())})

    @routes.get("/api/exports/box-ai.md")
    def export_ai(raids: bool = True):
        """The box and the app's battle results as Markdown for the user's own AI assistant."""
        data = reference.load_or_none(store.root)
        entries = box_of().list()
        battles = None
        if raids and data is not None and data.move_stats:
            listing = raid_listing(data)
            battles = []
            bosses = [boss for boss in listing["raids"] + listing["max_battles"] if boss["status"] == "ok"]
            for place, boss in enumerate(bosses, 1):
                try:  # cached per boss, box and options; raids follow the growth rules (mega, rejoin)
                    common.step(place, len(bosses))
                    options = ai_export.RAID_OPTIONS if boss["kind"] == "raid" else {}
                    battles.append((boss,
                        boss_recommend.recommend(store.root, data, entries, boss, options)["summary"]))
                except common.GivenUp as error:  # not a file with some of the bosses
                    raise HTTPException(422, str(error)) from None
                except raid.RaidError:
                    continue
        content = ai_export.markdown(entries, data, box_of().candies(), export.app_version(), battles,
                                     f"{raid.ENGINE_VERSION}, {max_battle.ENGINE_VERSION}")
        return Response(content.encode("utf-8"), media_type=ai_export.MEDIA_TYPE, headers={
            "Content-Disposition": attachment(ai_export.filename())})

    @routes.patch("/api/pokemon/{pokemon_id}")
    async def pokemon_edit(pokemon_id: UUID, request: Request):
        payload = await json_body(request)
        existing = box_of().get(str(pokemon_id))
        if existing is None:
            raise HTTPException(404, "박스에서 개체를 찾을 수 없습니다.")
        revision = payload.get("expected_revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise HTTPException(422, "현재 revision을 함께 보내야 합니다.")
        data = reference.load_or_none(store.root)
        sent = payload.get("values") or {}
        raw = sent if not isinstance(sent, dict) or "form" in sent or not existing.get("form") \
            else {**sent, "form": existing["form"]}  # an older client keeps the chosen form
        try:
            values = review.normalize(raw, data)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if "max_moves" not in sent:
            values["max_moves"] = existing.get("max_moves") or []  # an older client did not send them
        for key in ("mega_evolved", "mega_evolved_kinds", "mega_move_off"):
            if key not in sent:
                values[key] = existing.get(key)
        # A CP the user typed is a manual value; an unchanged CP keeps where it came from.
        changed = (values["cp"], values["max_hp"]) != (existing.get("cp"), existing.get("max_hp"))
        values["cp_source"] = "manual" if changed else existing.get("cp_source")
        note = payload.get("note")
        if note is not None and (not isinstance(note, str) or len(note) > 200):
            raise HTTPException(422, "수정 메모는 200자 이하로 적어 주세요.")
        try:
            return box_of().edit(str(pokemon_id), values, revision, note or None)
        except Conflict as error:
            raise HTTPException(409, str(error)) from None

    @routes.post("/api/pokemon/{pokemon_id}/code")
    async def pokemon_code(pokemon_id: UUID, request: Request):
        payload = await json_body(request)
        revision, number = payload.get("expected_revision"), payload.get("number")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise HTTPException(422, "현재 revision을 함께 보내야 합니다.")
        if isinstance(number, str) and number.strip().isdigit():
            number = int(number.strip())
        try:
            return box_of().set_code(str(pokemon_id), number, revision, payload.get("swap") is True)
        except CodeTaken as error:
            holder = error.holder
            return JSONResponse({"detail": str(error), "holder": {key: holder.get(key) for key in (
                "id", "code", "species", "cp", "nickname", "deleted")}}, status_code=409)
        except Conflict as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @routes.delete("/api/pokemon/{pokemon_id}", status_code=204)
    def pokemon_delete(pokemon_id: UUID, revision: int):
        try:
            box_of().delete(str(pokemon_id), revision)
        except Conflict as error:
            raise HTTPException(409, str(error)) from None

    return routes
