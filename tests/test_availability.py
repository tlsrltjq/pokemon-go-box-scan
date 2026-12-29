import json
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

from boxscan.gamedata import availability

# PvPoke's naming: one entry per form, Shadow and Mega form, each with a released flag.
POKEMON = [
    {"dex": 487, "speciesId": "giratina_altered", "released": True},
    {"dex": 487, "speciesId": "giratina_altered_shadow", "released": False},
    {"dex": 487, "speciesId": "giratina_origin", "released": True},
    {"dex": 128, "speciesId": "tauros", "released": True},
    {"dex": 128, "speciesId": "tauros_shadow", "released": True},
    {"dex": 128, "speciesId": "tauros_aqua", "released": True},
    {"dex": 128, "speciesId": "tauros_blaze", "released": False},
    {"dex": 555, "speciesId": "darmanitan_standard", "released": True},
    {"dex": 555, "speciesId": "darmanitan_galarian_standard", "released": True},
    {"dex": 555, "speciesId": "darmanitan_galarian_standard_shadow", "released": True},
    {"dex": 555, "speciesId": "darmanitan_galarian_zen", "released": False},
    {"dex": 150, "speciesId": "mewtwo", "released": True},
    {"dex": 150, "speciesId": "mewtwo_armored", "released": True},
    {"dex": 150, "speciesId": "mewtwo_mega_x", "released": True},
    {"dex": 150, "speciesId": "mewtwo_mega_y", "released": False},
    {"dex": 646, "speciesId": "kyurem", "released": True},
    {"dex": 646, "speciesId": "kyurem_white", "released": True},
    {"dex": 1007, "speciesId": "koraidon", "released": False},
    {"dex": 718, "speciesId": "zygarde", "released": True},
    {"dex": 718, "speciesId": "zygarde_10", "released": False},
    {"dex": 718, "speciesId": "zygarde_complete", "released": True},
]


def gamemaster(pokemon=POKEMON) -> bytes:
    return json.dumps({"settings": {}, "pokemon": pokemon}).encode()


def parsed(pokemon=POKEMON) -> list[dict]:
    with unittest.mock.patch.object(availability, "MINIMUM", 1):
        return availability.parse(gamemaster(pokemon))


class ParseTests(unittest.TestCase):
    def test_rows_split_the_id_into_species_form_shadow_and_mega(self):
        rows = {r["id"]: r for r in parsed()}
        self.assertEqual((rows["giratina_altered"]["form"], rows["giratina_origin"]["form"]), ("altered", "origin"))
        self.assertEqual(rows["tauros"]["form"], "")
        self.assertEqual((rows["tauros_shadow"]["form"], rows["tauros_shadow"]["shadow"]), ("", True))
        self.assertEqual(rows["darmanitan_galarian_zen"]["form"], "galarianzen")
        self.assertEqual((rows["mewtwo_mega_x"]["form"], rows["mewtwo_mega_x"]["temp"]), ("", "MEGA_X"))
        self.assertFalse(rows["koraidon"]["released"])

    def test_other_shapes_are_refused(self):
        for raw in (b"not json", b"[]", json.dumps({"settings": {}}).encode(),
                    json.dumps({"pokemon": [{"dex": 1}]}).encode()):
            with self.assertRaises(availability.AvailabilityError):
                availability.parse(raw)
        with self.assertRaises(availability.AvailabilityError):  # too few entries for the whole game
            availability.parse(gamemaster())

    def test_update_saves_a_version_and_a_failed_one_keeps_it(self):
        with tempfile.TemporaryDirectory() as folder, unittest.mock.patch.object(availability, "MINIMUM", 1):
            data_dir = Path(folder)
            self.assertIsNone(availability.current(data_dir))
            now = datetime(2026, 12, 8, 13, 16, 17, tzinfo=timezone.utc)
            asked = []
            manifest = availability.update(data_dir, fetch=lambda url: asked.append(url) or gamemaster(), now=now)
            self.assertEqual(asked, [availability.URL])
            self.assertEqual(manifest["version"], "20261208T131617Z-PvPoke")
            self.assertEqual(manifest["counts"], {"forms": len(POKEMON), "released": 15})
            changed = json.dumps({**json.loads(gamemaster()), "settings": {"another": 1}}).encode()
            again = availability.update(data_dir, fetch=lambda url: changed, now=datetime(2026, 12, 9, tzinfo=timezone.utc))
            self.assertEqual(again["version"], manifest["version"])  # the same flags in another file: no new version
            with self.assertRaises(availability.AvailabilityError):
                availability.update(data_dir, fetch=lambda url: b"{}", now=datetime(2026, 12, 9, tzinfo=timezone.utc))
            saved = availability.current(data_dir)
            self.assertEqual(saved["manifest"]["version"], manifest["version"])
            self.assertEqual(len(saved["rows"]), len(POKEMON))


class CheckerTests(unittest.TestCase):
    def setUp(self):
        # the game data's forms: "Normal" stands for the default form, named only when there are several
        forms = {487: ["Normal", "Origin"], 128: ["Normal", "Paldea_Combat", "Paldea_Aqua", "Paldea_Blaze"],
                 555: ["Normal", "Galarian_Standard", "Galarian_Zen", "Zen"], 150: ["Normal", "A"],
                 646: ["Normal", "White", "Black"], 1007: ["Normal"], 718: ["Normal", "Complete", "Complete_Ten_Percent"]}
        self.check = availability.Checker(parsed(), forms, "v1")

    def test_default_form_is_the_plain_entry_or_the_free_released_one(self):
        self.assertTrue(self.check.released(128))  # tauros
        self.assertTrue(self.check.released(487, "Normal"))  # giratina_altered, not taken by Origin
        self.assertTrue(self.check.released(487, "Origin"))
        self.assertFalse(self.check.released(1007))  # 코라이돈: in the game data, not out

    def test_forms_by_their_words_and_region(self):
        self.assertTrue(self.check.released(555, "Galarian_Standard"))
        self.assertFalse(self.check.released(555, "Galarian_Zen"))
        self.assertTrue(self.check.released(128, "Paldea_Aqua"))  # PvPoke tauros_aqua
        self.assertFalse(self.check.released(128, "Paldea_Blaze"))
        self.assertFalse(self.check.released(128, "Paldea_Combat"))  # PvPoke has no such entry
        self.assertTrue(self.check.released(150, "A"))  # 아머드 뮤츠
        self.assertTrue(self.check.released(646, "White"))
        self.assertFalse(self.check.released(646, "Black"))
        self.assertTrue(self.check.released(718, "Complete"))
        self.assertFalse(self.check.released(718, "Complete_Ten_Percent"))  # the 10% form, zygarde_10 here

    def test_shadow_and_mega_have_their_own_flags(self):
        self.assertTrue(self.check.released(128, shadow=True))
        self.assertFalse(self.check.released(487, "Normal", shadow=True))
        self.assertTrue(self.check.released(555, "Galarian_Standard", shadow=True))
        self.assertFalse(self.check.released(555, "Normal", shadow=True))
        self.assertTrue(self.check.released(150, temp="MEGA_X"))
        self.assertFalse(self.check.released(150, temp="MEGA_Y"))
        self.assertFalse(self.check.released(128, temp="MEGA"))

    def test_checker_needs_a_saved_list(self):
        self.assertIsNone(availability.checker(None, None))


if __name__ == "__main__":
    unittest.main()
