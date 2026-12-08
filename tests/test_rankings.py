import unittest

from boxscan import rankings
from boxscan.reference import BaseStats, Reference

MOVES = {
    "SPARK_FAST": {"type": "ELECTRIC", "power": 6, "energy": 9, "duration_ms": 700, "damage_start_ms": 300},
    "TACKLE_FAST": {"type": "NORMAL", "power": 5, "energy": 5, "duration_ms": 500, "damage_start_ms": 300},
    "BOLT": {"type": "ELECTRIC", "power": 90, "energy": -50, "duration_ms": 2500, "damage_start_ms": 1800},
    "BIG_BOLT": {"type": "ELECTRIC", "power": 140, "energy": -100, "duration_ms": 3000, "damage_start_ms": 2000},
}
NAMES = {"SPARK_FAST": "스파크", "TACKLE_FAST": "몸통박치기", "BOLT": "10만볼트", "BIG_BOLT": "번개"}


def reference() -> Reference:
    chart = {a: {d: 1.0 for d in rankings.TYPES} for a in rankings.TYPES}
    chart["GROUND"]["ELECTRIC"] = 1.6
    chart["ELECTRIC"]["GROUND"] = 0.39
    stats = {1: [BaseStats(1, "Volt", "Normal", 250, 150, 180)],
             2: [BaseStats(2, "Soft", "Normal", 150, 150, 180)],
             3: [BaseStats(3, "Wall", "Normal", 120, 250, 300)]}
    learnsets = {"1|Normal": {"fast": ["SPARK_FAST"], "charged": ["BOLT"], "elite_charged": ["BIG_BOLT"], "shadow": True},
                 "2|Normal": {"fast": ["TACKLE_FAST"], "charged": ["BOLT"]},
                 "3|Normal": {"fast": ["TACKLE_FAST"], "charged": ["BOLT"]}}
    return Reference(
        "t", "", stats, {40.0: 0.7903}, {"전기몬": 1, "약한몬": 2, "벽몬": 3}, move_names=NAMES, learnsets=learnsets,
        types={"1|Normal": ["ELECTRIC"], "2|Normal": ["NORMAL"], "3|Normal": ["GROUND"]}, move_stats=MOVES,
        type_chart=chart, battle={"sameTypeAttackBonusMultiplier": 1.2},
        max_moves={"VN_BM_ELEC": {"type": "ELECTRIC", "kind": "attack", "name": "다이썬더"},
                   "VN_BM_NORM": {"type": "NORMAL", "kind": "attack", "name": "다이어택"},
                   "VN_BM_GMAX_VOLT": {"type": "ELECTRIC", "kind": "gmax", "name": None}},
        max_move_by_type={"ELECTRIC": "VN_BM_ELEC", "NORMAL": "VN_BM_NORM"},
        species_max_moves={"1|*": "VN_BM_GMAX_VOLT"})


