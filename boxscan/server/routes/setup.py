"""What a first-time user still has to do before a scan works: the game data and the worker (the checklist on
the scan page). The download is the same as `python -m boxscan reference update`, only when the user asks."""
import threading
from pathlib import Path

from starlette.exceptions import HTTPException

from ... import heartbeat
from ...gamedata import reference
from .context import Context
from ..routing import Routes

DEFAULT_DATA = Path("data")  # the command line's default --data-dir


def router(ctx: Context) -> Routes:
    routes = Routes()
    store = ctx.store
    downloading = threading.Lock()
    usable: set[str] = set()  # versions already read once: the page asks every few seconds

    def reference_ready() -> bool:
        version = reference.current_version(store.root)
        if version is None:
            return False
        if version not in usable:
            data = reference.load_or_none(store.root)
            if data is None or not data.move_stats:
                return False
            usable.add(version)
        return True

    def state() -> dict:
        return {"reference": {"ready": reference_ready(), "downloading": downloading.locked()},
                "worker": heartbeat.status(store.root),
                "custom_data_dir": store.root != DEFAULT_DATA.resolve()}

    @routes.get("/api/setup")
    def setup():
        return state()

    @routes.post("/api/reference/update")
    def reference_update():
        if not downloading.acquire(blocking=False):
            raise HTTPException(409, "이미 기준 데이터를 받고 있습니다. 잠시 기다려 주세요.")
        try:
            reference.update(store.root, fetch=ctx.reference_fetch)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(502, f"기준 데이터를 받지 못했습니다. 인터넷 연결을 확인하고 다시 눌러 주세요: {error}") from None
        finally:
            downloading.release()
        return state()

    return routes
