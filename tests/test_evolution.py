import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from boxscan.box import autosave, evolution

# 미뇽 (147) -> 신뇽 (148) -> 망나뇽 (149) share one candy; 이브이 (133) is another family.
DATA = SimpleNamespace(korean_names={"미뇽": 147, "신뇽": 148, "망나뇽": 149, "이브이": 133},
                       families={147: 147, 148: 147, 149: 147, 133: 133})
IV = {"attack": 15, "defense": 14, "stamina": 13}


def entry(pokemon_id, species, code, iv=IV, level=20.0, deleted=False):
    return {"id": pokemon_id, "species": species, "code": code, "iv": iv, "cp": 800, "revision": 1,
            "level": {"value": level}, "deleted": deleted}


class FakeBox:
    def __init__(self, entries):
        self.entries = entries

    def by_code(self, species, code):
        return next((e for e in self.entries if e["species"] == species and e["code"] == code), None)

    def list(self):
        return [e for e in self.entries if not e["deleted"]]

    def get(self, pokemon_id):
        return next((e for e in self.entries if e["id"] == pokemon_id and not e["deleted"]), None)

    def approval(self, scan_id, index):
        return None


def candidate(species, nickname=None, levels=(25.0,)):
    return {"species": {"value": species}, "nickname": {"value": nickname} if nickname else None,
            "level": {"status": "RESOLVED", "levels": list(levels)}}


class EvolutionTests(unittest.TestCase):
    def test_nickname_of_the_pre_evolution_finds_its_entry(self):
        self.assertEqual(evolution.nickname_origin("미뇽01", "신뇽", DATA), ("미뇽", "01"))
        self.assertEqual(evolution.nickname_origin("R미뇽 1", "신뇽", DATA), None)  # one digit is not a code
        self.assertIsNone(evolution.nickname_origin("신뇽01", "신뇽", DATA))  # the same species: a normal code
        self.assertIsNone(evolution.nickname_origin("이브이01", "신뇽", DATA))  # another family
        box = FakeBox([entry("a", "미뇽", "01", iv={"attack": 1, "defense": 1, "stamina": 1})])
        found = evolution.find(candidate("신뇽", "미뇽01"), IV, box, DATA)
        self.assertEqual((found["pokemon_id"], found["species"], found["code"], found["by"]), ("a", "미뇽", "01", "nickname"))

    def test_the_only_same_iv_entry_of_the_family_is_found_without_a_nickname(self):
        box = FakeBox([entry("a", "미뇽", "01"), entry("b", "미뇽", "02", iv={"attack": 0, "defense": 0, "stamina": 0}),
                       entry("c", "이브이", "01")])
        found = evolution.find(candidate("망나뇽"), IV, box, DATA)
        self.assertEqual((found["pokemon_id"], found["by"]), ("a", "iv"))
        self.assertIsNone(evolution.find(candidate("망나뇽"), None, box, DATA))  # no IV read

    def test_no_guess_when_unsure(self):
        two = FakeBox([entry("a", "미뇽", "01"), entry("b", "신뇽", "01")])  # two same-IV entries in the family
        self.assertIsNone(evolution.find(candidate("망나뇽"), IV, two, DATA))
        higher = FakeBox([entry("a", "미뇽", "01", level=30.0)])  # a level cannot go down
        self.assertIsNone(evolution.find(candidate("신뇽", levels=(25.0,)), IV, higher, DATA))
        saved = FakeBox([entry("a", "미뇽", "01"), entry("b", "망나뇽", "01")])  # already saved as evolved
        self.assertIsNone(evolution.find(candidate("망나뇽"), IV, saved, DATA))
        removed = FakeBox([entry("a", "미뇽", "01", deleted=True)])
        self.assertIsNone(evolution.find(candidate("신뇽", "미뇽01"), IV, removed, DATA))
        self.assertIsNone(evolution.find(candidate("신뇽", "미뇽01"), IV, removed, None))  # no reference data

    def test_auto_save_holds_a_suspected_evolution_for_a_check(self):
        box = FakeBox([entry("a", "미뇽", "01")])
        individual = {**candidate("신뇽", "미뇽01"), "appraisals": [{"iv": IV}]}
        values = {"species": "신뇽", "iv": IV, "cp": 1200}
        with mock.patch.object(autosave.accuracy, "gate", return_value=[]), \
                mock.patch.object(autosave.accuracy, "duplicate_candidates", return_value=set()), \
                mock.patch.object(autosave.review, "normalize", return_value=values):
            (item,), _ = autosave.plan("s", [individual], box, DATA)
        self.assertEqual((item["status"], item["action"], item["target"]["id"]), ("check", "update", "a"))
        self.assertIn("진화 의심: 박스의 미뇽 01번", item["reasons"][0])

