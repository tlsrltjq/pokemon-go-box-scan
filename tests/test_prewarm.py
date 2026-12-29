"""The background round that calculates recommendations ahead (prewarm.py), with plain functions as jobs."""
import threading
import time
import unittest
from unittest import mock

from boxscan.battle import common, prewarm
from boxscan.battle.prewarm import BesidePages, Prewarmer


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


class BesidePagesTests(unittest.TestCase):
    """In a phone app the round shares one Python with the pages and with what the user asks for."""

    def setUp(self):
        rest = mock.patch.object(prewarm, "AFTER_ASKED_SECONDS", 0.05)
        rest.start()
        self.addCleanup(rest.stop)
        self.busy = self.answering = False
        self.there, self.steps, self.done, self.begun, self.length = True, 0, [], 0, 200
        self.warmer = BesidePages(lambda: [lambda: self.calculate("one"), lambda: self.calculate("two")],
                                  busy=lambda: self.busy, there=lambda: self.there, answering=lambda: self.answering,
                                  quiet=0.01, period=60, log=lambda message: None)

    def calculate(self, name):
        """A calculation as the engines make it: it says between two steps that it could end here."""
        self.begun += 1
        for _ in range(self.length):
            common.step()
            self.steps += 1
            time.sleep(0.001)
        self.done.append(name)
        return {"cached": False}

    def round(self):
        thread = threading.Thread(target=lambda: self.finished.append(self.warmer.run_once()))
        self.finished = []
        thread.start()
        self.addCleanup(thread.join, 10)
        self.assertTrue(_until(lambda: self.steps > 5))
        return thread

    def standing_still(self):
        time.sleep(0.05)  # the step it is at
        steps = self.steps
        time.sleep(0.1)
        return self.steps == steps

    def test_a_page_goes_first_and_the_calculation_goes_on_where_it_was(self):
        thread = self.round()
        self.answering = True
        self.assertTrue(self.standing_still())
        self.answering = False
        thread.join(10)
        self.assertEqual((self.finished, self.done, self.begun, self.steps), ([True], ["one", "two"], 2, 2 * self.length))

    def test_a_calculation_of_the_user_ends_it_and_it_begins_again_afterwards(self):
        thread = self.round()
        self.busy = self.answering = True
        self.warmer.give_way()
        self.assertTrue(self.standing_still())
        self.assertIsNone(self.warmer._own)  # it has let go of the boss: the user may have asked for that very one
        self.busy = self.answering = False
        thread.join(10)
        self.assertEqual((self.finished, self.done, self.begun), ([True], ["one", "two"], 3))

    def test_a_request_that_takes_long_may_be_waiting_for_the_calculation(self):
        with mock.patch.object(prewarm, "PASS_LIMIT_SECONDS", 0.05):
            thread = self.round()
            self.answering = True
            self.assertTrue(_until(lambda: self.warmer._own is None))
            self.answering = False
            thread.join(10)
        self.assertEqual((self.finished, self.done), ([True], ["one", "two"]))

    def test_it_ends_when_the_user_leaves_and_begins_when_they_are_back(self):
        thread = self.round()
        self.there = False
        thread.join(10)
        self.assertEqual((self.finished, self.done, self.warmer.rounds), ([False], [], 0))
        self.assertEqual((self.warmer.run_once(), self.begun), (False, 1))
        self.there = True
        self.assertTrue(self.warmer.run_once())
        self.assertEqual(self.done, ["one", "two"])

    def test_a_change_of_the_box_ends_the_calculation_with_the_old_one(self):
        thread = self.round()
        self.warmer.nudge()
        thread.join(10)
        self.assertEqual((self.finished, self.done), ([False], []))

    def test_a_boss_that_cannot_be_calculated_does_not_stop_the_others(self):
        said, warmer = [], self.warmer
        warmer.jobs, warmer.log = lambda: [lambda: 1 // 0, lambda: self.calculate("two")], said.append
        self.assertTrue(warmer.run_once())
        self.assertEqual((self.done, len(said)), (["two"], 2))
        self.assertIsNone(common.waiting.get())


def _until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


if __name__ == "__main__":
    unittest.main()
