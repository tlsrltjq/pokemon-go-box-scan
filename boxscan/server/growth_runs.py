"""Makes the lists of 육성 목록 뽑기 (growth_list.py) in a thread, for the 육성 page, and keeps what it finds
(docs/growth-list.md 6 and 7).

One list at a time. It comes last: between two steps of its calculation it lets the pages go first, and it waits as
long as the user's own calculation or a scan runs, or a phone app is not being looked at. Each item is in the profile's
folder as soon as it stands, so a list that was stopped, by the user or because the app was ended, goes on from there.

FILE holds the settings as the user left them, the last list for each goal, and the parties of the box as it is, which
any list for the same box can use. It is no part of the box: that file is public for one profile and goes into the
backups, and a list can be made again at any time."""
import json
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .. import growth_list
from ..battle import common
from ..battle.prewarm import PASS_LIMIT_SECONDS, PASS_SECONDS
from ..files import read_file, replace_file, storage_full

FILE = "growth-list.json"
HELD_SECONDS = 0.1  # how often it looks whether what it waits for is over
END_SECONDS = 5.0  # how long a request waits for a list to end that was given up; it ends after the step it is at
SAME_BOX = ("box", "program")  # the parts of growth_list.prints that the parties of the box as it is depend on
BROKEN = "목록을 뽑다가 오류가 났습니다. 다시 눌러 주세요."
FULL = "저장할 공간이 모자라 목록을 남기지 못했습니다. 공간을 비우고 다시 눌러 주세요."


class Elsewhere(Exception):
    """A list for another profile is being made."""


@dataclass
class Wish:
    """What a list is to be made of, as it was when the user pressed the button."""
    folder: Path  # the profile's
    data: object
    entries: list[dict]
    record: dict  # BoxStore.candies()
    bosses: dict[tuple, int]
    settings: dict
    about: dict  # what the page says of the list besides its items
    prints: dict = field(init=False)

    def __post_init__(self):
        self.prints = growth_list.prints(self.data, self.entries, self.record, self.bosses, self.settings)


@dataclass
class _Run:
    wish: Wish
    wait: common.Wait = field(default_factory=common.Wait)
    thread: threading.Thread | None = None
    told: tuple = ("look", 0, 0, "")  # what growth_list.Maker said last
    held: bool = False  # it waits for something else
    shown: bool = False  # the kept list of its goal is this one, no longer the one before
    asked_since: float | None = None  # since when a page has been waiting for an answer without a break


