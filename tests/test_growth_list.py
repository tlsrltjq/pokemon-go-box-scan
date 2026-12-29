"""육성 목록 뽑기 (boxscan/growth_plans.py, battle/scout.py, growth_list.py) on made-up boxes and game data."""
import json
import random
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

from boxscan import compare, growth_list, growth_plans
from boxscan.battle import common, raid, scout
from boxscan.gamedata.reference import BaseStats
from boxscan.growth_plans import Plan, Price, Purse
from harness import phone_seed
from test_compare import UPGRADES, entry
from test_compare import reference as small_reference

NOTHING = {"items": {}, "candies": {}}
SOON = growth_list.check_settings({})


def record(candies=None, **items):
    """What BoxStore.candies() gives."""
    return {"items": {name: {"value": value} for name, value in items.items()},
            "candies": {family: {"candy": candy} for family, candy in (candies or {}).items()}}


def small():
    """불꽃몬, 물몬, 풀몬 and 아기물몬, which becomes 물몬 for 50 candy."""
    data = small_reference()
    data.evolutions = {"4|Normal": [{"to": 2, "form": "Normal", "candy": 50}]}
    data.types["4|Normal"] = ["WATER"]
    data.learnsets["4|Normal"] = {"fast": ["SPLASH_FAST"], "charged": ["PUNCH"]}
    return data


def world(seed, species=40, box=60):
    """Game data and a box from phone_seed's made-up ones, with what growing costs, evolutions, and megas. The last
    three species are bosses."""
    data, entries, _ = phone_seed._made_up_data(species, box, seed)
    rng = random.Random(seed)
    data.upgrades = {**UPGRADES, "overrides": {}}
    data.families, data.evolves, data.evolutions = {}, {}, {}
    for number in range(1, species + 2):
        first = number - 1 + number % 2  # 1 and 2 are one family, 3 and 4 the next
        data.families[number] = first
        if number % 2 and number <= species // 2:
            data.evolves[number] = ["Normal"]
            data.evolutions[f"{number}|Normal"] = [{"to": number + 1, "form": "Normal", "candy": 25}]
    data.temp_boosts = {"same_type": 1.3, "different_type": 1.1, "special_move": [1.0, 1.0, 1.1, 1.2, 1.3], "types": {}}
    data.temp_stats = {}
    for number in rng.sample(range(1, species + 1), 6):
        (base,) = data.stats[number]
        data.temp_stats[number] = {"MEGA": BaseStats(number, base.name, "Mega", base.attack + 60, base.defense + 40,
                                                     base.stamina)}
        data.types[f"{number}|MEGA"] = data.types[f"{number}|Normal"]
    for number, one in enumerate(entries):
        one.update(id=f"id{number}", code=f"{number:02d}", dex=data.korean_names[one["species"]], form="Normal")
        if one["dex"] in data.temp_stats and rng.random() < 0.7:
            one["mega_evolved"] = True
    bosses = {(f"가상몬{number}", "5", None, None, number % 5 == 0): weight
              for number, weight in ((species + 1, 2), (species, 2), (species - 1, 1))}
    return data, entries, bosses


def make(data, entries, bosses, state=None, resources=NOTHING, settings=SOON, **more):
    maker = growth_list.Maker(data, entries, resources, bosses, settings, state or growth_list.new_state(), **more)
    maker.make()
    return maker.state


