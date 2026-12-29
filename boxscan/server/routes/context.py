"""What the web routes share: the scan store, the box of each profile, the profile of the request, the game
data and the current boss list as the pages need them, and the counter that pauses the background round
while the user's own recommendation is calculated. Made once by api.create_app and handed to each route
module's router(). Only the web layer: the rules themselves stay in the domain modules."""
import contextvars
import threading
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request

from ...gamedata import availability, reference, releases
from ...box import profiles
from ...battle import boss_calendar, rankings
from ...battle.refresher import Refresher
from ...box.box import BoxStore
from ...store import JobStore
from ..growth_runs import GrowthRuns

# The profile of the request: /p/<id>/... picks it (api.ProfilePath takes the prefix off before routing).
# Other requests use the data folder's own box (DEFAULT, as the command line does).
CURRENT_PROFILE: contextvars.ContextVar[str] = contextvars.ContextVar("boxscan_profile", default=profiles.DEFAULT)


async def json_body(request: Request) -> dict:
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "JSON 요청만 지원합니다.")
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "요청 형식이 올바르지 않습니다.") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "요청 형식이 올바르지 않습니다.")
    return payload


class Context:
    def __init__(self, store: JobStore, capture, raid_fetch=None, reference_fetch=None):
        self.store = store
        self.capture = capture  # live.Manager
        self.raid_fetch = raid_fetch  # tests download the lists from a fake
        self.reference_fetch = reference_fetch
        self.boxes: dict[str, BoxStore] = {}
        self.boxes_lock = threading.Lock()
        self.calculating = [0]  # recommendations the user is waiting for; the background round waits
        self.calculating_lock = threading.Lock()
        self.give_way: Callable[[], None] = lambda: None  # tells the background round of one (prewarm.py)
        self.refresher: Refresher | None = None  # looks for new lists; set by app.create_app
        self.growth_runs = GrowthRuns()  # makes the lists of 육성 목록 뽑기; app.create_app sets what it waits for
        self.recent_options: dict[tuple[str, str], dict] = {}  # (profile, kind) -> the settings last asked for

    def profile_id(self) -> str:
        return CURRENT_PROFILE.get()

    def current_profile(self) -> dict:
        return profiles.get(self.store.root, self.profile_id()) or {
            "id": self.profile_id(), "name": "프로필 없음", "color": profiles.COLORS[-1]}

    def profile_root(self, pid: str | None = None) -> Path:
        return profiles.folder(self.store.root, pid or self.profile_id())

    def box_of(self, pid: str | None = None) -> BoxStore:
        """The box of a profile, the request's by default."""
        pid = pid or self.profile_id()
        with self.boxes_lock:
            if pid not in self.boxes:
                self.boxes[pid] = BoxStore(self.profile_root(pid))
            return self.boxes[pid]

    def scan_box(self, scan_id) -> BoxStore:
        """A scan's candidates are saved into the box of the profile it was made for."""
        return self.box_of(profiles.of_job(self.store.get(str(scan_id))))

    def load_reference(self):
        """The game data for battle calculations, or 409 without it."""
        data = reference.load_or_none(self.store.root)
        if data is None or not data.move_stats:
            raise HTTPException(409, "전투 계산용 기준 데이터가 없습니다. 스캔 화면에서 '기준 데이터 받기'를 눌러 주세요.")
        return data

    def raid_listing(self, data) -> dict:
        try:
            return boss_calendar.listing_now(self.store.root, data)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(500, f"저장된 보스 목록을 읽지 못했습니다: {error}") from None

    def ranking_inputs(self, data):
        """What the type rankings take besides the game data: the Dynamax species known from the release list
        and the current Max list, the released Dynamax·mega list, the saved release file it came from, and the
        released forms (availability.Checker, None before the first refresh) with their saved file. The boxes
        do not change which Pokémon are ranked (a reference the same for everyone); they only mark the lines."""
        extra = []
        try:
            bosses = self.raid_listing(data)["max_battles"]
        except HTTPException:
            bosses = []
        for boss in bosses:
            if boss.get("species"):
                extra.append((boss["species"], boss.get("form"),
                              "gigantamax" if boss.get("tier") == "gmax" else "dynamax"))
        try:
            saved = releases.current(self.store.root)
        except (OSError, ValueError, KeyError):
            saved = None
        out = releases.released(saved)
        try:
            forms = availability.current(self.store.root)
        except (OSError, ValueError, KeyError):
            forms = None
        return rankings.known_dynamax(data, extra, out), out, saved, availability.checker(forms, data), forms

    async def calculating_while(self, work):
        """Runs a recommendation off the event loop; the background round (prewarm) waits meanwhile."""
        with self.calculating_lock:
            self.calculating[0] += 1
        self.give_way()
        try:
            return await run_in_threadpool(work)
        finally:
            with self.calculating_lock:
                self.calculating[0] -= 1

    def attachment(self, filename: str) -> str:
        """A download name with the profile's name in it (boxscan-부계-...) unless it is 기본."""
        if self.profile_id() != profiles.DEFAULT:
            stem, dot, suffix = filename.rpartition(".")
            safe = "".join(c for c in self.current_profile()["name"] if c.isalnum() or c in "-_") or self.profile_id()
            filename = f"{stem}-{safe}{dot}{suffix}"
        ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_")
        return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