def template(number, name, form=None, branches=()):
    """A species of the game master, as far as evolutions go."""
    settings = {"pokemonId": name, "evolutionBranch": list(branches)}
    if form:
        settings["form"] = form
    return {"templateId": f"V{number:04d}_POKEMON_{form or name}", "data": {"pokemonSettings": settings}}


class EvolvesTests(unittest.TestCase):
    """Which species evolve further (spec 6.3: they get no management number)."""

    def test_forms_that_evolve_into_another_species(self):
        from boxscan.gamedata import reference
        from boxscan.gamedata.reference import BaseStats, Reference

        master = [
            template(147, "DRATINI", branches=[{"evolution": "DRAGONAIR"}]),
            template(149, "DRAGONITE"),
            template(83, "FARFETCHD"),
            template(83, "FARFETCHD", "FARFETCHD_GALARIAN", [{"evolution": "SIRFETCHD"}]),
            template(6, "CHARIZARD", branches=[{"temporaryEvolution": "TEMP_EVOLUTION_MEGA_X"}]),  # mega only
        ]
        found = reference._evolves(master)
        self.assertEqual(found, {147: ["Normal"], 83: ["Galarian"]})
        stats = {147: [BaseStats(147, "Dratini", "Normal", 119, 91, 121)],
                 83: [BaseStats(83, "Farfetchd", "Normal", 124, 115, 141)]}
        data = Reference("v", "t", stats, {}, {"미뇽": 147, "파오리": 83, "망나뇽": 149, "리자몽": 6}, evolves=found)
        self.assertEqual([data.can_evolve(*args) for args in (("미뇽",), ("파오리",), ("파오리", "Galarian"),
                                                              ("망나뇽",), ("리자몽",), ("없는몬",))],
                         [True, False, True, False, False, None])
        self.assertIsNone(Reference("v", "t", stats, {}, {"미뇽": 147}).can_evolve("미뇽"))  # older data
        self.assertEqual(reference.from_json(reference.to_json(data)).evolves, found)


class EvolutionCostTests(unittest.TestCase):
    """What the game asks for an evolution (육성 목록 뽑기 counts it, docs/growth-list.md)."""

    MASTER = [
        template(133, "EEVEE", branches=[
            {"evolution": "ESPEON", "candyCost": 25, "form": "ESPEON_NORMAL", "kmBuddyDistanceRequirement": 10.0,
             "onlyDaytime": True, "questDisplay": [{"questRequirementTemplateId": "ESPEON_EVOLUTION_QUEST"}]},
            {"evolution": "LEAFEON", "candyCost": 25, "lureItemRequirement": "ITEM_TROY_DISK_MOSSY"},
            {"temporaryEvolution": "TEMP_EVOLUTION_MEGA", "temporaryEvolutionEnergyCost": 200}]),
        template(133, "EEVEE", "EEVEE_NORMAL", [{"evolution": "SOMEBODY_ELSE", "candyCost": 1}]),
        template(133, "EEVEE", "EEVEE_PARTY_HAT", [{"evolution": "ESPEON", "candyCost": 25}]),
        template(196, "ESPEON"), template(470, "LEAFEON"),
        template(840, "APPLIN", branches=[
            {"evolution": "FLAPPLE", "candyCost": 200, "evolutionItemRequirement": "ITEM_APPLE",
             "evolutionItemRequirementCost": 20, "genderRequirement": "MALE", "form": "FLAPPLE_ODD"}]),
        template(841, "FLAPPLE"),
        template(83, "FARFETCHD"),
        template(83, "FARFETCHD", "FARFETCHD_GALARIAN", [{"evolution": "SIRFETCHD", "candyCost": 50}]),
        template(865, "SIRFETCHD"),
    ]
    KEPT = {"133|Normal", "196|Normal", "470|Normal", "840|Normal", "841|Normal", "83|Normal", "83|Galarian",
            "865|Normal"}

    def test_the_candy_and_everything_else(self):
        from boxscan.gamedata import reference
        found = reference._evolutions(self.MASTER, self.KEPT)
        self.assertEqual(found, {
            "133|Normal": [
                {"to": 196, "form": "Normal", "candy": 25, "when": "day", "km": 10.0, "quest": True},
                {"to": 470, "form": "Normal", "candy": 25, "lure": "ITEM_TROY_DISK_MOSSY"}],
            # A form that the game data merges into the regular one is the regular one.
            "840|Normal": [{"to": 841, "form": "Normal", "candy": 200, "item": "ITEM_APPLE", "gender": "MALE",
                            "count": 20}],
            "83|Galarian": [{"to": 865, "form": "Normal", "candy": 50}]})
        data = reference.Reference("v", "t", {}, {}, {}, evolutions=found)
        self.assertEqual(reference.from_json(json.loads(json.dumps(reference.to_json(data)))).evolutions, found)

    def test_data_from_before_is_derived_again_from_its_originals(self):
        from boxscan.gamedata import reference
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            kept = reference.root(folder) / "abc"
            kept.mkdir(parents=True)
            (reference.root(folder) / "current").write_text("abc", encoding="utf-8")
            old = reference.to_json(reference.Reference("abc", "t", {}, {}, {}, evolves={}))
            del old["evolutions"]
            self.assertTrue(reference.outdated(old))
            (kept / reference.DERIVED).write_text(json.dumps(old), encoding="utf-8")
            # A phone app has no originals: it goes on with what it has.
            self.assertIsNone(reference.load(folder).evolutions)
            for name in reference.SOURCES:
                (kept / name).write_bytes(b"{}")
            (kept / "manifest.json").write_text(json.dumps({"version": "abc", "fetched_at": "t"}), encoding="utf-8")
            fresh = reference.Reference("abc", "t", {}, {}, {}, evolves={}, evolutions={"133|Normal": []})
            with mock.patch.object(reference, "parse", return_value=fresh) as parse:
                self.assertEqual(reference.load(folder).evolutions, {"133|Normal": []})
                self.assertEqual(reference.load(folder).evolutions, {"133|Normal": []})
            self.assertEqual(parse.call_count, 1)  # and it was written down


