"""What the phone apps need of the Python side (docs/phone-apps.md 8.3 and 8.5): the server answers a request
inside the process, with no socket (boxscan/server/inprocess.py), and the app loads where Python has no child
processes. Synthetic data only; nothing here was run on a phone."""
import contextlib
import io
import json
import subprocess
import sys
import threading
import time
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from boxscan.server import inprocess

ROOT = Path(__file__).parents[1]
WEB = ROOT / "boxscan" / "server" / "web"
VALUES = {"species": "하나몬", "cp": 500, "max_hp": 80, "iv": {"attack": 15, "defense": 14, "stamina": 13}}
JSON = [("content-type", "application/json")]


class InProcessServer(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "data"
        self.server = inprocess.start(self.root)
        self.addCleanup(self.server.close)

    def json(self, method, target, payload=None, headers=()):
        body = json.dumps(payload).encode() if payload is not None else b""
        answer = self.server.request(method, target, [*headers, *(JSON if payload is not None else [])], body)
        return answer.status, json.loads(answer.body) if answer.body else None

    def test_a_request_is_answered_as_the_server_answers_it(self):
        answer = self.server.request("GET", "/api/health")
        self.assertEqual((answer.status, answer.body), (200, b'{"status":"ok"}'))
        headers = dict(answer.headers)
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(headers["cache-control"], "no-store")  # the app's own checks ran
        self.assertEqual(self.server.request("get", "/api/health").status, 200)

    def test_pages_and_their_files(self):
        page = self.server.request("GET", "/box")
        self.assertEqual((page.status, page.body), (200, (WEB / "box.html").read_bytes()))
        self.assertIn("text/html", dict(page.headers)["content-type"])
        script = self.server.request("GET", "/assets/common.js")
        self.assertEqual((script.status, script.body), (200, (WEB / "common.js").read_bytes()))
        packed = self.server.request("GET", "/assets/common.js", [("accept-encoding", "gzip")])
        self.assertEqual(dict(packed.headers).get("content-encoding"), "gzip")  # only when the caller asks
        self.assertEqual(self.server.request("HEAD", "/assets/common.js").body, b"")
        refused = self.server.request("HEAD", "/api/health")  # the app answers 405 with a reason: not sent on
        self.assertEqual((refused.status, refused.body), (405, b""))

    def test_a_pokemon_is_saved_read_and_removed(self):
        status, added = self.json("POST", "/api/pokemon", {"values": VALUES, "note": "직접 입력"})
        self.assertEqual((status, added["species"]), (201, "하나몬"))
        self.assertEqual([entry["id"] for entry in self.json("GET", "/api/pokemon")[1]["pokemon"]], [added["id"]])
        # a name in the address, written as it is or as a browser sends it
        plain = self.server.request("GET", "/api/pokemon?species=하나몬")
        encoded = self.server.request("GET", "/api/pokemon?species=%ED%95%98%EB%82%98%EB%AA%AC")
        self.assertEqual((plain.status, plain.body), (200, encoded.body))
        self.assertEqual(len(json.loads(plain.body)["pokemon"]), 1)
        self.assertEqual(self.json("GET", "/api/pokemon?species=두리몬")[1]["pokemon"], [])
        self.assertEqual(self.json("PATCH", "/api/candies/하나몬", {"candy": "x"})[0], 422)
        gone = self.server.request("DELETE", f"/api/pokemon/{added['id']}?revision={added['revision']}")
        self.assertEqual((gone.status, gone.body), (204, b""))

    def test_profiles_in_the_path(self):
        status, profile = self.json("POST", "/api/profiles", {"name": "부계"})
        self.assertEqual(status, 201)
        prefix = f"/p/{profile['id']}"
        self.assertEqual(self.json("POST", prefix + "/api/pokemon", {"values": VALUES})[0], 201)
        self.assertEqual(len(self.json("GET", prefix + "/api/pokemon")[1]["pokemon"]), 1)
        self.assertEqual(self.json("GET", "/api/pokemon")[1]["pokemon"], [])
        first = self.server.request("GET", "/box?tab=1")
        self.assertEqual((first.status, dict(first.headers)["location"]), (307, prefix + "/box?tab=1"))
        self.assertEqual(self.server.request("GET", prefix + "/box").body, (WEB / "box.html").read_bytes())

    def test_refusals(self):
        self.assertEqual(self.json("GET", "/api/nope"), (404, {"detail": "Not Found"}))
        self.assertEqual(self.json("GET", "/api/pokemon/nope")[0], 422)
        self.assertEqual(self.json("POST", "/api/profiles", {"name": "셋째"}, [("origin", "http://evil.test")]),
                         (403, {"detail": "다른 사이트의 요청입니다."}))
        self.assertEqual(self.json("POST", "/api/profiles", {"name": "넷째"}, [("origin", "http://localhost")])[0], 201)
        self.assertEqual(self.server.request("GET", "/api/health", [("host", "example.com")]).status, 400)
        self.assertEqual(self.server.request("GET", "/api/health", [("Host", "127.0.0.1")]).status, 200)
        with self.assertRaises(ValueError):
            self.server.request("GET", "http://localhost/api/health")

    def test_a_file_sent_with_a_request_arrives_whole(self):
        content = bytes(range(256)) * 700  # 179 KB
        answer = self.server.request("POST", "/api/scans?filename=스캔.boxscan",
                                     [("content-type", "application/octet-stream")], content)
        self.assertEqual(answer.status, 202, answer.body)
        scan_id = json.loads(answer.body)["id"]
        self.assertEqual((self.root / scan_id / "source").read_bytes(), content)
        self.assertEqual(self.json("GET", f"/api/scans/{scan_id}")[1]["filename"], "스캔.boxscan")

    def test_requests_from_several_threads(self):
        answers = []

        def ask():
            for _ in range(5):
                answers.append(self.server.request("GET", "/api/profiles").status)

        threads = [threading.Thread(target=ask) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(answers, [200] * 40)


class OneAppKeptRunning(unittest.TestCase):
    def app(self, events, fail=None):
        @asynccontextmanager
        async def lifespan(_app):
            events.append("started")
            if fail == "start":
                raise RuntimeError("cannot start")
            yield {"shared": "state"}
            events.append("stopped")

        async def hello(request):
            events.append(request.state.shared)
            return PlainTextResponse("hello")

        async def broken(_request):
            raise RuntimeError("a handler's own error")

        def slow(_request):  # a plain function: in a worker thread, like the app's own calculations
            events.append("slow began")
            time.sleep(0.3)
            return PlainTextResponse("slow")

        def held(_request):  # answered when the test lets it go, so that no test depends on how long it takes
            events.append("held began")
            self.let_go.wait(10)
            return PlainTextResponse("held")

        self.let_go = threading.Event()
        self.addCleanup(self.let_go.set)
        routes = [Route("/", hello), Route("/broken", broken), Route("/slow", slow), Route("/held", held)]
        return Starlette(routes=routes, lifespan=lifespan)

    def test_the_app_is_started_once_and_stopped_on_close(self):
        events = []
        with inprocess.Server(self.app(events)) as server:
            self.assertEqual(events, ["started"])
            self.assertEqual(server.request("GET", "/").body, b"hello")
            self.assertEqual(server.request("GET", "/").body, b"hello")
        self.assertEqual(events, ["started", "state", "state", "stopped"])
        with self.assertRaises(RuntimeError):
            server.request("GET", "/")
        server.close()  # a second close does nothing

    def test_an_app_that_cannot_start_says_so(self):
        events = []
        with self.assertRaises(RuntimeError) as raised:
            inprocess.Server(self.app(events, fail="start"))
        self.assertEqual(events, ["started"])
        self.assertEqual(str(raised.exception.__cause__), "cannot start")

    def test_close_waits_for_a_request_that_is_running(self):
        events, answers = [], []
        server = inprocess.Server(self.app(events))
        asking = threading.Thread(target=lambda: answers.append(server.request("GET", "/slow").body))
        asking.start()
        while "slow began" not in events:
            time.sleep(0.01)
        server.close()
        self.assertEqual(answers, [b"slow"])
        self.assertEqual(events[-1], "stopped")
        asking.join(5)

    def test_waiting_until_no_request_is_being_answered(self):
        events, answers = [], []
        with inprocess.Server(self.app(events)) as server:
            self.assertTrue(server.wait_idle(0))
            asking = threading.Thread(target=lambda: answers.append(server.request("GET", "/held").body))
            asking.start()
            while "held began" not in events:
                time.sleep(0.01)
            self.assertFalse(server.wait_idle(0.01))  # still being answered
            self.let_go.set()
            self.assertTrue(server.wait_idle(10))
            asking.join(10)
            self.assertEqual(answers, [b"held"])

    def test_a_handlers_error_is_a_500_and_the_next_request_is_answered(self):
        log = io.StringIO()
        with inprocess.Server(self.app([])) as server:
            with contextlib.redirect_stderr(log):
                answer = server.request("GET", "/broken")
            self.assertEqual((answer.status, answer.body), (500, b"Internal Server Error"))
            self.assertEqual(server.request("GET", "/").status, 200)
        self.assertIn("a handler's own error", log.getvalue())  # the error itself goes to the log


# A phone app has one process: there the absence is real and the other tests show it.
ON_A_PHONE = sys.platform in ("ios", "android") or hasattr(sys, "getandroidapilevel")


class WithoutChildProcesses(unittest.TestCase):
    @unittest.skipIf(ON_A_PHONE, "starts another Python")
    def test_the_app_loads_where_python_has_no_multiprocessing(self):
        """An iPhone's Python 3.12 has no _multiprocessing, and loading the process pool failed there (2026-12-23).
        It is loaded only when child processes are asked for. Asking for them without the module is an error on
        every version: Python 3.12 fails when the pool is loaded, 3.13 and later when it is made."""
        code = "\n".join([
            "import sys",
            "sys.modules['_multiprocessing'] = None",
            "import boxscan.compare, boxscan.server.app, boxscan.server.inprocess",
            "from boxscan.battle import boss_recommend",
            "boss_recommend.use_processes(0)",
            "try:",
            "    boss_recommend.use_processes(1)",
            "except (ImportError, NotImplementedError):",
            "    print('loaded without it')",
        ])
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "loaded without it"), done.stderr)


if __name__ == "__main__":
    unittest.main()
