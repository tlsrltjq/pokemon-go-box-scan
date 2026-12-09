import base64
import binascii
import contextvars
import functools
import json
import re
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from . import ai_export, autosave, availability, backup, boxlist, cleanup, events, evolution, export, live, profiles, rankings, releases, sprites, max_battle, raid, raid_bosses, reference, review
from .forms import display_name
from . import species as species_names
from .species import TEMP_NAMES
from .analysis import LIVE_FILE, RESULT, detail_frame
from .box import BoxStore, CodeTaken, Conflict
from .prewarm import Prewarmer
from .store import JobStore
from .video import MAX_FRAMES

MAX_UPLOAD_BYTES = 2 * 1024 ** 3  # an iPhone's original screen recording of up to ten minutes
AUTO_BACKUP_CHECK_SECONDS = 3600
MAX_BACKUP_UPLOAD_BYTES = 8 * 1024 ** 3


async def _json_body(request: Request) -> dict:
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "JSON 요청만 지원합니다.")
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "요청 형식이 올바르지 않습니다.") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "요청 형식이 올바르지 않습니다.")
    return payload
WEB = Path(__file__).with_name("web")
# The profile of the request: /p/<id>/... picks it (the prefix is taken off before routing). Other
# requests use the data folder's own box (DEFAULT, as the command line does); pages without a profile
# go to the first profile, so the screens always show one the user added (there is no 기본 profile).
# Pages use relative links, so a tab opened on one profile stays on it.
CURRENT_PROFILE: contextvars.ContextVar[str] = contextvars.ContextVar("boxscan_profile", default=profiles.DEFAULT)
PROFILE_PATH = re.compile(r"^/p/([^/]+)(/.*)?$")
PAGES = {"/", "/box", "/raid", "/max", "/events", "/raids", "/rankings"}


class ProfilePath:
    """ASGI middleware: /p/<id>/rest -> rest, with the profile set for the request."""

    def __init__(self, app, root: Path):
        self.app, self.root = app, root

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["path"] in PAGES and scope["method"] in ("GET", "HEAD") and (first := profiles.first(self.root)):
            query = scope.get("query_string", b"").decode()
            target = f"/p/{first}{scope['path']}" + (f"?{query}" if query else "")
            await RedirectResponse(target, status_code=307)(scope, receive, send)
            return
        if not (match := PROFILE_PATH.match(scope["path"])):
            await self.app(scope, receive, send)
            return
        profile_id, rest = match[1], match[2]
        if profiles.get(self.root, profile_id) is None:
            await JSONResponse({"detail": "알 수 없는 프로필입니다."}, status_code=404)(scope, receive, send)
            return
        if rest is None:  # /p/<id> -> /p/<id>/ so relative links resolve inside the profile
            await RedirectResponse(f"/p/{profile_id}/", status_code=307)(scope, receive, send)
            return
        token = CURRENT_PROFILE.set(profile_id)
        try:
            await self.app({**scope, "path": rest, "raw_path": rest.encode()}, receive, send)
        finally:
            CURRENT_PROFILE.reset(token)