def told(state):
    """What the user sees of a list."""
    return [(item["group"], item["label"], item["steps"], item["gain"], item["places"]) for item in state["items"]]


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.data = small()

    def ways(self, one, cap=40):
        return growth_plans.ways_of(self.data, one, cap)

    def test_levels_go_from_its_own_up_to_the_limit(self):
        levels = lambda one, cap=40: [sorted(way.bodies) for way in self.ways(one, cap)]
        self.assertEqual(levels(entry(1)), [[20.0, 30.0, 35.0, 40.0]])
        self.assertEqual(levels(entry(1), 35), [[20.0, 30.0, 35.0]])
        self.assertEqual(levels(entry(1, level=35.0)), [[35.0, 40.0]])
        self.assertEqual(levels(entry(1, level=43.5)), [[43.5]])  # other attacks are all that is left

    def test_it_can_be_itself_or_its_last_stage(self):
        itself, grown = self.ways(entry(1, "아기물몬", charged=("PUNCH",)))
        self.assertEqual((itself.species, itself.evolves, itself.candy), ("아기물몬", False, 0))
        self.assertEqual((grown.species, grown.evolves, grown.candy), ("물몬", True, 50))
        self.assertEqual(grown.own(), (None, ()))  # it gets random attacks then
        self.assertEqual(itself.own(), ("SPLASH_FAST", ("PUNCH",)))
        self.assertGreater(grown.bodies[30.0][None].attack, itself.bodies[30.0][None].attack)

    def test_every_branch_is_followed_to_its_end_with_all_that_it_takes(self):
        self.data.korean_names.update({"중간몬": 5, "낮몬": 6, "돌몬": 7})
        self.data.evolutions = {
            "4|Normal": [{"to": 5, "form": "Normal", "candy": 25}],
            "5|Normal": [{"to": 6, "form": "Normal", "candy": 100, "when": "day"},
                         {"to": 7, "form": "Normal", "candy": 50, "item": "ITEM_SUN_STONE", "gender": "MALE"}]}
        found = {species: (candy, asked) for species, _, candy, asked in
                 growth_plans.last_stages(self.data, entry(1, "아기물몬"))}
        self.assertEqual(found, {"낮몬": (125, [{"when": "day"}]),
                                 "돌몬": (75, [{"item": "ITEM_SUN_STONE", "gender": "MALE"}])})
        price = lambda asked: Price(0, 0, "아기물몬", 0, 0, 0, asked)
        self.assertFalse(price(found["낮몬"][1]).unsure)  # waiting for the day costs nothing
        self.assertTrue(price(found["돌몬"][1]).unsure)  # nobody knows whether the stone is there

    def test_who_cannot_fight_is_left_out(self):
        for broken in ({"iv": None}, {"level": None}, {"moves": {"fast": None, "charged": []}},
                       {"moves": {"fast": {"move_id": "SPLASH_FAST"}, "charged": []}}):
            with self.subTest(broken):
                self.assertEqual(self.ways({**entry(1), **broken}), [])

    def test_frustration_stays_outside_of_the_rocket_events(self):
        (way,) = self.ways(entry(1, charged=("PUNCH",)))
        self.assertEqual(set(way.chargeds), {"PUNCH", "WAVE", "BLADE"})  # not BLAST, which an elite TM teaches
        self.data.move_stats = {**self.data.move_stats, compare.FRUSTRATION: self.data.move_stats["PUNCH"]}
        (way,) = self.ways(entry(1, charged=(compare.FRUSTRATION,), shadow=True))
        self.assertEqual(way.chargeds, [compare.FRUSTRATION])

    def test_an_attack_that_the_game_data_does_not_know_takes_no_part(self):
        plain = self.price(entry(1), charged=("BLADE",))
        for known_at, moves in enumerate((["WAVE", None], [None, "WAVE"], ["WAVE", "NEWER_THAN_THE_DATA"])):
            with self.subTest(moves):  # misread, mistyped, or new in the game
                one = entry(1)
                one["moves"]["charged"] = [{"name": "?", "move_id": move} for move in moves]
                (way,) = self.ways(one)
                self.assertEqual(way.own(), ("SPLASH_FAST", ("WAVE",)))
                self.assertEqual(self.price(one, charged=("BLADE",)), plain)
                plan = Plan("id1", "물몬", "Normal", 30.0, "SPLASH_FAST", ("BLADE",))
                self.assertEqual(growth_plans.steps(self.data, one, plan, []),
                                 ["레벨 20 → 30", "스페셜 기술 파도 → 잎날"])

    def test_a_mega_counts_once_it_has_been_one(self):
        self.data.temp_stats = {2: {"MEGA": BaseStats(2, "Wave", "Mega", 250, 180, 200)}}
        self.data.types["2|MEGA"] = ["WATER"]
        self.assertEqual(set(self.ways(entry(1))[0].bodies[40.0]), {None})
        self.assertEqual(set(self.ways(entry(1, mega_evolved=True))[0].bodies[40.0]), {None, "MEGA"})

    def price(self, one, purse=None, **plan):
        plan = Plan(**{"who": one["id"], "species": one["species"], "form": "Normal", "level": 20.0,
                       "fast": "SPLASH_FAST", "charged": ("WAVE",), **plan})
        way = next(way for way in self.ways(one) if way.species == plan.species)
        return growth_plans.price_of(self.data, way, plan, purse or Purse(NOTHING))

    def test_the_price_counts_candy_that_is_missing(self):
        price = self.price(entry(1), level=30.0)
        self.assertEqual((price.stardust, price.candy, price.family, price.lacking), (20_000, 44, "아기물몬", 24))
        self.assertEqual(price.total, 20_000 + 24 * 3000)
        rich = self.price(entry(1), Purse(record({"아기물몬": 44})), level=30.0)
        self.assertEqual((rich.lacking, rich.total), (0, 20_000))

    def test_an_evolution_costs_candy_and_the_tms_for_its_attacks(self):
        price = self.price(entry(1, "아기물몬", charged=("PUNCH",)), Purse(record({"아기물몬": 60})), species="물몬")
        self.assertEqual((price.candy, price.lacking, price.fast_tm, price.charged_tm), (50, 0, 0.5, 1.3))
        self.assertEqual(price.total, 7200)
        self.assertEqual(self.price(entry(1), charged=("BLADE",)).total, 8000)  # two on average
        self.assertEqual(self.price(entry(1), Purse(record({"아기물몬": 60})), level=20.5).total, 4000)  # at least

    def test_what_the_list_leaves_out_has_no_price(self):
        self.assertIsNone(self.price(entry(1), charged=("BLAST",)))  # an elite TM
        self.assertIsNone(self.price(entry(1), charged=("NOVA",)))
        self.assertIsNone(self.price(entry(1, level=40.0), level=41.0))  # candy XL

    def test_what_there_is_to_do(self):
        steps = lambda one, asked=(), **plan: growth_plans.steps(self.data, one, Plan(
            **{"who": "", "species": one["species"], "form": "Normal", "level": 20.0, "fast": "SPLASH_FAST",
               "charged": ("WAVE",), **plan}), list(asked))
        self.assertEqual(steps(entry(1), level=30.0), ["레벨 20 → 30"])
        self.assertEqual(steps(entry(1), level=30.0, fast="LEAF_FAST", charged=("BLADE",)),
                         ["레벨 20 → 30", "노말 기술 물튀기기 → 잎", "스페셜 기술 파도 → 잎날"])
        self.assertEqual(steps(entry(1, charged=("PUNCH", "WAVE")), charged=("BLADE", "WAVE")),
                         ["스페셜 기술 불펀치 → 잎날"])
        self.assertEqual(
            steps(entry(1, "아기물몬"), [{"item": "ITEM_SUN_STONE"}, {"when": "night", "km": 20.0, "quest": True}],
                  species="물몬", level=30.0),
            ["물몬으로 진화, 태양의돌 1개 필요, 파트너로 20 km 걸은 뒤에, 밤에", "레벨 20 → 30",
             "진화한 뒤 노말 기술 물튀기기, 스페셜 기술 파도"])
        self.assertEqual([growth_plans._to(name) for name in ("뮤츠", "이브이", "메탕", "코리갑", "버즐")],
                         ["로", "로", "으로", "으로", "로"])


