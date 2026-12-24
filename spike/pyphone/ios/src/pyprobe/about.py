"""What the app says about its own surroundings: lines of kind "host", as the launcher's "python start" line.
read_log.py prints them as "app: ...". main() runs before the probe and may not stop it. servers() is a start of
its own (PYPROBE_ONLY=servers), so that what it imports does not change what the probe measures."""
import json
import platform
import sys
from pathlib import Path


def say(what: str, **values) -> None:
    line = json.dumps({"kind": "host", "what": what, **values}, ensure_ascii=True, separators=(",", ":"))
    print("PYPROBE " + line, flush=True)


def short(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"[:300]


def main() -> None:
    try:
        reader = getattr(platform, "ios_ver", None)
        say("system", ios_ver=repr(reader())[:200] if reader else "no platform.ios_ver",
            multiarch=str(getattr(sys.implementation, "_multiarch", "")),
            executable="/".join(Path(sys.executable).parts[-2:]))
    except Exception as error:
        say("system", error=short(error)[:150])
    try:  # the way out of Python into the system's own libraries
        import ctypes
        say("ctypes", ok=True, void_pointer_bytes=ctypes.sizeof(ctypes.c_void_p))
    except Exception as error:
        say("ctypes", ok=False, error=short(error)[:150])
    try:  # what explains a difference in speed between two Pythons of the same version
        import sysconfig

        built = str(sysconfig.get_config_var("CONFIG_ARGS") or "")
        jit = getattr(sys, "_jit", None)
        say("interpreter", compiler=platform.python_compiler()[:80], optimizations="--enable-optimizations" in built,
            lto="--with-lto" in built, tail_calls="--with-tail-call-interp" in built,
            jit_built=bool(jit and jit.is_available()), jit_on=bool(jit and jit.is_enabled()))
    except Exception as error:
        say("interpreter", error=short(error)[:150])
    try:  # what the process holds before the program is loaded, measured as the probe does it later
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on Apple's systems, else kilobytes
        say("memory at the start", peak_mb=round(peak / (1048576 if sys.platform in ("darwin", "ios") else 1024), 1))
    except Exception as error:
        say("memory at the start", error=short(error)[:150])


def fetch(port: int) -> tuple:
    """One GET over a real socket on this device: (status, start of the body)."""
    import http.client

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", "/")
        answer = connection.getresponse()
        return answer.status, answer.read()[:200].decode("utf-8", "replace")
    finally:
        connection.close()


def plain_server() -> None:
    """The standard library alone: a listening socket, a thread that answers, a request from the same process."""
    try:
        import http.server
        import socketserver
        import threading
        import time

        class Answer(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b"pyprobe"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        began = time.perf_counter()
        server = Server(("127.0.0.1", 0), Answer)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            status, body = fetch(server.server_address[1])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
        say("local server", server="http.server", ok=status == 200 and body == "pyprobe", status=status,
            seconds=round(time.perf_counter() - began, 3))
    except Exception as error:
        say("local server", server="http.server", ok=False, error=short(error))


def uvicorn_server() -> None:
    """The program's own kind of server (uvicorn, with FastAPI when that can be imported) on this device's own
    address, started in a thread as an app would do it, and one request to it."""
    try:
        import uvicorn
    except Exception as error:
        say("local server", server="uvicorn", ok=False, error="import uvicorn: " + short(error))
        return
    try:
        import socket
        import threading
        import time

        details = {"uvicorn": str(getattr(uvicorn, "__version__", "?"))}
        try:
            import fastapi
            import pydantic

            api = fastapi.FastAPI()

            @api.get("/")
            def root():
                return {"pyprobe": True}

            details.update(app="fastapi", fastapi=str(fastapi.__version__),
                           pydantic=str(getattr(pydantic, "VERSION", "?")))
            wanted = '{"pyprobe":true}'
        except Exception as error:  # FastAPI is not there or cannot be imported: uvicorn alone, with a bare app
            details.update(app="bare ASGI", fastapi_error=short(error)[:160])
            wanted = "pyprobe"

            async def api(scope, receive, send):
                if scope["type"] == "http":
                    await send({"type": "http.response.start", "status": 200,
                                "headers": [(b"content-type", b"text/plain"), (b"content-length", b"7")]})
                    await send({"type": "http.response.body", "body": b"pyprobe"})

        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(api, log_config=None, access_log=False, lifespan="off"))
        failure = []

        def run() -> None:
            try:
                server.run(sockets=[listener])
            except BaseException as error:  # uvicorn leaves with SystemExit when it cannot start
                failure.append(short(error))

        began = time.perf_counter()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        while not server.started and thread.is_alive() and time.perf_counter() - began < 20:
            time.sleep(0.01)
        details["started_after"] = round(time.perf_counter() - began, 3)
        if not server.started:
            raise RuntimeError("uvicorn did not start: " + (failure[0] if failure else "no error, still waiting"))
        try:
            asked = time.perf_counter()
            status, body = fetch(port)
            details["first_request"] = round(time.perf_counter() - asked, 3)
            asked = time.perf_counter()
            fetch(port)
            details["second_request"] = round(time.perf_counter() - asked, 3)
        finally:
            server.should_exit = True
            thread.join(10)
        say("local server", server="uvicorn", ok=status == 200 and body.replace(" ", "") == wanted, status=status,
            body=body[:40], stopped=not thread.is_alive(), **details)
    except Exception as error:
        say("local server", server="uvicorn", ok=False, error=short(error))


def servers() -> None:
    plain_server()
    uvicorn_server()


if __name__ == "__main__":  # the Mac's own Python about itself, for the comparison
    main()
