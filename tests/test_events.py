import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from boxscan.gamedata import events

from test_raid import reference

NOW = datetime(2026, 11, 26, 18, 30)


def event_list() -> list:
    """A synthetic events.json in ScrapedDuck's shape (fake species names: Flame, Wave, Leaf)."""
    return [
        {"eventID": "mega-wave", "name": "Mega Wave in Mega Raids", "eventType": "raid-battles", "heading": "Raid Battles",
         "link": "https://leekduck.com/events/mega-wave/", "image": "https://example.test/a.jpg",
         "start": "2026-11-25T06:00:00.000", "end": "2026-12-01T22:00:00.000",
         "extraData": {"raidbattles": {"bosses": [{"name": "Mega Wave", "canBeShiny": True},
                                                  {"name": "Shadow Flame (Incarnate)", "canBeShiny": False},
                                                  {"name": "Unknownmon"}], "shinies": []},
                       "generic": {"hasSpawns": False}}},
        {"eventID": "raidhour", "name": "Flame Raid Hour", "eventType": "raid-hour", "heading": "Raid Hour",
         "start": "2026-11-26T18:00:00.000", "end": "2026-11-26T19:00:00.000", "extraData": {}},
        {"eventID": "spotlight", "name": "Leaf Spotlight Hour", "eventType": "pokemon-spotlight-hour",
         "start": "2026-12-02T18:00:00.000", "end": "2026-12-02T19:00:00.000",
         "extraData": {"spotlight": {"name": "Alolan Leaf", "bonus": "2× Catch Candy", "canBeShiny": True}}},
        {"eventID": "cd", "name": "Wave Community Day", "eventType": "community-day",
         "start": "2026-12-06T14:00:00.000", "end": "2026-12-06T17:00:00.000",
         "extraData": {"communityday": {"spawns": [{"name": "Wave"}], "bonuses": [{"text": "3× Stardust"}]}}},
        {"eventID": "gbl", "name": "GO Battle League", "eventType": "go-battle-league",
         "start": "2026-12-01T21:00:00.000Z", "end": "2026-12-08T21:00:00.000Z"},
        {"eventID": "old", "name": "Old Event", "eventType": "event", "start": "2026-11-01T10:00:00.000",
         "end": "2026-11-10T10:00:00.000"},
        {"eventID": "tba", "name": "Announced", "eventType": "event", "start": None, "end": None},
        "junk", {"name": "no id"}, {"eventID": "bad", "name": "Bad date", "start": "soon", "end": "later"},
    ]


def fetch_events(calls=None, data=None):
    def fetch(url):
        if calls is not None:
            calls.append(url)
        return json.dumps(event_list() if data is None else data).encode()
    return fetch