class PurseTests(unittest.TestCase):
    def test_what_is_not_noted_is_assumed_and_named(self):
        purse = Purse(record({"뮤츠": 0}, stardust=178_603, charged_tm=0), keep=50_000)
        self.assertEqual(purse.left, {"stardust": 128_603, "rare_candy": 10, "fast_tm": 10, "charged_tm": 0})
        self.assertEqual(purse.assumed, {"rare_candy", "fast_tm"})
        self.assertEqual((purse.candy("뮤츠"), purse.candy("이상해씨")), (0, 20))

    def test_what_is_to_be_kept_is_saved_up_for_too(self):
        purse = Purse(record(stardust=178_603), keep=200_000)
        tm, grow = Price(0, 0, "뮤츠", 0, 0, 1.0, []), Price(44_000, 0, "뮤츠", 0, 0, 0, [])
        self.assertEqual(purse.missing(tm), {})  # takes no stardust
        purse.pay(tm)
        self.assertEqual(purse.missing(grow), {"stardust": 65_397})
        self.assertEqual(purse.bill(grow)[0]["missing"], 65_397)
        purse.pay(grow, rare=False)
        self.assertEqual(purse.missing(grow), {"stardust": 44_000})  # by then there are 200,000 again

    def test_rare_candy_fills_up_only_what_can_be_paid_at_once(self):
        purse = Purse(record({"뮤츠": 40}, stardust=100_000, rare_candy=30))
        price = Price(80_000, 66, "뮤츠", 26, 0, 1.5, [])
        self.assertEqual(purse.missing(price), {})
        self.assertEqual(purse.missing(price, rare=False), {"candy": 26})
        purse.pay(price)
        self.assertEqual((purse.left["stardust"], purse.left["rare_candy"], purse.left["charged_tm"]), (20_000, 4, 8.5))
        self.assertEqual(purse.candy("뮤츠"), 0)
        self.assertEqual(purse.missing(price), {"stardust": 60_000, "candy": 22})
        purse.pay(price, rare=False)  # saved up for: nothing goes below nothing
        self.assertEqual((purse.left["stardust"], purse.left["rare_candy"]), (0, 4))

    def test_the_bill_names_what_was_assumed(self):
        purse = Purse(record({"뮤츠": 40}, stardust=100_000, rare_candy=30))
        price = Price(80_000, 66, "뮤츠", 26, 1.0, 0, [])
        self.assertEqual(purse.bill(price), [
            {"what": "별의모래", "need": 80_000, "missing": 0, "assumed": False},
            {"what": "뮤츠 사탕", "family": "뮤츠", "need": 66, "missing": 0, "assumed": False, "rare": 26},
            {"what": "노말 기술머신", "need": 1.0, "missing": 0, "about": True, "assumed": True}])
        self.assertEqual([(row["missing"], row.get("rare")) for row in purse.bill(price, rare=False)],
                         [(0, None), (26, 0), (0, None)])


