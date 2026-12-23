"""같은 종 비교 (boxscan/compare.py): the check an assistant runs before recommending whom to grow.
Synthetic entries and game data only; the case behind it is 테오키스 06 picked over the 15/15/15 04."""
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from boxscan import compare
from boxscan.gamedata.reference import BaseStats
from test_raid import entry as raid_entry
from test_raid import reference as raid_reference

BOSS = ("불꽃몬", "3", None, None, False)
UPGRADES = {"stardust": [1000] * 30 + [2000] * 20, "candy": [1] * 25 + [4] * 15, "xl": [10] * 10, "xl_from": 40.0,
            "shadow": 1.2, "purified": 0.9, "overrides": {"3": {"candy": [30] * 40}}}


def reference():
    data = raid_reference()
    data.upgrades, data.temp_boosts = UPGRADES, {"same_type": 1.3, "different_type": 1.1}
    data.korean_names = {**data.korean_names, "아기물몬": 4}
    data.stats[4] = [BaseStats(4, "Drop", "Normal", 90, 80, 90)]
    data.families, data.evolves = {1: 1, 2: 4, 3: 3, 4: 4}, {4: ["Normal"]}
    data.learnsets["2|Normal"] = {"fast": ["SPLASH_FAST", "LEAF_FAST"], "charged": ["WAVE", "BLADE", "PUNCH"],
                                  "elite_charged": ["BLAST"]}
    return data


def entry(number, species="물몬", level=20.0, **extra):
    return {**raid_entry(number, species, level=level, **extra), "code": f"{number:02d}"}


def goal(picked, level=30.0, **step):
    return {"pokemon_id": picked["id"], "species": None, "level": level, "fast": None, "charged": [], **step}


class CostTests(unittest.TestCase):
    def setUp(self):
        self.data = reference()

    def test_power_up_cost_per_half_level(self):
        cost = lambda level, to, **extra: tuple(
            compare.power_up_cost(self.data, entry(1, level=level, **extra), to).values())
        self.assertEqual(cost(20.0, 30.0), (20_000, 12 + 32, 0))  # Lv20~25 at 1 candy, Lv26~29 at 4, twice a level
        self.assertEqual(cost(20.5, 21.0), (1000, 1, 0))
        self.assertEqual(cost(30.0, 30.0), (0, 0, 0))
        self.assertEqual(cost(35.0, 30.0), (0, 0, 0))  # already above the goal
        self.assertEqual(cost(20.0, 21.0, lucky=True), (1000, 2, 0))
        self.assertEqual(cost(20.0, 21.0, shadow=True), (2400, 4, 0))  # candy rounds up per power-up
        self.assertEqual(cost(39.5, 40.5), (4000, 4, 10))  # XL from Lv40
        self.assertEqual(compare.power_up_cost(self.data, entry(1, "풀몬", 20.0), 21.0)["candy"], 60)  # own table

    def test_tm_cost_is_the_average_number_and_names_elite_moves(self):
        target = entry(1, charged=("WAVE",))
        cost = lambda have, want=target: compare.tm_cost(self.data, have, want)
        self.assertEqual((cost(target)["fast"], cost(target)["charged"]), (0, 0))
        other = entry(2, fast="LEAF_FAST", charged=("BLADE",))
        self.assertEqual((cost(other)["fast"], cost(other)["charged"]), (1, 2))
        self.assertEqual(cost(other, entry(1, charged=("BLAST",)))["elite"], ["BLAST"])
        self.assertEqual(cost(other, entry(1, charged=("NOVA",)))["unknown"], ["NOVA"])
        baby = cost(entry(3, "아기물몬"))  # random moves after evolving: 2/3 of the time wrong, then 2 TMs
        self.assertEqual((baby["fast"], baby["charged"]), (0.5, 1.3))

    def test_frustration_is_named_because_tms_replace_it_only_during_events(self):
        shadow = entry(1, charged=("FRUSTRATION",), shadow=True)
        cost = compare.tm_cost(self.data, shadow, entry(1, charged=("WAVE",), shadow=True))
        self.assertEqual(cost["event"], ["FRUSTRATION"])
        self.assertIn("로켓단 이벤트", compare._price(self.data, {"stardust": 0, "candy": 0, "xl": 0,
                                                              "missing_candy": 0, "tms": cost})[2])
        self.assertEqual(compare.tm_cost(self.data, shadow, shadow)["event"], [])  # nothing to replace
        self.assertEqual(compare.tm_cost(self.data, entry(2, charged=("BLADE",)), entry(1, charged=("WAVE",)))["event"], [])


def rotation(name, start, end, bosses, kind="raid-battles"):
    return {"id": name, "name": name, "type": kind, "start": datetime(2026, *start), "end": datetime(2026, *end),
            "extra": {"raidbattles": {"bosses": [{"name": boss} for boss in bosses]}} if bosses else {}}


