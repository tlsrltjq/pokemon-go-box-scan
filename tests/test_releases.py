import json
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime, timezone
from pathlib import Path

from boxscan.battle import rankings
from boxscan.gamedata import releases
from boxscan.gamedata.reference import BaseStats, Reference

DYNAMAX = """intro
==List of Pokémon capable of Dynamaxing by release date==
{| class="roundy"
! Date
|- style=background:#FFF
| Sep 4, 2024
| {{MSP/GO|0001|Alpha}}{{MSP/GO|0002|Beta}}
| note
|- style=background:#FFF
| Nov 16, 2024
| {{MSP/GO|0003A|Gamma}}{{MSP/GO|0003L|Gamma}}
| two forms
|- style=background:#FFF
| Dec 21, 2026
| {{MSP/GO|0004A|Delta|Alolan Form}}
| upcoming
|- style=background:#FFF
| TBA
| {{MSP/GO|0005|Epsilon}}
| later
|}
==Bugs and errors==
"""
GIGANTAMAX = """==List of Gigantamax Pokémon==
{| class="sortable"
|-
| {{MSP/GO|0001GMax|Alpha}}
| Gigantamax {{GO|Alpha}}
| data-sort-value="2024-10-26" | October 26, 2024
|-<!--
| {{MSP/HOME|0009Gi|Hidden}}
| data-sort-value="YYYY-MM-DD" | -->
|-
| {{MSP/GO|0002GMax|Beta}}
| data-sort-value="2027-01-01" | January 1, 2027
|}
==References==
"""
MEGA = """==List of Mega-Evolved Pokémon==
{| class="sortable"
|-
| #0001
| {{MSP/GO|0001M|Alpha}}
| data-sort-value="Fire-Dragon" | types
| data-sort-value="2020-08-27" | August 27, 2020
|-
| rowspan=2 | #0002
| {{MSP/GO|0002MX|Beta}}
| data-sort-value="2021-01-01" rowspan=2 | January 1, 2021
|-
| {{MSP/GO|0002MY|Beta}}
| 200
|}
==List of Primal Pokémon==
{|
|-
| {{MSP/GO|0003P|Gamma}}
| data-sort-value="2023-02-18" | February 18, 2023
|}
==Updates==
"""


class ReleaseTests(unittest.TestCase):
    def test_parse_dated_tables(self):
        dynamax = releases.parse_dynamax(DYNAMAX)
        self.assertEqual([(r["dex"], r["form"], r["date"]) for r in dynamax], [
            (1, "Normal", "2024-09-04"), (2, "Normal", "2024-09-04"), (3, "*", "2024-11-16"), (3, "*", "2024-11-16"),
            (4, "Alola", "2026-12-21"), (5, "Normal", None)])
        gmax = releases.parse_gigantamax(GIGANTAMAX)
        self.assertEqual([(r["dex"], r["date"]) for r in gmax], [(1, "2024-10-26"), (2, "2027-01-01")])
        mega = releases.parse_mega(MEGA)
        self.assertEqual([(r["dex"], r["temp"], r["date"]) for r in mega], [
            (1, "MEGA", "2020-08-27"), (2, "MEGA_X", "2021-01-01"), (2, "MEGA_Y", "2021-01-01"),
            (3, "PRIMAL", "2023-02-18")])

    def test_released_by_today(self):
        listing = {"dynamax": releases.parse_dynamax(DYNAMAX), "gigantamax": releases.parse_gigantamax(GIGANTAMAX),
                   "mega": releases.parse_mega(MEGA)}
        out = releases.released(listing, date(2026, 12, 8))
        self.assertEqual(out["dynamax"], {(1, "Normal"), (2, "Normal"), (3, "*")})
        self.assertEqual(out["gigantamax"], {(1, "Normal")})
        self.assertEqual(out["mega"], {(1, "MEGA"), (2, "MEGA_X"), (2, "MEGA_Y"), (3, "PRIMAL")})
        self.assertIsNone(releases.released(None))

    def test_update_saves_and_refuses_a_changed_table(self):
        pages = {"Dynamax": DYNAMAX, "Gigantamax": GIGANTAMAX, "Mega": MEGA}

        def fetch(url):
            return next(text for key, text in pages.items() if f"title={key}" in url).encode()

        with tempfile.TemporaryDirectory() as folder, unittest.mock.patch.dict(
                releases.MINIMUM, {"dynamax": 1, "gigantamax": 1, "mega": 1}):
            data_dir = Path(folder)
            manifest = releases.update(data_dir, fetch, datetime(2026, 12, 8, tzinfo=timezone.utc))
            self.assertEqual(manifest["counts"], {"dynamax": 6, "gigantamax": 2, "mega": 4})
            saved = releases.current(data_dir)
            self.assertEqual(saved["manifest"]["version"], manifest["version"])
            pages["Dynamax"] += "\nA sentence below the tables.\n"  # an edit that changes no row makes no new version
            again = releases.update(data_dir, fetch, datetime(2026, 12, 9, tzinfo=timezone.utc))
            self.assertEqual(again["version"], manifest["version"])
            pages["Mega"] = "==List of Mega-Evolved Pokémon==\n==Updates==\n"
            with self.assertRaises(releases.ReleaseListError):
                releases.update(data_dir, fetch, datetime(2026, 12, 9, tzinfo=timezone.utc))
            self.assertEqual(releases.current(data_dir)["manifest"]["version"], manifest["version"])
            self.assertEqual(json.loads((data_dir / "releases" / manifest["version"] / "manifest.json")
                                        .read_text(encoding="utf-8"))["source"], "Bulbapedia")

    def test_rankings_use_released_forms(self):
        data = Reference("t", "", {3: [BaseStats(3, "Gamma", "Normal", 100, 100, 100),
                                       BaseStats(3, "Gamma", "Other", 100, 100, 100)]},
                         {40.0: 0.79}, {"감마몬": 3})
        known = rankings.known_dynamax(data, released={"dynamax": {(3, "*")}, "gigantamax": {(1, "Normal")}})
        self.assertEqual(known, {(3, "Normal"): {"dynamax"}, (3, "Other"): {"dynamax"}, (1, "Normal"): {"gigantamax"}})


if __name__ == "__main__":
    unittest.main()
