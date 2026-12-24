"""The background round that calculates recommendations ahead (prewarm.py), with plain functions as jobs."""
import threading
import time
import unittest

from boxscan.battle.prewarm import Prewarmer


class PrewarmerTests(unittest.TestCase):
    def test_a_round_runs_every_job_and_survives_a_failing_one(self):
        done, logged = [], []

        def fail():
            raise ValueError("boss gone")

        warmer = Prewarmer(lambda: [lambda: done.append(1), fail, lambda: done.append(2)], log=logged.append)
        self.assertTrue(warmer.run_once())
        self.assertEqual((done, warmer.rounds), ([1, 2], 1))
        self.assertIn("boss gone", logged[0])

    def test_a_change_during_a_round_stops_it_between_jobs(self):
        done = []
        warmer = Prewarmer(lambda: [lambda: (done.append(1), warmer.nudge()), lambda: done.append(2)])
        self.assertFalse(warmer.run_once())
        self.assertEqual((done, warmer.rounds), ([1], 0))

    def test_parallel_jobs_run_at_once_and_are_counted(self):
        both = threading.Barrier(2, timeout=5)  # each job waits for the other: only passes when run together

        def job():
            both.wait()
            return {"cached": False}

        logged = []
        warmer = Prewarmer(lambda: [job, job, lambda: {"cached": True}], parallel=2, log=logged.append)
        self.assertTrue(warmer.run_once())
        self.assertEqual(warmer.rounds, 1)
        self.assertIn("추천 2개를", logged[0])

    def test_the_round_waits_while_busy(self):
        busy = threading.Event()
        busy.set()
        done = []
        warmer = Prewarmer(lambda: [lambda: done.append(1)], busy=busy.is_set)
        thread = threading.Thread(target=warmer.run_once)
        thread.start()
        time.sleep(0.2)
        self.assertEqual(done, [])  # the user's own calculation goes first
        busy.clear()
        thread.join(5)
        self.assertEqual(done, [1])

    def test_started_it_runs_after_start_up_and_again_after_a_quiet_change(self):
        done = []
        # The quiet time is far longer than the pause between two changes: with 0.05 s a loaded machine that stood
        # still between two of them made a round of its own there (GitHub's Mac, 2026-12-24: 3 rounds, not 2).
        warmer = Prewarmer(lambda: [lambda: done.append(1)], quiet=0.5, period=60)
        warmer.start()
        self.addCleanup(warmer.stop)
        self.assertTrue(_until(lambda: warmer.rounds == 1))
        for _ in range(3):  # several changes in a row make one round
            warmer.nudge()
            time.sleep(0.01)
        self.assertTrue(_until(lambda: warmer.rounds == 2))
        time.sleep(0.8)  # longer than the quiet time: a round that one more change had asked for would be over
        self.assertEqual(warmer.rounds, 2)
        warmer.stop()
        self.assertFalse(warmer._thread.is_alive())


def _until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


if __name__ == "__main__":
    unittest.main()