class CalendarTests(unittest.TestCase):
    """테오키스 사이코부스트: chosen for 메가대여르, a boss of next week, so the comparison showed no gain at all."""

    def setUp(self):
        self.data = reference()
        self.data.stats[2].append(BaseStats(2, "Wave", "Therian", 200, 150, 160))
        self.data.temp_stats = {1: {"MEGA": BaseStats(1, "Flame", "MEGA", 220, 170, 160)}}
        self.data.temp_types = {1: {"MEGA": ["FIRE"]}}

    def bosses(self, *listed, days=28):
        with mock.patch.object(compare.events, "current", return_value={"events": list(listed)}):
            return compare.calendar_bosses(Path("nowhere"), self.data, days, datetime(2026, 11, 10, 12))

    def test_bosses_on_now_or_soon_come_with_their_dates_and_form(self):
        found, unknown = self.bosses(
            rotation("Wave (Therian Forme) in 5-star Raid Battles", (11, 20, 6), (11, 26, 22), ["Wave (Therian)"]),
            rotation("Shadow Wave in Shadow Raids", (11, 1, 6), (11, 30, 22), ["Shadow Wave"]),
            rotation("Mega Flame in Mega Raids", (12, 1, 6), (12, 7, 22), ["Mega Flame"]),
            rotation("Flame in 3-star Raid Battles", (11, 20, 6), (11, 26, 22), ["Flame"]),
            rotation("Flame in 5-star Raid Battles", (11, 1, 6), (11, 9, 22), ["Flame"]),  # over
            rotation("Leaf in 5-star Raid Battles", (12, 20, 6), (12, 26, 22), ["Leaf"]),  # too far ahead
            rotation("Leaf Raid Hour", (11, 11, 18), (11, 11, 19), [], "raid-hour"))
        self.assertEqual(found, {("물몬", "5", None, None, True): "11/1~11/30",
                                 ("물몬", "5", "Therian", None, False): "11/20~11/26",
                                 ("불꽃몬", "mega", None, "MEGA", False): "12/1~12/7"})
        self.assertEqual(unknown, [])

    def test_a_raid_event_without_known_bosses_is_named(self):
        found, unknown = self.bosses(rotation("Super Raid Day", (11, 14, 14), (11, 14, 17), [], "raid-day"),
                                     rotation("Nobody in 5-star Raid Battles", (11, 20, 6), (11, 26, 22), ["Nobody"]))
        self.assertEqual((found, unknown), ({}, ["Super Raid Day (11/14)", "Nobody in 5-star Raid Battles (11/20~11/26)"]))

    def test_no_calendar_or_no_days_means_no_bosses(self):
        on = rotation("Wave in 5-star Raid Battles", (11, 1, 6), (11, 30, 22), ["Wave"])
        self.assertEqual(self.bosses(on, days=0), ({}, []))
        with mock.patch.object(compare.events, "current", side_effect=ValueError):
            self.assertEqual(compare.calendar_bosses(Path("nowhere"), self.data), ({}, []))

    def test_the_report_dates_a_boss_of_the_calendar(self):
        picked = entry(1)
        others = [entry(n, "풀몬", fast="LEAF_FAST", charged=("BLADE",)) for n in range(20, 25)]
        found = compare.compare(self.data, [picked, *others], {}, [("시험", goal(picked))], [BOSS])
        self.assertIn("- 불꽃몬 [12/1~12/7]: ", "\n".join(compare.format_report(self.data, found, {BOSS: "12/1~12/7"})))
        self.assertIn("- 불꽃몬: ", "\n".join(compare.format_report(self.data, found)))


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.data = reference()
        self.others = [entry(n, "풀몬", fast="LEAF_FAST", charged=("BLADE",)) for n in range(20, 25)]

    def compare(self, box, step, candies=None, **options):
        return compare.compare(self.data, box + self.others, candies or {"아기물몬": {"candy": 999}},
                               [("시험", step)], [BOSS], **options)[0]

    def test_a_perfect_twin_beats_the_picked_one(self):
        picked, perfect = entry(6, iv=(11, 15, 14)), entry(4, iv=(15, 15, 15))
        found = self.compare([picked, perfect], goal(picked))
        self.assertEqual((found["verdict"], [r["verdict"] for r in found["rivals"]]), ("change", ["더 나음"]))
        self.assertGreater(found["pick"]["gain"], 0)
        text = "\n".join(compare.format_report(self.data, [found]))
        self.assertIn("**다시 고르세요:** 물몬 04 (Lv20, 15/15/15)", text)
        self.assertEqual(self.compare([picked, perfect], goal(perfect))["verdict"], "keep")

    def test_a_cheaper_one_added_later_is_found_before_evolving(self):
        """아공이: the goal kept the Lv18 one after a Lv27 one with the same attack IV came into the box."""
        picked, later = entry(1, "아기물몬", 18.0, iv=(12, 13, 15)), entry(2, "아기물몬", 27.0, iv=(12, 12, 12))
        step = goal(picked, species="물몬", fast="SPLASH_FAST", charged=["WAVE"])
        found = self.compare([picked, later], step)
        self.assertLess(found["rivals"][0]["cost"]["stardust"], found["pick"]["cost"]["stardust"])
        self.assertEqual(found["verdict"], "change")
        self.assertEqual(found["pick"]["target"]["species"], "물몬")

    def test_one_already_at_the_target_or_in_another_goal_is_not_a_reason_to_change(self):
        """테오키스 09: 07 had the move already and 04 was goal 1, yet both were shown as better picks."""
        picked, ready = entry(9, iv=(11, 11, 12), fast="LEAF_FAST", charged=("BLADE",)), entry(7, iv=(12, 13, 15))
        first = entry(4, iv=(15, 15, 15), fast="LEAF_FAST", charged=("BLADE",))
        steps = [("첫째", goal(first, None, fast="SPLASH_FAST", charged=["WAVE"])),
                 ("둘째", goal(picked, None, fast="SPLASH_FAST", charged=["WAVE"]))]
        for order, verdict in ((steps, "이미 목표 상태"), (steps[::-1], "다른 목표에 있음")):  # 04 before 09, and after
            found = compare.compare(self.data, [picked, ready, first, *self.others], {}, order, [BOSS])
            found = next(item for item in found if item["title"] == "둘째")
            self.assertEqual({r["entry"]["code"]: r["verdict"] for r in found["rivals"]},
                             {"07": "이미 목표 상태", "04": verdict})
            self.assertEqual(found["verdict"], "keep")
            self.assertEqual([r["gain"] for r in found["rivals"] if r["verdict"] == "이미 목표 상태"],
                             [0.0] * (2 if order is steps else 1))
        self.assertEqual(self.compare([picked, ready, first], steps[1][1])["verdict"], "change")  # 04 is free here

    def test_what_is_left_out_is_named(self):
        picked = entry(1, iv=(15, 15, 15))
        weaker, no_iv = entry(2, iv=(1, 1, 1)), {**entry(3), "iv": None}
        other_form, grown = {**entry(4), "form": "Other"}, entry(5, "불꽃몬", fast="EMBER_FAST", charged=("PUNCH",))
        found = self.compare([picked, weaker, no_iv, other_form, grown], goal(picked))
        codes = {key: [(r.get("entry") or r)["code"] for r in found[key]]
                 for key in ("rivals", "beaten", "incomplete", "other_form", "skipped")}
        self.assertEqual(codes, {"rivals": [], "beaten": ["02"], "incomplete": ["03"], "other_form": ["04"],
                                 "skipped": []})
        text = "\n".join(compare.format_report(self.data, [found]))
        for words in ("그대로 둬도 됩니다", "물몬 02", "물몬 03", "물몬 04"):
            self.assertIn(words, text)
        many = [entry(n, iv=(10, 10, n)) for n in range(2, 10)]
        low = entry(1, iv=(0, 0, 0))
        found = self.compare([low, *many], goal(low), limit=2)
        self.assertEqual((len(found["rivals"]), len(found["skipped"])), (2, 6))
        self.assertIn("수가 많아 계산하지 않음", "\n".join(compare.format_report(self.data, [found])))

    def test_missing_candy_counts_and_nothing_in_the_box_changes(self):
        picked, near = entry(1, level=20.0), entry(2, level=29.0, iv=(14, 15, 15))
        box = [picked, near]
        before = repr(box)
        found = self.compare(box, goal(picked), candies={"아기물몬": {"candy": 4}})
        self.assertEqual(found["pick"]["cost"]["missing_candy"], 40)
        self.assertEqual(found["rivals"][0]["cost"]["missing_candy"], 4)
        self.assertEqual(repr(box), before)

    def test_unknown_moves_and_levels_are_explained_not_guessed(self):
        picked = {**entry(1), "moves": {}}
        found = self.compare([picked], goal(picked))
        self.assertIn("기술이 기록되지 않았습니다", found["error"])
        self.assertIn("비교하지 못함", "\n".join(compare.format_report(self.data, [found])))
        self.assertIn("레벨이 없어", self.compare([{**entry(1), "level": None}], goal(entry(1)))["error"])

    def test_verdicts(self):
        def row(gain, total, iv=(10, 10, 10), elite=()):
            return {"gain": gain, "entry": entry(1, iv=iv),
                    "cost": {"total": total, "tms": {"elite": list(elite), "event": []}}}
        pick = row(5.0, 100_000)
        for other, verdict in [(row(8.0, 100_000), "더 나음"), (row(5.1, 50_000), "더 나음"),
                               (row(5.1, 104_000, (15, 15, 15)), "더 나음"), (row(5.0, 100_000), "비슷함"),
                               (row(8.0, 200_000), "따져 볼 것"), (row(3.0, 50_000), "따져 볼 것"),
                               (row(0.0, 0), "못함"), (row(1.0, 50_000), "못함"),
                               (row(3.0, 100_000), "못함"), (row(5.0, 200_000), "못함"),
                               (row(8.0, 100_000, elite=["BLAST"]), "따져 볼 것")]:
            with self.subTest(gain=other["gain"], total=other["cost"]["total"]):
                self.assertEqual(compare.judge(other, pick), verdict)

    def test_a_rival_in_the_picked_ones_seat_gets_what_a_full_search_gives(self):
        picked, twin = entry(1, iv=(10, 10, 10)), entry(2, iv=(15, 15, 15), fast="LEAF_FAST", charged=("BLADE",))
        found = self.compare([picked, twin], goal(picked))
        target = found["rivals"][0]["target"]
        alone = compare.fight(self.data, [picked, twin, *self.others], [[target]], [BOSS])[BOSS]
        self.assertAlmostEqual(found["rivals"][0]["gain"], alone[0, twin["id"]]["value"] - alone[None]["value"])

    def test_a_rival_is_added_when_the_picked_one_has_a_seat_already(self):
        """테오키스 04 beside 07: 07 was in the party already, so 04 joins it instead of taking its seat."""
        picked = entry(1, level=30.0, iv=(10, 10, 10))
        twin = entry(2, level=5.0, iv=(15, 15, 15), fast="LEAF_FAST", charged=("BLADE",))
        box, hard = [picked, twin, *self.others], ("불꽃몬", "5", None, None, False)  # every seat of the party fights
        found = compare.compare(self.data, box, {}, [("시험", goal(picked, 40.0))], [hard])[0]
        self.assertEqual((found["pick"]["used_now"], found["rivals"][0]["used_now"]), ([hard], []))
        alone = compare.fight(self.data, box, [[found["rivals"][0]["target"]]], [hard])[hard]
        self.assertAlmostEqual(found["rivals"][0]["gain"], alone[0, twin["id"]]["value"] - alone[None]["value"])

    def test_goals_follow_each_other(self):
        first, second = entry(1, iv=(15, 15, 15)), entry(2, iv=(14, 14, 14))
        box, candies = [first, second, *self.others], {"아기물몬": {"candy": 50}}
        steps = [("첫째", goal(first)), ("둘째", goal(second)), ("셋째", goal(first, 35.0))]
        found = compare.compare(self.data, box, candies, steps, [BOSS])
        missing = [item["pick"]["cost"]["missing_candy"] for item in found]
        need = [item["pick"]["cost"]["candy"] for item in found]
        self.assertEqual(missing[0], max(0, need[0] - 50))
        self.assertEqual(missing[1:], [need[1] - max(0, 50 - need[0]), need[2]])  # the first goal spent it
        self.assertEqual(found[2]["pick"]["entry"]["level"]["value"], 30.0)  # grown by the first goal
        together = compare.fight(self.data, box, [[item["pick"]["target"]] for item in found], [BOSS])[BOSS]
        self.assertAlmostEqual(sum(item["pick"]["gain"] for item in found),
                               together[2, first["id"]]["value"] - together[None]["value"])
        self.assertEqual({r["entry"]["code"]: r["verdict"] for r in found[1]["rivals"]}, {"01": "이미 목표 상태"})
        self.assertEqual(candies, {"아기물몬": {"candy": 50}})  # nothing of the box's own is changed
        self.assertEqual((first["level"]["value"], second["level"]["value"]), (20.0, 20.0))

    def test_growing_one_never_lowers_the_party_when_the_present_one_can_still_fight(self):
        picked = entry(1, "풀몬", 20.0, iv=(0, 0, 0), fast="LEAF_FAST", charged=("BLADE",))
        strong = [entry(n, level=40.0) for n in range(2, 9)]
        results = iter([100.0, 90.0, 90.0])  # the box as it is, then a search that ends lower
        original, compare._value = compare._value, lambda report: next(results)
        self.addCleanup(setattr, compare, "_value", original)
        found = compare.compare(self.data, [picked, *strong], {}, [("시험", goal(picked))], [BOSS])[0]
        self.assertEqual((found["pick"]["used_now"], found["pick"]["gain"]), ([], 0.0))


class BossTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual([compare.boss_name(b) for b in [("토네로스", "5", None, None, True), BOSS,
                                                         ("메타그로스", "mega", None, "MEGA", False)]],
                         ["그림자 토네로스", "불꽃몬", "메가메타그로스"])


if __name__ == "__main__":
    unittest.main()