def create_app(
    data_dir: Path,
    host: str = "127.0.0.1",
    lan_password: str | None = None,
    live_manager: live.Manager | None = None,
    auto_backup: bool = False,
    raid_fetch=None,
    prewarm: bool = False,
    calc_processes: int = 0,
) -> FastAPI:
    if host != "127.0.0.1" and not lan_password:
        raise ValueError("LAN 모드에는 접속 암호가 필요합니다.")
    store = JobStore(data_dir)
    capture = live_manager or live.Manager(store)
    boxes: dict[str, BoxStore] = {}
    boxes_lock = threading.Lock()

    def profile_id() -> str:
        return CURRENT_PROFILE.get()

    def current_profile() -> dict:
        return profiles.get(store.root, profile_id()) or {"id": profile_id(), "name": "프로필 없음",
                                                          "color": profiles.COLORS[-1]}

    def profile_root(pid: str | None = None) -> Path:
        return profiles.folder(store.root, pid or profile_id())

    def box_of(pid: str | None = None) -> BoxStore:
        """The box of a profile, the request's by default."""
        pid = pid or profile_id()
        with boxes_lock:
            if pid not in boxes:
                boxes[pid] = BoxStore(profile_root(pid))
            return boxes[pid]

    def scan_box(scan_id) -> BoxStore:
        """A scan's candidates are saved into the box of the profile it was made for."""
        return box_of(profiles.of_job(store.get(str(scan_id))))

    stop_backups = threading.Event()

    def backup_loop():
        # A daily safety copy of the box: made when the newest backup is older than a day. Backups
        # are small (box and reference version only) and are never deleted automatically.
        while not stop_backups.is_set():
            for profile in profiles.listing(store.root):
                try:
                    backup.ensure_recent(store.root, export.app_version(), box_dir=profile_root(profile["id"]),
                                         profile=profile)
                except Exception as error:  # a failed backup must not stop the server
                    print(f"자동 백업을 만들지 못했습니다({profile['name']}): {error}", flush=True)
            stop_backups.wait(AUTO_BACKUP_CHECK_SECONDS)

    # Recommendations calculated ahead in the background (prewarm.py): woken by changes, paused while the
    # user's own recommendation is calculated or a live capture runs.
    calculating = [0]
    calculating_lock = threading.Lock()
    recent_options: dict[tuple[str, str], dict] = {}  # (profile, kind) -> the settings last asked for

    def capturing() -> bool:
        session = getattr(capture, "session", None)
        return session is not None and not session.finished.is_set()

    # With child processes, all but one calculate the background round, the last one is kept for the user.
    warmer = Prewarmer(lambda: warm_jobs(), busy=lambda: calculating[0] > 0 or capturing(),
                       log=lambda message: print(message, flush=True), parallel=max(1, calc_processes - 1))

    @asynccontextmanager
    async def lifespan(_app):
        if auto_backup:
            threading.Thread(target=backup_loop, daemon=True).start()
        if calc_processes:
            raid_bosses.use_processes(calc_processes)
        if prewarm:
            warmer.start()
        yield
        warmer.stop()
        if calc_processes:
            raid_bosses.use_processes(0)
        stop_backups.set()
        capture.shutdown()  # finish the live scan with what it has read

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.warmer = warmer  # tests run a round directly

    @app.middleware("http")
    async def protect_local_data(request: Request, call_next):
        if lan_password is not None:
            scheme, _, value = request.headers.get("authorization", "").partition(" ")
            try:
                credentials = base64.b64decode(value, validate=True)
            except (ValueError, binascii.Error):
                credentials = b""
            if scheme.lower() != "basic" or not secrets.compare_digest(
                credentials, f"boxscan:{lan_password}".encode()
            ):
                return JSONResponse(
                    {"detail": "접속 암호가 필요합니다."},
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="Box Scan", charset="UTF-8"'},
                )
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = f"{request.url.scheme}://{request.headers['host']}"
            origin = request.headers.get("origin")
            if origin is not None and origin != expected:
                return JSONResponse({"detail": "다른 사이트의 요청입니다."}, status_code=403)
        response = await call_next(request)
        # Nothing is kept in the browser's cache except what a route marks itself: the Pokémon images (the
        # same file for everyone, a day). They were sent again on every page (2026-12-09: 54 on the raid page).
        response.headers.setdefault("Cache-Control", "no-store")
        if (request.method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400
                and not request.url.path.endswith(("/recommend", "/cached"))):
            warmer.nudge()  # the box, the boss list or a chosen tier may have changed
        return response

    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost"] if host == "127.0.0.1" else [host],
    )
    app.add_middleware(ProfilePath, root=store.root)
    # Text and JSON are compressed for a phone on the home Wi-Fi (the box list: 716KB -> about 100KB). Starlette
    # already leaves pictures, video, zips and live event streams as they are.
    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.mount("/assets", StaticFiles(directory=WEB), name="assets")

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/box")
    def box_page():
        return FileResponse(WEB / "box.html")

    @app.get("/raid")
    def raid_page():
        return FileResponse(WEB / "raid.html")

    @app.get("/max")
    def max_page():
        return FileResponse(WEB / "max.html")

    @app.get("/events")
    def events_page():
        return FileResponse(WEB / "events.html")

    @app.get("/rankings")
    def rankings_page():
        return FileResponse(WEB / "rankings.html")

    def ranking_inputs(data):
        """What the type rankings take besides the game data: the Dynamax species known from the release list
        and the current Max list, the released Dynamax·mega list, the saved release file it came from, and the
        released forms (availability.Checker, None before the first refresh) with their saved file. The boxes
        do not change which Pokémon are ranked (a reference the same for everyone); they only mark the lines."""
        extra = []
        try:
            bosses = raid_listing(data)["max_battles"]
        except HTTPException:
            bosses = []
        for boss in bosses:
            if boss.get("species"):
                extra.append((boss["species"], boss.get("form"), "gigantamax" if boss.get("tier") == "gmax" else "dynamax"))
        try:
            saved = releases.current(store.root)
        except (OSError, ValueError, KeyError):
            saved = None
        out = releases.released(saved)
        try:
            forms = availability.current(store.root)
        except (OSError, ValueError, KeyError):
            forms = None
        return rankings.known_dynamax(data, extra, out), out, saved, availability.checker(forms, data), forms

    @app.get("/api/rankings")
    def rankings_current():
        """Type rankings (raid attackers, Max attackers, Max tanks), each line with this profile's box.
        Dynamax species are those of the release list and the current Max list (G-Max moves before the
        first refresh)."""
        data = load_reference()
        known, out, saved, available, forms = ranking_inputs(data)
        lists = rankings.with_box(rankings.compute(data, known, out["mega"] if out else None, available),
                                  box_of().list(), data)
        source = None
        if saved:
            manifest = saved["manifest"]
            source = {"credit": manifest["credit"], "fetched_at": manifest["fetched_at"],
                      "counts": {kind: len(rows) for kind, rows in out.items()}}
        forms_source = None
        if forms:
            manifest = forms["manifest"]
            forms_source = {"credit": manifest["credit"], "fetched_at": manifest["fetched_at"],
                            "released": manifest["counts"]["released"]}
        # Plain JSON (no FastAPI encoder walk over the ~4,300 lines: about a second, 2026-12-09)
        return JSONResponse({"kinds": rankings.KINDS, "limit": rankings.LIMIT, "show": rankings.SHOW, "level": rankings.LEVEL,
                             "releases": source, "availability": forms_source,
                             "types": [{"code": t, "name": raid.TYPE_NAMES.get(t, t)} for t in rankings.TYPES],
                             "lists": lists})

    @app.get("/raids")
    def raids_page():
        # The former 레이드·이벤트 page: its raid part is now on 레이드 추천, its calendar on 이벤트.
        return RedirectResponse("raid", status_code=307)  # relative: stays inside /p/<id>/

    def load_reference():
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        if data is None or not data.move_stats:
            raise HTTPException(409, "전투 계산용 기준 데이터가 없습니다. 이 컴퓨터에서 reference update를 실행하세요.")
        return data

    @app.get("/api/raid/options")
    def raid_options(species: str | None = None):
        data = load_reference()
        options = {
            "species": sorted(name for name, pokemon_id in data.korean_names.items() if pokemon_id in data.stats),
            "tiers": [{"id": key, **{k: v for k, v in rule.items() if k != "cpm"}}
                      for key, rule in raid.RULESET["tiers"].items()],
            "weather": [{"id": key, "name": name} for key, name in raid.WEATHER_NAMES.items()],
            "ruleset": raid.RULESET["version"],
        }
        if species:
            forms = data.forms(species)
            if not forms:
                raise HTTPException(404, "기준 데이터에서 그 종을 찾지 못했습니다.")
            pokemon_id = forms[0].pokemon_id
            learnset = (data.learnsets or {}).get(f"{pokemon_id}|Normal") or {}
            options["boss"] = {
                "forms": [{"id": name, "name": display_name(pokemon_id, name) or "기본 모습"}
                          for name in data.form_names(species)],
                "temp": [{"id": k, "name": TEMP_NAMES.get(k, k)} for k in (data.temp_stats or {}).get(pokemon_id, {})],
                "fast": [{"id": m, "name": data.move_names.get(m, m)} for m in learnset.get("fast", [])],
                "charged": [{"id": m, "name": data.move_names.get(m, m)} for m in learnset.get("charged", [])],
            }
        return options

    async def calculating_while(work):
        """Runs a recommendation off the event loop; the background round (prewarm) waits meanwhile."""
        with calculating_lock:
            calculating[0] += 1
        try:
            return await run_in_threadpool(work)
        finally:
            with calculating_lock:
                calculating[0] -= 1

    @app.post("/api/raid/recommend")
    async def raid_recommend(request: Request):
        payload = await _json_body(request)
        data = load_reference()

        def text(key):
            value = payload.get(key)
            return value.strip() or None if isinstance(value, str) else None

        def number(key):
            value = payload.get(key)
            if value in (None, ""):
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                raise HTTPException(422, "숫자 입력을 확인하세요.") from None

        species = text("species")
        if not species:
            raise HTTPException(422, "보스 이름을 입력하세요.")
        trainers = payload.get("trainers", 1)
        if isinstance(trainers, str) and trainers.strip().isdigit():
            trainers = int(trainers)
        shadow = payload.get("shadow")
        if shadow is not None and not isinstance(shadow, dict):
            raise HTTPException(422, "그림자 레이드 설정이 올바르지 않습니다.")
        dodge = payload.get("dodge") or "auto"
        if dodge not in raid.DODGE_MODES:
            raise HTTPException(422, "회피 방식을 다시 선택하세요.")
        try:
            mega = raid_bosses.mega_mode(payload)
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None
        style = text("style") or "party"
        if style not in raid.PARTY_STYLES:
            raise HTTPException(422, "파티 방식을 다시 선택하세요.")
        extra = {"trainers": trainers, "shadow": shadow, "dodge": dodge, "mega": mega, "style": style}
        common = dict(form=text("form"), temp=text("temp"), time_limit_s=number("time_limit_s"),
                      rejoin_delay_s=number("rejoin_delay_s"), boss_fast=text("boss_fast"),
                      boss_charged=text("boss_charged"), **extra)
        entries = box_of().list()
        tier = text("tier") or "5"

        def calculate():  # in a calculation process (raid_bosses.compute), waited for off the event loop
            found = raid_bosses.compute(raid.recommend, data, entries, species, tier,
                                        weather=text("weather") or "", **common)
            if payload.get("compare_weather") is True:
                found["weather_comparison"] = raid_bosses.compute(raid.compare_weather, data, entries, species,
                                                                  tier, **common)
            return found

        try:
            result = await calculating_while(calculate)
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None
        result["boss"]["temp_name"] = TEMP_NAMES.get(result["boss"]["temp"])
        return result

    def raid_listing(data) -> dict:
        try:
            listing = raid_bosses.current(store.root)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(500, f"저장된 보스 목록을 읽지 못했습니다: {error}") from None
        if listing is None:
            return {"version": None, "raids": [], "max_battles": [], "failed": 0, "errors": {}}
        result = raid_bosses.mapped(data, listing)
        try:
            saved = events.current(store.root)
        except (OSError, ValueError, KeyError):
            saved = None
        # The raids on now in this computer's local time: the source list lags a rotation in Korea, so
        # the saved event calendar drops bosses that ended and adds the new ones. Never downloads.
        raid_bosses.with_calendar(result, saved, data)
        # Max battles the source does not list (its list can be empty) come from the event calendar.
        try:
            calendar = events.view(saved, data) if saved is not None else None
        except (OSError, ValueError, KeyError):
            calendar = None
        result["max_battles"] += raid_bosses.calendar_max(data, calendar, result["max_battles"],
                                                          chosen=raid_bosses.chosen_tiers(store.root))
        return result

    def with_calendar_check(listing: dict, data) -> dict:
        """The list with its comparison against the saved calendar (made in raid_listing); never downloads."""
        listing.setdefault("calendar_check", None)
        return listing

    @app.get("/api/raids/current")
    def raids_current():
        data = load_reference()
        return with_calendar_check(raid_listing(data), data)

    @app.post("/api/raids/current/refresh")
    def raids_refresh():
        # The only request in this page that goes to the internet, and only when the user asks.
        data = load_reference()
        try:
            raid_bosses.update(store.root, fetch=raid_fetch)
        except (OSError, ValueError) as error:
            raise HTTPException(502, f"보스 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {error}") from None
        try:  # the event calendar is refreshed with the list; a failure keeps the previous calendar
            events.update(store.root, fetch=raid_fetch)
            events_error = None
        except (OSError, ValueError) as error:
            events_error = f"이벤트 달력을 갱신하지 못했습니다. 기존 달력을 유지합니다: {error}"
        try:  # the released Dynamax, Gigantamax and Mega forms (rankings); a failure keeps the previous list
            releases.update(store.root, fetch=raid_fetch)
            releases_error = None
        except (OSError, ValueError) as error:
            releases_error = f"다이맥스·메가 출시 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {error}"
        try:  # the released species, forms and Shadow forms (rankings); a failure keeps the previous list
            availability.update(store.root, fetch=raid_fetch)
        except (OSError, ValueError) as error:
            releases_error = ((releases_error + " ") if releases_error else "") + \
                f"포켓몬·폼 출시 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {error}"
        listing = raid_listing(data)  # after the calendar, whose Max Battles join the list
        listing["events_error"] = events_error
        listing["releases_error"] = releases_error
        return with_calendar_check(listing, data)

    def sprite_targets() -> tuple[list[str], object]:
        """Images for the box, the saved raid list, the event calendar's bosses and the type rankings' lines,
        and the game data (its English species names make the source's file names)."""
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        bosses = []
        if data is not None and data.move_stats:
            listing = raid_listing(data)
            bosses += [b for b in listing["raids"] + listing["max_battles"] if b["status"] == "ok"]
            known, out, _, available, _ = ranking_inputs(data)
            lists = rankings.compute(data, known, out["mega"] if out else None, available)
            bosses += [line for by_type in lists.values() for lines in by_type.values() for line in lines]
        try:
            calendar = events.view(events.current(store.root), data)
        except (OSError, ValueError, KeyError):
            calendar = {"events": []}
        bosses += [b for e in calendar["events"] for b in e["bosses"] + ([e["spotlight"]] if e["spotlight"] else [])
                   if b.get("dex")]
        return sprites.wanted(box_of().list(), data, bosses), data

    @app.get("/api/sprite")
    def sprite(dex: int, form: str | None = None, temp: str | None = None, shiny: bool = False):
        """A stored Pokémon image; 404 until the user downloads the images."""
        path = sprites.find(store.root, dex, sprites.suffix(form, temp), shiny)
        if path is None:
            raise HTTPException(404, "이미지를 아직 받지 않았습니다.")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/sprites")
    def sprites_status():
        return sprites.status(store.root, sprite_targets()[0])

    @app.post("/api/sprites/download")
    def sprites_download():
        # Goes to the internet only when the user presses the button; the box itself is not sent.
        names, data = sprite_targets()
        result = sprites.download(store.root, names, data)
        return {**result, **sprites.status(store.root, names)}

    @app.get("/api/events")
    def events_current():
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        try:
            listing = events.current(store.root)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(500, f"저장된 이벤트 달력을 읽지 못했습니다: {error}") from None
        return events.view(listing, data)

    @app.post("/api/raids/current/max-tier")
    async def raids_max_tier(request: Request):
        """The tier the user saw in the game for a max battle boss taken from the event calendar
        (tier null goes back to the guess). Returns the list with it applied."""
        payload = await _json_body(request)
        data = load_reference()
        listing = raid_listing(data)
        boss = next((b for b in listing["max_battles"] if b.get("tier_source")
                     and b["species"] == payload.get("species") and b["form"] == payload.get("form")), None)
        if boss is None:
            raise HTTPException(404, "달력에서 가져온 맥스배틀 보스 중에 그 포켓몬이 없습니다.")
        try:
            raid_bosses.choose_tier(store.root, boss["species"], boss["form"], payload.get("tier"))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return with_calendar_check(raid_listing(data), data)

    @app.post("/api/raids/current/recommend")
    async def raids_recommend(request: Request):
        payload = await _json_body(request)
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
            result = await calculating_while(lambda: raid_bosses.recommend(store.root, data, entries, boss, payload))
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None
        recent_options[(profile_id(), kind)] = result["options"]  # as the cache key has them
        return {"kind": kind, "index": boss["index"], **result}

    @app.post("/api/raids/current/cached")
    async def raids_cached(request: Request):
        """Every saved recommendation of the current bosses for these settings, at once; nothing is calculated.
        The page shows these first and asks /recommend only for the rest."""
        payload = await _json_body(request)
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
                    result = raid_bosses.cached(store.root, data, entries, boss, payload, prints)
                    if result is not None:
                        found.append({"kind": boss["kind"], "index": boss["index"], **result})
            return found

        return {"results": await run_in_threadpool(saved)}

    def warm_jobs():
        """For the background round: every current boss of every profile, with the default settings and the
        settings last asked for. Saved results return at once, so a round after no change is quick."""
        data = reference.load(store.root)
        if data is None or not data.move_stats:
            return
        listing = raid_listing(data)
        for pid in [p["id"] for p in profiles.listing(store.root)] or [profiles.DEFAULT]:
            entries = box_of(pid).list()
            for kind, bosses in (("raid", listing["raids"]), ("max", listing["max_battles"])):
                settings = [raid_bosses.DEFAULT_OPTIONS[kind]]
                if (recent := recent_options.get((pid, kind))) and recent not in settings:
                    settings.append(recent)
                for options in settings:
                    for boss in bosses:
                        if boss["status"] == "ok":
                            yield functools.partial(raid_bosses.recommend, store.root, data, entries, boss, options)

    @app.get("/api/max/options")
    def max_options(species: str | None = None):
        data = load_reference()
        options = {
            "species": sorted(name for name, pokemon_id in data.korean_names.items() if pokemon_id in data.stats),
            "tiers": [{"id": key, "name": rule["name"], "hp": rule["hp"], "time_limit": rule["time_limit"]}
                      for key, rule in max_battle.RULESET["tiers"].items()],
            "weather": [{"id": key, "name": name} for key, name in raid.WEATHER_NAMES.items()],
            "ruleset": max_battle.RULESET["version"],
        }
        if species:
            forms = data.forms(species)
            if not forms:
                raise HTTPException(404, "기준 데이터에서 그 종을 찾지 못했습니다.")
            pokemon_id = forms[0].pokemon_id
            learnset = (data.learnsets or {}).get(f"{pokemon_id}|Normal") or {}
            options["boss"] = {
                "forms": [{"id": name, "name": display_name(pokemon_id, name) or "기본 모습"}
                          for name in data.form_names(species)],
                "charged": [{"id": m, "name": data.move_names.get(m, m),
                             "type": raid.TYPE_NAMES.get(getattr(raid._move(data, m), "type", None))}
                            for m in learnset.get("charged", [])],
            }
        return options

    @app.post("/api/max/recommend")
    async def max_recommend(request: Request):
        payload = await _json_body(request)
        data = load_reference()

        def text(key):
            value = payload.get(key)
            return value.strip() or None if isinstance(value, str) else None

        def number(key):
            value = payload.get(key)
            if value in (None, ""):
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                raise HTTPException(422, "숫자 입력을 확인하세요.") from None

        species = text("species")
        if not species:
            raise HTTPException(422, "보스 이름을 입력하세요.")
        trainers = number("trainers") or 1
        if trainers != int(trainers):
            raise HTTPException(422, "함께하는 트레이너 수는 1~4명입니다.")
        dodge = payload.get("dodge") or "auto"
        if dodge not in raid.DODGE_MODES:
            raise HTTPException(422, "회피 방식을 다시 선택하세요.")
        entries = box_of().list()
        try:
            return await calculating_while(lambda: raid_bosses.compute(
                max_battle.recommend, data, entries, species, text("tier") or "1", form=text("form"),
                weather=text("weather") or "", time_limit_s=number("time_limit_s"),
                boss_charged=text("boss_charged"), orbs=payload.get("orbs") is not False, trainers=int(trainers),
                dodge=dodge))
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    def _attachment(filename: str) -> str:
        """A download name with the profile's name in it (boxscan-부계-...) unless it is 기본."""
        if profile_id() != profiles.DEFAULT:
            stem, dot, suffix = filename.rpartition(".")
            safe = "".join(c for c in current_profile()["name"] if c.isalnum() or c in "-_") or profile_id()
            filename = f"{stem}-{safe}{dot}{suffix}"
        ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_")
        return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"

    @app.get("/api/profiles")
    def profile_list():
        return {"profiles": profiles.listing(store.root), "current": profile_id(), "colors": list(profiles.COLORS)}

    @app.post("/api/profiles", status_code=201)
    async def profile_create(request: Request):
        payload = await _json_body(request)
        try:
            return profiles.create(store.root, payload.get("name"), payload.get("color"))
        except profiles.ProfileError as error:
            raise HTTPException(422, str(error)) from None

    @app.patch("/api/profiles/{target}")
    async def profile_update(target: str, request: Request):
        payload = await _json_body(request)
        try:
            return profiles.update(store.root, target, payload.get("name"), payload.get("color"))
        except profiles.ProfileError as error:
            raise HTTPException(422, str(error)) from None

    @app.delete("/api/profiles/{target}")
    def profile_remove(target: str):
        current = capture.status()
        if current and current.get("running") and profiles.of_job(store.get(current["scan_id"])) == target:
            raise HTTPException(409, "이 프로필로 실시간 캡처 중입니다. 먼저 중지하세요.")
        try:
            moved = profiles.remove(store.root, target)
        except profiles.ProfileError as error:
            raise HTTPException(422, str(error)) from None
        with boxes_lock:
            boxes.pop(target, None)
        return {"removed": target, "kept_at": moved}

    @app.post("/api/scans", status_code=202)
    async def upload(request: Request, filename: str, all_shiny: bool = False):
        # all_shiny: the recording was made with the box searched for 이로치, so every Pokémon in it is shiny.
        if (
            not filename or len(filename) > 255
            or any(ord(char) < 32 for char in filename)
            or "/" in filename or chr(92) in filename
            or Path(filename).suffix.lower() not in {".mp4", ".mov"}
        ):
            raise HTTPException(422, "MOV 또는 MP4 파일을 선택하세요.")
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "영상 바이너리 요청만 지원합니다.")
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

    @app.get("/api/live")
    def live_status():
        return {"session": capture.status(), "max_seconds": live.MAX_SECONDS, "unavailable": live.unavailable()}

    @app.get("/api/live/windows")
    def live_windows():
        try:
            return {"windows": capture.windows()}
        except live.LiveError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/api/live/start", status_code=202)
    async def live_start(request: Request):
        payload = await _json_body(request)
        window = payload.get("window_id")
        if not isinstance(window, int) or isinstance(window, bool) or window <= 0:
            raise HTTPException(422, "캡처할 창을 선택하세요.")
        label = payload.get("label")
        label = label.strip()[:40] or None if isinstance(label, str) else None
        try:
            return {"id": capture.start(window, label, payload.get("all_shiny") is True, profile=profile_id())}
        except live.LiveError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/api/live/stop")
    def live_stop():
        session = capture.stop()
        if session is None:
            raise HTTPException(409, "실행 중인 실시간 캡처가 없습니다.")
        return session

    @app.get("/api/scans")
    def scan_list():
        rows = cleanup.scans(store, box_of().saved_counts(), profile=profile_id())
        versions = cleanup.reference_versions(store.root)
        return {"scans": rows, "bytes": sum(row["bytes"] for row in rows),
                "reference": {"versions": versions, "bytes": sum(v["bytes"] for v in versions),
                              "prunable": sum(v["bytes"] for v in versions if not v["keep"])}}

    @app.post("/api/scans/{scan_id}/trim")
    def scan_trim(scan_id: UUID):
        try:
            return {"freed": cleanup.trim(store, str(scan_id))}
        except cleanup.CleanupError as error:
            raise HTTPException(409, str(error)) from None

    @app.delete("/api/scans/{scan_id}")
    def scan_delete(scan_id: UUID):
        try:
            return {"freed": cleanup.delete(store, str(scan_id))}
        except cleanup.CleanupError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/api/reference/prune")
    def reference_prune():
        return {"freed": cleanup.prune_reference(store.root)}

    @app.get("/api/scans/{scan_id}")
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
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        entries = None
        for index, individual in enumerate(job["analysis"]["individuals"]):
            individual["approval"] = box.approval(str(scan_id), index)
            individual["code_match"] = _code_match(individual, box)
            individual["evolution"] = None
            if individual["approval"] is None and (individual["code_match"] or {}).get("status") not in ("match", "sole"):
                # Saved before as the pre-evolution (the nickname still says 미뇽01 on a 신뇽).
                entries = box.list() if entries is None else entries
                individual["evolution"] = evolution.find(individual, autosave.raw_values(individual)["iv"],
                                                         box, data, entries)
        job["auto_save"] = None
        if job["analysis"]["status"] == "done" and job["analysis"]["individuals"]:
            # Which candidates the automatic-save rules would save, and why the others need a look.
            result = json.loads((store.root / str(scan_id) / RESULT).read_text(encoding="utf-8"))
            items, _ = autosave.plan(str(scan_id), result["individuals"], box, data)
            for item, individual in zip(items, job["analysis"]["individuals"]):
                individual["auto"] = None if item["status"] == "saved" else {
                    k: item.get(k) for k in ("status", "reasons", "action", "target")}
            job["auto_save"] = {"enabled": autosave.enabled(profile_root(owner)),
                                "rule": autosave.RULE_VERSION,
                                "reference": data is not None}
        return job

    @app.get("/api/scans/{scan_id}/box-list")
    def scan_box_list(scan_id: UUID):
        """Tiles of the game's box list (searched for 이로치 …) in this scan, matched to box entries."""
        job = store.get(str(scan_id))
        result_path = store.root / str(scan_id) / RESULT
        if job is None or not result_path.is_file():
            raise HTTPException(404, "분석을 마친 스캔을 찾을 수 없습니다.")
        frames = json.loads(result_path.read_text(encoding="utf-8")).get("frames") or []
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        tiles = boxlist.read_frames(frames)
        box = scan_box(scan_id)
        return {"tiles": boxlist.match(tiles, box.list(), set(data.korean_names) if data else set()),
                "flags": boxlist.FLAGS, "search_count": boxlist.search_count(frames)}

    @app.post("/api/scans/{scan_id}/box-list/apply")
    async def scan_box_list_apply(scan_id: UUID, request: Request):
        payload = await _json_body(request)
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

    @app.get("/api/settings")
    def settings_read():
        return {"auto_save": autosave.enabled(profile_root())}

    @app.put("/api/settings")
    async def settings_write(request: Request):
        payload = await _json_body(request)
        value = payload.get("auto_save")
        if not isinstance(value, bool):
            raise HTTPException(422, "자동 저장 설정 값이 올바르지 않습니다.")
        autosave.set_enabled(profile_root(), value)
        return {"auto_save": value}

    @app.post("/api/scans/{scan_id}/auto-save")
    def scan_auto_save(scan_id: UUID):
        """Save every candidate of the scan that passes the rules (the user pressed the button)."""
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        if data is None:
            raise HTTPException(409, "기준 데이터가 없어 레벨을 확인할 수 없습니다. 이 컴퓨터에서 reference update를 실행하세요.")
        try:
            return autosave.run(store, scan_box(scan_id), str(scan_id), data)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None

    @app.delete("/api/scans/{scan_id}/individuals/{index}/approval")
    def approval_undo(scan_id: UUID, index: int):
        try:
            return scan_box(scan_id).undo_approval(str(scan_id), index)
        except Conflict as error:
            raise HTTPException(409, str(error)) from None

    def _code_match(individual: dict, box: BoxStore) -> dict | None:
        """Spec 6.3: the management code from the nickname, counted within the species read on screen,
        suggests the entry to update. A removed entry is shown, not selected. Without a number, the
        box's only entry of the species is selected when the IV is the same (spec 6.3, 2026-12-01)."""
        code = (individual.get("code") or {}).get("value")
        species = (individual.get("species") or {}).get("value")
        if not code:
            entry = box.sole(species)
            iv = autosave.raw_values(individual)["iv"]
            if entry is None or not iv or entry.get("iv") != iv:
                return None
            return {"code": entry.get("code"), "status": "sole", "pokemon_id": entry["id"],
                    "species": entry.get("species"), "cp": entry.get("cp"), "revision": entry["revision"]}
        if not species:
            return {"code": code, "status": "species_unknown"}
        entry = box.by_code(species, code)
        if entry is None:
            return {"code": code, "status": "not_found", "species": species, "free": box.number_free(species, code)}
        return {"code": code, "status": "deleted" if entry["deleted"] else "match", "pokemon_id": entry["id"],
                "species": entry.get("species"), "cp": entry.get("cp"), "revision": entry["revision"]}

    @app.post("/api/scans/{scan_id}/individuals/{index}/approve")
    async def approve(scan_id: UUID, index: int, request: Request):
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "JSON 요청만 지원합니다.")
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(400, "요청 형식이 올바르지 않습니다.") from None
        if not isinstance(payload, dict):
            raise HTTPException(400, "요청 형식이 올바르지 않습니다.")
        job = store.get(str(scan_id))
        result_path = store.root / str(scan_id) / RESULT
        if job is None or job["status"] != "ready" or not result_path.is_file():
            raise HTTPException(404, "분석을 마친 스캔을 찾을 수 없습니다.")
        box = box_of(profiles.of_job(job))
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not 0 <= index < len(result["individuals"]):
            raise HTTPException(404, "판독 후보를 찾을 수 없습니다.")
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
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

    def _with_family(entries: list[dict]) -> list[dict]:
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        for entry in entries:
            entry["candy_family"] = data.candy_name(entry.get("species")) if data else None
            entry["mega"] = species_names.mega_info(data, entry)
            if entry["mega"] is not None:  # CP, types and moves once mega evolved, at this level and IV
                entry["mega"]["forms"] = [{**form, "evolved": form["kind"] in entry["mega"]["evolved_kinds"]}
                                          for form in raid.mega_preview(data, entry)]
            entry["types"] = raid._types(data, entry["dex"], entry.get("form")) if data and entry.get("dex") else []
            entry["form_options"] = form_options(data, entry.get("species"))
        return entries

    def form_options(data, species: str | None) -> list[dict]:
        """Forms the user can pick for a species with more than one (히스이의 모습, 영물폼)."""
        forms = data.forms(species) if data and species else []
        if not forms:
            return []
        pokemon_id = forms[0].pokemon_id
        names = data.form_names(species) + [c["target"] for c in (data.form_changes or {}).get(pokemon_id, [])]
        options = [{"id": name, "name": display_name(pokemon_id, name) or "기본 모습"} for name in dict.fromkeys(names)]
        return options if len(options) > 1 else []

    @app.get("/api/pokemon")
    def pokemon_list(species: str | None = None):
        return {"pokemon": _with_family(box_of().list(species))}

    @app.get("/api/candies")
    def candy_list():
        return box_of().candies()

    @app.patch("/api/candies/{family}")
    async def candy_edit(family: str, request: Request):
        payload = await _json_body(request)
        try:
            return box_of().set_candy(family, payload)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.patch("/api/items")
    async def items_edit(request: Request):
        payload = await _json_body(request)
        try:
            return {"items": box_of().set_items(payload)}
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/pokemon", status_code=201)
    async def pokemon_add(request: Request):
        payload = await _json_body(request)
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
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

    @app.get("/api/pokemon/{pokemon_id}")
    def pokemon_detail(pokemon_id: UUID):
        entry = box_of().get(str(pokemon_id))
        if entry is None:
            raise HTTPException(404, "박스에서 개체를 찾을 수 없습니다.")
        return entry

    @app.get("/api/exports/box.xlsx")
    def export_box():
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        content = export.workbook_bytes(box_of().list(), data, export.app_version(), box_of().candies())
        return Response(content, media_type=export.MEDIA_TYPE, headers={
            "Content-Disposition": _attachment(export.filename())})

    @app.get("/api/exports/box-ai.md")
    def export_ai(raids: bool = True):
        """The box and the app's battle results as Markdown for the user's own AI assistant."""
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
        entries = box_of().list()
        battles = None
        if raids and data is not None and data.move_stats:
            listing = raid_listing(data)
            battles = []
            for boss in listing["raids"] + listing["max_battles"]:
                if boss["status"] != "ok":
                    continue
                try:  # cached per boss, box and options; raids follow the growth rules (mega, rejoin)
                    options = ai_export.RAID_OPTIONS if boss["kind"] == "raid" else {}
                    battles.append((boss, raid_bosses.recommend(store.root, data, entries, boss, options)["summary"]))
                except raid.RaidError:
                    continue
        content = ai_export.markdown(entries, data, box_of().candies(), export.app_version(), battles,
                                     f"{raid.ENGINE_VERSION}, {max_battle.ENGINE_VERSION}")
        return Response(content.encode("utf-8"), media_type=ai_export.MEDIA_TYPE, headers={
            "Content-Disposition": _attachment(ai_export.filename())})

    @app.patch("/api/pokemon/{pokemon_id}")
    async def pokemon_edit(pokemon_id: UUID, request: Request):
        payload = await _json_body(request)
        existing = box_of().get(str(pokemon_id))
        if existing is None:
            raise HTTPException(404, "박스에서 개체를 찾을 수 없습니다.")
        revision = payload.get("expected_revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise HTTPException(422, "현재 revision을 함께 보내야 합니다.")
        try:
            data = reference.load(store.root)
        except (OSError, ValueError, KeyError):
            data = None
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

    @app.get("/api/backups")
    def backups_list():
        return {"backups": backup.listing(profile_root())}

    @app.post("/api/backups")
    async def backups_create(request: Request):
        payload = await _json_body(request)
        with_scans = payload.get("with_scans") is True
        manifest = backup.create(store.root, with_scans=with_scans,
                                 with_videos=with_scans and payload.get("with_videos") is True,
                                 app_version=export.app_version(), box_dir=profile_root(),
                                 profile=current_profile())
        return {"name": Path(manifest["path"]).name, "bytes": manifest["bytes"], "box": manifest["box"],
                "with_scans": manifest["with_scans"], "with_videos": manifest["with_videos"]}

    @app.get("/api/backups/{name}")
    def backups_download(name: str):
        path = backup.folder(profile_root()) / name
        if not backup.NAME.match(name) or not path.is_file():
            raise HTTPException(404, "백업 파일을 찾을 수 없습니다.")
        return FileResponse(path, media_type="application/zip", filename=name)

    @app.post("/api/backups/preview")
    async def backups_preview(request: Request):
        """Receive a backup zip, check it, and keep it until the user confirms the restore."""
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "백업 파일을 그대로 보내 주세요.")
        uploads = backup.folder(profile_root()) / "uploads"
        uploads.mkdir(exist_ok=True)
        token = uuid4().hex
        path = uploads / f"{token}.zip"
        size = 0
        try:
            with path.open("xb") as output:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_BACKUP_UPLOAD_BYTES:
                        raise HTTPException(413, "백업 파일이 너무 큽니다.")
                    output.write(chunk)
            summary = backup.inspect(path)
        except backup.BackupError as error:
            path.unlink(missing_ok=True)
            raise HTTPException(422, str(error)) from None
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return {"token": token, "summary": summary}

    @app.post("/api/backups/restore")
    async def backups_restore(request: Request):
        payload = await _json_body(request)
        token, name = payload.get("token"), payload.get("name")
        if isinstance(token, str) and len(token) == 32 and all(c in "0123456789abcdef" for c in token):
            path = backup.folder(profile_root()) / "uploads" / f"{token}.zip"
        elif isinstance(name, str) and backup.NAME.match(name):
            path = backup.folder(profile_root()) / name
        else:
            raise HTTPException(422, "복원할 백업을 다시 선택하세요.")
        if not path.is_file():
            raise HTTPException(404, "백업 파일을 찾을 수 없습니다. 다시 올려 주세요.")
        try:
            result = backup.restore(store.root, path, export.app_version(), box_dir=profile_root(),
                                    profile=current_profile())
            with boxes_lock:
                boxes.pop(profile_id(), None)  # the database file was replaced
        except backup.BackupError as error:
            raise HTTPException(422, str(error)) from None
        if token:
            path.unlink(missing_ok=True)
        result["safety_backup"] = Path(result["safety_backup"]).name
        return result

    @app.post("/api/pokemon/{pokemon_id}/code")
    async def pokemon_code(pokemon_id: UUID, request: Request):
        payload = await _json_body(request)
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

    @app.delete("/api/pokemon/{pokemon_id}", status_code=204)
    def pokemon_delete(pokemon_id: UUID, revision: int):
        try:
            box_of().delete(str(pokemon_id), revision)
        except Conflict as error:
            raise HTTPException(409, str(error)) from None

    @app.get("/api/scans/{scan_id}/evidence/{number}")
    def evidence(scan_id: UUID, number: int):
        job = store.get(str(scan_id))
        path = store.root / str(scan_id) / f"iv-{number:02d}.jpg"
        if not job or job["status"] != "ready" or not 1 <= number <= 999 or not path.is_file():
            raise HTTPException(404, "판독 근거 프레임을 찾을 수 없습니다.")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/scans/{scan_id}/frames/{number}")
    def frame(scan_id: UUID, number: int):
        job = store.get(str(scan_id))
        path = store.root / str(scan_id) / f"frame-{number:03d}.jpg"
        if (not job or job["status"] != "ready" or not 1 <= number <= max(MAX_FRAMES, live.MAX_FRAMES)
                or not path.is_file()):
            raise HTTPException(404, "프레임을 찾을 수 없습니다.")
        return FileResponse(path, media_type="image/jpeg")

    return app


def _analysis(folder: Path, scan_id: str, status: str | None, error: str | None) -> dict:
    """Summarize analysis.json for the browser. Raw OCR text stays on disk."""
    result_path = folder / RESULT
    if status is None:  # scans from before automatic analysis
        status = "done" if result_path.is_file() else "none"
    summary = {"status": status, "error": error, "individuals": [], "unassigned": 0}
    # A live capture shows its partial result while it runs.
    if status not in ("done", "live") or not result_path.is_file():
        return summary
    result = json.loads(result_path.read_text(encoding="utf-8"))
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