class ScoutTests(unittest.TestCase):
    """The estimates before the engine is asked."""

    def fighters(self, data, entries, bosses):
        return growth_list.Maker(data, entries, NOTHING, bosses, SOON, growth_list.new_state())._fighters()

    def test_the_engine_finds_the_same_party_among_the_front(self):
        for seed in range(3):
            data, entries, bosses = world(seed, box=150)
            fighters = self.fighters(data, entries, bosses)
            for boss in bosses:
                chosen = scout.front(scout.Ground(data, boss), fighters)
                self.assertLess(len(chosen), 100)
                with self.subTest(seed=seed, boss=boss):
                    self.assertEqual(growth_list.play(data, [one for one in entries if one["id"] in chosen], boss),
                                     growth_list.play(data, entries, boss))

    def test_a_fight_of_the_present_party_gives_the_engines_number(self):
        data, entries, bosses = world(3)
        maker = growth_list.Maker(data, entries, NOTHING, bosses, SOON, growth_list.new_state())
        for board in maker.boards.values():
            maker._survey(board)
        maker._fill_boards()
        for boss, board in maker.boards.items():
            with self.subTest(boss):
                self.assertEqual(len(board.crew.team), 6)
                self.assertAlmostEqual(board.ground.fought(board.crew.team), board.now["value"], places=6)
                self.assertAlmostEqual(board.crew.value, board.now["value"], delta=0.15 * board.now["value"])

    def test_an_enraged_boss_takes_less_from_there_on(self):
        data = small()
        ground = scout.Ground(data, ("불꽃몬", "5", None, None, True))
        self.assertIsNotNone(ground.foe["shadow"])
        unit = mock.Mock(spec=scout.Unit, pace=1.0)
        half = lambda dealt: [(dealt, 10_000)] * len(ground.scenarios)
        plain = scout.Ground(data, ("불꽃몬", "5", None, None, False))
        for share, alike in ((0.1, True), (0.9, False)):
            unit.runs = half(int(ground.foe["hp"] * share / 25))
            self.assertEqual(round(ground.worth([unit]), 1) == round(plain.worth([unit]), 1), alike, share)

    def test_somebody_new_takes_the_seat_where_most_is_gained(self):
        ground = mock.Mock()
        ground.worth = lambda team: sum(unit.pace for unit in team)
        unit = lambda who, pace, mega=False: mock.Mock(who=who, pace=pace, mega=mega)
        team = [unit("a", 5), unit("b", 3), unit("c", 9, mega=True)]
        crew = scout.Crew(ground, team, [unit("d", 2), unit("c", 1)], 3)
        names = lambda found: (found[0], sorted(one.who for one in found[1]))
        self.assertEqual(names(crew.best("x", [unit("x", 4)])), (18, ["a", "c", "x"]))
        self.assertEqual(names(crew.best("x", [unit("x", 1)])), (17, ["a", "b", "c"]))  # nothing changes
        self.assertEqual(names(crew.best("x", [unit("x", 12, mega=True)])), (20, ["a", "b", "x"]))  # one mega only
        self.assertEqual(names(crew.best("b", [unit("b", 1)])), (16, ["a", "c", "d"]))  # made weaker: the bench is in
        self.assertEqual(names(crew.best("b", [unit("b", 4)])), (18, ["a", "b", "c"]))


