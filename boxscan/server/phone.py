"""What a phone app calls. The app carries this Python inside itself and shows the computer's web screens in a web
view (docs/phone-apps.md 8). It asks six things of it: start the server without a socket on the app's own data
folder, answer a request of a screen, say how far that one is or stop it, take in a scan file that the app has
written, know that the app was opened or left, and time a recommendation.
Every call takes bytes and gives bytes, which Swift and Kotlin both have, so an app's own glue is "call this
function with these bytes".

    start(b'{"data": "/…/data", "origin": "boxscan://localhost"}')
        ->  b'{"python": "3.15.3", "home": "/p/p-12ab34/", …}'
    request(b'{"method": "GET", "target": "/api/health", "headers": []}\\n')
        ->  b'{"status": 200, "headers": [["content-type", "application/json"], …]}\\n{"status":"ok"}'
    progress(b'{"id": "7c0a…"}')        # of a request that had this "id" in its line of JSON
        ->  b'{"done": 3, "of": 8}'
    give_up(b'{"id": "7c0a…"}')
        ->  b'{"known": true}'
    take(b'{"path": "/…/박스 스캔 2026-12-28 211305.boxscan", "profile": "p-12ab34"}')
        ->  b'{"id": "0b3d915d-…", "new": true}'
    attend(b'{"shown": false, "scanning": true}')
        ->  b'{"at_work": false}'

A request is one line of JSON, a line feed, then the body as it is; an answer has the same shape. The JSON holds
no line feed (json.dumps writes one as \\n), so the first line feed ends it. An app may also give the body as a
second argument: a large file (a backup) is then not copied once to be put behind the line and once to be cut off it.

The app has bars of its own where the pages have theirs, and some of what the pages offer needs a computer. So every
page is marked as being in an app (IN_APP), and the style sheet and the scripts go by that mark.

While it runs, this Python goes to no other address of the internet than those that the lists come from (the bosses,
the event calendar, the field research, what is released: battle/sources.py). It fetches them by itself when they are
old and the app is being looked at, and when the user presses 갱신 (the user's decision of 2026-12-29; until then an
app fetched nothing at all). Nothing is sent there. The two larger downloads of a computer, new reference data and the
Pokemon images, answer in an app that this is not done there.

Nothing on the computer uses this; tests/test_phone_server.py calls it the way an app does."""
import json
import os
import platform
import shutil
import sqlite3
import sys
import threading
import time
import traceback
import unicodedata
import urllib.request
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from ..battle import common, sources
from ..box import profiles
from ..files import storage_full
from ..gamedata import download, reference
from ..scan import phone as scan_files
from ..store import JobStore
from . import inprocess
from .presence import Presence

JSON = [("content-type", "application/json")]
IDLE_WAIT_SECONDS = 600  # how long a timed run waits for requests that are still being answered
RETRY_SECONDS = 60  # until it is tried again to write down that a scan has failed
# What every page of server/web has once (tests/test_phone_server.py holds that so), and what an app gets for it: the
# mark, and that the page goes on under the app's own bar at the bottom (env(safe-area-inset-bottom) is its height).
IN_APP = {
    b'<html lang="ko">': b'<html lang="ko" class="in-app">',
    b'content="width=device-width, initial-scale=1"':
        b'content="width=device-width, initial-scale=1, viewport-fit=cover"',
}
# A recommendation takes seconds and holds Python's lock between two looks at who else waits. At Python's own 5 ms the
# box's list came after 1.3 s instead of 0.03 s, since reading a row of the box gives the lock away each time; at
# this it came after 0.04 to 0.2 s and the recommendation took a tenth longer (2.1 instead of 1.9 s; 936 Pokémon, an M5
# Mac, 2026-12-28). A computer calculates in processes of its own instead (boss_recommend.use_processes), which a phone
# does not have.
SWITCH_SECONDS = 0.0005
FAILED = "이 스캔을 정리하다가 오류가 났습니다. 스캔 목록에서 다시 열면 처음부터 다시 읽습니다."
SEED = "seed.json"  # what the app's data was made from (harness/phone_seed.py); the app keeps it in the folder
CLOSED = "휴대폰 앱은 인터넷에서 이 자료를 받지 않습니다."
MADE_UP = "시험하려고 지어낸 자료가 든 앱이라 목록을 받지 않습니다."
_guard = threading.Lock()
_server: inprocess.Server | None = None
_folder: Path | None = None
_origin = ""  # the address of the app's own pages, as its web view names it ("boxscan://localhost")
_reader: "_Reader | None" = None
_presence = Presence()
_waits: dict[str, common.Wait] = {}  # who waits for an answer, by the id that the app gave its request