class EventTests(unittest.TestCase):
    def test_parse_keeps_dated_events_and_reads_local_and_utc_times(self):
        parsed = {e["id"]: e for e in events.parse(json.dumps(event_list()).encode())}
        self.assertEqual(sorted(parsed), ["cd", "gbl", "mega-wave", "old", "raidhour", "spotlight"])
        self.assertEqual(parsed["raidhour"]["start"], datetime(2026, 11, 26, 18, 0))  # local wall-clock time
        utc = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        self.assertEqual(parsed["gbl"]["start"], utc)  # "Z" times become this computer's local time
        for bad in (b"not json", b'{"events": []}'):
            with self.subTest(bad=bad), self.assertRaises(events.EventListError):
                events.parse(bad)

    def test_view_orders_by_status_and_maps_pokemon_to_korean(self):
        listing = {"manifest": {"version": "v", "source": "ScrapedDuck", "source_home": "h", "fetched_at": "t"},
                   "events": events.parse(json.dumps(event_list()).encode())}
        view = events.view(listing, reference(), now=NOW)
        ids = [e["id"] for e in view["events"]]
        self.assertNotIn("old", ids)  # ended more than a day ago
        self.assertEqual(ids[:2], ["mega-wave", "raidhour"])  # on now, by start
        by_id = {e["id"]: e for e in view["events"]}
        self.assertEqual((by_id["raidhour"]["status"], by_id["spotlight"]["status"]), ("live", "upcoming"))
        mega = by_id["mega-wave"]
        self.assertEqual((mega["type_name"], mega["raid"]), ("레이드 보스", True))
        self.assertEqual([b["name"] for b in mega["bosses"]], ["메가물몬", "그림자 불꽃몬", "Unknownmon"])
        self.assertEqual((mega["bosses"][0]["temp"], mega["bosses"][0]["shiny"], mega["bosses"][0]["dex"]), ("MEGA", True, 2))
        self.assertEqual((mega["bosses"][1]["species"], mega["bosses"][1]["shadow"]), ("불꽃몬", True))
        self.assertFalse(mega["bosses"][2]["mapped"])  # unknown names stay as published
        spotlight = by_id["spotlight"]["spotlight"]
        self.assertEqual((spotlight["name"], spotlight["bonus"]), ("풀몬 (알로라)", "2× Catch Candy"))
        self.assertEqual((by_id["cd"]["spawns"], by_id["cd"]["bonuses"]), (["물몬"], ["3× Stardust"]))
        self.assertEqual(by_id["gbl"]["type_name"], "GO 배틀리그")
        self.assertEqual(by_id["raidhour"]["start"], "2026-11-26T18:00")
        self.assertEqual(events.view(None, reference()), {"version": None, "events": []})
        self.assertEqual(events.pokemon("Mega Wave Y", reference())["name"], "메가물몬Y")
        self.assertEqual(events.pokemon("Primal Leaf", reference())["name"], "원시풀몬")

    def test_a_costume_keeps_the_species(self):
        for published in ("Costumed Wave", "costumed Wave", "Holiday Wave", "Winter Attire Wave",
                          "Holiday Attire Wave", "Wave wearing a holiday ribbon"):
            with self.subTest(published=published):
                mapped = events.pokemon(published, reference())
                self.assertEqual((mapped["name"], mapped["species"], mapped["dex"]), ("물몬 (의상)", "물몬", 2))
        self.assertEqual(events.pokemon("Shadow Wave", reference())["name"], "그림자 물몬")  # not a costume
        self.assertEqual(events.pokemon("Holiday Unknownmon", reference())["name"], "Holiday Unknownmon")

    def test_the_form_in_brackets_is_kept_when_the_game_data_has_it(self):
        """2026-12-30: "Tornadus (Therian)" was read as the regular 토네로스."""
        from boxscan.gamedata.reference import BaseStats
        data = reference()
        for form in ("Therian", "Crowned_Sword"):
            data.stats[2].append(BaseStats(2, "Wave", form, 200, 150, 160))
        for published, name, form in (("Wave (Therian)", "물몬 (영물폼)", "Therian"),
                                      ("Shadow Wave (Therian Forme)", "그림자 물몬 (영물폼)", "Therian"),
                                      ("Wave (Crowned Sword)", "물몬 (Crowned_Sword)", "Crowned_Sword"),
                                      ("Holiday Wave (Therian)", "물몬 (영물폼) (의상)", "Therian"),
                                      ("Wave (Incarnate)", "물몬", None), ("Wave (Normal)", "물몬", None),
                                      ("Wave (1/3)", "물몬", None), ("Wave ()", "물몬", None), ("Wave", "물몬", None),
                                      ("Flame (Therian)", "불꽃몬", None)):  # no such form of this species
            with self.subTest(published=published):
                mapped = events.pokemon(published, data)
                self.assertEqual((mapped["name"], mapped["form"], mapped["mapped"]), (name, form, True))
        named = events.featured("Wave (Therian Forme) and Flame Raid Hour", data)
        self.assertEqual([(p["name"], p["form"]) for p in named], [("물몬 (영물폼)", "Therian"), ("불꽃몬", None)])
        self.assertEqual(events.pokemon("Unknownmon (Therian)", data)["name"], "Unknownmon (Therian)")
        # "Formes" after the last name is said of all the names before it; "Forme" only of its own.
        self.assertEqual([p["form"] for p in events.featured("Wave, Wave (Therian Formes) and Wave Raid Hour", data)],
                         ["Therian", "Therian", None])
        self.assertEqual([p["form"] for p in events.featured("Wave and Wave (Therian Forme) Raid Hour", data)],
                         [None, "Therian"])

    def test_shadow_raid_rotation_marks_its_bosses_shadow(self):
        rotation = {"eventID": "s", "name": "Shadow Wave in Shadow Raids", "eventType": "raid-battles",
                    "start": "2026-11-16T06:00:00.000", "end": "2026-12-01T22:00:00.000",
                    "extraData": {"raidbattles": {"bosses": [{"name": "Wave (Incarnate)"}, {"name": "Unknownmon"}]}}}
        listing = {"manifest": {"version": "v", "source": "ScrapedDuck", "source_home": "h", "fetched_at": "t"},
                   "events": events.parse(json.dumps([rotation]).encode())}
        bosses = events.view(listing, reference(), now=NOW)["events"][0]["bosses"]
        self.assertEqual([(b["name"], b["shadow"]) for b in bosses], [("그림자 물몬", True), ("Unknownmon", True)])

    def test_a_rotation_without_bosses_takes_them_from_its_title(self):
        """2026-12-30: the source left "bosses" empty for 토네로스·볼트로스·랜드로스 (영물폼); only the title and
        the shiny list named them."""
        from boxscan.gamedata.reference import BaseStats
        data = reference()
        for pokemon_id, name in ((1, "Flame"), (2, "Wave")):
            data.stats[pokemon_id].append(BaseStats(pokemon_id, name, "Therian", 200, 150, 160))

        def bosses(title, kind="raid-battles", raid=None):
            raid = {"bosses": [], "shinies": [{"name": "Wave (Therian)"}, {"name": "Wave"}]} if raid is None else raid
            event = {"eventID": "r", "name": title, "eventType": kind, "start": "2026-11-26T06:00:00.000",
                     "end": "2026-12-01T22:00:00.000", "extraData": {"raidbattles": raid}}
            return events.raid_bosses(events.parse(json.dumps([event]).encode())[0], data)

        found = bosses("Flame, Wave, and Mr. Leaf (Therian Formes) in 5-star Raid Battles")
        self.assertEqual([(b["name"], b["form"], b["shiny"]) for b in found],
                         [("불꽃몬 (영물폼)", "Therian", False), ("물몬 (영물폼)", "Therian", True), ("풀몬", None, False)])
        self.assertEqual([(b["name"], b["shadow"]) for b in bosses("Shadow Flame in Shadow Raids")],
                         [("그림자 불꽃몬", True)])
        self.assertEqual([(b["species"], b["temp"]) for b in bosses("Mega Wave in Mega Raids", raid={})],
                         [("물몬", "MEGA")])
        self.assertEqual(bosses("Legendary Raids"), [])  # names nobody
        self.assertEqual(bosses("Flame Raid Hour", kind="raid-hour"), [])  # only rotations are compared with the list
        self.assertEqual([b["name"] for b in bosses("Flame in 5-star Raid Battles", raid={"bosses": [{"name": "Wave"}]})],
                         ["물몬"])  # published bosses come first

    def test_update_keeps_the_previous_calendar_when_a_download_fails(self):
        with TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.assertIsNone(events.current(data_dir))
            calls = []
            manifest = events.update(data_dir, fetch=fetch_events(calls), now=datetime(2026, 11, 26, tzinfo=timezone.utc))
            self.assertEqual(calls, [events.SOURCE_URL, events.LINEUP_URL])
            self.assertEqual((manifest["count"], manifest["credit"]), (6, events.CREDIT))
            stored = events.current(data_dir)
            self.assertEqual(stored["manifest"]["version"], manifest["version"])
            self.assertEqual(len(stored["events"]), 6)

            def offline(url):
                raise OSError("offline")
            for broken in (offline, fetch_events(data={"x": 1}), fetch_events(data=[])):
                with self.subTest(broken=broken), self.assertRaises((OSError, ValueError)):
                    events.update(data_dir, fetch=broken, now=datetime(2026, 11, 27, tzinfo=timezone.utc))
            again = events.update(data_dir, fetch=fetch_events(), now=datetime(2026, 11, 28, tzinfo=timezone.utc))
            self.assertEqual(again["version"], manifest["version"])  # it says the same: no new version
            self.assertEqual(events.current(data_dir)["manifest"]["version"], manifest["version"])
            for day in range(1, 15):  # old downloads are pruned
                another = [{"eventID": "a", "name": f"Event {day}", "eventType": "event", "start": "2026-11-26T18:00:00.000"}]
                events.update(data_dir, fetch=fetch_events(data=another), now=datetime(2026, 12, day, tzinfo=timezone.utc))
            folders = [p for p in events.root(data_dir).iterdir() if p.is_dir()]
            self.assertEqual(len(folders), events.KEEP_VERSIONS)

    def test_the_calendar_says_when_it_changes_next(self):
        """Until then an open page is right; from then on it asks again (web/lists.js)."""
        with TemporaryDirectory() as temporary:
            events.update(Path(temporary), fetch=fetch_events(), now=datetime(2026, 11, 26, tzinfo=timezone.utc))
            saved = events.current(Path(temporary))
        times = sorted({e[side] for e in saved["events"] for side in ("start", "end") if e[side]})
        self.assertGreater(len(times), 3)
        just_before = times[1] - timedelta(minutes=1)
        self.assertEqual(events.next_change(saved, just_before), times[1].isoformat(timespec="minutes"))
        self.assertEqual(events.next_change(saved, times[1]), times[2].isoformat(timespec="minutes"))
        self.assertEqual(events.view(saved, None, now=just_before)["until"], times[1].isoformat(timespec="minutes"))
        lineup = {"events": [], "lineups": [{"start": just_before, "end": None}]}
        self.assertEqual(events.next_change(lineup, times[0]), just_before.isoformat(timespec="minutes"))
        self.assertEqual((events.next_change(saved, times[-1]), events.next_change(None)), (None, None))


