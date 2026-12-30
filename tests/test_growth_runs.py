"""육성 목록 뽑기 on the server (boxscan/server/growth_runs.py, server/routes/growth.py): made beside the pages, kept,
stopped and taken up again. A made-up box and made-up game data (test_growth_list.world)."""
import errno
import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from starlette.testclient import TestClient

from boxscan import growth_list
from boxscan.box import profiles
from boxscan.box.box import BoxStore
from boxscan.gamedata import reference
from boxscan.server import growth_runs
from boxscan.server.app import create_app
from boxscan.server.growth_runs import Elsewhere, GrowthRuns, Wish
from boxscan.server.presence import Presence
from test_growth_list import NOTHING, SOON, make, told, world

ABOUT = {"box": 20, "near": 2, "far": 1, "unknown": [], "dates": {}}


def until(condition, seconds=30) -> bool:
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            return False
        time.sleep(0.005)
    return True


class RunsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.entries, cls.bosses = world(4, 20, 20)
        cls.expected = told(json.loads(json.dumps(make(cls.data, cls.entries, cls.bosses))))
        assert len(cls.expected) == 3

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.runs = GrowthRuns()
        self.addCleanup(lambda: self.runs.stop(wait=True))

    def wish(self, folder=None, **settings):
        return Wish(folder or self.folder, self.data, self.entries, NOTHING, self.bosses,
                    growth_list.check_settings(settings), ABOUT)

    def finish(self, runs=None):
        self.assertTrue(until(lambda: not (runs or self.runs).running))

    def list(self, runs=None, goal="soon"):
        return (runs or self.runs).kept(self.folder)["lists"].get(goal)

    def test_what_is_kept_is_what_the_calculation_finds(self):
        began = mock.Mock()
        self.runs.began = began
        self.runs.start(self.wish())
        began.assert_called_once_with()
        self.assertEqual(self.runs.progress(self.folder)["goal"], "soon")
        self.assertIsNone(self.runs.progress(self.folder / "other"))
        self.finish()
        found = self.list()
        self.assertEqual(told(found["state"]), self.expected)
        self.assertTrue(found["state"]["done"])
        self.assertEqual((found["usable"], found["box"], found["settings"]), (20, 20, SOON))
        self.assertIsNone(self.runs.said(self.folder))
        self.assertEqual(GrowthRuns().kept(self.folder), self.runs.kept(self.folder))  # so it is in the file

    def test_stopped_after_an_item_it_goes_on_there_also_after_a_new_start_of_the_app(self):
        self.runs.busy = lambda: self.list() is not None  # it has to wait as soon as it has kept an item
        self.runs.start(self.wish())
        self.assertTrue(until(lambda: self.runs.running and self.runs.progress(self.folder)["held"]))
        asked = time.monotonic()
        self.runs.stop(self.folder, wait=True)
        self.assertLess(time.monotonic() - asked, 2)
        self.assertFalse(self.runs.running)
        self.assertEqual(told(self.list()["state"]), self.expected[:1])
        self.assertFalse(self.list()["state"]["done"])

        later, played = GrowthRuns(), []
        play = growth_list.play
        with mock.patch.object(growth_list, "play", lambda *args: played.append(args) or play(*args)):
            self.assertTrue(later.goes_on(self.wish()))
            later.start(self.wish())
            self.assertTrue(later.progress(self.folder)["shown"])
            self.finish(later)
        self.assertEqual(told(self.list(later)["state"]), self.expected)
        # The parties of the box as it is were kept: what is calculated has somebody grown.
        self.assertTrue(all(any(entry not in self.entries for entry in args[1]) for args in played))

    def test_the_list_before_stays_until_the_new_one_has_an_item(self):
        self.runs.start(self.wish())
        self.finish()
        before = self.list()
        self.runs.busy = lambda: True
        self.runs.start(self.wish(cap=30))
        self.assertFalse(self.runs.progress(self.folder)["shown"])
        self.runs.stop(wait=True)
        self.assertEqual(self.list(), before)
        self.assertFalse(self.runs.goes_on(self.wish(cap=30)))
        self.runs.busy = lambda: False
        self.runs.start(self.wish(cap=30))
        self.finish()
        self.assertEqual(self.list()["settings"]["cap"], 30)
        self.runs.start(self.wish(goal="lasting"))  # each goal has its own
        self.finish()
        self.assertEqual((self.list()["settings"]["cap"], self.list(goal="lasting")["settings"]["cap"]), (30, 40))

    def test_the_parties_of_the_box_serve_the_next_list(self):
        self.runs.start(self.wish())
        self.finish()
        with mock.patch.object(growth_list, "play", wraps=growth_list.play) as play:
            self.runs.start(self.wish(keep=50_000))
            self.finish()
        self.assertTrue(self.list()["state"]["done"])
        self.assertFalse(any(call.args[1] == self.entries for call in play.call_args_list))

    def test_begun_anew_it_is_the_same(self):
        self.runs.start(self.wish())
        self.finish()
        self.runs.start(self.wish(), anew=True)
        self.assertFalse(self.runs.progress(self.folder)["shown"])
        self.finish()
        self.assertEqual(told(self.list()["state"]), self.expected)

    def test_it_waits_for_what_the_user_does(self):
        for name, value in (("busy", lambda: True), ("there", lambda: False)):
            with self.subTest(name):
                runs = GrowthRuns(**{name: value})
                runs.start(self.wish())
                self.assertTrue(until(lambda: runs.progress(self.folder)["held"]))
                before = runs.progress(self.folder)
                time.sleep(0.3)
                self.assertEqual(runs.progress(self.folder), before)
                setattr(runs, name, getattr(GrowthRuns(), name))
                self.finish(runs)
                self.assertEqual(told(self.list(runs)["state"]), self.expected)
                (self.folder / growth_runs.FILE).unlink()

    def test_a_page_goes_first_but_not_for_ever(self):
        with mock.patch.object(growth_runs, "PASS_LIMIT_SECONDS", 0.4):
            answering = threading.Event()
            answering.set()
            runs = GrowthRuns(answering=answering.is_set)
            asked = time.monotonic()
            runs.start(self.wish())
            time.sleep(0.2)
            self.assertEqual(runs.progress(self.folder)["done"], 0)
            self.finish(runs)  # it goes on beside a request that takes this long, without waiting at every step
            self.assertGreater(time.monotonic() - asked, 0.4)
        self.assertEqual(told(self.list(runs)["state"]), self.expected)

    def test_one_at_a_time(self):
        self.runs.busy = lambda: True
        self.runs.start(self.wish())
        self.runs.start(self.wish())  # pressed twice
        with TemporaryDirectory() as other:
            with self.assertRaises(Elsewhere):
                self.runs.start(self.wish(Path(other)))
            self.runs.stop(Path(other), wait=True)
        self.assertTrue(self.runs.running)

    def test_what_went_wrong_is_said_and_the_next_press_tries_again(self):
        for error, text in ((growth_list.NotEnough("박스가 작습니다."), "박스가 작습니다."),
                            (RuntimeError("!"), growth_runs.BROKEN),
                            (OSError(errno.ENOSPC, "full"), growth_runs.FULL)):
            with self.subTest(text), mock.patch.object(growth_list.Maker, "make", side_effect=error), \
                    mock.patch.object(growth_runs.traceback, "print_exc"):
                self.runs.start(self.wish())
                self.finish()
                self.assertEqual(self.runs.said(self.folder), text)
        self.runs.start(self.wish())
        self.assertIsNone(self.runs.said(self.folder))

    def test_a_file_that_cannot_be_used_is_as_none(self):
        file = self.folder / growth_runs.FILE
        nothing = GrowthRuns().kept(self.folder)
        self.assertEqual((nothing["settings"], nothing["lists"]), (SOON, {}))
        for text in ("", "[]", '{"settings": {"goal": "?"}}', '{"settings": {}}'):
            file.write_text(text, encoding="utf-8")
            self.assertEqual(GrowthRuns().kept(self.folder), nothing, text)
        self.runs.set_settings(self.folder, growth_list.check_settings({"cap": 35}))
        with mock.patch.object(growth_list, "VERSION", growth_list.VERSION + 1):  # a newer app
            kept = GrowthRuns().kept(self.folder)
        self.assertEqual((kept["settings"]["cap"], kept["lists"]), (35, {}))

    def test_a_profile_that_is_taken_away_gets_no_file_any_more(self):
        self.runs.busy = lambda: True
        self.runs.start(self.wish())
        self.runs.forget(self.folder)
        self.assertFalse(self.runs.running)
        (self.folder / growth_runs.FILE).unlink(missing_ok=True)
        time.sleep(0.2)
        self.assertEqual(list(self.folder.iterdir()), [])


class RoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.entries, cls.bosses = world(4, 20, 20)

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # As the app has it: on a Mac the temporary folder has two names, and the kept lists go by the folder's.
        self.root = Path(temporary.name).resolve() / "data"
        self.box = BoxStore(self.root)
        self.dates, self.unknown = {next(iter(self.bosses)): "1/6~1/12"}, []
        for target, name, value in ((reference, "load_or_none", lambda root: self.data),
                                    (growth_list, "bosses_for", lambda *_: (self.bosses, self.dates, self.unknown))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.open()

    def open(self, **more):
        self.app = create_app(self.root, **more)
        self.runs = self.app.state.growth_runs
        self.client = TestClient(self.app, base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.addCleanup(lambda: self.runs.stop(wait=True))

    def fill(self):
        self.ids = [self.box.add({key: value for key, value in entry.items() if key not in ("id", "code")})["id"]
                    for entry in self.entries]

    def look(self):
        answer = self.client.get("/api/growth/list")
        self.assertEqual(answer.status_code, 200)
        return answer.json()

    def press(self, path, status=200, **body):
        answer = self.client.post(f"/api/growth/list/{path}", json=body)
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()

    def finish(self):
        self.assertTrue(until(lambda: self.look()["progress"] is None))
        return self.look()

    def test_before_the_first_list(self):
        view = self.look()
        self.assertEqual((view["settings"], view["list"], view["progress"], view["said"]), (SOON, None, None, None))
        self.assertTrue(view["empty"])
        self.assertEqual([(row["key"], row["value"], row["assumed"]) for row in view["resources"]],
                         [("stardust", None, 100_000), ("rare_candy", None, 10), ("fast_tm", None, 10),
                          ("charged_tm", None, 10)])
        self.press("start")
        self.assertIn("계산할 수 있는 포켓몬이 없습니다", self.finish()["said"])
        self.client.patch("/api/items", json={"stardust": 70_000})
        self.assertEqual(self.look()["resources"][0]["value"], 70_000)

    def test_a_list_from_the_press_to_the_end(self):
        self.fill()
        goals = {"goals": [{"title": "하나", "steps": [{"pokemon_id": self.ids[0], "level": 50}]}]}
        self.client.put("/api/growth", json=goals)
        with mock.patch.object(self.app.state.warmer, "nudge") as nudge:
            begun = self.press("start")
            self.assertEqual((begun["progress"]["goal"], begun["list"], begun["empty"]), ("soon", None, False))
            self.assertTrue(self.app.state.warmer.busy())  # what is calculated ahead waits meanwhile
            view = self.finish()
            nudge.assert_not_called()
        self.assertFalse(self.app.state.warmer.busy())
        found = view["list"]
        self.assertEqual((found["done"], found["changed"], found["box"], found["usable"], found["near"], found["far"]),
                         (True, [], 20, 20, 2, 1))
        self.assertGreaterEqual(len(found["items"]), 3)
        for item in found["items"]:
            self.assertEqual(set(item), {"id", "state", "group", "label", "look", "steps", "bill", "alike", "reason",
                                         "places"})
            self.assertIn(item["id"], self.ids)
            self.assertEqual(item["state"], "open")
            self.assertTrue(item["steps"] and item["bill"] and item["reason"])
        named = {place["name"]: place["dates"] for item in found["items"] for place in item["places"]}
        self.assertEqual({name: when for name, when in named.items() if when}, {"가상몬21": "1/6~1/12"})
        families = {row["family"] for item in found["items"] for row in item["bill"] if "family" in row}
        self.assertEqual({row["family"] for row in found["candies"]}, families)
        self.assertEqual([goal["title"] for goal in self.client.get("/api/growth").json()["plan"]["goals"]], ["하나"])

        self.open()  # the next day
        self.assertEqual(self.look(), view)

    def test_stopped_and_gone_on_with(self):
        self.fill()
        self.runs.busy = lambda: bool(self.runs.kept(self.root)["lists"])
        self.press("start")
        self.assertTrue(until(lambda: self.look()["progress"]["held"]))
        self.assertEqual(self.client.put("/api/growth/list/settings", json={"cap": 35}).status_code, 409)
        first = self.press("stop")
        self.assertEqual((first["progress"], len(first["list"]["items"]), first["list"]["done"]), (None, 1, False))
        self.open()
        self.press("start")
        found = self.finish()["list"]
        self.assertTrue(found["done"])
        self.assertEqual(found["items"][0], first["list"]["items"][0])
        self.assertEqual(self.press("stop")["list"], found)  # nothing to stop

    def test_one_is_left_out_and_taken_back(self):
        self.fill()
        self.press("start")
        before = self.finish()["list"]
        out = before["items"][1]
        self.press("leave-out", id=out["id"], at=1)
        after = self.finish()["list"]
        self.assertEqual(after["items"][0], before["items"][0])
        self.assertNotIn(out["id"], [item["id"] for item in after["items"]])
        self.assertEqual(after["left_out"], [{"id": out["id"], "label": out["label"], "steps": []}])
        back = self.press("leave-out", id=out["id"], out=False)
        self.assertIsNone(back["progress"])  # it is all there still
        self.assertEqual((back["list"]["items"], back["list"]["left_out"]), (before["items"], []))
        self.press("leave-out", 404, id="nobody", at=1)
        self.press("leave-out", 404, id=out["id"], at=0)
        self.press("leave-out", 404, id=out["id"])
        self.press("leave-out", 404, id=out["id"], out=False)
        self.assertEqual(self.look()["list"], back["list"])

        state = self.runs.kept(self.root)["lists"]["soon"]["state"]
        later = {"id": out["id"], "label": "하나", "group": "now", "at": 2, "rest": None, "steps": ["레벨 30 → 40"],
                 "upto": state["items"][1]["plan"]}  # an earlier item of it stays in the list
        for notes, steps in (([later], ["레벨 30 → 40"]), ([later, {**later, "at": 1, "upto": None}], [])):
            self.runs.set_state(self.root, "soon", {**state, "left_out": notes})
            self.assertEqual(self.look()["list"]["left_out"], [{"id": out["id"], "label": "하나", "steps": steps}])

    def test_who_was_left_out_stays_out_until_taken_back(self):
        self.fill()
        self.press("start")
        out = self.finish()["list"]["items"][0]
        self.press("leave-out", id=out["id"], at=0)
        self.finish()
        self.client.patch("/api/items", json={"stardust": 90_000})
        self.press("start")
        view = self.finish()["list"]
        self.assertEqual((view["changed"], view["left_out"]),
                         ([], [{"id": out["id"], "label": out["label"], "steps": []}]))
        self.assertNotIn(out["id"], [item["id"] for item in view["items"]])
        self.assertIsNotNone(self.press("leave-out", id=out["id"], out=False)["progress"])  # it is looked for again
        view = self.finish()["list"]
        self.assertEqual(view["left_out"], [])
        self.assertIn(out["id"], [item["id"] for item in view["items"]])

    def test_one_is_left_out_while_the_list_is_being_made(self):
        self.fill()
        self.runs.busy = lambda: bool(self.runs.kept(self.root)["lists"]) and not self.runs.kept(
            self.root)["lists"]["soon"]["state"]["left_out"]
        self.press("start")
        self.assertTrue(until(lambda: self.look()["progress"]["held"]))
        out = self.look()["list"]["items"][0]
        self.press("leave-out", 404, id=out["id"], at=1)
        self.assertIsNotNone(self.look()["progress"])  # a press that is refused does not stop the list
        self.assertIsNotNone(self.press("leave-out", id=out["id"], at=0)["progress"])
        found = self.finish()["list"]
        self.assertTrue(found["done"])
        self.assertNotIn(out["id"], [item["id"] for item in found["items"]])

    def test_what_has_changed_since_is_named(self):
        self.fill()
        self.press("start")
        found = self.finish()["list"]
        first = found["items"][0]
        entry = self.box.get(first["id"])
        self.box.edit(entry["id"], {**entry, "nickname": "이름", "cp": 77}, entry["revision"])
        self.assertEqual(self.look()["list"]["changed"], [])  # that is nothing to the list
        self.client.patch(f"/api/candies/{found['candies'][0]['family'] if found['candies'] else '가상몬1'}",
                          json={"candy": 7})
        self.assertEqual(self.look()["list"]["changed"], ["resources"])
        self.client.put("/api/growth/list/settings", json={**SOON, "keep": 50_000})
        self.bosses = dict(list(self.bosses.items())[:2])
        entry = self.box.get(first["id"])
        self.box.edit(entry["id"], {**entry, "level": {"value": 39.5}}, entry["revision"])
        view = self.look()
        self.assertEqual(view["list"]["changed"], ["box", "resources", "settings", "bosses"])
        self.assertEqual(view["list"]["items"], self.look()["list"]["items"])
        self.press("leave-out", 409, id=first["id"], at=0)
        self.press("start")
        self.assertEqual(self.finish()["list"]["changed"], [])

    def test_what_the_user_has_done_is_marked(self):
        self.fill()
        self.press("start")
        self.finish()
        items = self.runs.kept(self.root)["lists"]["soon"]["state"]["items"]
        plan = next(item["plan"] for item in items if item["plan"]["species"] == self.box.get(
            item["plan"]["who"])["species"])
        entry = self.box.get(plan["who"])
        moves = {"fast": {"name": "x", "move_id": plan["fast"]},
                 "charged": [{"name": "y", "move_id": move} for move in plan["charged"]]}
        self.box.edit(entry["id"], {**entry, "level": {"value": plan["level"]}, "moves": moves}, entry["revision"])
        states = {item["id"]: item["state"] for item in self.look()["list"]["items"]}
        self.assertEqual(states[plan["who"]], "done")
        gone = next(who for who, state in states.items() if state == "open")
        self.box.delete(gone, self.box.get(gone)["revision"])
        self.assertEqual({item["id"]: item["state"] for item in self.look()["list"]["items"]}[gone], "missing")

    def test_settings_are_checked_and_kept(self):
        put = lambda **settings: self.client.put("/api/growth/list/settings", json=settings)
        self.assertEqual(put(goal="lasting", cap=35, keep=200_000).json()["settings"],
                         {"goal": "lasting", "cap": 35, "keep": 200_000})
        self.assertEqual(put(cap=50).status_code, 422)
        self.open()
        self.assertEqual(self.look()["settings"], {"goal": "lasting", "cap": 35, "keep": 200_000})

    def test_without_game_data_the_page_says_so(self):
        self.fill()
        with mock.patch.object(reference, "load_or_none", lambda root: None):
            view = self.look()
            self.assertIn("기준 데이터가 없습니다", view["blocked"])
            self.press("start", 409)
        self.assertIsNone(self.look()["blocked"])

    def test_each_profile_has_its_own(self):
        one, other = profiles.create(self.root, "하나")["id"], profiles.create(self.root, "둘")["id"]
        self.box = BoxStore(self.root / "profiles" / one)
        self.fill()
        self.runs.busy = lambda: True
        self.assertIsNotNone(self.client.post(f"/p/{one}/api/growth/list/start", json={}).json()["progress"])
        self.assertIsNone(self.client.get(f"/p/{other}/api/growth/list").json()["progress"])
        refused = self.client.post(f"/p/{other}/api/growth/list/start", json={})
        self.assertEqual(refused.status_code, 409)
        self.assertIn("다른 프로필", refused.json()["detail"])
        self.client.post(f"/p/{one}/api/growth/list/stop")
        self.box = BoxStore(self.root / "profiles" / other)
        self.fill()
        self.runs.busy = lambda: False
        self.client.post(f"/p/{other}/api/growth/list/start", json={})
        self.assertTrue(until(lambda: not self.runs.running))
        done = self.client.get(f"/p/{other}/api/growth/list").json()
        self.runs.busy = lambda: True
        self.client.post(f"/p/{one}/api/growth/list/start", json={})
        refused = self.client.post(f"/p/{other}/api/growth/list/leave-out",
                                   json={"id": done["list"]["items"][0]["id"], "at": 0})
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(self.client.get(f"/p/{other}/api/growth/list").json(), done)  # nothing is cut off
        self.client.delete("/api/profiles/unknown")
        self.assertTrue(self.runs.running)
        self.assertEqual(self.client.delete(f"/api/profiles/{one}").status_code, 200)
        self.assertFalse(self.runs.running)
        self.assertEqual({path.name for path in (self.root / "profiles").iterdir()}, {other, ".removed"})

    def test_the_server_ends_a_list_when_it_stops(self):
        self.fill()
        with TestClient(self.app, base_url="http://localhost") as client:
            self.runs.busy = lambda: True
            client.post("/api/growth/list/start", json={})
            self.assertTrue(self.runs.running)
        self.assertFalse(self.runs.running)

    def test_on_a_phone_it_waits_until_somebody_looks(self):
        presence = Presence()
        self.open(presence=presence)
        self.fill()
        presence.tell(shown=False, scanning=False)
        self.press("start")
        self.assertTrue(until(lambda: self.look()["progress"]["held"]))
        presence.tell(shown=True, scanning=True)
        time.sleep(0.2)
        self.assertTrue(self.look()["progress"]["held"])  # the game is being played
        presence.tell(shown=True, scanning=False)
        self.assertTrue(self.finish()["list"]["done"])


if __name__ == "__main__":
    unittest.main()
