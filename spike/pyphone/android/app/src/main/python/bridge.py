"""What the app's own page asks of Python. No socket is in between: the app hands every question over.

MainActivity.kt calls these. ask() answers the page's JavaScript, through the app's JavaScript interface and through
its message port. fetch() answers a request that the page made with fetch() and that the app caught before it could
leave the app. Only made-up data.

On a computer:  python bridge.py   prints the times of calibrate() in the form of the probe's lines.
"""
import json
import platform
import sys
import tempfile
import zipfile
from urllib.parse import parse_qs

_app = None


def prepare(archive):
    """Unpacks the copy of the repository that the app carries, as boot.py does, so that boxscan can be imported."""
    root = tempfile.mkdtemp(prefix="pyprobe-page-")
    with zipfile.ZipFile(archive) as packed:
        packed.extractall(root)
    sys.path.insert(0, root)
    return root


def ask(text):
    """The version of the program's raid rules, and the question back."""
    from boxscan.battle import raid
    return json.dumps({"ruleset": raid.RULESET["version"], "echo": text, "python": platform.python_version()})


def fetch(method, path, query, headers):
    """One request of the page: {"status", "type", "body"} as JSON text. Android does not show an app the body of a
    request, so none is given here."""
    try:
        if path == "/api/ruleset":
            from boxscan.battle import raid
            echo = parse_qs(query).get("echo", [None])[0]
            return _answer(200, {"ruleset": raid.RULESET["version"], "echo": echo, "method": method})
        if path == "/api/seen":
            return _answer(200, {"method": method, "headers": sorted(json.loads(headers)), "body": None})
        if path.startswith("/api/starlette/"):
            return _through_starlette(method, path, query)
        return _answer(404, {"error": f"no such path: {path}"})
    except Exception as error:
        return _answer(500, {"error": f"{type(error).__name__}: {error}"[:300]})


def calibrate():
    """Three short pieces of work of different kinds, to tell where an app loses time against a computer. Long
    numbers are multiplied and a list is sorted by compiled code inside Python (sorting also walks through much
    memory); the loop is the interpreter's own work. The best of three rounds of each, in seconds."""
    import random
    import time

    def best(work):
        times = []
        for _ in range(3):
            started = time.perf_counter()
            work()
            times.append(time.perf_counter() - started)
        return round(min(times), 4)

    number = 7 ** 300_000
    source = random.Random(1)
    values = [source.random() for _ in range(1_000_000)]

    def multiply():
        for _ in range(3):
            number * number

    def loop():
        total = 0
        for index in range(2_000_000):
            total += index * index % 7
        return total

    return json.dumps({"python": platform.python_version(), "long_numbers": best(multiply),
                       "sorting": best(lambda: sorted(values)), "loop": best(loop)})


def inet_socket():
    """Tries what a web server would need. Without the permission to use the internet, Android refuses it."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            return json.dumps({"ok": True, "port": listener.getsockname()[1]})
    except Exception as error:
        return json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"[:200]})


def _answer(status, body):
    return json.dumps({"status": status, "type": "application/json", "body": json.dumps(body)})


def _through_starlette(method, path, query):
    """The same request answered by a Starlette app inside this process, through its ASGI interface."""
    import asyncio
    global _app
    if _app is None:
        import starlette
        from starlette.applications import Starlette
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        def ruleset(request):  # not async: Starlette runs it in a worker thread, like most routes of the program
            from boxscan.battle import raid
            return JSONResponse({"ruleset": raid.RULESET["version"], "echo": request.query_params.get("echo"),
                                 "name": request.path_params["name"], "starlette": starlette.__version__})

        _app = Starlette(routes=[Route("/api/starlette/{name}", ruleset)])
    parts = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        parts.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
             "headers": [], "client": ("app", 0), "server": ("appassets.androidplatform.net", 443)}
    asyncio.run(_app(scope, receive, send))
    start = next(part for part in parts if part["type"] == "http.response.start")
    body = b"".join(part.get("body", b"") for part in parts if part["type"] == "http.response.body")
    kind = dict(start.get("headers") or []).get(b"content-type", b"application/json").decode().split(";")[0]
    return json.dumps({"status": start["status"], "type": kind, "body": body.decode("utf-8")})


if __name__ == "__main__":
    print("PYPROBE", json.dumps({"kind": "host", "what": "calibration", **json.loads(calibrate())}), flush=True)
