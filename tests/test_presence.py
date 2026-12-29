"""Whether the user has a phone app before them (server/presence.py)."""
import unittest
from unittest import mock

from boxscan.server import presence
from boxscan.server.presence import Presence


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.now, self.told = 1000.0, []
        clock = mock.patch.object(presence.time, "time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.presence = Presence()
        self.presence.came = lambda: self.told.append("came")
        self.presence.left = lambda: self.told.append("left")

    def ask(self, target="/p/p-000001/api/lists"):
        with self.presence.request(target):
            return self.presence.answering

    def test_an_app_that_says_nothing_is_looked_at_as_long_as_its_pages_ask(self):
        self.assertTrue(self.presence.there())  # it has just been opened
        self.now += 60
        self.assertEqual((self.ask(), self.presence.answering, self.told), (1, 0, []))
        self.now += 60
        self.assertTrue(self.presence.there())
        self.now += presence.SILENT_SECONDS
        self.assertFalse(self.presence.there())
        self.ask()
        self.assertEqual((self.presence.there(), self.told), (True, ["came"]))
        self.now -= 5000  # the clock was set back
        self.assertFalse(self.presence.there())
        self.ask()
        self.assertTrue(self.presence.there())

    def test_an_app_that_says_it_is_believed(self):
        steps = [((True, False), True, []), ((False, False), False, ["left"]), ((False, True), False, []),
                 ((True, True), False, []), ((True, False), True, ["came"]), ((True, True), False, ["left"])]
        for (shown, scanning), there, told in steps:
            with self.subTest(shown=shown, scanning=scanning):
                self.told.clear()
                self.presence.tell(shown, scanning)
                self.assertEqual((self.presence.there(), self.told), (there, told))
        self.told.clear()
        self.ask()  # a page asks behind the game
        self.assertEqual((self.presence.there(), self.told), (False, []))

    def test_another_profile_on_the_screen_is_a_reason_to_calculate(self):
        self.ask("/assets/style.css")
        self.assertIsNone(self.presence.profile)
        self.ask("/p/p-000001/raid")
        self.ask("/assets/style.css")
        self.assertEqual((self.presence.profile, self.told), ("p-000001", []))
        self.ask("/p/p-000002/raid?x=1")
        self.assertEqual((self.presence.profile, self.told), ("p-000002", ["came"]))

    def test_an_error_in_the_answer_leaves_nobody_waiting(self):
        with self.assertRaises(ValueError), self.presence.request("/box"):
            raise ValueError
        self.assertEqual(self.presence.answering, 0)


if __name__ == "__main__":
    unittest.main()