if __name__ == "__main__":
    unittest.main()


class FeaturedTests(unittest.TestCase):
    def test_pokemon_named_in_the_title_only(self):
        from boxscan.gamedata.reference import BaseStats, Reference
        stats = {895: [BaseStats(895, "Regidrago", "Normal", 1, 1, 1)], 615: [BaseStats(615, "Cryogonal", "Normal", 1, 1, 1)],
                 641: [BaseStats(641, "Tornadus", "Normal", 1, 1, 1)], 642: [BaseStats(642, "Thundurus", "Normal", 1, 1, 1)],
                 27: [BaseStats(27, "Sandshrew", "Normal", 1, 1, 1)], 250: [BaseStats(250, "Ho_Oh", "Normal", 1, 1, 1)]}
        data = Reference("t", "", stats, {1.0: 0.1}, {"레지드래고": 895, "프리지오": 615, "토네로스": 641, "볼트로스": 642,
                                                     "모래두지": 27, "칠색조": 250})
        names = lambda title: [p["name"] for p in events.featured(title, data)]
        self.assertEqual(names("Regidrago Raid Hour"), ["레지드래고"])
        self.assertEqual(names("Dynamax Cryogonal during Max Monday"), ["다이맥스 프리지오"])
        self.assertEqual(names("Dynamax Alolan Sandshrew during Max Monday"), ["다이맥스 모래두지 (알로라)"])
        self.assertEqual(names("Tornadus (Therian Forme) and Thundurus (Therian Forme) Raid Hour"), ["토네로스", "볼트로스"])
        self.assertEqual(names("Ho-Oh Raid Hour"), ["칠색조"])
        self.assertEqual(names("Twilight Wishes"), [])
        self.assertEqual(names("GO Pass: December"), [])