class RankingTests(unittest.TestCase):
    def test_raid_attackers_by_move_type(self):
        lists = rankings.raid_attackers(reference())
        labels = [i["label"] for i in sorted(lists["ELECTRIC"], key=lambda i: -i["score"])]
        # shadow first (attack ×1.2), then the regular, then a non-electric Pokémon with an electric move
        self.assertEqual(labels, ["그림자 전기몬", "전기몬", "약한몬", "벽몬"])
        best = max(lists["ELECTRIC"], key=lambda i: i["score"])
        self.assertEqual(best["fast"], "스파크")
        self.assertIn(best["charged"], ("10만볼트", "번개"))
        if best["charged"] == "번개":
            self.assertEqual(best["elite"], ["번개"])
        self.assertEqual(lists["GROUND"], [])  # nobody has a ground move

    def test_max_lists_only_known_dynamax(self):
        data = reference()
        known = rankings.known_dynamax(data, [("약한몬", None, "dynamax"), ("모르는몬", None, "dynamax")])
        self.assertEqual(known, {(1, "Normal"): {"gigantamax"}, (2, "Normal"): {"dynamax"}})
        attackers, tanks = rankings.max_lists(data, known)
        gmax = attackers["ELECTRIC"][0]
        self.assertEqual((gmax["label"], gmax["charged"], gmax["state"]), ("거다이맥스 전기몬", "거다이맥스 기술", "gigantamax"))
        self.assertEqual([i["label"] for i in attackers["NORMAL"]], ["다이맥스 약한몬"])
        self.assertNotIn("벽몬", str(tanks))  # not known as Dynamax

    def test_tank_score_follows_effectiveness(self):
        data = reference()
        _, tanks = rankings.max_lists(data, {(3, "Normal"): {"dynamax"}})
        weak, resisted = tanks["GROUND"], tanks["ELECTRIC"]
        self.assertEqual(weak[0]["effective"], 1.0)
        self.assertEqual(resisted[0]["effective"], 0.39)
        self.assertGreater(resisted[0]["score"], weak[0]["score"])

    def test_limit_one_line_per_label_and_box_marks(self):
        items = [{"label": f"몬{i % 40}", "score": i} for i in range(80)]
        top = rankings._top(items)
        self.assertEqual(len(top), rankings.LIMIT)
        self.assertEqual(len({i["label"] for i in top}), rankings.LIMIT)
        lists = rankings.compute(reference(), {(1, "Normal"): {"gigantamax"}})
        entries = [{"species": "전기몬", "code": 7, "level": {"value": 30.0}, "shadow": True},
                   {"species": "전기몬", "code": 8, "level": {"value": 40.0}, "form": "Normal"},
                   {"species": "전기몬", "code": 9, "level": {"value": 35.0}, "max_state": "gigantamax"}]
        marked = rankings.with_box(lists, entries)
        by_label = {i["label"]: i["owned"] for i in marked["raid"]["ELECTRIC"]}
        self.assertEqual([o["code"] for o in by_label["그림자 전기몬"]], [7])
        self.assertEqual([o["code"] for o in by_label["전기몬"]], [8, 9])  # any non-shadow one, highest level first
        self.assertEqual([o["code"] for o in marked["max"]["ELECTRIC"][0]["owned"]], [9])

    def test_earlier_stage_in_the_box(self):
        data = reference()
        data.korean_names = {**data.korean_names, "아기전기몬": 4, "다른몬": 5}
        data.families = {4: 4, 1: 4}
        data.evolves = {4: ["Normal"]}
        lists = rankings.compute(data, {(1, "Normal"): {"dynamax"}})
        entries = [{"species": "아기전기몬", "code": 1, "level": {"value": 20.0}, "iv": {"attack": 15, "defense": 15, "stamina": 14}},
                   {"species": "아기전기몬", "code": 2, "level": {"value": 30.0}, "iv": {"attack": 10, "defense": 10, "stamina": 10}},
                   {"species": "아기전기몬", "code": 3, "level": {"value": 15.0}, "shadow": True},
                   {"species": "아기전기몬", "code": 4, "level": {"value": 15.0}, "max_state": "dynamax"},
                   {"species": "다른몬", "code": 5, "level": {"value": 40.0}}]
        marked = rankings.with_box(lists, entries, data)
        by_label = {i["label"]: i["evolve"] for i in marked["raid"]["ELECTRIC"]}
        self.assertEqual([o["code"] for o in by_label["전기몬"]], [1, 2, 4])  # best IV first (no IV last); no shadow, no other family
        self.assertEqual([o["code"] for o in by_label["그림자 전기몬"]], [3])
        self.assertEqual([o["code"] for o in marked["max"]["ELECTRIC"][0]["evolve"]], [4])  # same Dynamax state
        self.assertEqual(rankings.with_box(lists, entries)["raid"]["ELECTRIC"][0]["evolve"], [])  # no game data


if __name__ == "__main__":
    unittest.main()
