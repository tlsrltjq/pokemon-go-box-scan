"""Keeps the lists from outside fresh while the server runs, without anybody asking (sources.py says which lists there
are and when each is due; the user's wish of 2026-12-29).

A thread looks when the next list is due, fetches those that are, and says so (`changed`) when one of them has
something new, so that the recommendations of new bosses are calculated ahead at once (prewarm.py). The pages ask how
the lists stand (server/routes/lists.py) and show a new one by themselves.

On a computer that goes on as long as the server runs. A phone app does it only while the user has it before them:
`shown` tells, and look() is called when that changes. A fetch that the user asks for (press) and one of the thread
never run at the same time; the later one waits for the other."""
import threading
from collections.abc import Callable
from pathlib import Path

from ..gamedata import snapshots
from . import sources

START_SECONDS = 2  # the first page of an app that has just been opened goes first
LONGEST_WAIT_SECONDS = 600  # the clock may be set and the computer may sleep: when a list is due is worked out anew
AFTER_FAULT_SECONDS = 60


class Refresher:
    def __init__(self, data_dir: Path, fetch=None, changed: Callable[[], None] = lambda: None,
                 shown: Callable[[], bool] = lambda: True, keep: int | None = None,
                 log: Callable[[str], None] = print):
        self.data_dir, self.fetch, self.changed, self.shown = data_dir, fetch, changed, shown
        self.keep, self.log = keep, log
        self.running = False  # a round is on, by itself or asked for
        self._one = threading.Lock()  # one round at a time
        self._wake, self._stop, self._back = threading.Event(), threading.Event(), False
        self._thread: threading.Thread | None = None

    @property
    def on(self) -> bool:
        """Whether the lists are looked at by themselves."""
        return self._thread is not None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="boxscan-lists", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def look(self, back: bool = False) -> bool:
        """Somebody is looking: is a list due? `back`: they have just opened the app or come back to it. Says whether
        lists are being fetched or are about to be: a page that asks shall soon ask again then."""
        self._back = back = self._back or back
        soon = self.running or self.on and self.shown() and bool(sources.due(self.data_dir, back)[0])
        self._wake.set()
        return soon

    def press(self) -> dict:
        """Fetches every list for the user who asked for it, whatever their age (sources.refresh)."""
        return self._round(None, asked=True)

    def _round(self, names, asked: bool) -> dict:
        with self._one:
            self.running = True
            try:
                before = self._versions()
                found = sources.refresh(self.data_dir, self.fetch, names, asked, keep=self.keep,
                                        going=lambda: asked or (self.shown() and not self._stop.is_set()))
                if self._versions() != before:
                    self.changed()
                return found
            finally:
                self.running = False

    def _versions(self) -> list[str | None]:
        return [snapshots.pointed(source.module.root(self.data_dir)) for source in sources.LISTS]

    def _loop(self) -> None:
        wait = START_SECONDS
        while True:
            self._wake.wait(wait)
            self._wake.clear()
            if self._stop.is_set():
                return
            wait = self.run_once()

    def run_once(self) -> float:
        """Fetches the lists that are due, when somebody is there. Returns how many seconds it is until the next one."""
        if not self.shown():
            return LONGEST_WAIT_SECONDS  # look() is called when they are back
        back, self._back = self._back, False
        try:
            names, until = sources.due(self.data_dir, back)
            if names:
                self._say(self._round(names, asked=False)["errors"])
                names, until = sources.due(self.data_dir)
            return min(LONGEST_WAIT_SECONDS, max(1.0, until.total_seconds()))
        except Exception as error:  # a full disk, a folder that cannot be read: not again at once
            self.log(f"바깥 목록을 확인하지 못했습니다: {error!r}")
            return AFTER_FAULT_SECONDS

    def _say(self, errors: dict[str, str]) -> None:
        titles = {source.name: source.title for source in sources.LISTS}
        for name, error in errors.items():
            self.log(f"{titles[name]}을 새로 받지 못했습니다. 있던 것을 그대로 씁니다: {error}")