class NeighbourAppraisalTests(unittest.TestCase):
    """2026-12-01 live captures: swiping with the appraisal open attached the next Pokémon's bars too."""

    def test_the_iv_that_fits_the_level_is_chosen_and_the_other_marked(self):
        from boxscan.box import accuracy
        from boxscan.scan import analysis
        from boxscan.gamedata import level
        own = {"iv": {"attack": 15, "defense": 15, "stamina": 13}, "stable_seconds": 3.7}
        neighbour = {"iv": {"attack": 13, "defense": 14, "stamina": 13}, "stable_seconds": 1.4}
        individual = {"appraisals": [own, neighbour], "cp": {"value": 1071}}
        resolved = {"species": "묘두기", "form": None}
        fits = lambda data, species, iv, cp, hp, temp, form: {
            "status": level.RESOLVED if iv == own["iv"] else level.CONFLICT}
        with mock.patch.object(analysis.level, "estimate", side_effect=fits):
            chosen = analysis._choose_iv(individual, None, resolved, None, 97)
        self.assertEqual(chosen, own["iv"])
        self.assertIs(individual["appraisals"][-1], own)  # the form and the save read the last one
        self.assertTrue(neighbour["other_pokemon"])
        self.assertFalse(any("IV가 여러 개" in r for r in accuracy.gate({**individual, "species": {"value": "묘두기"}})))
        # Nothing fits (a misread CP): the one held longest, not the last.
        both = {"appraisals": [dict(own), dict(neighbour)], "cp": {"value": 1}}
        with mock.patch.object(analysis.level, "estimate", return_value={"status": level.CONFLICT}):
            self.assertEqual(analysis._choose_iv(both, None, resolved, None, 97), own["iv"])

    def test_a_misread_move_on_a_frame_with_cp_and_hp_does_not_start_a_new_pokemon(self):
        from boxscan.scan.grouping import group_frames
        def frame(n, cp, hp, fast):
            return {"frame": n, "seconds": n, "duration": 1, "cp": cp, "hp": {"current": hp, "max": hp},
                    "moves": [{"name": fast, "role": "fast", "power": 5, "boost": None, "boost_kind": None}] if fast else []}
        frames = [frame(1, 1133, 120, "안다리걸기"), frame(2, 1133, 120, "안다리걸기"), frame(3, 1133, 120, "아다리걸기"),
                  frame(4, 3119, 140, None), frame(5, 3119, 140, None)]
        first, second = group_frames(frames)
        self.assertEqual((first["frames"], second["frames"]), ([1, 2, 3], [4, 5]))
        # Another move on the same CP and HP is another Pokémon (several 근육몬 CP1133 in a row).
        others = [frame(1, 1133, 120, "안다리걸기"), frame(2, 1133, 120, "안다리걸기"),
                  frame(3, 1133, 120, "기합구슬"), frame(4, 1133, 120, "기합구슬")]
        self.assertEqual(len(group_frames(others)), 2)

    def test_the_same_charged_move_is_saved_once(self):
        from boxscan.box import review
        values = review.normalize({"species": "메타그로스", "charged_moves": ["러스터캐논", "러스터캐논"]}, None)
        self.assertEqual([m["name"] for m in values["moves"]["charged"]], ["러스터캐논"])


if __name__ == "__main__":
    unittest.main()
