"""The local web server: the app, its safety checks (this computer only, a password on the home network, no
requests from other sites), the profile in the path, and the background jobs (a daily backup, recommendations
calculated ahead, a look for new lists). The routes are in server/routes/, a file per screen area sharing a
routes.context.Context; before 2026-12-09 they were all here, in boxscan/api.py (1,200 lines)."""
import base64
import binascii
import re
import secrets
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

from ..box import autosave, backup, export, profiles
from ..scan import live
from ..battle import boss_recommend
from ..battle.prewarm import BesidePages, Prewarmer
from ..battle.refresher import Refresher
from .presence import Presence
from .routes import backups, battle, bosses, box, growth, lists, pages, scans, setup, sprites
from .routes import profiles as profile_routes
from .routes.context import CURRENT_PROFILE, Context
from .routing import http_error, write_error
from ..store import JobStore

AUTO_BACKUP_CHECK_SECONDS = 3600
PHONE_LIST_VERSIONS = 2  # of each list from outside, in a phone app; a computer keeps more to look back at
WEB = Path(__file__).with_name("web")
# The profile of the request: /p/<id>/... picks it (the prefix is taken off before routing). Other
# requests use the data folder's own box (DEFAULT, as the command line does); pages without a profile
# go to the first profile, so the screens always show one the user added (there is no 기본 profile).
# Pages use relative links, so a tab opened on one profile stays on it.
PROFILE_PATH = re.compile(r"^/p/([^/]+)(/.*)?$")
PAGES = {"/", "/box", "/raid", "/max", "/events", "/raids", "/rankings", "/growth", "/research"}


class Counted:
    """ASGI middleware: `count` has the number of requests that are being answered, each until its last byte is sent."""

    def __init__(self, app, count: list[int]):
        self.app, self.count = app, count

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        self.count[0] += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.count[0] -= 1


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
    open_lan: bool = False,
    live_manager: live.Manager | None = None,
    auto_backup: bool = False,
    raid_fetch=None,
    prewarm: bool = False,
    calc_processes: int = 0,
    reference_fetch=None,
    auto_refresh: bool = False,
    presence: Presence | None = None,
) -> Starlette:
    """`presence` is given by a phone app (server/phone.py): what is done unasked is then done only while the user is
    there, and beside the pages in one Python."""
    # On the home network a password is asked unless the user opened it without one on purpose
    # (serve --lan-ip … --no-password, 2026-12-09: sharing with people on the same Wi-Fi).
    if host != "127.0.0.1" and not lan_password and not open_lan:
        raise ValueError("LAN 모드에는 접속 암호가 필요합니다.")
    store = JobStore(data_dir)
    capture = live_manager or live.Manager(store, after=autosave.after_analysis)  # the automatic save, when on
    ctx = Context(store, capture, raid_fetch, reference_fetch)  # what the routes share

    stop_backups = threading.Event()

    def backup_loop():
        # A daily safety copy of the box: made when the newest backup is older than a day. Backups
        # are small (box and reference version only) and are never deleted automatically.
        while not stop_backups.is_set():
            for profile in profiles.listing(store.root):
                try:
                    backup.ensure_recent(store.root, export.app_version(), box_dir=ctx.profile_root(profile["id"]),
                                         profile=profile)
                except Exception as error:  # a failed backup must not stop the server
                    print(f"자동 백업을 만들지 못했습니다({profile['name']}): {error}", flush=True)
            stop_backups.wait(AUTO_BACKUP_CHECK_SECONDS)

    # Recommendations calculated ahead in the background (prewarm.py): woken by changes, paused while the
    # user's own recommendation is calculated or a live capture runs.
    def capturing() -> bool:
        session = getattr(capture, "session", None)
        return session is not None and not session.finished.is_set()

    def others() -> bool:
        return ctx.calculating[0] > 0 or capturing()

    def busy() -> bool:
        return others() or ctx.growth_runs.running

    def say(message: str) -> None:
        print(message, flush=True)

    # 육성 목록 뽑기 (growth_runs.py): the user waits for it, so what is calculated ahead waits for it too, but it lets
    # their other pages and calculations go first. With child processes it leaves one of them to the user.
    runs, answering = ctx.growth_runs, [0]  # how many requests are being answered (Counted)
    runs.busy, runs.answering, runs.began = others, lambda: answering[0] > 0, lambda: ctx.give_way()
    runs.parallel = max(1, calc_processes - 1) if calc_processes else 0

    if presence is None:
        # With child processes, all but one calculate the background round, the last one is kept for the user.
        warmer = Prewarmer(lambda: bosses.warm_jobs(ctx), busy, log=say, parallel=max(1, calc_processes - 1))
        refresher = Refresher(store.root, raid_fetch, changed=warmer.nudge, log=say)
    else:
        runs.there, runs.answering = presence.there, lambda: presence.answering > 0
        warmer = BesidePages(lambda: bosses.warm_jobs(ctx, presence), busy, presence.there, answering=runs.answering,
                             log=say)
        refresher = Refresher(store.root, raid_fetch, changed=warmer.nudge, shown=presence.there,
                              keep=PHONE_LIST_VERSIONS, log=say)

        def came() -> None:
            refresher.look(back=True)
            warmer.nudge()

        presence.came, presence.left = came, warmer.give_way
    ctx.give_way, ctx.refresher = warmer.give_way, refresher

    @asynccontextmanager
    async def lifespan(_app):
        if auto_backup:
            threading.Thread(target=backup_loop, daemon=True).start()
        if calc_processes:
            boss_recommend.use_processes(calc_processes)
        if prewarm:
            warmer.start()
        if auto_refresh:
            refresher.start()
        yield
        runs.stop(wait=True)
        refresher.stop()
        warmer.stop()
        if calc_processes:
            boss_recommend.use_processes(0)
        stop_backups.set()
        capture.shutdown()  # finish the live scan with what it has read

    routes = [Mount("/assets", app=StaticFiles(directory=WEB), name="assets")]
    for module in (pages, setup, lists, battle, bosses, sprites, profile_routes, scans, box, growth, backups):
        routes.extend(module.router(ctx).routes)
    app = Starlette(routes=routes, lifespan=lifespan, exception_handlers={
        HTTPException: http_error, OSError: write_error, sqlite3.OperationalError: write_error})
    # For phone.py, and for tests to run a round directly.
    app.state.warmer, app.state.refresher, app.state.growth_runs = warmer, refresher, runs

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
                and not request.url.path.endswith(("/recommend", "/cached"))
                and not request.url.path.startswith("/api/growth")):
            warmer.nudge()  # the box, the boss list or a chosen tier may have changed
        return response

    # The middleware added last is the first to see a request: compression, the profile in the path, the host
    # check, then the checks above.
    app.add_middleware(BaseHTTPMiddleware, dispatch=protect_local_data)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost"] if host == "127.0.0.1" else [host],
    )
    app.add_middleware(ProfilePath, root=store.root)
    # Text and JSON are compressed for a phone on the home Wi-Fi (the box list: 716KB -> about 100KB). Starlette
    # already leaves pictures, video, zips and live event streams as they are.
    app.add_middleware(GZipMiddleware, minimum_size=2048)
    if presence is None:
        app.add_middleware(Counted, count=answering)
    return app
