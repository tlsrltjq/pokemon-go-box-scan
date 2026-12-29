"""Recommendations calculated ahead, in the background, so the 레이드 추천 and 맥스배틀 추천 cards open
from saved results instead of waiting (2026-12-08: one raid boss took more than 10 s to calculate, a
saved result about 0.1 s).

The server wakes the warmer after a change (a box edit, a refreshed boss list), waits until nothing has
changed for `quiet` seconds (approving a scan changes the box many times in a row), then asks for the
recommendation of every current boss with the page's default settings and the settings last used. Saved
results come back at once (boss_recommend.recommend), so only what changed is calculated. A new change stops
the round between two bosses and starts it again; the round also waits while the user's own request is
being calculated or a live capture runs. It also wakes every `period` seconds, for changes made outside
the server (the scan worker's auto-save, the command line) and for raid rotations that start on time.

With `parallel` above 1 that many bosses are calculated at once (2026-12-09: the server calculates in
child processes, boss_recommend.use_processes; a round over 23 bosses took about 160 s one at a time).

A phone app has no processes to calculate in: there the round shares one Python with the pages and with the
calculations that the user asks for. BesidePages is for that (the user's wish of 2026-12-29).
"""
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Callable, Iterable

from . import common

QUIET_SECONDS = 20
PERIOD_SECONDS = 600
BUSY_CHECK_SECONDS = 1.0
# In a phone app:
PASS_SECONDS = 0.01  # how often a calculation that lets a page go first looks whether that is over
PASS_LIMIT_SECONDS = 2.0  # a request that takes longer may be waiting for the very calculation that waits for it
AFTER_ASKED_SECONDS = 3.0  # the pages ask for one boss after the other: not in between


class Prewarmer:
    def __init__(self, jobs: Callable[[], Iterable[Callable[[], object]]], busy: Callable[[], bool] = lambda: False,
                 quiet: float = QUIET_SECONDS, period: float = PERIOD_SECONDS, log: Callable[[str], None] = print,
                 parallel: int = 1):
        self.jobs, self.busy, self.quiet, self.period, self.log = jobs, busy, quiet, period, log
        self.parallel = max(1, parallel)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.rounds = 0  # finished rounds, for tests and the log

    def nudge(self) -> None:
        """Something changed: calculate again once it has been quiet for a while."""
        self._wake.set()

    def give_way(self) -> None:
        """The user asks for a calculation. A computer has a process left for it; see BesidePages."""

    def _cut(self) -> bool:
        """Whether the round ends here: something changed, or the server stops."""
        return self._wake.is_set() or self._stop.is_set()

    def start(self) -> None:
        if self._thread is None:
            self._wake.set()  # a first round at start-up
            self._thread = threading.Thread(target=self._loop, name="boxscan-prewarm", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def run_once(self) -> bool:
        """One round over every job; False when a change or stop cut it short. The jobs read the box and
        the list as they are now, so changes made before the round are in it."""
        self._wake.clear()
        started, calculated, cut = time.monotonic(), 0, False
        running: set = set()

        def count(finished) -> int:
            return sum(isinstance(r, dict) and r.get("cached") is False for r in (f.result() for f in finished))

        with ThreadPoolExecutor(max_workers=self.parallel, thread_name_prefix="boxscan-prewarm-job") as pool:
            for job in self.jobs():
                if len(running) >= self.parallel:  # wait for a free place first, then look at the changes
                    finished, running = wait(running, return_when=FIRST_COMPLETED)
                    calculated += count(finished)
                while self.busy() and not self._stop.is_set():
                    self._stop.wait(BUSY_CHECK_SECONDS)
                if self._cut():
                    cut = True
                    break
                running.add(pool.submit(self._run, job))
            calculated += count(wait(running)[0])
        if cut:
            return False
        self.rounds += 1
        if calculated:
            self.log(f"추천 {calculated}개를 미리 계산했습니다 ({time.monotonic() - started:.0f}초).")
        return True

    def _run(self, job):
        try:
            return job()
        except Exception as error:  # one boss that cannot be calculated must not stop the others
            return self._failed(error)

    def _failed(self, error: Exception) -> None:
        self.log(f"미리 계산하지 못한 추천이 있습니다: {error}")

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self.period)
            if self._stop.is_set():
                return
            self._wake.clear()
            while self._wake.wait(self.quiet) and not self._stop.is_set():
                self._wake.clear()  # still changing: wait for a quiet moment
            if self._stop.is_set():
                return
            try:
                self.run_once()
            except Exception as error:  # the reference or the list could not be read: try at the next wake
                self.log(f"추천을 미리 계산하지 못했습니다: {error}")


class BesidePages(Prewarmer):
    """The round in a phone app, where one Python does everything. It works only while the user has the app before
    them (`there`), one boss at a time, and always comes last: it stops between two steps of its calculation
    (common.step) for as long as a page is being answered (`answering`), and gives up the boss it is at when the user
    asks for a calculation, when the box changes and when the user leaves. Little is lost by that: the fights that
    were simulated until then are remembered (raid._remembered), and the boss is begun again a little later."""

    def __init__(self, jobs, busy: Callable[[], bool], there: Callable[[], bool], answering: Callable[[], bool],
                 **more):
        super().__init__(jobs, busy, parallel=1, **more)
        self.there, self.answering = there, answering
        self._own: common.Wait | None = None  # the calculation it is at

    def nudge(self) -> None:
        super().nudge()
        self.give_way()

    def give_way(self) -> None:
        own = self._own
        if own is not None:
            own.given_up = True

    def _cut(self) -> bool:
        return super()._cut() or not self.there()

    def run_once(self) -> bool:
        if not self.there():
            return False  # and it is nudged when the user is back
        return super().run_once()

    def _run(self, job):
        while not self._cut():
            own = self._own = common.Wait(pause=self._let_pass)
            held = common.waiting.set(own)
            try:
                if not self.busy():  # looked at again now that give_way() would be heard
                    return job()
            except common.GivenUp:
                pass
            except Exception as error:
                return self._failed(error)
            finally:
                common.waiting.reset(held)
                self._own = None
            self._rest()
        return None

    def _let_pass(self) -> None:
        """Between two steps of a calculation."""
        limit = time.monotonic() + PASS_LIMIT_SECONDS
        while self.answering() and not self._own.given_up:
            time.sleep(PASS_SECONDS)
            if time.monotonic() > limit:
                self.give_way()
        if not self.there():
            self.give_way()

    def _rest(self) -> None:
        """Until the user has not asked for anything for a while."""
        free = time.monotonic()
        while not self._cut() and time.monotonic() - free < AFTER_ASKED_SECONDS:
            if self.busy() or self.answering():
                free = time.monotonic()
            self._stop.wait(AFTER_ASKED_SECONDS / 10)