class PageTierTests(unittest.TestCase):
    def test_tier_is_read_from_a_max_battle_event_page(self):
        page = b"<p>The following Pok\xc3\xa9mon will appear in <strong>six-star</strong> Max Battles!</p>"
        self.assertEqual(events.page_tier(page), "gmax")
        self.assertEqual(events.page_tier(b"<li>Dynamax Deino will appear in one-star Max Battles</li>"), "1")
        self.assertIsNone(events.page_tier(b"Max Monday: catch Dynamax Cryogonal"))  # no tier on the page
        both = b"appear in one-star Max Battles ... appear in three-star Max Battles"
        self.assertIsNone(events.page_tier(both))  # several tiers: left to the guess

    def test_update_reads_pages_of_near_max_battle_events_only(self):
        from datetime import datetime, timezone
        feed = json.dumps([
            {"eventID": "a", "name": "Gigantamax X Max Battle Day", "eventType": "max-battles",
             "link": "https://leekduck.com/events/a/", "start": "2026-12-05T14:00:00.000", "end": "2026-12-05T17:00:00.000"},
            {"eventID": "b", "name": "Dynamax Y during Max Monday", "eventType": "max-mondays",
             "link": "https://leekduck.com/events/b/", "start": "2027-01-04T06:00:00.000", "end": "2027-01-04T21:00:00.000"},
            {"eventID": "c", "name": "Raid Hour", "eventType": "raid-hour",
             "link": "https://leekduck.com/events/c/", "start": "2026-12-02T18:00:00.000", "end": "2026-12-02T19:00:00.000"},
        ]).encode()
        asked = []

        def fetch(url):
            asked.append(url)
            if url == events.SOURCE_URL:
                return feed
            return b"will appear in six-star Max Battles!"

        with TemporaryDirectory() as folder:
            manifest = events.update(Path(folder), fetch, now=datetime(2026, 11, 29, 11, 0, tzinfo=timezone.utc))
            self.assertEqual(asked, [events.SOURCE_URL, "https://leekduck.com/events/a/",  # not b (5 weeks), not c
                                     events.LINEUP_URL])
            self.assertEqual(manifest["page_tiers"], 1)
            listing = events.current(Path(folder))
            self.assertEqual(listing["page_tiers"], {"a": "gmax"})
            shown = events.view(listing, None, now=datetime(2026, 11, 29, 20, 0))
            self.assertEqual({e["id"]: e["page_tier"] for e in shown["events"]}, {"a": "gmax", "b": None, "c": None})


