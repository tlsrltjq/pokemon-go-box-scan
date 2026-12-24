"""육성 목표 (box/growth.py and /api/growth): goals tied to box entries, done once the box reaches them.
Synthetic entries and game data only."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from starlette.testclient import TestClient

from boxscan.box import growth
from boxscan.box.box import BoxStore
from boxscan.server.app import create_app

DATA = SimpleNamespace(
    move_names={"EMBER_FAST": "불꽃세례", "FIRE_FANG_FAST": "불꽃엄니", "OVERHEAT": "오버히트",
                "FLAMETHROWER": "화염방사"},
    move_stats={"EMBER_FAST": {}, "FIRE_FANG_FAST": {}, "OVERHEAT": {}, "FLAMETHROWER": {}},
    korean_names={"불꽃몬": 1, "큰불꽃몬": 2},
)


def entry(pokemon_id, species, code, level, fast="EMBER_FAST", charged=("FLAMETHROWER",), iv=(15, 11, 14)):
    return {"id": pokemon_id, "species": species, "code": code, "updated_at": "2026-12-14T00:00:00+00:00",
            "iv": dict(zip(("attack", "defense", "stamina"), iv)), "level": {"value": level},
            "moves": {"fast": {"move_id": fast}, "charged": [{"move_id": move} for move in charged]}}


PLAN = {"basis": "시험", "goals": [
    {"title": "불꽃몬 → 큰불꽃몬", "effect": "빨리 처치", "steps": [
        {"from_species": "불꽃몬", "code": "3", "species": "큰불꽃몬", "level": 30, "fast": "불꽃엄니",
         "charged": ["오버히트"]}]},
    {"title": "레벨만", "steps": [{"pokemon_id": "b", "level": 20}]},
]}


class GrowthRuleTests(unittest.TestCase):
    def setUp(self):
        self.box = [entry("a", "불꽃몬", "03", 20), entry("b", "불꽃몬", "04", 25, iv=(1, 2, 3))]

    def test_normalize_ties_steps_to_entries_and_resolves_moves(self):
        plan = growth.normalize(PLAN, self.box, DATA)
        first, second = plan["goals"]
        self.assertEqual(first["steps"][0]["pokemon_id"], "a")  # 불꽃몬 03 found by species and number
        by_iv = growth.normalize({"goals": [{"title": "x", "steps": [
            {"from_species": "불꽃몬", "iv": "1/2/3", "level": 30}]}]}, self.box, DATA)
        self.assertEqual(by_iv["goals"][0]["steps"][0]["pokemon_id"], "b")
        self.assertEqual((first["steps"][0]["fast"], first["steps"][0]["charged"]), ("FIRE_FANG_FAST", ["OVERHEAT"]))
        self.assertEqual(first["steps"][0]["label"], "불꽃몬 03 (Lv20, 15/11/14)")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(plan["basis"], "시험")

    def test_normalize_explains_what_is_wrong(self):
        cases = [
            ({"goals": []}, "목표는"),
            ({"goals": [{"title": "x", "steps": [{"from_species": "불꽃몬", "code": "09", "level": 30}]}]}, "불꽃몬 09"),
            ({"goals": [{"title": "x", "steps": [{"from_species": "불꽃몬", "level": 30}]}]}, "2마리"),
            ({"goals": [{"title": "x", "steps": [{"pokemon_id": "a", "fast": "오버히트"}]}]}, "노말 기술 '오버히트'"),
            ({"goals": [{"title": "x", "steps": [{"pokemon_id": "a", "level": 30.3}]}]}, "0.5 단위"),
            ({"goals": [{"title": "x", "steps": [{"pokemon_id": "a"}]}]}, "하나는"),
            ({"goals": [{"title": "x", "steps": [{"pokemon_id": "a", "species": "없는몬"}]}]}, "없는몬"),
            ({"goals": [{"steps": [{"pokemon_id": "a", "level": 30}]}]}, "제목"),
        ]
        for plan, words in cases:
            with self.subTest(words=words), self.assertRaises(ValueError) as caught:
                growth.normalize(plan, self.box, DATA)
            self.assertIn(words, str(caught.exception))

    def test_goal_is_done_once_every_condition_is_met(self):
        plan = growth.normalize(PLAN, self.box, DATA)
        first, second = growth.check(plan, self.box, DATA)["goals"]
        self.assertEqual((first["state"], second["state"]), ("open", "done"))
        self.assertEqual([(c["what"], c["now"], c["ok"]) for c in first["steps"][0]["conditions"]],
                         [("종", "불꽃몬", False), ("레벨", "20", False), ("노말 기술", "불꽃세례", False),
                          ("스페셜 기술", "화염방사", False)])
        self.assertEqual(second["done_at"], "2026-12-14T00:00:00+00:00")

        evolved = [entry("a", "큰불꽃몬", None, 30, "FIRE_FANG_FAST", ("FLAMETHROWER", "OVERHEAT")), self.box[1]]
        self.assertEqual(growth.check(plan, evolved, DATA)["goals"][0]["state"], "done")

    def test_an_evolved_pokemon_saved_as_a_new_entry_still_counts(self):
        plan = {**growth.normalize(PLAN, self.box, DATA), "updated_at": "2026-12-14T10:00:00+00:00"}
        evolved = entry("c", "큰불꽃몬", None, 30, "FIRE_FANG_FAST", ("OVERHEAT",))
        older = {**evolved, "created_at": "2026-12-01T00:00:00+00:00"}  # another Pokémon with the same IV
        goal = growth.check(plan, self.box + [older], DATA)["goals"][0]
        self.assertEqual((goal["state"], goal["steps"][0]["now"]["pokemon_id"]), ("open", "a"))
        newer = {**evolved, "created_at": "2026-12-15T00:00:00+00:00"}  # saved after the goal was set
        goal = growth.check(plan, self.box + [newer], DATA)["goals"][0]
        self.assertEqual((goal["state"], goal["steps"][0]["now"]["pokemon_id"]), ("done", "c"))

    def test_a_removed_entry_marks_the_goal(self):
        plan = growth.normalize(PLAN, self.box, DATA)
        goal = growth.check(plan, [self.box[1]], DATA)["goals"][0]
        self.assertEqual((goal["state"], goal["steps"][0]["now"]), ("missing", None))

    def test_without_takes_one_goal_off(self):
        plan = growth.normalize(PLAN, self.box, DATA)
        left = growth.without(plan, plan["goals"][0]["id"])
        self.assertEqual([goal["title"] for goal in left["goals"]], ["레벨만"])
        with self.assertRaises(KeyError):
            growth.without(plan, "없음")


class GrowthApiTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "data"
        self.client = TestClient(create_app(self.root), base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.box = BoxStore(self.root)  # the data folder's own box, used by requests without a profile
        self.mon = self.box.add({"species": "하나몬", "cp": 500, "iv": {"attack": 15, "defense": 14, "stamina": 13},
                                 "level": {"value": 20.0}})

    def test_save_check_reach_and_remove(self):
        self.assertIsNone(self.client.get("/api/growth").json()["plan"])
        self.assertEqual(self.client.get("/growth").status_code, 200)
        bad = self.client.put("/api/growth", json={"goals": [{"title": "x", "steps": [{"pokemon_id": "없음", "level": 30}]}]})
        self.assertEqual(bad.status_code, 422)
        self.assertIn("찾지 못했습니다", bad.json()["detail"])

        plan = {"goals": [{"title": "하나몬 Lv30", "steps": [{"pokemon_id": self.mon["id"], "level": 30}]},
                          {"title": "하나몬 Lv25", "steps": [{"from_species": "하나몬", "level": 25}]}]}
        saved = self.client.put("/api/growth", json=plan).json()["plan"]  # the only 하나몬 needs no number
        self.assertEqual([goal["state"] for goal in saved["goals"]], ["open", "open"])
        self.client.delete(f"/api/growth/goals/{saved['goals'][1]['id']}")
        self.assertTrue(saved["updated_at"])

        # an edit that reaches the level moves the goal to done, with nothing else to do
        self.box.edit(self.mon["id"], {**self.mon, "level": {"value": 31.0}}, self.mon["revision"])
        goal = self.client.get("/api/growth").json()["plan"]["goals"][0]
        self.assertEqual((goal["state"], goal["steps"][0]["conditions"][0]["now"]), ("done", "31"))

        self.assertEqual(self.client.delete("/api/growth/goals/없음").status_code, 404)
        self.assertIsNone(self.client.delete(f"/api/growth/goals/{goal['id']}").json()["plan"])
        self.assertIsNone(self.box.growth_plan())


if __name__ == "__main__":
    unittest.main()