class GrowthRuns:
    def __init__(self, busy: Callable[[], bool] = lambda: False, there: Callable[[], bool] = lambda: True,
                 answering: Callable[[], bool] = lambda: False, began: Callable[[], None] = lambda: None,
                 parallel: int = 0):
        """`busy`: the user's own calculation or a scan is running. `there`: somebody looks at the app. `answering`: a
        page waits for an answer. `began` hears that a list has been started. `parallel`: as growth_list.Maker."""
        self.busy, self.there, self.answering, self.began, self.parallel = busy, there, answering, began, parallel
        self._guard = threading.RLock()
        self._files: dict[Path, dict] = {}
        self._run: _Run | None = None
        self._said: dict[Path, str] = {}  # why the last run ended without a list
        self._known: tuple[object, dict] = (None, {})  # fights alone, for the next list of the same box

    # --- what is kept

    def kept(self, folder: Path) -> dict:
        with self._guard:
            if folder not in self._files:
                self._files[folder] = self._read(folder)
            return self._files[folder]

    @staticmethod
    def _read(folder: Path) -> dict:
        try:
            saved = json.loads(read_file(folder / FILE))
            settings = growth_list.check_settings(saved["settings"])
            if saved["version"] == growth_list.VERSION:
                return {**saved, "settings": settings}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # none yet, or nothing to be made of it
            settings = growth_list.check_settings({})
        return {"version": growth_list.VERSION, "settings": settings, "parties": {"of": None, "found": {}},
                "lists": {}}

    def _write(self, folder: Path) -> None:
        with self._guard:
            text = json.dumps(self._files[folder], ensure_ascii=False)
            partial = folder / f"{FILE}.partial"
            partial.write_text(text, encoding="utf-8")
            replace_file(partial, folder / FILE)

    def set_settings(self, folder: Path, settings: dict) -> None:
        with self._guard:
            self.kept(folder)["settings"] = settings
            self._write(folder)
        self._said.pop(folder, None)

    def set_state(self, folder: Path, goal: str, state: dict) -> None:
        with self._guard:
            lists = self.kept(folder)["lists"]
            lists[goal] = {**lists[goal], "state": state}
            self._write(folder)

    def forget(self, folder: Path) -> None:
        """The profile is taken away: nothing may write into its folder any more."""
        self.stop(folder, wait=True)
        with self._guard:
            self._files.pop(folder, None)
        self._said.pop(folder, None)

    # --- making one

    @property
    def running(self) -> bool:
        return self._run is not None

    def progress(self, folder: Path) -> dict | None:
        """How far the list for this profile is; None when none is being made. `shown`: what is kept is of it."""
        run = self._run
        if run is None or run.wish.folder != folder:
            return None
        stage, done, of, who = run.told
        return {"goal": run.wish.settings["goal"], "stage": stage, "done": done, "of": of, "who": who,
                "held": run.held, "shown": run.shown}

    def said(self, folder: Path) -> str | None:
        return self._said.get(folder)

    def goes_on(self, wish: Wish) -> bool:
        """Whether the kept list for this goal is of the same box, resources, bosses and settings."""
        found = self.kept(wish.folder)["lists"].get(wish.settings["goal"])
        return found is not None and found["prints"] == wish.prints

    def start(self, wish: Wish, anew: bool = False) -> None:
        """Goes on with the kept list where that is possible, else begins one."""
        if (run := self._run) is not None and run.wait.given_up:
            self.stop(run.wish.folder, wait=True)
        with self._guard:
            if self._run is not None:
                if self._run.wish.folder != wish.folder:
                    raise Elsewhere
                return
            self._said.pop(wish.folder, None)
            run = self._run = _Run(wish)
            run.wait.pause = lambda: self._let_others(run)
            run.shown = not anew and self.goes_on(wish)
            run.thread = threading.Thread(target=self._make, args=(run,), name="boxscan-growth-list", daemon=True)
            run.thread.start()
        self.began()

    def stop(self, folder: Path | None = None, wait: bool = False) -> None:
        """Ends the list that is being made (for this profile). With `wait` it has ended when this returns."""
        run = self._run
        if run is None or folder not in (None, run.wish.folder):
            return
        run.wait.given_up = True
        if wait:
            run.thread.join(END_SECONDS)

    def _let_others(self, run: _Run) -> None:
        """Between two steps of a calculation."""
        while not run.wait.given_up:
            if self.busy() or not self.there():
                run.held = True
                time.sleep(HELD_SECONDS)
                continue
            if not self.answering():
                run.asked_since = None
                break
            run.asked_since = run.asked_since or time.monotonic()
            if time.monotonic() - run.asked_since > PASS_LIMIT_SECONDS:
                break  # such a long one (lists being fetched, a backup) is not kept waiting for by this
            time.sleep(PASS_SECONDS)
        run.held = False

    def _make(self, run: _Run) -> None:
        wish = run.wish
        common.waiting.set(run.wait)  # of this thread alone
        try:
            self._make_it(run)
        except common.GivenUp:
            pass
        except growth_list.NotEnough as error:
            self._said[wish.folder] = str(error)
        except Exception as error:
            traceback.print_exc()
            self._said[wish.folder] = FULL if storage_full(error) else BROKEN
        finally:
            self._run = None

    def _make_it(self, run: _Run) -> None:
        wish, goal, kept = run.wish, run.wish.settings["goal"], self.kept(run.wish.folder)
        box = [wish.prints[part] for part in SAME_BOX]
        if self._known[0] != box:
            self._known = (box, {})
        # Copies: what is kept changes only in keep(), and the list before stays until this one has something to show.
        before = kept["lists"].get(goal)
        state = (_copy(before["state"]) if run.shown else growth_list.anew(before["state"], wish.entries) if before
                 else growth_list.new_state())
        state["parties"] = dict(kept["parties"]["found"]) if kept["parties"]["of"] == box else {}
        about = {**wish.about, "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "settings": wish.settings, "prints": wish.prints}

        def tell(stage: str, done: int, of: int, who: str) -> None:
            run.told = stage, done, of, who

        def keep() -> None:
            with self._guard:
                kept["parties"] = {"of": box, "found": dict(state["parties"])}
                run.shown = run.shown or bool(state["items"]) or state["done"]
                if run.shown:
                    kept["lists"][goal] = {**about, "usable": len(maker.ways),
                                           "state": _copy({**state, "parties": {}})}
                self._write(wish.folder)

        maker = growth_list.Maker(wish.data, wish.entries, wish.record, wish.bosses, wish.settings, state, tell, keep,
                                  self.parallel, self._known[1])
        try:
            maker.make()
        except common.GivenUp:
            keep()  # the parties that it has found so far need not be looked for the next time
            raise


def _copy(value):
    """As it is after it was written and read again."""
    return json.loads(json.dumps(value))