# A synthetic event page in the shape of LeekDuck's (2026-12-08): a "Raids" section with one heading per tier.
EVENT_PAGE = """<h2 id="spawns" class="event-section-header">Spawns</h2><ul><li><div class="pkmn-name">Leaf</div></li></ul>
<h2 id="raids" class="event-section-header raids">
Raids <img src="raids.png" /></h2><p>The following Pok&eacute;mon will appear in raids.</p>
<h3 id="one-star-raids">One-Star Raids</h3><ul class="pkmn-list-flex -cp">
<li class="pkmn-list-item"><div class="pkmn-name">Mr. Leaf</div><div class="raid-cp"><dl><dt>Level 20</dt><dd>660</dd></dl></div></li>
</ul><h3 id="three-star-raids">Three-Star Raids</h3><ul class="pkmn-list-flex -cp">
<li class="pkmn-list-item"><div class="pkmn-name">Wave</div></li><li class="pkmn-list-item"><div class="pkmn-name">Alolan Flame</div></li>
<li class="pkmn-list-item"><div class="pkmn-name">Wave</div></li>
</ul><h3 id="five-star-raids">Five-Star Raids*</h3><ul><li><div class="pkmn-name">Flame</div></li></ul>
<h3>Shadow Three-Star Raids</h3><ul><li><div class="pkmn-name">Flame</div></li></ul>
<h2 id="research">Research</h2><h3>Three-Star Raids</h3><ul><li><div class="pkmn-name">Unknownmon</div></li></ul>
""".encode()


class LineupTests(unittest.TestCase):
    """LeekDuck's raid lineup file (raids/manifest.json), in its 2026-12-15 shape."""

    def test_descriptions_give_one_and_three_star_bosses(self):
        self.assertEqual(events.lineup_raids(
            "Sableye, Meditite, Timburr, and Yamask in 1-star raids; Wobbuffet, Chimecho, and Hisuian Braviary in "
            "3-star raids; Latias and Latios in 5-star raids; Mega Gengar in Mega raids"),
            {"1": ["Sableye", "Meditite", "Timburr", "Yamask"], "3": ["Wobbuffet", "Chimecho", "Hisuian Braviary"]})
        self.assertEqual(events.lineup_raids("Mega Latios in Mega Raids."), {})
        self.assertEqual(events.lineup_raids("Raichu and Garchomp in 3-star raids."), {"3": ["Raichu", "Garchomp"]})
        # 2026-12-30: the full stop of a name is not the end of the sentence
        self.assertEqual(events.lineup_raids("Mime Jr. and Hoothoot in 1-star raids; Galarian Mr. Mime, Aggron, and "
                                             "Mr. Rime in 3-star raids. Lugia in 5-star raids."),
                         {"1": ["Mime Jr.", "Hoothoot"], "3": ["Galarian Mr. Mime", "Aggron", "Mr. Rime"]})

    def test_lineups_use_the_local_wall_clock_and_skip_shadow_and_bossless_ones(self):
        data = json.dumps({"regular_raids": [
            {"slug": "a", "title": "A", "description": "Wave in 3-star raids", "local_time": True,
             "start_date": "2026-12-15 06:00:00 -0800", "end_date": "2026-12-15 20:00:00 -0800"},
            {"slug": "b", "title": "B", "description": "Flame in 5-star raids", "local_time": True,
             "start_date": "2026-12-16 06:00:00 -0800", "end_date": "2026-12-22 22:00:00 -0800"},
            {"slug": "c", "description": "Wave in 1-star raids", "local_time": False,
             "start_date": "2026-12-15 06:00:00 -0800", "end_date": None},
            {"slug": "d", "description": "Wave in 1-star raids", "start_date": "soon"}, "junk"],
            "shadow_raids": [{"slug": "s", "description": "Shadow Wave in 3-star Shadow Raids",
                              "start_date": "2026-12-01 06:00:00 -0800", "end_date": "2027-01-05 20:00:00 -0800"}]}).encode()
        found = {e["id"]: e for e in events.lineups(data)}
        self.assertEqual(sorted(found), ["lineup:a", "lineup:c"])
        self.assertEqual((found["lineup:a"]["start"], found["lineup:a"]["end"]),
                         (datetime(2026, 12, 15, 6, 0), datetime(2026, 12, 15, 20, 0)))
        utc = datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        self.assertEqual((found["lineup:c"]["start"], found["lineup:c"]["end"]), (utc, None))
        self.assertEqual(found["lineup:a"]["raids"], {"3": ["Wave"]})
        self.assertEqual(events.lineups(b"not json"), [])

    def test_update_keeps_the_previous_lineups_when_their_download_fails(self):
        lineup = json.dumps({"regular_raids": [{"slug": "a", "title": "A", "description": "Wave in 3-star raids",
                                                "start_date": "2026-12-15 06:00:00 -0800",
                                                "end_date": "2026-12-15 20:00:00 -0800", "local_time": True}]}).encode()
        offline = []

        def fetch(url):
            if url == events.LINEUP_URL:
                if offline:
                    raise OSError("offline")
                return lineup
            return json.dumps(event_list()).encode()

        with TemporaryDirectory() as folder:
            manifest = events.update(Path(folder), fetch, now=datetime(2026, 12, 14, 22, 0, tzinfo=timezone.utc))
            self.assertEqual(manifest["raid_lineups"], 1)
            self.assertEqual([e["id"] for e in events.current(Path(folder))["lineups"]], ["lineup:a"])
            offline.append(True)
            manifest = events.update(Path(folder), fetch, now=datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc))
            self.assertEqual(manifest["raid_lineups"], 1)
            self.assertEqual([e["id"] for e in events.current(Path(folder))["lineups"]], ["lineup:a"])


