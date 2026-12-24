"""The current raid and Max Battle bosses (the saved list, put right with the event calendar), their
recommendations, the refresh that downloads the outside lists, and the event calendar."""
import functools

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request

from ...gamedata import events, reference, research
from ...box import profiles
from ...battle import boss_calendar, boss_recommend, raid, sources
from .context import Context, json_body
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    store = ctx.store
    raid_fetch = ctx.raid_fetch
    recent_options = ctx.recent_options
    profile_id = ctx.profile_id
    box_of = ctx.box_of
    load_reference = ctx.load_reference
    raid_listing = ctx.raid_listing
    calculating_while = ctx.calculating_while

    def with_calendar_check(listing: dict, data) -> dict:
        """The list with its comparison against the saved calendar (made in raid_listing); never downloads."""
        listing.setdefault("calendar_check", None)
        return listing

    @routes.get("/api/raids/current")
    def raids_current():
        data = load_reference()
        return with_calendar_check(raid_listing(data), data)

    @routes.post("/api/raids/current/refresh")
    def raids_refresh():
        # The only request in this page that goes to the internet, and only when the user asks.
        data = load_reference()
        try:
            refreshed = sources.refresh(store.root, fetch=raid_fetch)
        except (OSError, ValueError) as error:
            raise HTTPException(502, f"보스 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {error}") from None
        errors = refreshed["errors"]
        events_error = " ".join(text for text in (
            f"이벤트 달력을 갱신하지 못했습니다. 기존 달력을 유지합니다: {errors['events']}"
            if "events" in errors else None,
            f"필드 리서치 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['research']}"
            if "research" in errors else None) if text) or None
        releases_error = " ".join(text for text in (
            f"다이맥스·메가 출시 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['releases']}"
            if "releases" in errors else None,
            f"포켓몬·폼 출시 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['availability']}"
            if "availability" in errors else None) if text) or None
        listing = raid_listing(data)  # after the calendar, whose Max Battles join the list
        listing["events_error"] = events_error
        listing["releases_error"] = releases_error
        return with_calendar_check(listing, data)

    @routes.get("/api/events")
    def events_current():
        data = reference.load_or_none(store.root)
        try:
            listing = events.current(store.root)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(500, f"저장된 이벤트 달력을 읽지 못했습니다: {error}") from None
        return events.view(listing, data)

    @routes.get("/api/research")
    def research_current():
        """The saved field research tasks and their Pokémon (never downloads)."""
        data = reference.load_or_none(store.root)
        try:
            listing = research.current(store.root)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(500, f"저장된 필드 리서치 목록을 읽지 못했습니다: {error}") from None
        return research.view(listing, data)

    @routes.post("/api/raids/current/max-tier")
    async def raids_max_tier(request: Request):
        """The tier the user saw in the game for a max battle boss taken from the event calendar
        (tier null goes back to the guess). Returns the list with it applied."""
        payload = await json_body(request)
        data = load_reference()
        listing = raid_listing(data)
        boss = next((b for b in listing["max_battles"] if b.get("tier_source")
                     and b["species"] == payload.get("species") and b["form"] == payload.get("form")), None)
        if boss is None:
            raise HTTPException(404, "달력에서 가져온 맥스배틀 보스 중에 그 포켓몬이 없습니다.")
        try:
            boss_calendar.choose_tier(store.root, boss["species"], boss["form"], payload.get("tier"))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return with_calendar_check(raid_listing(data), data)

    @routes.post("/api/raids/current/recommend")
    async def raids_recommend(request: Request):
        payload = await json_body(request)
        data = load_reference()
        listing = raid_listing(data)
        if not listing["version"] or payload.get("version") != listing["version"]:
            raise HTTPException(409, "보스 목록이 바뀌었습니다. 화면을 새로 고치세요.")
        kind = payload.get("kind")
        bosses = {"raid": listing["raids"], "max": listing["max_battles"]}.get(kind)
        boss = next((b for b in bosses or [] if b["index"] == payload.get("index")), None)
        if boss is None:
            raise HTTPException(404, "목록에서 그 보스를 찾지 못했습니다.")
        entries = box_of().list()
        try:
            result = await calculating_while(lambda: boss_recommend.recommend(store.root, data, entries, boss, payload))
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None
        recent_options[(profile_id(), kind)] = result["options"]  # as the cache key has them
        return {"kind": kind, "index": boss["index"], **result}

    @routes.post("/api/raids/current/cached")
    async def raids_cached(request: Request):
        """Every saved recommendation of the current bosses for these settings, at once; nothing is calculated.
        The page shows these first and asks /recommend only for the rest."""
        payload = await json_body(request)
        data = load_reference()
        listing = raid_listing(data)
        if not listing["version"] or payload.get("version") != listing["version"]:
            raise HTTPException(409, "보스 목록이 바뀌었습니다. 화면을 새로 고치세요.")
        entries = box_of().list()

        def saved():
            found = []
            prints = {}
            for boss in listing["raids"] + listing["max_battles"]:
                if payload.get("kind") in (None, boss["kind"]):
                    result = boss_recommend.cached(store.root, data, entries, boss, payload, prints)
                    if result is not None:
                        found.append({"kind": boss["kind"], "index": boss["index"], **result})
            return found

        return {"results": await run_in_threadpool(saved)}

    return routes


def warm_jobs(ctx: Context):
    """For the background round: every current boss of every profile, with the default settings and the
    settings last asked for. Saved results return at once, so a round after no change is quick."""
    store = ctx.store
    recent_options = ctx.recent_options
    box_of = ctx.box_of
    raid_listing = ctx.raid_listing

    data = reference.load_or_none(store.root)
    if data is None or not data.move_stats:
        return
    listing = raid_listing(data)
    for pid in [p["id"] for p in profiles.listing(store.root)] or [profiles.DEFAULT]:
        entries = box_of(pid).list()
        for kind, bosses in (("raid", listing["raids"]), ("max", listing["max_battles"])):
            settings = [boss_recommend.DEFAULT_OPTIONS[kind]]
            if (recent := recent_options.get((pid, kind))) and recent not in settings:
                settings.append(recent)
            for options in settings:
                for boss in bosses:
                    if boss["status"] == "ok":
                        yield functools.partial(boss_recommend.recommend, store.root, data, entries, boss, options)
