"""Whether the worker is running, for the first-run checklist on the scan page (2026-12-23). The server and the
worker are separate programs that share only the data folder, so the worker touches a small file there every
few seconds, from a thread of its own because reading one video can take minutes. An old file means it was
closed or killed."""
import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path

NAME = "worker-alive.json"
EVERY_SECONDS = 5
STALE_SECONDS = 20


@contextmanager
def beating(data_dir: Path, ocr_problem: str | None = None):
    """Keep the file fresh while the worker runs; ocr_problem is why it can only extract frames, if so."""
    path = data_dir / NAME
    text = json.dumps({"ocr_problem": ocr_problem}, ensure_ascii=False)
    stop = threading.Event()

    def write():
        try:
            path.write_text(text, encoding="utf-8")
        except OSError:
            pass  # the checklist is a help only; the worker goes on

    def loop():
        while not stop.wait(EVERY_SECONDS):
            write()

    write()
    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def status(data_dir: Path) -> dict:
    path = data_dir / NAME
    try:
        running = time.time() - path.stat().st_mtime < STALE_SECONDS
    except OSError:
        running = False
    if not running:
        return {"running": False, "ocr_problem": None}
    try:
        problem = json.loads(path.read_text(encoding="utf-8")).get("ocr_problem")
    except (OSError, ValueError, AttributeError):  # read while it was being written
        problem = None
    return {"running": True, "ocr_problem": problem}
