import unittest

from boxscan.battle import rankings
from boxscan.gamedata.reference import BaseStats, Reference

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
        # shadow first (attack ×1.2), then the regular; 약한몬·벽몬 have an electric charged move but a
        # normal fast move, and a type list counts only movesets with both moves of the type
        self.assertEqual(labels, ["그림자 전기몬", "전기몬"])
        best = max(lists["ELECTRIC"], key=lambda i: i["score"])
        self.assertEqual(best["fast"], "스파크")
        self.assertIn(best["charged"], ("10만볼트", "번개"))
        if best["charged"] == "번개":
            self.assertEqual(best["elite"], ["번개"])
        self.assertEqual(lists["GROUND"], [])  # nobody has a ground move

    def test_every_list_counts_a_moveset_with_one_move_of_the_type(self):
        lists = rankings.raid_attackers(reference(), mixed=True)
        by_label = {i["label"]: i for i in lists["ELECTRIC"]}
        # 약한몬·벽몬: normal fast attack, electric charged attack; the other move is named with its type
        self.assertEqual(set(by_label), {"그림자 전기몬", "전기몬", "약한몬", "벽몬"})
        self.assertEqual((by_label["약한몬"]["fast_type"], by_label["약한몬"]["charged_type"]), ("노말", None))
        self.assertEqual((by_label["전기몬"]["fast_type"], by_label["전기몬"]["charged_type"]), (None, None))
        pure = {i["label"]: i for i in rankings.raid_attackers(reference())["ELECTRIC"]}
        self.assertEqual(by_label["전기몬"]["score"], pure["전기몬"]["score"])  # its best moveset is all electric
        # the normal list: a normal fast attack with an electric charged attack counts there too
        self.assertIn("약한몬", [i["label"] for i in lists["NORMAL"]])
        self.assertEqual(rankings.raid_attackers(reference())["NORMAL"], [])
        computed = rankings.compute(reference(), {})
        self.assertEqual([i["label"] for i in computed["raid_all"]["ELECTRIC"]][:2], ["그림자 전기몬", "전기몬"])
        marked = rankings.with_box(computed, [{"species": "약한몬", "code": 3, "shadow": True},
                                              {"species": "약한몬", "code": 4}])
        weak = next(i for i in marked["raid_all"]["ELECTRIC"] if i["label"] == "약한몬")
        self.assertEqual([o["code"] for o in weak["owned"]], [4])  # a raid list: shadow ones only on shadow lines

    def test_mega_line_gets_its_plus_move(self):
        data = reference()
        data.temp_stats = {1: {"MEGA": BaseStats(1, "Volt", "Normal", 300, 170, 180)}}
        data.temp_boosts = {"same_type": 1.3, "different_type": 1.1, "special_move": [1.0, 1.0, 1.1, 1.2, 1.3],
                            "types": {}}
        without = {i["temp"]: i for i in rankings.raid_attackers(data)["ELECTRIC"] if not i["shadow"]}
        data.move_stats = {**MOVES, "VM_BOLT_PLUS": {"type": "ELECTRIC", "power": 200, "energy": -100,
                                                      "duration_ms": 3000, "damage_start_ms": 2000}}
        data.mega_moves = {1: {"MEGA": {"move_id": "VM_BOLT_PLUS", "base_move": "BOLT", "name": "10만볼트+",
                                        "power": 200.0}}}
        lines = {i["temp"]: i for i in rankings.raid_attackers(data)["ELECTRIC"] if not i["shadow"]}
        # the "+" attack is the mega's own: the mega line uses it, the regular line cannot
        self.assertEqual((lines["MEGA"]["charged"], lines["MEGA"]["elite"]), ("10만볼트+", []))
        self.assertGreater(lines["MEGA"]["score"], without["MEGA"]["score"])
        self.assertNotEqual(lines[None]["charged"], "10만볼트+")
        self.assertEqual(lines[None]["score"], without[None]["score"])

    def test_random_type_move_and_unreleased_forms_are_left_out(self):
        data = reference()
        data.move_stats = {**MOVES, "HIDDEN_POWER_FAST": {**MOVES["SPARK_FAST"], "power": 15}}
        data.learnsets["2|Normal"] = {"fast": ["HIDDEN_POWER_FAST"], "charged": ["BOLT"], "shadow": True}
        # 잠재파워's type differs per Pokémon: 약한몬 is not an electric attacker with it
        self.assertNotIn("약한몬", [i["label"] for i in rankings.raid_attackers(data)["ELECTRIC"]])

        class Available:
            version = "v"

            def released(self, dex, form=None, temp=None, shadow=False):
                return dex == 1 and not shadow

        labels = [i["label"] for i in rankings.raid_attackers(reference(), available=Available())["ELECTRIC"]]
        self.assertEqual(labels, ["전기몬"])  # the Shadow form is not out
        attackers, _ = rankings.max_lists(reference(), {(1, "Normal"): {"dynamax"}, (2, "Normal"): {"dynamax"}},
                                          Available())
        self.assertEqual([i["label"] for i in attackers["ELECTRIC"]], ["다이맥스 전기몬"])
        self.assertEqual(attackers["NORMAL"], [])  # 약한몬 is not out

    def test_shared_stat_form_with_a_fusion_move(self):
        data = reference()
        data.move_stats = {**MOVES, "FUSION_BOLT": {**MOVES["BIG_BOLT"], "power": 160}}
        data.move_names = {**NAMES, "FUSION_BOLT": "합체번개"}
        data.move_forms = {"1|Fused": "Normal"}  # same stats and types as Normal, its own moves
        data.learnsets["1|Fused"] = {"fast": ["SPARK_FAST"], "charged": ["BOLT"]}
        data.form_changes = {1: [{"target": "Fused", "existing_moves": ["BIG_BOLT"],
                                  "replacement_moves": ["FUSION_BOLT"]}]}
        learnset = rankings._learnset(data, 1, "Fused")
        self.assertEqual(learnset["elite_charged"], ["FUSION_BOLT"])  # replaces an Elite TM move
        data.form_changes[1][0]["existing_moves"] = []
        self.assertEqual(rankings._learnset(data, 1, "Fused")["charged"], ["BOLT", "FUSION_BOLT"])
        fused = [i for i in rankings.raid_attackers(data)["ELECTRIC"] if i["form"] == "Fused"]
        self.assertEqual([(i["charged"], i["elite"]) for i in fused], [("합체번개", [])])

    def test_shared_stat_forms_with_other_moves_are_kept(self):
        from boxscan.gamedata.reference import _move_forms
        stats = {646: [BaseStats(646, "Kyurem", "Normal", 246, 170, 245),
                       BaseStats(646, "Kyurem", "Black", 310, 183, 245)]}
        lines = {"646|Normal": (246, 170, 245), "646|Black": (310, 183, 245), "646|White": (310, 183, 245),
                 "646|Costume": (246, 170, 245)}
        learnsets = {"646|Black": {"fast": {"DRAGON_TAIL_FAST"}, "charged": {"FREEZE_SHOCK"}},
                     "646|White": {"fast": {"DRAGON_TAIL_FAST"}, "charged": {"ICE_BURN"}},
                     "646|Normal": {"fast": {"DRAGON_BREATH_FAST"}, "charged": {"BLIZZARD"}},
                     "646|Costume": {"fast": {"DRAGON_BREATH_FAST"}, "charged": {"BLIZZARD"}}}
        self.assertEqual(_move_forms(stats, lines, learnsets, {}), {"646|White": "Black"})
        self.assertEqual(_move_forms(stats, lines, learnsets, {"646|White": "Black"}), {})  # listed by type already

    def test_gmax_move_of_a_species_given_only_to_its_forms(self):
        data = reference()
        data.max_moves = {**data.max_moves, "VN_BM_GMAX_PUNK": {"type": "POISON", "kind": "gmax", "name": None}}
        data.species_max_moves = {"5|Amped": "VN_BM_GMAX_PUNK", "5|Low_Key": "VN_BM_GMAX_PUNK"}
        self.assertEqual(rankings._gmax_move(data, 5, "Normal"), "VN_BM_GMAX_PUNK")
        self.assertEqual(rankings._gmax_move(data, 5, "Amped"), "VN_BM_GMAX_PUNK")
        data.species_max_moves["5|Low_Key"] = "VN_BM_GMAX_VOLT"
        self.assertIsNone(rankings._gmax_move(data, 5, "Normal"))  # two different moves: unknown

    def test_max_lists_only_known_dynamax(self):
        data = reference()
        known = rankings.known_dynamax(data, [("약한몬", None, "dynamax"), ("모르는몬", None, "dynamax")])
        self.assertEqual(known, {(1, "Normal"): {"gigantamax"}, (2, "Normal"): {"dynamax"}})
        attackers, tanks = rankings.max_lists(data, known)
        gmax = attackers["ELECTRIC"][0]
        self.assertEqual((gmax["label"], gmax["charged"], gmax["state"]), ("거다이맥스 전기몬", "거다이맥스 기술", "gigantamax"))
        self.assertEqual([i["label"] for i in attackers["NORMAL"]], ["다이맥스 약한몬"])
        self.assertNotIn("벽몬", str(tanks))  # not known as Dynamax

    def test_forms_with_their_own_max_move_without_dynamax(self):
        data = reference()
        data.max_moves = {**data.max_moves, "VN_BM_062": {"type": "ELECTRIC", "kind": "attack", "name": "전용포",
                                                          "vfx": "max_dynamax_cannon"}}
        data.species_max_moves = {"3|Normal": "VN_BM_062"}  # 벽몬 cannot Dynamax but fights with its own move

        class Available:
            version = "v"

            def released(self, dex, form=None, temp=None, shadow=False):
                return True

        attackers, tanks = rankings.max_lists(data, {}, Available())
        own = attackers["ELECTRIC"][0]
        self.assertEqual((own["label"], own["charged"], own["state"], own["special"]), ("벽몬", "전용포", "dynamax", True))
        attack = (120 + rankings.IV) * 0.7903
        self.assertEqual(own["score"], round(0.5 * 350 * attack / rankings.BOSS_DEFENSE * rankings.SUPER_EFFECTIVE))
        self.assertEqual([i["label"] for i in tanks["GROUND"]], ["벽몬"])
        self.assertEqual(rankings.max_lists(data, {})[0]["ELECTRIC"], [])  # no release list: only when known from a box
        listed = rankings.max_lists(data, {(3, "Normal"): {"dynamax"}})[0]["ELECTRIC"]
        self.assertEqual([i["label"] for i in listed], ["벽몬"])

    def test_tank_score_follows_effectiveness(self):
        data = reference()
        _, tanks = rankings.max_lists(data, {(3, "Normal"): {"dynamax"}})
        weak, resisted = tanks["GROUND"], tanks["ELECTRIC"]
        self.assertEqual(weak[0]["effective"], 1.0)
        self.assertEqual(resisted[0]["effective"], 0.39)
        self.assertGreater(resisted[0]["score"], weak[0]["score"])

    def test_limit_one_line_per_label_and_box_marks(self):
        items = [{"label": f"몬{i % (rankings.LIMIT + 10)}", "score": i} for i in range(rankings.LIMIT * 2 + 20)]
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
