"""What a phone app calls. The app carries this Python inside itself and shows the computer's web screens in a web
view (docs/phone-apps.md 8). It asks three things of it: start the server without a socket on the app's own data
folder, answer a request of a screen, and time a recommendation (the trial of stage 2). Every call takes bytes and
gives bytes, which Swift and Kotlin both have, so an app's own glue is "call this function with these bytes".

    start(b'{"data": "/…/data", "origin": "boxscan://localhost"}')
        ->  b'{"python": "3.15.3", "home": "/p/p-12ab34/", …}'
    request(b'{"method": "GET", "target": "/api/health", "headers": []}\\n')
        ->  b'{"status": 200, "headers": [["content-type", "application/json"], …]}\\n{"status":"ok"}'

A request is one line of JSON, a line feed, then the body as it is; an answer has the same shape. The JSON holds
no line feed (json.dumps writes one as \\n), so the first line feed ends it.

While it runs, this Python does not go to the internet. On the computer three buttons do (new reference data, the
boss list, the Pokemon images); in an app they answer that it is not done there. How a phone gets new data is
decided before a release (docs/phone-apps.md 8.5, stage 5).

Nothing on the computer uses this; tests/test_phone_server.py calls it the way an app does."""
import json
import platform
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

from ..box import profiles
from ..gamedata import reference
from . import inprocess

JSON = [("content-type", "application/json")]
IDLE_WAIT_SECONDS = 600  # how long a timed run waits for requests that are still being answered
_guard = threading.Lock()
_server: inprocess.Server | None = None
_folder: Path | None = None
_origin = ""  # the address of the app's own pages, as its web view names it ("boxscan://localhost")


def _text(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _packed(status: int, headers, body: bytes) -> bytes:
    head = json.dumps({"status": status, "headers": [list(pair) for pair in headers]})
    return head.encode("ascii") + b"\n" + body


def _refused(status: int, detail: str) -> bytes:
    return _packed(status, JSON, _text({"detail": detail}))


class _Offline(urllib.request.BaseHandler):
    """Refuses every address before a connection is made. Everything that downloads here goes through
    urllib.request.urlopen (tests/test_phone_server.py holds that so), and it asks its handlers this first."""

    def default_open(self, _request):
        raise OSError("휴대폰 앱의 시험판은 인터넷에서 자료를 받지 않습니다.")


def _go_offline() -> None:
    closed = urllib.request.OpenerDirector()
    closed.add_handler(_Offline())
    urllib.request.install_opener(closed)


def _home(folder: Path) -> str:
    """Where the first profile's pages are; the pages' own links and requests are relative to it."""
    first = profiles.first(folder)
    return f"/p/{first}/" if first else "/"


def start(packed: bytes) -> bytes:
    """Starts the server on the app's data folder; asked again, it only reports. `origin` is the address that the
    app's web view gives the app's own pages: a request that names it as where it comes from is one of the
    server's own pages asking (the server refuses changes that any other site asks for)."""
    global _server, _folder, _origin
    asked = json.loads(packed)
    began = time.perf_counter()
    with _guard:
        if _server is None:
            folder = Path(asked["data"])
            folder.mkdir(parents=True, exist_ok=True)
            _go_offline()
            _server, _folder, _origin = inprocess.start(folder), folder, str(asked.get("origin") or "")
        folder = _folder
    return _text({"python": platform.python_version(), "system": sys.platform, "data": str(folder),
                  "home": _home(folder), "profiles": len(profiles.listing(folder)),
                  "reference": reference.current_version(folder),
                  "seconds": round(time.perf_counter() - began, 3)})


def request(packed: bytes) -> bytes:
    """One request of a screen, answered by the same routes and checks as on the computer. Two things differ in a
    web view. It cannot unpack a compressed body that an app hands to it, so the page's offer to take one is left
    out. And its pages have the app's own address, which is put as the server's (see start)."""
    server = _server
    if server is None:
        return _refused(503, "앱의 Python이 아직 켜지지 않았습니다.")
    head, _, body = bytes(packed).partition(b"\n")
    try:
        asked = json.loads(head)
        headers = []
        for name, value in asked.get("headers") or []:
            name, value = str(name), str(value)
            if name.lower() in ("accept-encoding", "host"):  # the host is the server's own, added where it is asked
                continue
            if name.lower() == "origin" and _origin and value == _origin:
                value = f"http://{server.host}"
            headers.append((name, value))
        answer = server.request(str(asked.get("method") or "GET"), str(asked["target"]), headers, body)
    except Exception as error:  # an app has no other way to hear of it than the answer
        traceback.print_exc()
        return _refused(500, f"요청을 처리하지 못했습니다: {type(error).__name__}")
    return _packed(answer.status, answer.headers, answer.body)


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
    """Closes the server and opens the way to the internet again. For tests: an app's Python ends with the app."""
    global _server, _folder, _origin
    with _guard:
        server, _server, _folder, _origin = _server, None, None, ""
    if server is not None:
        server.close()
        urllib.request.install_opener(None)  # urlopen makes its usual one when it is next asked