class SettingTests(unittest.TestCase):
    def test_the_defaults_and_what_is_on_offer(self):
        self.assertEqual(growth_list.check_settings({}), {"goal": "soon", "cap": 40, "keep": 0})
        chosen = {"goal": "lasting", "cap": 30, "keep": 200_000}
        self.assertEqual(growth_list.check_settings({**chosen, "more": 1}), chosen)
        for wrong in ({"goal": "all"}, {"cap": 50}, {"keep": 1}, {"keep": False}, {"cap": "40"}, {"goal": ["soon"]}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                growth_list.check_settings(wrong)

    def test_the_coming_bosses_count_twice(self):
        fire, water, leaf = (f"{name}몬" for name in ("불꽃", "물", "풀"))
        boss = lambda name: (name, "5", None, None, False)
        with mock.patch.object(compare, "BOSSES", [boss(fire), boss(leaf), boss("없는몬")]), \
                mock.patch.object(compare, "current_bosses", return_value=[boss(fire)]), \
                mock.patch.object(compare, "calendar_bosses", return_value=({boss(water): "1/6~1/12"}, ["?"])):
            found, dates, unknown = growth_list.bosses_for(None, small(), "soon", datetime(2026, 12, 29))
            self.assertEqual(found, {boss(fire): 2, boss(water): 2, boss(leaf): 1})
            self.assertEqual((dates, unknown), ({boss(water): "1/6~1/12"}, ["?"]))
            self.assertEqual(growth_list.bosses_for(None, small(), "lasting"), ({boss(fire): 1, boss(leaf): 1}, {}, []))

    def test_a_list_goes_on_only_with_the_same_box_and_wishes(self):
        data, entries, bosses = world(1, box=8)
        prints = lambda entries=entries, resources=NOTHING, bosses=bosses, settings=SOON: growth_list.prints(
            data, entries, resources, bosses, settings)
        same = prints()
        changed = lambda other: [part for part in same if other[part] != same[part]]
        self.assertEqual(changed(prints([{**one, "nickname": "이름", "shiny": True, "fusion": None} for one in entries])),
                         [])
        self.assertEqual(changed(prints([{**entries[0], "level": {"value": 12.0}}, *entries[1:]])), ["box"])
        self.assertEqual(changed(prints(resources=record(stardust=1))), ["resources"])
        self.assertEqual(changed(prints(resources=record(elite_fast_tm=3))), [])  # not counted with
        self.assertEqual(changed(prints(settings={**SOON, "cap": 30})), ["settings"])
        self.assertEqual(changed(prints(bosses=dict(list(bosses.items())[1:]))), ["bosses"])


    def test_a_close_estimate_is_looked_at_before_the_pick(self):
        # 2026-12-30: 테오키스 05 (0.24, known) came before 디안시 (0.23 as nine tenths of the estimate, 0.27 in truth).
        maker, fought = object.__new__(growth_list.Maker), []
        offer = lambda known, score, real=None: SimpleNamespace(known=known, score=score, real=real,
                                                                price=SimpleNamespace(total=1))
        maker._gains, maker._score = lambda one: ({}, one.known), lambda one: one.score
        maker._worth = lambda one: growth_list.LEAST_GAIN

        def fight(one):
            fought.append(one)
            one.known, one.score = growth_list.FOUGHT, one.real

        maker._fight = fight
        known, close, far = (offer(growth_list.SHOWN, 0.24), offer(growth_list.GUESSED, 0.23, 0.27),
                             offer(growth_list.GUESSED, 0.2, 0.9))
        self.assertIs(maker._top([known, close, far]), close)
        self.assertEqual(fought, [close])
        self.assertIs(maker._top([known, offer(growth_list.GUESSED, 0.23, 0.22)]), known)

    def test_how_far_the_box_has_got_with_a_list(self):
        plan = lambda one, **wanted: {"plan": {"who": one["id"], "species": one["species"], "form": "Normal",
                                               "level": one["level"]["value"], "fast": "SPLASH_FAST",
                                               "charged": ["WAVE"], **wanted}}
        first, second, third = entry(1), entry(2), entry(3)
        items = [plan(first, charged=["PUNCH"]), plan(second, level=30.0), plan(first, level=30.0, charged=["BLADE"]),
                 plan(third, level=30.0)]
        reached = lambda *box: growth_list.reached(small(), list(box), items, "2026-12-29T00:00:00+00:00")
        self.assertEqual(reached(first, second, third), ["open"] * 4)
        self.assertEqual(reached(first, entry(2, level=31.0)), ["open", "done", "open", "missing"])
        # The attacks of the first item went again for the one that takes the same Pokémon further.
        self.assertEqual(reached(entry(1, level=30.0, charged=("BLADE",)), second, third), ["done", "open", "done", "open"])


class ListTests(unittest.TestCase):
    """A whole list on a made-up box."""

    @classmethod
    def setUpClass(cls):
        cls.data, cls.entries, cls.bosses = world(5)
        cls.resources = record({"가상몬1": 300, "가상몬3": 300}, stardust=60_000, rare_candy=20, charged_tm=6)
        cls.state = make(cls.data, cls.entries, cls.bosses, resources=cls.resources)

    def test_every_item_is_worth_it_and_shows_the_engines_numbers(self):
        items = self.state["items"]
        self.assertTrue(self.state["done"])
        self.assertGreater(len(items), 2)
        box = {one["id"]: one for one in self.entries}
        names = {compare.boss_name(boss): boss for boss in self.bosses}
        for item in items:
            self.assertGreaterEqual(item["gain"], growth_list.LEAST_GAIN)
            self.assertAlmostEqual(item["score"] * item["total"], item["gain"], delta=0.06)
            plan = growth_list._plan(item["plan"])
            box[plan.who] = growth_plans.target(self.data, box[plan.who], plan)
            for place in item["places"]:
                played = growth_list.play(self.data, list(box.values()), names[place["name"]])
                self.assertAlmostEqual(played["value"], place["after"], delta=0.05)
                self.assertIn(plan.who, [member["id"] for member in played["party"]])

    def test_what_can_be_paid_comes_first_and_is_paid(self):
        groups = [item["group"] for item in self.state["items"]]
        self.assertEqual(groups, sorted(groups, reverse=True))  # "now" before "later"
        self.assertEqual(set(groups), {"now", "later"})
        purse = Purse(self.resources)
        for item in self.state["items"]:
            price, now = Price(**item["price"]), item["group"] == "now"
            self.assertEqual(purse.missing(price, rare=now) == {}, now or not any(b["missing"] for b in item["bill"]))
            self.assertEqual(item["bill"], purse.bill(price, rare=now))
            purse.pay(price, rare=now)

    def test_the_state_is_json_and_says_nothing_new_when_it_is_done(self):
        kept = json.loads(json.dumps(self.state))
        with mock.patch.object(growth_list, "play", side_effect=AssertionError("nothing is left to calculate")):
            again = make(self.data, self.entries, self.bosses, json.loads(json.dumps(kept)), self.resources)
        self.assertEqual(told(again), told(kept))

    def test_it_can_be_stopped_anywhere_and_goes_on_from_there(self):
        """Also from a state that was kept in a file, and without any calculation being repeated."""
        whole, played = told(self.state), []
        real = growth_list.play
        state, stops = growth_list.new_state(), 0
        for limit in (40, 400, 1200, 2500, 4000, None):
            kept, steps = [json.dumps(state)], [0]

            def pause():
                steps[0] += 1
                if steps[0] == limit:
                    waiting.given_up = True

            waiting = common.Wait(pause=pause)
            maker = growth_list.Maker(self.data, self.entries, self.resources, self.bosses, SOON, state,
                                      keep=lambda: kept.append(json.dumps(maker.state)))
            token = common.waiting.set(waiting)
            try:
                with mock.patch.object(growth_list, "play", side_effect=lambda data, box, boss: (
                        played.append((boss, json.dumps(sorted(map(str, box))))), real(data, box, boss))[1]):
                    maker.make()
            except common.GivenUp:
                stops += 1
            finally:
                common.waiting.reset(token)
            state = json.loads(kept[-1])
            self.assertEqual(told(state), whole[:len(state["items"])])
        self.assertTrue(state["done"])
        self.assertEqual(told(state), whole)
        self.assertGreater(stops, 2)

    def test_several_at_once_find_the_same(self):
        self.assertEqual(told(make(self.data, self.entries, self.bosses, resources=self.resources, parallel=3)),
                         told(self.state))

    def test_it_says_how_far_it_is(self):
        heard = []
        make(self.data, self.entries, self.bosses, resources=self.resources,
             tell=lambda *what: heard.append(what))
        stages = list(dict.fromkeys(stage for stage, *_ in heard))
        self.assertEqual(stages[:4], ["look", "parties", "estimate", "choose"])
        self.assertLessEqual({"confirm", "item"}, set(stages))
        self.assertIn(("parties", 3, 3, ""), heard)
        self.assertEqual([done for stage, done, *_ in heard if stage == "item"],
                         list(range(1, len(self.state["items"]) + 1)))

    def test_an_attack_that_is_not_known_spoils_nothing(self):
        plain = [{**one, "moves": {**one["moves"], "charged": one["moves"]["charged"][:1]}} for one in self.entries]
        odd = [{**one, "moves": {**one["moves"], "charged": [*one["moves"]["charged"],
                                                             {"name": "모르는기술", "move_id": None}]}} for one in plain]
        self.assertEqual(told(make(self.data, odd, self.bosses, resources=self.resources)),
                         told(make(self.data, plain, self.bosses, resources=self.resources)))

    def test_one_left_out_makes_room_for_the_next(self):
        who = self.state["items"][1]["plan"]["who"]
        cut = growth_list.without(self.state, who, 1)
        self.assertEqual(told(cut), told(self.state)[:1])
        less = make(self.data, self.entries, self.bosses, cut, self.resources)
        self.assertNotIn(who, [item["plan"]["who"] for item in less["items"]])
        self.assertGreater(len(less["items"]), 1)
        self.assertEqual([note["label"] for note in less["left_out"]], [self.state["items"][1]["label"]])
        self.assertEqual(growth_list.with_again(less, who), self.state)  # at once, and just as it was
        for wrong, at in (("nobody", 1), (who, 0), (who, len(self.state["items"])), (who, -1)):
            with self.subTest((wrong, at)), self.assertRaises(KeyError):
                growth_list.without(self.state, wrong, at)
        with self.assertRaises(KeyError):
            growth_list.with_again(self.state, who)

    def test_a_later_item_of_the_same_one_is_left_out_alone(self):
        data, entries, bosses = world(5, 16, 16)
        state = json.loads(json.dumps(make(data, entries, bosses)))
        whom = [item["plan"]["who"] for item in state["items"]]
        self.assertEqual((whom[0], whom.count(whom[0])), (whom[2], 2))  # other attacks first, then a higher level
        less = json.loads(json.dumps(make(data, entries, bosses, growth_list.without(state, whom[2], 2))))
        self.assertEqual(told(less)[:2], told(state)[:2])
        self.assertNotIn(whom[2], [item["plan"]["who"] for item in less["items"][2:]])
        # A new list goes as far with it, and no further.
        new = growth_list.anew(less, entries)
        self.assertEqual((new["left_out"][0]["upto"], new["left_out"][0]["steps"]),
                         (state["items"][0]["plan"], state["items"][2]["steps"]))
        self.assertEqual(told(json.loads(json.dumps(make(data, entries, bosses, new)))), told(less))
        none = growth_list.without(less, whom[0], 0)  # and now the first one as well
        self.assertEqual((none["items"], [(note["at"], note["upto"]) for note in none["left_out"]]),
                         ([], [(2, state["items"][0]["plan"]), (0, None)]))
        self.assertEqual([note["upto"] for note in growth_list.anew(none, entries)["left_out"]], [None])
        made = make(data, entries, bosses, json.loads(json.dumps(none)))
        self.assertNotIn(whom[0], [item["plan"]["who"] for item in made["items"]])
        self.assertEqual(growth_list.with_again(none, whom[0]), less)  # back in the order in which they went
        self.assertEqual(growth_list.with_again(less, whom[0]), state)

    def test_who_was_left_out_stays_out_of_a_new_list(self):
        first, second = (self.state["items"][n]["plan"]["who"] for n in (0, 1))
        cut = growth_list.without(growth_list.without(self.state, second, 1), first, 0)
        here = [one for one in self.entries if one["id"] != first]  # the first one is no longer in the box
        new = growth_list.anew(cut, here)
        self.assertEqual({**new, "left_out": []}, growth_list.new_state())
        self.assertEqual([(note["id"], note["at"], note["group"], note["rest"]) for note in new["left_out"]],
                         [(second, 0, "now", None)])
        self.assertEqual(growth_list.with_again(new, second), growth_list.new_state())
        made = make(self.data, here, self.bosses, new, self.resources)
        self.assertTrue(made["items"])
        self.assertNotIn(second, [item["plan"]["who"] for item in made["items"]])

    def test_an_earlier_one_comes_back_where_it_was(self):
        first, second = (self.state["items"][n]["plan"]["who"] for n in (0, 1))
        self.assertNotEqual(first, second)
        run = lambda state: make(self.data, self.entries, self.bosses, json.loads(json.dumps(state)), self.resources)
        without_both = run(growth_list.without(run(growth_list.without(self.state, second, 1)), first, 0))
        back = growth_list.with_again(without_both, second)
        self.assertEqual((back["items"], back["done"], back["group"]), ([], False, "now"))
        self.assertEqual([(note["id"], note["at"], note["rest"]) for note in back["left_out"]], [(first, 0, None)])
        only_first = run(back)
        self.assertNotIn(first, [item["plan"]["who"] for item in only_first["items"]])
        both = run(growth_list.with_again(only_first, first))
        self.assertEqual(both["left_out"], [])
        self.assertEqual(told(both)[0], told(self.state)[0])

    def test_the_limit_of_levels_and_the_dust_to_keep(self):
        settings = {**SOON, "cap": 30, "keep": 50_000}
        state = make(self.data, self.entries, self.bosses, resources=self.resources, settings=settings)
        levels = {one["id"]: one["level"]["value"] for one in self.entries}
        for item in state["items"]:
            self.assertIn(item["plan"]["level"], (30.0, levels[item["plan"]["who"]]))
        spent = sum(item["price"]["stardust"] for item in state["items"] if item["group"] == "now")
        self.assertLessEqual(spent, 10_000)

    def test_without_a_box_or_a_boss_it_says_what_is_missing(self):
        for entries, bosses in (([], self.bosses), ([{**self.entries[0], "iv": None}], self.bosses), (self.entries, {})):
            with self.assertRaises(growth_list.NotEnough):
                make(self.data, entries, bosses)
        with mock.patch.object(self.data, "upgrades", None), self.assertRaisesRegex(growth_list.NotEnough, "강화 비용"):
            make(self.data, self.entries, self.bosses)

    def test_a_few_pokemon_are_enough(self):
        state = make(self.data, self.entries[:3], self.bosses, resources=self.resources)
        self.assertTrue(state["done"])
        self.assertTrue(state["items"])


class LimitTests(unittest.TestCase):
    def test_what_leads_as_far_as_the_limit(self):
        data = small()
        within = lambda one, limit, *change: growth_list._within(
            Plan("id1", *limit), next(way for way in growth_plans.ways_of(data, one, 40) if way.species == limit[0]),
            *change)
        fast, itself, grown = "SPLASH_FAST", entry(1), entry(1, "아기물몬", charged=("PUNCH",))
        limit = "물몬", "Normal", 30.0, fast, ("BLADE",)
        for change, expected in (((30.0, fast, ("BLADE",)), True), ((20.0, fast, ("BLADE",)), True),
                                 ((30.0, fast, ("WAVE",)), True), ((35.0, fast, ("BLADE",)), False),
                                 ((30.0, "LEAF_FAST", ("BLADE",)), False), ((30.0, fast, ("PUNCH",)), False)):
            with self.subTest(change):
                self.assertEqual(within(itself, limit, *change), expected)
        self.assertTrue(within(grown, limit, 30.0, fast, ("BLADE",)))
        self.assertFalse(within(grown, limit, 30.0, fast, ("WAVE",)))  # its attacks are gone when it has evolved
        _, evolved = growth_plans.ways_of(data, grown, 40)
        self.assertFalse(growth_list._within(Plan("id1", "아기물몬", "Normal", 40.0, fast, ("PUNCH",)), evolved, 40.0,
                                             fast, ("PUNCH",)))  # only stronger, not evolved


class ReasonTests(unittest.TestCase):
    def test_the_reason_is_made_of_the_numbers(self):
        place = lambda name, before, after, joins=False: {"name": name, "weight": 1, "before": before, "after": after,
                                                          "joins": joins}
        self.assertEqual(growth_list.reason([place("라이코", 59.2, 61.4), place("앤테이", 50.0, 51.0, True)]),
                         "보스 1종에서 이미 드는 파티가 더 세지고, 보스 1종에서 새로 파티에 들어가고, "
                         "가장 크게는 라이코에서 59.2 → 61.4%가 됩니다.")
        self.assertEqual(growth_list.reason([place("뮤츠", 80.0, 85.0), place("히드런", 70.0, 69.4)]),
                         "보스 1종에서 이미 드는 파티가 더 세지고, 가장 크게는 뮤츠에서 80 → 85%가 됩니다. "
                         "대신 히드런에서는 조금 약해집니다.")


if __name__ == "__main__":
    unittest.main()