class PageRaidTests(unittest.TestCase):
    def test_one_and_three_star_bosses_are_read_from_the_raids_section(self):
        self.assertEqual(events.page_raids(EVENT_PAGE), {"1": ["Mr. Leaf"], "3": ["Wave", "Alolan Flame"]})
        self.assertEqual(events.page_raids(b"<h2>Spawns</h2><h3>Three-Star Raids</h3><div class='pkmn-name'>Wave</div>"), {})
        self.assertEqual(events.page_raids(b'<h2 id="raids">Raids</h2><h3>Five-Star Raids</h3>'), {})

    def test_update_reads_the_pages_of_events_on_now_and_keeps_the_last_reading_when_a_page_fails(self):
        feed = json.dumps([
            {"eventID": "fest", "name": "Celebration Event", "eventType": "event", "link": "https://leekduck.com/events/fest/",
             "start": "2026-12-08T10:00:00.000", "end": "2026-12-14T20:00:00.000"},
            {"eventID": "far", "name": "Far Event", "eventType": "event", "link": "https://leekduck.com/events/far/",
             "start": "2027-01-20T10:00:00.000", "end": "2027-01-24T20:00:00.000"},
            {"eventID": "elsewhere", "name": "Other Site", "eventType": "event", "link": "https://example.test/x/",
             "start": "2026-12-08T10:00:00.000", "end": "2026-12-14T20:00:00.000"},
        ]).encode()
        asked, offline = [], []

        def fetch(url):
            asked.append(url)
            if url == events.SOURCE_URL:
                return feed
            if offline:
                raise OSError("offline")
            return EVENT_PAGE

        now = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)
        with TemporaryDirectory() as folder:
            manifest = events.update(Path(folder), fetch, now=now)
            self.assertEqual(asked, [events.SOURCE_URL, "https://leekduck.com/events/fest/", events.LINEUP_URL])
            self.assertEqual(manifest["page_raids"], 1)
            listing = events.current(Path(folder))
            self.assertEqual(listing["page_raids"], {"fest": {"1": ["Mr. Leaf"], "3": ["Wave", "Alolan Flame"]}})
            offline.append(True)
            events.update(Path(folder), fetch, now=now.replace(minute=30))
            self.assertEqual(events.current(Path(folder))["page_raids"], listing["page_raids"])
            shown = events.view(listing, reference(), now=datetime(2026, 12, 8, 12, 0))
            fest = next(e for e in shown["events"] if e["id"] == "fest")
            self.assertEqual([(b["name"], b["tier"], b["mapped"]) for b in fest["page_raids"]],
                             [("Mr. Leaf", "1", False), ("물몬", "3", True), ("불꽃몬 (알로라)", "3", True)])
