import unittest
from types import SimpleNamespace
from unittest import mock

from boxscan import autosave, evolution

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
                mock.patch.object(autosave.accuracy, "_duplicates", return_value=set()), \
                mock.patch.object(autosave.review, "normalize", return_value=values):
            (item,), _ = autosave.plan("s", [individual], box, DATA)
        self.assertEqual((item["status"], item["action"], item["target"]["id"]), ("check", "update", "a"))
        self.assertIn("진화 의심: 박스의 미뇽 01번", item["reasons"][0])

class EvolvesTests(unittest.TestCase):
    """Which species evolve further (spec 6.3: they get no management number)."""

    def test_forms_that_evolve_into_another_species(self):
        from boxscan import reference
        from boxscan.reference import BaseStats, Reference

        def template(number, name, form=None, branches=()):
            settings = {"pokemonId": name, "evolutionBranch": list(branches)}
            if form:
                settings["form"] = form
            return {"templateId": f"V{number:04d}_POKEMON_{form or name}", "data": {"pokemonSettings": settings}}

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


if __name__ == "__main__":
    unittest.main()
