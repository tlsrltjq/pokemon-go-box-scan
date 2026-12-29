"""육성: the stored list of what to grow and how far the box has got (box/growth.py), and 육성 목록 뽑기, the list that
the app works out by itself (growth_list.py, server/growth_runs.py)."""
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request

from ... import compare, growth_list, growth_plans
from ...box import growth
from ...gamedata import reference
from ..growth_runs import Elsewhere, Wish
from .context import Context, json_body
from ..routing import Routes

SHOWN = ("group", "label", "look", "steps", "bill", "alike", "reason")  # of an item, as it is kept


def router(ctx: Context) -> Routes:
    routes = Routes()
    runs = ctx.growth_runs

    def checked() -> dict:
        box = ctx.box_of()
        return {"plan": growth.check(box.growth_plan(), box.list(), reference.load_or_none(ctx.store.root))}

    @routes.get("/api/growth")
    def growth_plan():
        return checked()

    @routes.put("/api/growth")
    async def growth_replace(request: Request):
        payload = await json_body(request)
        box = ctx.box_of()
        try:
            plan = growth.normalize(payload, box.list(), reference.load_or_none(ctx.store.root))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        box.set_growth_plan(plan)
        return checked()

    @routes.delete("/api/growth")
    def growth_clear():
        ctx.box_of().set_growth_plan(None)
        return checked()

    @routes.delete("/api/growth/goals/{goal_id}")
    def growth_remove(goal_id: str):
        box = ctx.box_of()
        plan = box.growth_plan()
        try:
            plan = growth.without(plan or {}, goal_id)
        except KeyError:
            raise HTTPException(404, "목표를 찾지 못했습니다.") from None
        box.set_growth_plan(plan if plan["goals"] else None)
        return checked()

    # --- 육성 목록 뽑기

    def wish() -> Wish:
        """What a list would be made of now."""
        data, box, folder = ctx.load_reference(), ctx.box_of(), ctx.profile_root()
        entries, settings = box.list(), runs.kept(folder)["settings"]
        try:
            bosses, dates, unknown = growth_list.bosses_for(ctx.store.root, data, settings["goal"])
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(500, f"저장된 보스 목록을 읽지 못했습니다: {error}") from None
        near = sum(weight == growth_list.NEAR_WEIGHT for weight in bosses.values())
        about = {"box": len(entries), "near": near, "far": len(bosses) - near, "unknown": unknown,
                 "dates": {compare.boss_name(boss): when for boss, when in dates.items()}}
        return Wish(folder, data, entries, box.candies(), bosses, settings, about)

    def shown(found: dict, now: Wish | None, record: dict) -> dict:
        """A kept list for the page. `now` tells what has changed since; None while one is being made."""
        state, changed, reached = found["state"], [], ["open"] * len(found["state"]["items"])
        if now is not None:
            changed = [part for part, value in now.prints.items() if found["prints"].get(part) != value]
            reached = growth_list.reached(now.data, now.entries, state["items"], found["made_at"])
        items = [{"id": item["plan"]["who"], "state": reached[n], **{key: item[key] for key in SHOWN},
                  "places": [{**place, "dates": found["dates"].get(place["name"])} for place in item["places"]]}
                 for n, item in enumerate(state["items"])]
        families = dict.fromkeys(row["family"] for item in items for row in item["bill"] if "family" in row)
        candies = [{"family": family, "candy": (record["candies"].get(family) or {}).get("candy")}
                   for family in families]
        return {**{key: found[key] for key in ("made_at", "settings", "box", "usable", "near", "far", "unknown")},
                "done": state["done"], "changed": changed, "items": items, "candies": candies,
                # The last note of each one, which is the first to be taken back.
                "left_out": [{"id": note["id"], "label": note["label"], "steps": note["steps"] if note["upto"] else []}
                             for note in {note["id"]: note for note in state["left_out"]}.values()]}

    def view() -> dict:
        folder, record = ctx.profile_root(), ctx.box_of().candies()
        progress, kept, now, blocked = runs.progress(folder), runs.kept(folder), None, None
        found = kept["lists"].get(kept["settings"]["goal"])
        if progress is None:
            try:
                now = wish()
            except HTTPException as error:
                blocked = error.detail
        elif not progress["shown"]:
            found = None  # the list before this one: it is back when this one is stopped before it has an item
        return {
            "settings": kept["settings"], "defaults": growth_list.DEFAULTS, "goals": growth_list.GOALS,
            "caps": growth_list.CAPS, "keeps": growth_list.KEEPS,
            "resources": [{"key": key, "name": name, "assumed": growth_plans.ASSUMED[key],
                           "value": (record["items"].get(key) or {}).get("value")}
                          for key, name in growth_plans.RESOURCES.items()],
            "assumed_candy": growth_plans.ASSUMED_CANDY, "progress": progress, "said": runs.said(folder),
            "blocked": blocked, "empty": now is not None and not now.entries,
            "list": shown(found, now, record) if found else None}

    @routes.get("/api/growth/list")
    def list_view():
        return view()

    @routes.put("/api/growth/list/settings")
    async def list_settings(request: Request):
        payload = await json_body(request)
        folder = ctx.profile_root()
        if runs.progress(folder) is not None:
            raise HTTPException(409, "목록을 뽑는 동안에는 바꿀 수 없습니다. 먼저 취소해 주세요.")
        try:
            settings = growth_list.check_settings(payload)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        runs.set_settings(folder, settings)
        return await run_in_threadpool(view)

    def begin(now: Wish, anew: bool = False) -> dict:
        try:
            runs.start(now, anew)
        except Elsewhere:
            raise HTTPException(409, "다른 프로필의 목록을 뽑는 중입니다. 끝난 뒤에 다시 눌러 주세요.") from None
        return view()

    @routes.post("/api/growth/list/start")
    async def list_start(request: Request):
        """Goes on with the list of these settings, or begins it (`anew`: in any case)."""
        payload = await json_body(request)
        return await run_in_threadpool(lambda: begin(wish(), payload.get("anew") is True))

    @routes.post("/api/growth/list/stop")
    def list_stop():
        runs.stop(ctx.profile_root(), wait=True)
        return view()

    @routes.post("/api/growth/list/leave-out")
    async def list_leave_out(request: Request):
        """Takes the Pokémon of the item at the place "at" out of the list from there on, or one that was taken out back
        into it ("out": false), and looks for what comes in its place. When it is refused, nothing has changed."""
        payload = await json_body(request)
        who, at = str(payload.get("id")), payload.get("at")

        def changed(state: dict) -> dict:
            try:
                if payload.get("out") is False:
                    return growth_list.with_again(state, who)
                return growth_list.without(state, who, at if isinstance(at, int) else -1)
            except KeyError:
                raise HTTPException(404, "목록에서 이 포켓몬을 찾지 못했습니다.") from None

        def work() -> dict:
            folder, now = ctx.profile_root(), wish()
            goal, progress = now.settings["goal"], runs.progress(folder)
            if progress and not progress["shown"]:
                raise HTTPException(409, "목록을 새로 뽑는 중입니다. 첫 항목이 나온 뒤에 눌러 주세요.")
            if not runs.goes_on(now):
                raise HTTPException(409, "박스나 설정이 바뀌어 이 목록은 고칠 수 없습니다. 다시 뽑아 주세요.")
            changed(runs.kept(folder)["lists"][goal]["state"])  # before the list is stopped for it
            runs.stop(folder, wait=True)
            before = runs.kept(folder)["lists"][goal]["state"]
            state = changed(before)
            runs.set_state(folder, goal, state)
            if state["done"]:
                return view()
            try:
                return begin(now)
            except HTTPException:  # another profile's list is being made
                runs.set_state(folder, goal, before)
                raise
        return await run_in_threadpool(work)

    return routes