def _text(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _packed(status: int, headers, body: bytes) -> bytes:
    head = json.dumps({"status": status, "headers": [list(pair) for pair in headers]})
    return head.encode("ascii") + b"\n" + body


def _refused(status: int, detail: str) -> bytes:
    return _packed(status, JSON, _text({"detail": detail}))


class _Gate(urllib.request.BaseHandler):
    """Refuses every address but those of the lists before a connection is made. Everything that downloads here goes
    through urllib.request.urlopen (tests/test_phone_server.py holds that so). It asks its handlers this first, also
    for the address that a source sends it on to."""

    def default_open(self, request):
        asked = request.full_url
        if not any(asked == known or known.endswith("/") and asked.startswith(known) for known in sources.ADDRESSES):
            raise download.Refused(CLOSED)
        return None  # the next handler goes there


def _open_only_the_lists() -> None:
    urllib.request.install_opener(urllib.request.build_opener(
        _Gate(), urllib.request.HTTPSHandler(context=download.certificates())))


def _made_up(folder: Path) -> bool:
    """Whether the app carries invented game data, for a test: none of the lists belongs to it."""
    try:
        return json.loads((folder / SEED).read_text(encoding="utf-8")).get("made_up") is True
    except (OSError, ValueError, AttributeError):
        return False


def _no_lists(_url: str) -> bytes:
    raise download.Refused(MADE_UP)


class _Reader:
    """Reads the scan files that the app gives, one after the other, in a thread of its own: what the worker does on a
    computer. The text was read by the app, so nothing is recognized here and no other program is needed. After each
    one it says so (`read`): the automatic save may have put something into the box."""

    def __init__(self, store: JobStore, read: Callable[[], None]):
        self.store, self.read = store, read
        self._wake, self._ended = threading.Event(), False
        store.restart()  # what the app was ended in the middle of
        self._wake.set()
        self._thread = threading.Thread(target=self._loop, name="boxscan-scans", daemon=True)
        self._thread.start()

    def look(self) -> None:
        self._wake.set()

    def close(self) -> None:
        self._ended = True
        self._wake.set()
        self._thread.join()

    def _loop(self) -> None:
        # Loaded here, so that the app's first page does not wait for it.
        from ..scan.analysis import analyze_scan
        from ..scan.video import run_next
        pause = None  # there is none as long as nothing goes wrong
        while True:
            self._wake.wait(pause)
            if self._ended:
                return
            self._wake.clear()
            try:
                if pause is not None:
                    self.store.fail_unfinished(FAILED)
                    pause = None
                while not self._ended and run_next(
                        self.store, "", phone_analyzer=lambda scan_id: analyze_scan(self.store, scan_id, ""),
                        failed=FAILED):
                    self.read()
            except Exception:  # a full disk, say. Nobody must wait for that scan for ever: it has failed
                traceback.print_exc()
                pause = 0 if pause is None else RETRY_SECONDS


def _home(folder: Path) -> str:
    """Where the first profile's pages are; the pages' own links and requests are relative to it."""
    first = profiles.first(folder)
    return f"/p/{first}/" if first else "/"


def start(packed: bytes) -> bytes:
    """Starts the server on the app's data folder; asked again, it only reports. `origin` is the address that the
    app's web view gives the app's own pages: a request that names it as where it comes from is one of the
    server's own pages asking (the server refuses changes that any other site asks for)."""
    global _server, _folder, _origin, _reader, _presence
    asked = json.loads(packed)
    began = time.perf_counter()
    with _guard:
        if _server is None:
            folder = Path(asked["data"])
            folder.mkdir(parents=True, exist_ok=True)
            _open_only_the_lists()
            sys.setswitchinterval(SWITCH_SECONDS)
            made_up, _presence = _made_up(folder), Presence()
            if not made_up:
                sources.restore(folder)
            _server = inprocess.start(folder, presence=_presence, prewarm=True, auto_refresh=not made_up,
                                      raid_fetch=_no_lists if made_up else None)
            _folder, _origin = folder, str(asked.get("origin") or "")
            _reader = _Reader(JobStore(folder), read=_server.app.state.warmer.nudge)
        folder = _folder
    return _text({"python": platform.python_version(), "system": sys.platform, "data": str(folder),
                  "home": _home(folder), "profiles": len(profiles.listing(folder)),
                  "reference": reference.current_version(folder),
                  "seconds": round(time.perf_counter() - began, 3)})


def request(packed: bytes, sent: bytes | None = None) -> bytes:
    """One request of a screen, answered by the same routes and checks as on the computer. Three things differ in a
    web view. It cannot unpack a compressed body that an app hands to it, so the page's offer to take one is left
    out. Its pages have the app's own address, which is put as the server's (see start). And a page is marked as
    being in an app. With an `id` of its own the request can be given up before it is answered (give_up)."""
    server = _server
    if server is None:
        return _refused(503, "앱의 Python이 아직 켜지지 않았습니다.")
    head, _, body = bytes(packed).partition(b"\n")
    if sent is not None:
        body = sent
    own, wait = "", common.Wait()
    held = common.waiting.set(wait)  # the thread that calculates gets it too
    try:
        asked = json.loads(head)
        own = str(asked.get("id") or "")
        _waits[own] = wait
        headers = []
        for name, value in asked.get("headers") or []:
            name, value = str(name), str(value)
            if name.lower() in ("accept-encoding", "host"):  # the host is the server's own, added where it is asked
                continue
            if name.lower() == "origin" and _origin and value == _origin:
                value = f"http://{server.host}"
            headers.append((name, value))
        target = str(asked["target"])
        with _presence.request(target):
            answer = server.request(str(asked.get("method") or "GET"), target, headers, body)
    except Exception as error:  # an app has no other way to hear of it than the answer
        traceback.print_exc()
        return _refused(500, f"요청을 처리하지 못했습니다: {type(error).__name__}")
    finally:
        common.waiting.reset(held)
        _waits.pop(own, None)
    return _packed(answer.status, *_marked(answer))


def progress(packed: bytes) -> bytes:
    """How far the calculation is that a request waits for: part 3 of 8, say. 0 of 0 when that is not known."""
    wait = _waits.get(str(json.loads(packed)["id"])) or common.Wait()
    return _text({"done": wait.done, "of": wait.of})


def give_up(packed: bytes) -> bytes:
    """Nobody waits any more for the request with this `id`: what it calculates ends after the step it is at, and it
    is answered with a refusal. What was worked out until then is remembered for the next time. On a phone the next
    calculation would share the processor with it otherwise."""
    wait = _waits.get(str(json.loads(packed)["id"]))
    if wait is not None:
        wait.given_up = True
    return _text({"known": wait is not None})


def attend(packed: bytes) -> bytes:
    """The app says whether it is on the screen and whether it is scanning, each time that this changes. What the
    server does unasked (new lists, recommendations ahead) it does only while the user has the app before them and does
    not scan. An app that never says it is taken to be looked at as long as its pages ask for something
    (server/presence.py)."""
    told = json.loads(packed)
    _presence.tell(bool(told.get("shown")), bool(told.get("scanning")))
    return _text({"at_work": _presence.there()})


def _marked(answer: inprocess.Answer) -> tuple[list[tuple[str, str]], bytes]:
    """The answer's headers and body; in a page the mark that it is shown in an app."""
    kind = next((value for name, value in answer.headers if name.lower() == "content-type"), "")
    if not kind.startswith("text/html"):
        return answer.headers, answer.body
    body = answer.body
    for written, shown in IN_APP.items():
        body = body.replace(written, shown, 1)
    return [(name, str(len(body)) if name.lower() == "content-length" else value)
            for name, value in answer.headers], body


def take(packed: bytes) -> bytes:
    """Makes a scan of a file that the app has written, for the box of `profile` (the first one when none is named),
    and answers with the scan's id at once. It is read in the background; the page of the scan (./?scan=ID) shows
    how far that is and then what was found, for the user to approve one by one. The app keeps its file. Asked again
    for the same file it gives the same scan, with what was saved from it, unless the reading had failed: then it is
    read anew."""
    folder, reader = _folder, _reader
    if reader is None:
        return _text({"detail": "앱의 Python이 아직 켜지지 않았습니다."})
    asked = json.loads(packed)
    path = Path(asked["path"])
    # A phone may give a file's Korean name in parts (NFD); it is one name however it is written.
    name = unicodedata.normalize("NFC", path.name)
    profile = str(asked.get("profile") or profiles.first(folder) or profiles.DEFAULT)
    if profile != profiles.DEFAULT and profiles.get(folder, profile) is None:
        return _text({"detail": "알 수 없는 프로필입니다."})
    store = reader.store
    with _guard:
        for job in reversed(store.all(profile)):
            if job["filename"] != name or not (folder / job["id"]).is_dir():
                continue
            if "failed" not in (job["status"], job["analysis_status"]):
                return _text({"id": job["id"], "new": False})
            store.delete(job["id"])
            shutil.rmtree(folder / job["id"], ignore_errors=True)
        scan_id = str(uuid4())
        made = folder / scan_id
        try:
            made.mkdir()
            try:
                os.link(path, made / "source")  # the same file under a second name, which unpacking takes away again
            except OSError:
                shutil.copyfile(path, made / "source")
            store.create(scan_id, name, profile=profile)
        except BaseException as error:
            shutil.rmtree(made, ignore_errors=True)
            if not isinstance(error, (OSError, sqlite3.Error)):
                raise
            if storage_full(error):
                return _text({"detail": scan_files.UNWRITTEN})
            return _text({"detail": f"스캔 파일을 열지 못했습니다: {getattr(error, 'strerror', None) or error}"})
    reader.look()
    return _text({"id": scan_id, "new": True})


def measure(packed: bytes) -> bytes:
    """Times a raid recommendation the way a screen asks for one: the request of 다른 보스 계산 on the 레이드 page
    with the settings that the page opens with (boss_recommend.DEFAULT_OPTIONS: alone, no weather, no mega, back in
    after 10 s when all six have fainted), for the first profile's box, `runs` times
    (b'{"species": "그란돈", "tier": "5", "runs": 3}'). The engine forgets the simulations it remembers before each
    run, so every run calculates everything. A run begins when no other request is being answered: a calculation
    that a page began and the user left goes on to its end, and would share the processor with the run. For the
    trial on a real phone (docs/phone-apps.md 8.5, stage 2)."""
    from ..battle import boss_recommend, raid  # the engine is loaded when it is first asked for, as by the pages
    server, folder = _server, _folder
    if server is None:
        return _text({"detail": "앱의 Python이 아직 켜지지 않았습니다."})
    asked = json.loads(packed)
    species, tier = str(asked.get("species") or ""), str(asked.get("tier") or "5")
    home = _home(folder)
    wanted = _text({"species": species, "tier": tier, **boss_recommend.DEFAULT_OPTIONS["raid"]})
    runs, answer = [], None
    with _presence.request(home):  # nothing is calculated ahead meanwhile
        for _ in range(max(1, min(int(asked.get("runs") or 1), 10))):
            server.wait_idle(IDLE_WAIT_SECONDS)
            raid.clear_memo()
            began = time.perf_counter()
            answer = server.request("POST", f"{home}api/raid/recommend", JSON, wanted)
            runs.append({"seconds": round(time.perf_counter() - began, 3), "status": answer.status})
    found = json.loads(answer.body)
    box = json.loads(server.request("GET", f"{home}api/pokemon").body)
    done = answer.status == 200
    return _text({"species": species, "tier": tier, "runs": runs, "box": len(box.get("pokemon") or []),
                  "party": [member.get("name") for member in found.get("party") or []] if done else [],
                  "detail": None if done else found.get("detail")})


def stop() -> None:
    """Closes the server and opens the whole way to the internet again. For tests: an app's Python ends with the app."""
    global _server, _folder, _origin, _reader
    with _guard:
        server, reader = _server, _reader
        _server, _folder, _origin, _reader = None, None, "", None
    if server is not None:
        reader.close()
        server.close()
        sys.setswitchinterval(0.005)
        urllib.request.install_opener(None)  # urlopen makes its usual one when it is next asked
