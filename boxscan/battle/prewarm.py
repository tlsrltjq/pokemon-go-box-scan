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
"""
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Callable, Iterable

QUIET_SECONDS = 20
PERIOD_SECONDS = 600
BUSY_CHECK_SECONDS = 1.0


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
                if self._wake.is_set() or self._stop.is_set():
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
            self.log(f"미리 계산하지 못한 추천이 있습니다: {error}")
            return None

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
