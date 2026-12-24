"""The server without a socket: a request goes in and its answer comes out inside this process. A phone app keeps
the box and the recommendations in this same Python and shows the same web screens in a web view, but an Android
app without the internet permission cannot open a socket even to itself, and on a phone nothing should listen
on a port (docs/phone-apps.md 8.3). The app hands each request of a screen to request(), and it goes through the
same routes and checks as on the computer.

    server = inprocess.start(data_dir)
    answer = server.request("GET", "/api/health")    # answer.status, answer.headers, answer.body
    server.close()

Nothing on the computer uses this yet; the phone apps will (docs/phone-apps.md 8.5, stages 2 and 3)."""
import asyncio
import threading
import traceback
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote, unquote


class Answer(NamedTuple):
    status: int
    headers: list[tuple[str, str]]
    body: bytes


def _ascii(text: str) -> bytes:
    """A path or query as a browser sends it: what is not ASCII is percent-encoded, the rest is left as written."""
    return "".join(char if ord(char) < 128 else quote(char) for char in text).encode("ascii")


class Server:
    """An ASGI app kept running on an event loop of its own, in one background thread. It is started once (its
    lifespan: the app's background jobs) and closed once. request() may be called from any thread, several at
    a time, and waits for the answer."""

    def __init__(self, app, host: str = "localhost"):
        self.app, self.host = app, host
        self._state = {}
        self._running, self._closed, self._idle = 0, False, threading.Condition()
        self._stop = asyncio.Event()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_until_complete, args=(self._stop.wait(),),
                                        name="boxscan-inprocess", daemon=True)
        self._thread.start()
        try:
            self._wait(self._lifespan_start())
        except BaseException:
            self._end()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.close()

    def _wait(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result()

    def _end(self):
        self._closed = True
        self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join()
        self._loop.close()

    async def _lifespan_start(self):
        self._to_app, self._from_app = asyncio.Queue(), asyncio.Queue()
        scope = {"type": "lifespan", "asgi": {"version": "3.0", "spec_version": "2.0"}, "state": self._state}
        self._lifespan = asyncio.ensure_future(self.app(scope, self._to_app.get, self._from_app.put))
        await self._lifespan_step("lifespan.startup")

    async def _lifespan_step(self, step: str):
        await self._to_app.put({"type": step})
        reply = asyncio.ensure_future(self._from_app.get())
        await asyncio.wait({reply, self._lifespan}, return_when=asyncio.FIRST_COMPLETED)
        if not reply.done():  # the app ended without an answer: with its own error, or silently
            reply.cancel()
            self._lifespan.result()
            raise RuntimeError(f"the app ended during {step}")
        message = reply.result()
        if message["type"] != f"{step}.complete":
            # The app says that it failed and then ends with the error itself: taken here as the cause, so that
            # asyncio does not report it as an error nobody looked at.
            await asyncio.wait({self._lifespan}, timeout=5)
            ended = self._lifespan.done() and not self._lifespan.cancelled()
            raise RuntimeError(f"{step} failed") from (self._lifespan.exception() if ended else None)

    async def _lifespan_end(self):
        await self._lifespan_step("lifespan.shutdown")
        await self._lifespan

    def request(self, method: str, target: str, headers=(), body: bytes = b"") -> Answer:
        """One request. `target` is the path with its query as a page writes it ("/p/x/api/pokemon?species=…"),
        `headers` are (name, value) pairs. A host is added when none is given, since the app refuses hosts it
        does not know."""
        if not target.startswith("/"):
            raise ValueError("the target of a request starts with /")
        with self._idle:
            if self._closed:
                raise RuntimeError("the server is closed")
            self._running += 1
        try:
            return self._wait(self._request(method.upper(), target, list(headers), bytes(body)))
        finally:
            with self._idle:
                self._running -= 1
                self._idle.notify_all()

    async def _request(self, method: str, target: str, headers: list, body: bytes) -> Answer:
        path, _, query = target.partition("?")
        raw_path = _ascii(path)
        sent = [(name.lower().encode("latin-1"), value.encode("latin-1")) for name, value in headers]
        names = {name for name, _ in sent}
        if b"host" not in names:
            sent.append((b"host", self.host.encode("latin-1")))
        if body and b"content-length" not in names:
            sent.append((b"content-length", str(len(body)).encode("ascii")))
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
                 "method": method, "scheme": "http", "path": unquote(raw_path.decode("ascii")), "raw_path": raw_path,
                 "query_string": _ascii(query), "root_path": "", "headers": sent, "client": ("127.0.0.1", 0),
                 "server": (self.host, 80), "state": dict(self._state)}
        received, finished = False, asyncio.Event()
        status, head, chunks = None, [], []

        async def receive():
            nonlocal received
            if not received:
                received = True
                return {"type": "http.request", "body": body, "more_body": False}
            await finished.wait()  # nobody hangs up: the next thing to hear is that the answer was taken
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status, head
            if message["type"] == "http.response.start":
                status, head = message["status"], list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                chunks.append(bytes(message.get("body", b"")))
                if not message.get("more_body", False):
                    finished.set()

        try:
            await self.app(scope, receive, send)
        except Exception:
            if status is None:
                raise
            traceback.print_exc()  # the answer (500) is sent first and the error raised after it, for the log
        finally:
            finished.set()
        if status is None:
            raise RuntimeError("the app sent no answer")
        # The answer to a HEAD has no body, whatever the app sent: a web server leaves it out too.
        return Answer(status, [(name.decode("latin-1"), value.decode("latin-1")) for name, value in head],
                      b"" if method == "HEAD" else b"".join(chunks))

    def wait_idle(self, timeout: float | None = None) -> bool:
        """Waits until no request is being answered; False when `timeout` seconds passed first."""
        with self._idle:
            return self._idle.wait_for(lambda: self._running == 0, timeout)

    def close(self) -> None:
        """Take no more requests, wait for those still running, then stop the app's background jobs and the loop."""
        with self._idle:
            if self._closed:
                return
            self._closed = True
            self._idle.wait_for(lambda: self._running == 0)
        try:
            self._wait(self._lifespan_end())
        finally:
            self._end()


def start(data_dir, **options) -> Server:
    """The app for a data folder, as a phone app starts it: nothing listens and no child processes calculate.
    `options` are create_app's."""
    from .app import create_app
    return Server(create_app(Path(data_dir), **options))
