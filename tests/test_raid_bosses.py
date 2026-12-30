"""Current raid boss list: download cache, mapping, recommendation cache, API and page.

Only synthetic boss lists and a synthetic reference are used; nothing goes to the internet.
"""
import json
import math
import threading
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from boxscan.gamedata import download, events
from boxscan.battle import boss_calendar, boss_recommend, bosses, common, raid
from boxscan.box.box import BoxStore
from boxscan.gamedata.reference import BaseStats
from boxscan.server.routes.bosses import identity
from test_max_battle import reference as max_reference

CPM_20 = 0.5974


def catch_cp(attack, defense, stamina):
    return math.floor((attack + 15) * math.sqrt(defense + 15) * math.sqrt(stamina + 15) * CPM_20 ** 2 / 10)


def reference():
    """The raid test reference with game-master-style names, a regional form, a mega and CPM 20."""
    data = max_reference()
    data.stats = {1: [BaseStats(1, "Flame", "Normal", 200, 150, 200), BaseStats(1, "Flame", "Alola", 210, 140, 200)],
                  2: [BaseStats(2, "Wave", "Normal", 180, 160, 180)],
                  3: [BaseStats(3, "Mr_Leaf", "Normal", 170, 170, 170)],
                  4: [BaseStats(4, "Nameless", "Normal", 100, 100, 100)]}
    data.cpm = {**data.cpm, 20.0: CPM_20}
    data.learnsets = {**data.learnsets, "1|Alola": data.learnsets["1|Normal"]}
    data.types = {**data.types, "1|Alola": ["FIRE", "GRASS"], "2|MEGA": ["WATER", "DRAGON"]}
    data.temp_stats = {2: {"MEGA": BaseStats(2, "Wave", "Mega", 260, 200, 180)}}
    data.temp_boosts = {"same_type": 1.3, "different_type": 1.1, "special_move": [1.0], "types": {}}
    return data


def raid_item(pokemon, form=None, cp=None, korean=None):
    return {"id": pokemon, "form": form, "costume": None, "level": None,
            "names": {"English": pokemon.title(), "Korean": korean},
            "types": ["Fire"], "cpRange": [cp - 80, cp] if cp else None, "shiny": True}


def raid_list():
    return {"currentList": {
        "lvl5": [raid_item("FLAME", "FLAME", catch_cp(200, 150, 200))],
        "lvl3": [raid_item("FLAME", "FLAME_ALOLA", catch_cp(210, 140, 200))],
        "lvl1": [raid_item("MR_LEAF", "MR_LEAF_FESTIVAL_HAT", catch_cp(170, 170, 170))],  # costume
        "mega": [raid_item("WAVE", "WAVE_MEGA", catch_cp(180, 160, 180))],
        "shadow_lvl3": [raid_item("FLAME", "FLAME", catch_cp(200, 150, 200))],
        "lvl9": [raid_item("FLAME", "FLAME")],                                   # unknown level
        "legendary_mega": [raid_item("UNKNOWNMON", "UNKNOWNMON_MEGA")],          # unknown species
        "ex": [raid_item("WAVE", "WAVE_ORIGIN", 9999)],                          # unknown form
        "ultra_beast": [raid_item("NAMELESS", "NAMELESS")],                      # no Korean name
    }}


def max_list(empty=False):
    return {"currentList": [] if empty else {
        "tier_1": [{"id": "WAVE", "names": {"English": "Wave"}, "types": ["Water"],
                    "cpRange": [1, catch_cp(180, 160, 180)], "level": 1}],
        "tier_3": [{"id": "FLAME", "names": {"English": "Alolan Flame"}, "types": ["Fire"],
                    "cpRange": [1, catch_cp(210, 140, 200)], "level": 3}],
    }}


def fake_fetch(raids=None, maxes=None, fail_max=False, calls=None):
    def fetch(url):
        if calls is not None:
            calls.append(url)
        if url.endswith("raidboss.json"):
            return json.dumps(raids or raid_list()).encode()
        if url.endswith("events.json"):
            from test_events import event_list
            return json.dumps(event_list()).encode()
        if url.endswith("research.json"):
            from test_research import research_list
            return json.dumps(research_list()).encode()
        if fail_max:
            raise OSError("max list offline")
        return json.dumps(maxes or max_list()).encode()
    return fetch


def by_label(bosses):
    return {(b["source"]["level"], b["source"]["id"]): b for b in bosses}


class ParseAndMapTests(unittest.TestCase):
    def setUp(self):
        self.data = reference()
        self.raids = [bosses.map_boss(self.data, e) for e in bosses.parse_raids(raid_list())]
        self.found = by_label(self.raids)

    def test_species_form_mega_tier_and_shadow(self):
        five = self.found[("lvl5", "FLAME")]
        self.assertEqual((five["status"], five["species"], five["form"], five["tier"], five["shadow"]),
                         ("ok", "불꽃몬", None, "5", False))
        alola = self.found[("lvl3", "FLAME")]
        self.assertEqual((alola["form"], alola["form_name"], alola["types"]), ("Alola", "알로라의 모습", ["불꽃", "풀"]))
        mega = self.found[("mega", "WAVE")]
        self.assertEqual((mega["temp"], mega["tier"], mega["label"], mega["types"]), ("MEGA", "mega", "메가물몬", ["물", "드래곤"]))
        shadow = self.found[("shadow_lvl3", "FLAME")]
        self.assertEqual((shadow["tier"], shadow["shadow"], shadow["label"]), ("3", True, "그림자 불꽃몬"))

    def test_costume_uses_the_regular_stats_when_the_cp_range_matches(self):
        costume = self.found[("lvl1", "MR_LEAF")]
        self.assertEqual((costume["status"], costume["species"], costume["form"], costume["variant"]),
                         ("ok", "풀몬", None, "Festival_Hat"))
        self.assertIn("CP 범위 일치", costume["notes"][0])

    def test_failures_are_kept_with_a_reason(self):
        reasons = {key: b["reason"] for key, b in self.found.items() if b["status"] == "failed"}
        self.assertEqual(set(reasons), {("lvl9", "FLAME"), ("legendary_mega", "UNKNOWNMON"), ("ex", "WAVE"),
                                        ("ultra_beast", "NAMELESS")})
        self.assertIn("등급", reasons[("lvl9", "FLAME")])
        self.assertIn("UNKNOWNMON", reasons[("legendary_mega", "UNKNOWNMON")])
        self.assertIn("Origin", reasons[("ex", "WAVE")])
        self.assertIn("한국어 이름", reasons[("ultra_beast", "NAMELESS")])

    def test_cp_mismatch_is_reported(self):
        item = raid_item("FLAME", "FLAME", catch_cp(200, 150, 200) + 50)
        boss = bosses.map_boss(self.data, bosses.parse_raids({"currentList": {"lvl5": [item]}})[0])
        self.assertEqual(boss["status"], "ok")
        self.assertTrue(any("다릅니다" in note for note in boss["notes"]))

    def test_max_battles_map_tiers_and_regional_names(self):
        maxes = [bosses.map_boss(self.data, e, "max") for e in bosses.parse_max(max_list())]
        self.assertEqual([(b["species"], b["tier"], b["form"]) for b in maxes], [("물몬", "1", None), ("불꽃몬", "3", "Alola")])
        self.assertEqual(bosses.parse_max(max_list(empty=True)), [])

    def test_bad_files_are_rejected(self):
        with self.assertRaises(bosses.BossListError):
            bosses._decode("raidboss.json", b"not json")
        with self.assertRaises(bosses.BossListError):
            bosses._decode("raidboss.json", b'{"list": []}')


KST = timezone(timedelta(hours=9))


def rotation(event_id, name, bosses, start, end, kind="raid-battles"):
    return {"eventID": event_id, "name": name, "eventType": kind, "start": start, "end": end,
            "extraData": {"raidbattles": {"bosses": [{"name": b} for b in bosses]}}}


def calendar(rotations):
    return {"manifest": {"version": "cal", "fetched_at": "2026-11-29T07:00:00+00:00"},
            "events": events.parse(json.dumps(rotations).encode())}


class CalendarCheckTests(unittest.TestCase):
    """The saved list against the saved calendar, in a fixed local time zone (UTC+9)."""

    def setUp(self):
        manifest = {"version": "v", "source": "s", "fetched_at": "2026-11-26T15:00:00+00:00",  # 11-27 00:00 local
                    "files": {"raidboss.json": {"url": "u"}}}
        self.data = reference()
        self.listing = bosses.mapped(self.data, {"manifest": manifest, "raids": bosses.parse_raids(raid_list()),
                                                 "max_battles": []})
        self.now = datetime(2026, 11, 29, 18, 0)

    def check(self, rotations):
        return boss_calendar.calendar_check(self.listing, calendar(rotations), self.data, now=self.now, tz=KST)

    def test_listed_bosses_of_rotations_that_started_before_the_fetch_are_fine(self):
        result = self.check([rotation("a", "Flame in 5-star Raid Battles", ["Flame"],
                                      "2026-11-25T06:00:00.000", "2026-12-01T22:00:00.000")])
        self.assertEqual(result["list_fetched_at"], "2026-11-27T00:00")  # UTC fetch time shown in local time
        self.assertEqual(result["calendar_fetched_at"], "2026-11-29T16:00")
        self.assertEqual((result["started_after_fetch"], result["missing"], result["not_in_calendar"]), ([], [], []))

    def test_rotation_after_the_fetch_missing_bosses_and_ended_bosses(self):
        result = self.check([
            rotation("five", "Flame in 5-star Raid Battles", ["Flame"], "2026-11-25T06:00:00.000", "2026-12-01T22:00:00.000"),
            rotation("new", "Mega Mr. Leaf in Mega Raids", ["Mega Mr. Leaf"], "2026-11-27T06:00:00.000", "2026-12-01T22:00:00.000"),
            # shadow rotations publish their bosses without "Shadow"
            rotation("shadow", "Shadow Wave in Shadow Raids", ["Wave"], "2026-11-16T06:00:00.000", "2026-12-01T22:00:00.000"),
            rotation("old", "Mega Wave in Mega Raids", ["Mega Wave"], "2026-11-18T06:00:00.000", "2026-11-24T22:00:00.000"),
            rotation("odd", "Unknownmon in 5-star Raid Battles", ["Unknownmon"], "2026-11-20T06:00:00.000", "2026-12-01T22:00:00.000"),
            rotation("hour", "Leaf Raid Hour", ["Leaf"], "2026-11-29T17:30:00.000", "2026-11-29T18:30:00.000", "raid-hour"),
            rotation("next", "Leaf in 5-star Raid Battles", ["Mr. Leaf"], "2026-12-02T06:00:00.000", "2026-12-08T22:00:00.000"),
        ])
        self.assertEqual([(e["name"], e["start"]) for e in result["started_after_fetch"]],
                         [("Mega Mr. Leaf in Mega Raids", "2026-11-27T06:00")])
        self.assertEqual(result["started_after_fetch"][0]["bosses"], ["메가풀몬"])
        self.assertEqual([(m["name"], m["end"]) for m in result["missing"]],
                         [("그림자 물몬", "2026-12-01T22:00"), ("메가풀몬", "2026-12-01T22:00")])
        self.assertEqual(result["unmapped"], ["Unknownmon"])
        self.assertEqual(result["live_rotations"], 4)  # raid hours and later rotations are not compared
        extra = {b["label"]: b["ended"] for b in result["not_in_calendar"]}
        self.assertEqual(extra, {"메가물몬": {"name": "Mega Wave in Mega Raids", "end": "2026-11-24T22:00"}})

    def test_listed_boss_without_a_rotation_is_only_noted_for_kinds_the_calendar_has_on_now(self):
        only_mega = self.check([rotation("m", "Mega Mr. Leaf in Mega Raids", ["Mega Mr. Leaf"],
                                         "2026-11-20T06:00:00.000", "2026-12-01T22:00:00.000")])
        self.assertEqual([(b["label"], b["ended"]) for b in only_mega["not_in_calendar"]], [("메가물몬", None)])
        self.assertEqual(only_mega["started_after_fetch"], [])  # started before the fetch, still missing
        self.assertEqual([m["name"] for m in only_mega["missing"]], ["메가풀몬"])

    def test_bosses_of_ended_rotations_are_noted_when_nothing_is_on(self):
        """2026-12-01 22:00-06:00: 테오키스 and 메가메타그로스 ended, the next rotations start at 06:00,
        and the list still has them. Before, nothing was noted because no rotation of their kind was on."""
        gap = self.check([
            rotation("five", "Flame in 5-star Raid Battles", ["Flame"], "2026-11-25T06:00:00.000", "2026-11-29T17:00:00.000"),
            rotation("mega", "Mega Wave in Mega Raids", ["Mega Wave"], "2026-11-25T06:00:00.000", "2026-11-29T17:00:00.000"),
            rotation("next", "Leaf in 5-star Raid Battles", ["Mr. Leaf"], "2026-11-30T06:00:00.000", "2026-12-08T22:00:00.000"),
        ])
        self.assertEqual(gap["live_rotations"], 0)
        ended = {b["label"]: b["ended"]["end"] for b in gap["not_in_calendar"] if b["ended"]}
        self.assertEqual(ended, {"불꽃몬": "2026-11-29T17:00", "메가물몬": "2026-11-29T17:00"})
        self.assertFalse([b for b in gap["not_in_calendar"] if not b["ended"]])  # no kind on now: nothing else

    def test_with_calendar_follows_the_rotations_on_now(self):
        """2026-12-02 in Seoul: the source still listed 테오키스 and 메가메타그로스 (ended 12-01 22:00) and
        lacked 레지드래고 and 메가야도란 (from 12-02 06:00); the calendar's local times put it right."""
        listing = boss_calendar.with_calendar(self.listing, calendar([
            rotation("five", "Flame in 5-star Raid Battles", ["Flame"], "2026-11-22T06:00:00.000", "2026-11-29T17:00:00.000"),
            rotation("mega", "Mega Wave in Mega Raids", ["Mega Wave"], "2026-11-22T06:00:00.000", "2026-11-29T17:00:00.000"),
            rotation("new5", "Wave in 5-star Raid Battles", ["Wave"], "2026-11-29T06:00:00.000", "2026-12-05T22:00:00.000"),
            # no mega stats for 풀몬 in the game data: not added, still named in the comparison
            rotation("newmega", "Mega Mr. Leaf in Mega Raids", ["Mega Mr. Leaf"], "2026-11-29T06:00:00.000", "2026-12-05T22:00:00.000"),
            rotation("shadow", "Shadow Wave in Shadow Raids", ["Wave"], "2026-11-29T06:00:00.000", "2026-12-05T22:00:00.000"),
            rotation("later", "Mr. Leaf in 5-star Raid Battles", ["Mr. Leaf"], "2026-12-06T06:00:00.000", "2026-12-12T22:00:00.000"),
        ]), self.data, now=self.now, tz=KST)
        labels = [b["label"] for b in listing["raids"] if b["status"] == "ok"]
        self.assertNotIn("불꽃몬", labels)  # ended rotations are left out
        self.assertNotIn("메가물몬", labels)
        self.assertEqual({b["label"] for b in listing["ended_raids"]}, {"불꽃몬", "메가물몬"})
        self.assertEqual(listing["calendar_added"], ["그림자 물몬", "물몬"])
        added = {b["label"]: b for b in listing["raids"] if b["source"]["level"] == "calendar"}
        self.assertEqual([(b["tier"], b["shadow"], b["types"]) for b in added.values()],
                         [("5", False, ["물"]), ("5", True, ["물"])])
        self.assertTrue(all(b["index"] >= boss_calendar.CALENDAR_INDEX for b in added.values()))
        self.assertEqual(added["물몬"]["calendar_event"]["end"], "2026-12-05T22:00")
        self.assertIn("Wave in 5-star Raid Battles", added["물몬"]["notes"][0])
        # 1- and 3-star bosses stay from the source; tabs order: regular first, highest tier first
        self.assertIn("불꽃몬 (알로라의 모습)", labels)
        self.assertEqual(listing["raids"], sorted(listing["raids"], key=bosses.order_key))
        self.assertIn("메가풀몬", [m["name"] for m in listing["calendar_check"]["missing"]])

    def test_a_calendar_boss_keeps_its_form(self):
        """2026-12-30: 영물폼 토네로스·볼트로스·랜드로스 would have been the regular form until the source updated."""
        self.data.stats[2].append(BaseStats(2, "Wave", "Therian", 260, 150, 160))
        listing = boss_calendar.with_calendar(self.listing, calendar([
            rotation("five", "Wave (Therian Forme) in 5-star Raid Battles", ["Wave (Therian)"],
                     "2026-11-29T06:00:00.000", "2026-12-05T22:00:00.000")]), self.data, now=self.now, tz=KST)
        boss = next(b for b in listing["raids"] if b["source"]["level"] == "calendar")
        self.assertEqual((boss["label"], boss["form"], boss["form_name"], boss["tier"]),
                         ("물몬 (영물폼)", "Therian", "영물폼", "5"))

    def test_a_rotation_published_without_bosses_joins_the_list(self):
        """2026-12-30: 5성 토네로스·볼트로스·랜드로스 were missing because the calendar's boss list was empty."""
        self.data.stats[2].append(BaseStats(2, "Wave", "Therian", 260, 150, 160))
        listing = boss_calendar.with_calendar(self.listing, calendar([
            rotation("five", "Wave and Mr. Leaf (Therian Formes) in 5-star Raid Battles", [],
                     "2026-11-29T06:00:00.000", "2026-12-05T22:00:00.000")]), self.data, now=self.now, tz=KST)
        added = [(b["label"], b["form"], b["tier"]) for b in listing["raids"] if b["source"]["level"] == "calendar"]
        self.assertEqual(added, [("물몬 (영물폼)", "Therian", "5")])  # 풀몬 is in the source's list already

    def test_event_page_bosses_replace_a_list_from_before_the_event(self):
        """2026-12-08 in Seoul: the event's page listed 한카리아스·고릴타 in 3-star raids from 10:00, the
        source list still had 해무기 alone. A tier whose page bosses the list has none of is replaced; a
        tier the list already follows only gets the bosses it lacks."""
        cal = calendar([{"eventID": "fest", "name": "Celebration Event", "eventType": "event",
                         "link": "https://leekduck.com/events/fest/",
                         "start": "2026-11-29T10:00:00.000", "end": "2026-12-05T20:00:00.000"},
                        {"eventID": "later", "name": "Later Event", "eventType": "event",
                         "start": "2026-12-01T10:00:00.000", "end": "2026-12-05T20:00:00.000"}])
        # The costumed one is the same boss, so it is not added a second time.
        cal["page_raids"] = {"fest": {"1": ["Mr. Leaf", "Wave", "Winter Attire Wave"], "3": ["Wave", "Unknownmon"]},
                             "later": {"3": ["Mr. Leaf"]}}  # not on yet
        check = boss_calendar.calendar_check(self.listing, cal, self.data, now=self.now, tz=KST)
        self.assertEqual([(r["label"], r["event"], r["start"]) for r in check["replaced"]],
                         [("불꽃몬 (알로라의 모습)", "Celebration Event", "2026-11-29T10:00")])
        self.assertEqual([(m["name"], m["tier"]) for m in check["missing"]], [("물몬", "1")])  # one boss, first tier
        self.assertEqual(check["unmapped"], ["Unknownmon"])
        self.assertEqual(check["started_after_fetch"][0]["bosses"], ["풀몬", "물몬", "물몬 (의상)", "물몬"])

        listing = boss_calendar.with_calendar(self.listing, cal, self.data, now=self.now, tz=KST)
        labels = [(b["label"], b["tier"]) for b in listing["raids"] if b["status"] == "ok" and not b["shadow"]]
        self.assertNotIn(("불꽃몬 (알로라의 모습)", "3"), labels)
        self.assertIn(("물몬", "1"), labels)
        self.assertEqual(listing["ended_raids"], [{"label": "불꽃몬 (알로라의 모습)", "ended": {
            "name": "Celebration Event", "end": "2026-11-29T10:00", "replaced": True}}])
        added = next(b for b in listing["raids"] if b["source"]["level"] == "calendar")
        self.assertEqual(added["calendar_event"]["type_name"], "이벤트")
        self.assertIn("페이지", added["notes"][0])
        self.assertIn(("그림자 불꽃몬", "3"), [(b["label"], b["tier"]) for b in listing["raids"] if b.get("shadow")])

    def test_raid_lineup_bosses_replace_the_list_and_come_before_event_pages(self):
        """2026-12-15 06:00 in Seoul: LeekDuck's lineup had 마자용·치렁·히스이 워글 in 3-star raids with no event
        of their own, and the source list still had the ended event's 3-star bosses. A lineup on now sets
        a tier before an event page does; one that ended or has not started changes nothing."""
        cal = calendar([{"eventID": "fest", "name": "Celebration Event", "eventType": "event",
                         "start": "2026-11-20T10:00:00.000", "end": "2026-12-05T20:00:00.000"}])
        cal["page_raids"] = {"fest": {"3": ["Alolan Flame"], "1": ["Mr. Leaf"]}}
        manifest = {"regular_raids": [
            {"slug": "old", "title": "Old Lineup", "description": "Flame in 3-star raids",
             "start_date": "2026-11-20 06:00:00 -0800", "end_date": "2026-11-28 20:00:00 -0800", "local_time": True},
            {"slug": "today", "title": "November 29 Raid Lineup", "local_time": True,
             "description": "Wave and Unknownmon in 3-star raids; Flame in 5-star raids; Mega Wave in Mega raids",
             "start_date": "2026-11-29 06:00:00 -0800", "end_date": "2026-11-29 20:00:00 -0800"},
            {"slug": "next", "title": "Next Lineup", "description": "Mr. Leaf in 3-star raids",
             "start_date": "2026-11-30 06:00:00 -0800", "end_date": "2026-12-01 20:00:00 -0800", "local_time": True},
        ], "shadow_raids": [{"slug": "s", "description": "Shadow Wave in 3-star Shadow Raids",
                             "start_date": "2026-11-20 06:00:00 -0800", "end_date": "2026-12-20 06:00:00 -0800"}]}
        cal["lineups"] = events.lineups(json.dumps(manifest).encode())
        self.assertEqual([e["id"] for e in cal["lineups"]], ["lineup:old", "lineup:today", "lineup:next"])
        check = boss_calendar.calendar_check(self.listing, cal, self.data, now=self.now, tz=KST)
        self.assertEqual([(r["label"], r["event"]) for r in check["replaced"]],
                         [("불꽃몬 (알로라의 모습)", "November 29 Raid Lineup")])
        # 3-star from the lineup only; the event page still sets the 1-star tier the lineup does not name
        self.assertEqual([(m["name"], m["tier"]) for m in check["missing"]], [("물몬", "3")])
        self.assertEqual(check["unmapped"], ["Unknownmon"])
        listing = boss_calendar.with_calendar(self.listing, cal, self.data, now=self.now, tz=KST)
        added = next(b for b in listing["raids"] if b["source"]["level"] == "calendar")
        self.assertEqual((added["label"], added["tier"]), ("물몬", "3"))
        self.assertEqual(added["calendar_event"]["type_name"], "레이드 라인업")
        self.assertIn("레이드 라인업", added["notes"][0])

    def test_event_page_bosses_the_list_already_has_change_nothing(self):
        cal = calendar([{"eventID": "fest", "name": "Celebration Event", "eventType": "event",
                         "start": "2026-11-20T10:00:00.000", "end": "2026-12-05T20:00:00.000"}])
        cal["page_raids"] = {"fest": {"3": ["Alolan Flame"]}}
        check = boss_calendar.calendar_check(self.listing, cal, self.data, now=self.now, tz=KST)
        self.assertEqual((check["replaced"], check["missing"], check["started_after_fetch"]), ([], [], []))

    def test_calendar_tiers(self):
        self.assertEqual(boss_calendar._calendar_tier("Mega Slowbro in Mega Raids", 80, "MEGA", False), "mega")
        self.assertEqual(boss_calendar._calendar_tier("Mega Rayquaza in Mega Raids", 384, "MEGA", False), "mega_legendary")
        self.assertEqual(boss_calendar._calendar_tier("Primal Kyogre in Primal Raids", 382, "PRIMAL", False), "mega_legendary")
        self.assertEqual(boss_calendar._calendar_tier("Shadow Dialga in Shadow Raids", 483, None, True), "5")
        self.assertEqual(boss_calendar._calendar_tier("Regidrago in 5-star Raid Battles", 895, None, False), "5")
        self.assertEqual(boss_calendar._calendar_tier("Pyukumuku in 3-star Raid Battles", 771, None, False), "3")

    def test_with_calendar_without_a_calendar_keeps_the_list(self):
        before = [b["label"] for b in self.listing["raids"]]
        listing = boss_calendar.with_calendar(self.listing, None, self.data, now=self.now, tz=KST)
        self.assertEqual([b["label"] for b in listing["raids"]], before)
        self.assertIsNone(listing["calendar_check"])
        self.assertEqual((listing["ended_raids"], listing["calendar_added"]), ([], []))

    def test_nothing_to_compare(self):
        self.assertIsNone(boss_calendar.calendar_check(self.listing, None, self.data, now=self.now, tz=KST))
        self.assertIsNone(boss_calendar.calendar_check({"version": None, "raids": []}, calendar([]), self.data))
        empty = self.check([])
        self.assertEqual((empty["live_rotations"], empty["missing"], empty["not_in_calendar"]), (0, [], []))


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data_dir = Path(temporary.name)

    def test_update_keeps_a_dated_copy_with_source_and_hash(self):
        calls = []
        manifest = bosses.update(self.data_dir, fetch=fake_fetch(calls=calls),
                                 now=datetime(2026, 11, 25, 13, 0, tzinfo=timezone.utc))
        self.assertEqual(manifest["version"], "20261125T130000Z-pokemon-go-api")
        self.assertEqual(calls, list(bosses.SOURCES.values()))
        folder = self.data_dir / "raid-bosses" / manifest["version"]
        self.assertTrue((folder / "raidboss.json").is_file())
        saved = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["files"]["raidboss.json"]["url"], bosses.SOURCES["raidboss.json"])
        self.assertEqual(len(saved["files"]["raidboss.json"]["sha256"]), 64)
        listing = bosses.current(self.data_dir)
        self.assertEqual(len(listing["raids"]), 9)
        self.assertEqual(len(listing["max_battles"]), 2)

    def test_failed_download_keeps_the_previous_list(self):
        first = bosses.update(self.data_dir, fetch=fake_fetch(),
                              now=datetime(2026, 11, 24, tzinfo=timezone.utc))

        def offline(url):
            raise OSError("offline")
        with self.assertRaises(OSError):
            bosses.update(self.data_dir, fetch=offline)
        with self.assertRaises(bosses.BossListError):
            bosses.update(self.data_dir, fetch=fake_fetch(raids={"currentList": {}}))
        self.assertEqual(bosses.current(self.data_dir)["manifest"]["version"], first["version"])

    def test_missing_max_list_is_recorded_not_fatal(self):
        manifest = bosses.update(self.data_dir, fetch=fake_fetch(fail_max=True))
        self.assertIn("maxbattles.json", manifest["errors"])
        self.assertEqual(bosses.current(self.data_dir)["max_battles"], [])

    def test_a_max_list_that_was_there_stays_until_it_is_read_again_or_gone(self):
        first = bosses.update(self.data_dir, fetch=fake_fetch(), now=datetime(2026, 11, 24, tzinfo=timezone.utc))
        again = bosses.update(self.data_dir, fetch=fake_fetch(fail_max=True),
                              now=datetime(2026, 11, 25, tzinfo=timezone.utc))
        self.assertEqual((again["version"], list(again["errors"])), (first["version"], ["maxbattles.json"]))
        self.assertEqual(len(bosses.current(self.data_dir)["max_battles"]), 2)

        def gone(url):
            if url.endswith("maxbattles.json"):
                raise download.Declined(404)
            return fake_fetch()(url)

        without = bosses.update(self.data_dir, fetch=gone, now=datetime(2026, 11, 26, tzinfo=timezone.utc))
        self.assertNotEqual(without["version"], first["version"])
        self.assertEqual(bosses.current(self.data_dir)["max_battles"], [])

    def test_only_a_list_that_says_something_new_makes_a_version(self):
        def on(day, raids=None):
            return bosses.update(self.data_dir, fetch=fake_fetch(raids=raids), keep=2,
                                 now=datetime(2026, 11, day, tzinfo=timezone.utc))["version"][:8]

        fewer = {"currentList": {"lvl5": raid_list()["currentList"]["lvl5"]}}
        unread = {**raid_list(), "graphics": "of no use here"}  # a part of the file that the program does not read
        self.assertEqual([on(20), on(21), on(22, unread)], ["20261120"] * 3)
        self.assertEqual([on(23, fewer), on(24, fewer), on(25)], ["20261123", "20261123", "20261125"])
        folders = sorted(p.name[:8] for p in (self.data_dir / "raid-bosses").iterdir() if p.is_dir())
        self.assertEqual(folders, ["20261123", "20261125"])  # as many as were asked for

    def test_old_versions_are_pruned(self):
        for day in range(bosses.KEEP_VERSIONS + 3):
            cp = catch_cp(200, 150, 200) + day  # another list each day
            bosses.update(self.data_dir, fetch=fake_fetch(raids={"currentList": {"lvl5": [raid_item("FLAME", "FLAME", cp)]}}),
                          now=datetime(2026, 10, 1 + day, tzinfo=timezone.utc))
        folders = [p for p in (self.data_dir / "raid-bosses").iterdir() if p.is_dir()]
        self.assertEqual(len(folders), bosses.KEEP_VERSIONS)


class RecommendCacheTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data_dir = Path(temporary.name)
        self.data = reference()
        self.box = BoxStore(self.data_dir)
        self.add(1, "물몬", "SPLASH_FAST", "WAVE")
        bosses.update(self.data_dir, fetch=fake_fetch())
        self.listing = bosses.mapped(self.data, bosses.current(self.data_dir))

    def add(self, number, species, fast, charged, **extra):
        self.box.approve("scan", number, {"species": species, "iv": {"attack": 15, "defense": 15, "stamina": 15},
                                          "level": {"value": 40.0}, **extra,
                                          "moves": {"fast": {"move_id": fast}, "charged": [{"move_id": charged}]}},
                         {"scan_id": "scan", "individual": number})

    def boss(self, level, pokemon="FLAME", kind="raids"):
        return next(b for b in self.listing[kind] if b["source"]["level"] == level and b["source"]["id"] == pokemon)

    def test_saved_result_is_read_without_calculating_and_one_calculation_runs_at_a_time(self):
        from unittest import mock
        from boxscan.battle import raid
        boss = self.boss("lvl5")
        self.assertIsNone(boss_recommend.cached(self.data_dir, self.data, self.box.list(), boss, {}))
        real, calls, gate = raid.recommend, [], threading.Event()

        def slow(*args, **kwargs):
            calls.append(1)
            gate.wait(5)
            return real(*args, **kwargs)

        with mock.patch.object(raid, "recommend", slow):
            results = []
            threads = [threading.Thread(target=lambda: results.append(
                boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {}))) for _ in range(2)]
            for thread in threads:
                thread.start()
            time.sleep(0.2)
            gate.set()
            for thread in threads:
                thread.join(10)
        self.assertEqual(len(calls), 1)  # the second request waited and read the first one's result
        self.assertEqual(sorted(r["cached"] for r in results), [False, True])
        saved = boss_recommend.cached(self.data_dir, self.data, self.box.list(), boss, {"trainers": "1"})
        self.assertTrue(saved["cached"])
        self.assertIsNone(boss_recommend.cached(self.data_dir, self.data, self.box.list(), boss, {"weather": "RAINY"}))
        self.assertIsNone(boss_recommend.cached(self.data_dir, self.data, self.box.list(), boss, {"weather": "HAIL"}))
        # A shared prints dict makes the box fingerprint once and finds the same saved result.
        entries, prints = self.box.list(), {}
        real = boss_recommend.box_fingerprint
        with unittest.mock.patch.object(boss_recommend, "box_fingerprint", side_effect=real) as fingerprint:
            again = [boss_recommend.cached(self.data_dir, self.data, entries, boss, {"trainers": "1"}, prints) for _ in range(3)]
        self.assertEqual(fingerprint.call_count, 1)
        self.assertEqual(again, [saved] * 3)

    def test_result_is_cached_until_the_box_or_options_change(self):
        boss = self.boss("lvl5")
        first = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {})
        self.assertFalse(first["cached"])
        self.assertEqual([m["name"] for m in first["summary"]["party"]], ["물몬"])
        again = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {})
        self.assertTrue(again["cached"])
        self.assertEqual(again["summary"], first["summary"])
        rainy = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {"weather": "RAINY"})
        self.assertFalse(rainy["cached"])
        self.add(2, "풀몬", "LEAF_FAST", "BLADE")
        changed = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {})
        self.assertFalse(changed["cached"])
        self.assertEqual(len(changed["summary"]["party"]), 2)

    def test_child_process_gives_the_same_saved_result(self):
        # The server calculates in child processes (2026-12-09) so that its pages stay quick meanwhile.
        boss = self.boss("lvl5")
        here = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {})
        boss_recommend.use_processes(1)
        try:
            child = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {"weather": "RAINY"})
            with self.assertRaises(raid.RaidError):  # an error raised in the child comes back as it was
                boss_recommend.recommend(self.data_dir, self.data, self.box.list(), {**boss, "species": "없는몬"}, {})
        finally:
            boss_recommend.use_processes(0)
        self.assertFalse(child["cached"])
        self.assertEqual([m["name"] for m in child["summary"]["party"]], [m["name"] for m in here["summary"]["party"]])
        saved = boss_recommend.cached(self.data_dir, self.data, self.box.list(), boss, {"weather": "RAINY"})
        self.assertEqual(saved["summary"], child["summary"])  # written by the child, read here

    def test_chosen_boss_is_calculated_in_a_child_process_too(self):
        # 다른 보스 계산 (2026-12-09): the same report as in this process, and its errors come back as they were.
        boss = self.boss("lvl5")
        entries = self.box.list()
        here = raid.recommend(self.data, entries, boss["species"], boss["tier"])
        boss_recommend.use_processes(1)
        try:
            child = boss_recommend.compute(raid.recommend, self.data, entries, boss["species"], boss["tier"])
            with self.assertRaises(raid.RaidError):
                boss_recommend.compute(raid.recommend, self.data, entries, "없는몬", "5")
        finally:
            boss_recommend.use_processes(0)
        self.assertEqual(json.dumps(child, sort_keys=True, default=str), json.dumps(here, sort_keys=True, default=str))

    def test_unrelated_edits_keep_saved_results(self):
        boss = self.boss("lvl5")
        entries = self.box.list()
        boss_recommend.recommend(self.data_dir, self.data, entries, boss, {})
        touched = [{**e, "revision": e["revision"] + 1, "updated_at": "2026-11-30T00:00:00", "background": True}
                   for e in entries]
        self.assertTrue(boss_recommend.recommend(self.data_dir, self.data, touched, boss, {})["cached"])
        stronger = [{**e, "cp": (e.get("cp") or 0) + 1} for e in entries]
        self.assertNotEqual(boss_recommend.box_fingerprint(stronger), boss_recommend.box_fingerprint(entries))
        # A Max Battle only looks at Dynamax and Gigantamax entries.
        plain = {"species": "풀몬", "cp": 500}
        dynamax = {"species": "물몬", "cp": 900, "max_state": "dynamax"}
        self.assertEqual(boss_recommend.box_fingerprint([dynamax], "max"), boss_recommend.box_fingerprint([dynamax, plain], "max"))
        self.assertNotEqual(boss_recommend.box_fingerprint([dynamax], "raid"), boss_recommend.box_fingerprint([dynamax, plain], "raid"))

    def test_shadow_mega_and_max_bosses(self):
        shadow = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("shadow_lvl3"), {})
        self.assertEqual(shadow["summary"]["shadow"]["enrage_at"], 0.6)
        self.assertIsNotNone(shadow["summary"]["shadow"]["comparison"])
        mega = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("mega", "WAVE"),
                                        {"include_mega": True})
        self.assertEqual(mega["options"]["mega"], "all")
        self.assertIn("mega_comparison", mega["summary"])
        evolved = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("mega", "WAVE"),
                                           {"mega": "evolved"})
        self.assertEqual(evolved["options"]["mega"], "evolved")
        self.add(3, "물몬", "SPLASH_FAST", "WAVE", max_state="dynamax")
        maxed = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("tier_3", kind="max_battles"),
                                         {"trainers": 9})
        self.assertEqual(maxed["options"]["trainers"], 4)
        self.assertEqual(maxed["summary"]["party"][0]["max_move"], "다이스트림")

    def test_failed_boss_and_bad_options_raise(self):
        from boxscan.battle import raid
        with self.assertRaises(raid.RaidError):
            boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("lvl9"), {})
        with self.assertRaises(raid.RaidError):
            boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("lvl5"), {"weather": "SUNNY"})
        with self.assertRaises(raid.RaidError):
            boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("lvl5"), {"trainers": 0})
        with self.assertRaises(raid.RaidError):
            boss_recommend.recommend(self.data_dir, self.data, self.box.list(), self.boss("lvl5"), {"rejoin_delay_s": 121})

    def test_rejoin_option_is_its_own_saved_result(self):
        boss = self.boss("lvl5")
        plain = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {})
        self.assertNotIn("rejoin_delay_s", plain["options"])  # the cards' cache keys stay as they were
        self.assertIsNone(plain["summary"]["rejoin_delay_s"])
        rejoin = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {"rejoin_delay_s": 10})
        self.assertFalse(rejoin["cached"])
        self.assertEqual(rejoin["options"]["rejoin_delay_s"], 10)
        self.assertEqual(rejoin["summary"]["rejoin_delay_s"], 10)
        self.assertIn("avg", rejoin["summary"]["rejoins"])
        self.assertGreaterEqual(rejoin["summary"]["damage"]["avg"], plain["summary"]["damage"]["avg"])

    def test_loop_option_is_its_own_saved_result(self):
        boss = self.boss("lvl5")
        party = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {"rejoin_delay_s": 10})
        self.assertNotIn("style", party["options"])
        self.assertEqual(party["summary"]["style"], "party")
        self.assertLessEqual(len(party["summary"]["loop_comparison"]["party"]), 2)  # every card has the loop too
        for member in party["summary"]["loop_comparison"]["members"]:  # an open card shows them like its own party
            self.assertTrue(member["level"] and member["fast"] and member["charged"])
            self.assertEqual(set(member["iv"]), {"attack", "defense", "stamina"})
        loop = boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss,
                                        {"rejoin_delay_s": 10, "style": "loop", "mega": "evolved"})
        self.assertFalse(loop["cached"])
        self.assertEqual(loop["options"]["style"], "loop")
        self.assertEqual(loop["summary"]["style"], "loop")
        self.assertLessEqual(len(loop["summary"]["party"]), 2)
        self.assertIn("avg", loop["summary"]["flees"])
        self.assertIsNotNone(loop["summary"]["mega_comparison"]["options"]["off"])  # six, for comparison
        from boxscan.battle import raid
        with self.assertRaises(raid.RaidError):
            boss_recommend.recommend(self.data_dir, self.data, self.box.list(), boss, {"style": "swarm"})


class CurrentRaidApiTests(unittest.TestCase):
    def setUp(self):
        from starlette.testclient import TestClient
        from boxscan.gamedata import reference as reference_module
        from boxscan.server.app import create_app
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data_dir = Path(temporary.name)
        self.calls = []
        self.fetch = fake_fetch(calls=self.calls)
        self.client = TestClient(create_app(self.data_dir, raid_fetch=lambda url: self.fetch(url)),
                                 base_url="http://localhost")
        self.addCleanup(self.client.close)
        folder = self.data_dir / "reference" / "t"
        folder.mkdir(parents=True)
        (folder / "reference.json").write_text(json.dumps(reference_module.to_json(reference())), encoding="utf-8")
        (self.data_dir / "reference" / "current").write_text("t", encoding="utf-8")
        BoxStore(self.data_dir).approve(
            "scan", 1, {"species": "물몬", "iv": {"attack": 15, "defense": 15, "stamina": 15}, "level": {"value": 40.0},
                        "moves": {"fast": {"move_id": "SPLASH_FAST"}, "charged": [{"move_id": "WAVE"}]}},
            {"scan_id": "scan", "individual": 1})

    def test_ai_export_has_the_box_and_current_bosses(self):
        before = self.client.get("/api/exports/box-ai.md")
        self.assertEqual(before.status_code, 200)
        self.assertTrue(before.headers["content-type"].startswith("text/markdown"))
        self.assertIn('filename="pokemon-box-ai-', before.headers["content-disposition"])
        self.assertIn("저장된 현재 보스 목록이 없습니다", before.text)
        self.client.post("/api/raids/current/refresh")
        text = self.client.get("/api/exports/box-ai.md").text
        self.assertIn("| - | 물몬 |", text)
        self.assertIn("· 레이드 5성", text)
        self.assertIn("· 맥스배틀", text)
        self.assertIn("- 추천: 물몬(Lv40.0)", text)  # the only 물몬: no number
        self.assertNotIn("현재 레이드·맥스배틀 추천", self.client.get("/api/exports/box-ai.md?raids=false").text)
        self.assertEqual(self.calls[7:], [])  # the export never downloads
        # On a phone it can be stopped: then there is no file, and not one with some of the bosses.
        with unittest.mock.patch.object(boss_recommend, "recommend", side_effect=common.GivenUp("계산을 멈췄습니다.")):
            stopped = self.client.get("/api/exports/box-ai.md")
        self.assertEqual((stopped.status_code, stopped.json()["detail"]), (422, "계산을 멈췄습니다."))

    def test_rankings_page_and_api_with_the_box(self):
        # Added 2026-12-10 (checklist 7-1): the rankings module had tests, its route none.
        self.assertEqual(self.client.get("/rankings").status_code, 200)
        found = self.client.get("/api/rankings")
        self.assertEqual(found.status_code, 200)
        body = found.json()
        self.assertEqual(set(body["lists"]), {"raid", "raid_all", "max", "tank"})
        self.assertIsNone(body["releases"])  # no release list saved yet
        lines = [line for by_type in body["lists"]["raid"].values() for line in by_type if line["species"] == "물몬"]
        self.assertTrue(lines)
        self.assertTrue(any(owned["level"] == 40.0 for line in lines for owned in line["owned"]))  # the box's 물몬
        self.assertEqual(self.calls, [])  # opening the rankings never downloads

    def test_tier_seen_in_the_game_for_a_calendar_max_boss(self):
        # Added 2026-12-10 (checklist 7-1): POST /api/raids/current/max-tier had no test.
        self.client.post("/api/raids/current/refresh")
        now = datetime.now()
        calendar = {"events": [{"type": "max-mondays", "status": "live", "name": "맥스 먼데이", "type_name": "맥스배틀",
                                "start": (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
                                "end": (now + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"), "link": None,
                                "featured": [{"dex": 3, "species": "풀몬", "max": "다이맥스", "form": None}],
                                "bosses": []}]}

        def boss(listing):
            return next(b for b in listing["max_battles"] if b["species"] == "풀몬")
        with unittest.mock.patch.object(boss_calendar.events, "view", return_value=calendar):
            self.assertEqual(boss(self.client.get("/api/raids/current").json())["tier_source"], "guess")
            chosen = self.client.post("/api/raids/current/max-tier", json={"species": "풀몬", "form": None, "tier": "1"})
            self.assertEqual(chosen.status_code, 200)
            self.assertEqual((boss(chosen.json())["tier"], boss(chosen.json())["tier_source"]), ("1", "chosen"))
            self.assertEqual(boss(self.client.get("/api/raids/current").json())["tier"], "1")  # kept
            wrong = self.client.post("/api/raids/current/max-tier", json={"species": "풀몬", "form": None, "tier": "7"})
            self.assertEqual(wrong.status_code, 422)
            # Only bosses taken from the calendar: one of the source list (불꽃몬) has the source's tier.
            listed = self.client.post("/api/raids/current/max-tier", json={"species": "불꽃몬", "form": None, "tier": "1"})
            self.assertEqual(listed.status_code, 404)
            other_site = self.client.post("/api/raids/current/max-tier", json={"species": "풀몬", "form": None, "tier": "3"},
                                          headers={"Origin": "http://evil.test"})
            self.assertEqual(other_site.status_code, 403)
            back = self.client.post("/api/raids/current/max-tier", json={"species": "풀몬", "form": None, "tier": None})
            self.assertEqual(boss(back.json())["tier_source"], "guess")

    def test_command_line_lists_the_same_bosses_as_the_pages(self):
        # 2026-12-09: `raids show` listed the source list only, the pages put it right with the calendar.
        import contextlib, io
        from boxscan.gamedata import reference as reference_module
        from boxscan.__main__ import main
        self.client.post("/api/raids/current/refresh")
        page = self.client.get("/api/raids/current").json()
        here = boss_calendar.listing_now(self.data_dir, reference_module.load(self.data_dir))
        for kind in ("raids", "max_battles"):
            self.assertEqual([b["label"] for b in here[kind]], [b["label"] for b in page[kind]])
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), unittest.mock.patch(
                "sys.argv", ["boxscan", "--data-dir", str(self.data_dir), "raids", "show"]):
            main()
        self.assertIn(f"레이드 {len(page['raids'])}개", printed.getvalue())
        self.assertIn(f"맥스배틀 {len(page['max_battles'])}개", printed.getvalue())

    def test_list_refresh_and_recommend(self):
        empty = self.client.get("/api/raids/current").json()
        self.assertIsNone(empty["version"])
        self.assertIsNone(empty["calendar_check"])
        self.assertEqual(self.calls, [])  # opening the page never downloads
        listing = self.client.post("/api/raids/current/refresh").json()
        # raid list, max battle list, event calendar, LeekDuck's raid lineups, the field research, the release list (its
        # first page fails here), then PvPoke's released forms (not a game master here: fails too)
        self.assertEqual(len(self.calls), 7)
        told = {item["name"]: item["error"] for item in self.client.get("/api/lists").json()["lists"]}
        self.assertEqual([name for name, error in told.items() if error], ["releases", "availability"])
        calendar = self.client.get("/api/events").json()
        self.assertEqual(calendar["credit"], "ScrapedDuck · LeekDuck")
        self.assertTrue(calendar["version"])  # (the view keeps ended events for a day only: no event names here)
        self.assertEqual(listing["failed"], 4)
        ordered = [(b["tier"], b["shadow"]) for b in listing["raids"] if b["status"] == "ok"]
        # the calendar's Mega Wave rotation ended 2026-12-01 22:00, so the list leaves 메가물몬 out
        self.assertEqual(ordered, [("5", False), ("3", False), ("1", False), ("3", True)])
        self.assertEqual([b["label"] for b in listing["ended_raids"]], ["메가물몬"])
        self.assertEqual(len(listing["raids"]), 8)  # failures are listed too
        self.assertEqual(len(listing["max_battles"]), 2)
        self.assertEqual(self.client.get("/api/raids/current").json()["version"], listing["version"])
        self.assertEqual(listing["calendar_check"]["calendar_version"], calendar["version"])
        saved = self.client.get("/api/raids/current").json()["calendar_check"]
        self.assertEqual(saved["list_fetched_at"], listing["calendar_check"]["list_fetched_at"])
        self.client.get("/api/events")
        self.assertEqual(len(self.calls), 7)  # reading, checking the list against the calendar never downloads

        def named(boss):  # as the page names a boss: by what it is
            return {part: boss[part] for part in ("kind", "species", "form", "temp", "shadow", "tier")}

        body = named(next(b for b in listing["raids"] if b["status"] == "ok" and b["tier"] == "5"))
        first = self.client.post("/api/raids/current/recommend", json=body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertFalse(first.json()["cached"])
        self.assertTrue(self.client.post("/api/raids/current/recommend", json=body).json()["cached"])
        gone = next(b for b in listing["raids"] if b["status"] == "ok" and b["tier"] == "1")
        self.fetch = fake_fetch(raids={"currentList": {"lvl5": raid_list()["currentList"]["lvl5"]}})
        self.client.post("/api/raids/current/refresh")  # another list, as it may come while the page is open
        self.assertTrue(self.client.post("/api/raids/current/recommend", json=body).json()["cached"])
        lost = self.client.post("/api/raids/current/recommend", json=named(gone))
        self.assertEqual((lost.status_code, lost.json()["detail"]), (404, "지금 보스 목록에 없는 보스입니다."))
        self.assertEqual(self.client.post("/api/raids/current/recommend", json={}).status_code, 404)
        self.assertEqual(self.client.post("/api/raids/current/recommend", json=body,
                                          headers={"Origin": "http://evil.example"}).status_code, 403)

    def test_saved_results_at_once_and_the_background_round(self):
        listing = self.client.post("/api/raids/current/refresh").json()
        body = {"weather": "", "trainers": "1", "mega": "off", "rejoin_delay_s": 10}
        self.assertEqual(self.client.post("/api/raids/current/cached", json=body).json()["results"], [])
        warmer = self.client.app.state.warmer
        self.assertTrue(warmer.run_once())  # what the server does in the background after a change
        saved = self.client.post("/api/raids/current/cached", json=body).json()["results"]
        ok = [b for b in listing["raids"] + listing["max_battles"] if b["status"] == "ok"]
        self.assertEqual(sorted(str(identity(r)) for r in saved), sorted(str(identity(b)) for b in ok))
        self.assertTrue(all(r["cached"] for r in saved))
        only_max = self.client.post("/api/raids/current/cached", json={**body, "kind": "max"}).json()["results"]
        self.assertEqual({r["kind"] for r in only_max}, {"max"})
        self.assertEqual(self.client.post("/api/raids/current/cached", json={**body, "weather": "RAINY"}).json()["results"], [])
        # settings the user asked for join the next round
        rainy = self.client.post("/api/raids/current/recommend", json={**ok[0], **body, "weather": "RAINY"}).json()
        self.assertFalse(rainy["cached"])
        self.assertTrue(warmer.run_once())
        rainy_saved = self.client.post("/api/raids/current/cached", json={**body, "weather": "RAINY", "kind": "raid"})
        self.assertEqual(len(rainy_saved.json()["results"]), sum(1 for b in ok if b["kind"] == "raid"))

    def test_failed_refresh_keeps_the_list_and_says_why(self):
        self.client.post("/api/raids/current/refresh")

        def offline(url):
            raise OSError("offline")
        self.fetch = offline
        response = self.client.post("/api/raids/current/refresh")
        self.assertEqual(response.status_code, 502)
        self.assertIn("기존 목록을 유지", response.json()["detail"])
        self.assertIsNotNone(self.client.get("/api/raids/current").json()["version"])

    def test_page_and_navigation(self):
        raid_page = self.client.get("/raid")  # the current bosses by tier; the manual form in a panel
        self.assertEqual(raid_page.status_code, 200)
        for text in ("/assets/raids.js", "/assets/calendar.js", "/assets/raid.js", "/assets/lists.js", 'id="refresh"', 'id="tier-tabs"',
                     'id="boss-list"', 'id="manual-dialog"', 'id="raid-form"'):
            self.assertIn(text, raid_page.text)
        self.assertLess(raid_page.text.index('id="boss-list"'), raid_page.text.index('id="raid-form"'))
        self.assertLess(raid_page.text.index('id="manual-dialog"'), raid_page.text.index('id="raid-form"'))
        self.assertLess(raid_page.text.index("/assets/raids.js"), raid_page.text.index("/assets/raid.js"))
        # Defaults (the user's choice, 2026-12-03): six without a mega, the same party again 10 s later;
        # the cards can also show six with a mega or one or two strong ones going in and out.
        bar = raid_page.text[raid_page.text.index('id="raids-form"'):raid_page.text.index("</form>")]
        self.assertIn('<option value="off" selected>', bar)
        for value in ("evolved", "loop"):
            self.assertIn(f'<option value="{value}">', bar)
        self.assertIn('<option value="10" selected>', bar)
        manual = raid_page.text[raid_page.text.index('id="raid-form"'):]
        self.assertIn('<option value="off" selected>', manual)
        self.assertIn('<option value="party" selected>', manual)
        self.assertIn('name="rejoin" checked', manual)
        events_page = self.client.get("/events")  # the calendar has its own page
        self.assertEqual(events_page.status_code, 200)
        for text in ("/assets/events.js", "/assets/calendar.js", 'id="calendar-now"', 'id="refresh"'):
            self.assertIn(text, events_page.text)
        self.assertNotIn('id="quick-now"', events_page.text)
        for asset in ("/assets/raids.js", "/assets/calendar.js", "/assets/events.js", "/assets/lists.js"):
            self.assertEqual(self.client.get(asset).status_code, 200)
        old = self.client.get("/raids", follow_redirects=False)  # the former 레이드·이벤트 page
        self.assertEqual((old.status_code, old.headers["location"]), (307, "raid"))  # relative, so /p/<id>/raids stays in the profile
        for path in ("/", "/box", "/raid", "/max", "/events"):
            text = self.client.get(path).text  # relative links: the same page works under /p/<id>/
            self.assertIn('<a href="events"', text)
            self.assertIn('<a href="raid"', text)
            self.assertNotIn("레이드·이벤트", text)
        self.assertEqual(self.calls, [])  # opening the pages never downloads


if __name__ == "__main__":
    unittest.main()


class CalendarMaxTests(unittest.TestCase):
    def test_max_battle_bosses_from_the_calendar(self):
        from datetime import datetime, timedelta
        from test_raid import reference as raid_reference
        data = raid_reference()
        now = datetime(2026, 11, 29, 20, 0)
        at = lambda days: (now + timedelta(days=days)).isoformat(timespec="minutes")
        def event(kind, days, featured, status="upcoming"):
            return {"type": kind, "status": status, "start": at(days), "end": at(days + 0.5), "name": f"{kind} {days}",
                    "type_name": "맥스배틀", "link": None, "featured": featured, "bosses": []}
        calendar = {"events": [
            event("max-mondays", 1, [{"dex": 2, "species": "물몬", "max": "다이맥스", "form": None}]),
            event("max-battles", 6, [{"dex": 3, "species": "풀몬", "max": "거다이맥스", "form": None}]),
            event("max-battles", 9, [{"dex": 1, "species": "불꽃몬", "max": "다이맥스", "form": None}]),  # more than a week away
            event("raid-hour", 1, [{"dex": 1, "species": "불꽃몬", "max": None, "form": None}]),  # not a max battle
            event("max-mondays", -2, [{"dex": 1, "species": "불꽃몬", "max": "다이맥스", "form": None}], status="ended"),
        ]}
        found = boss_calendar.calendar_max(data, calendar, [], now)
        self.assertEqual([(b["species"], b["tier"], b["index"]) for b in found], [("물몬", "3", 1000), ("풀몬", "gmax", 1001)])
        self.assertEqual(found[0]["tier_name"], "3성 (짐작)")
        self.assertIn("3성으로 짐작", found[0]["notes"][0])
        listed = [{"status": "ok", "species": "물몬", "form": None}]  # the source already lists it
        self.assertEqual([b["species"] for b in boss_calendar.calendar_max(data, calendar, listed, now)], ["풀몬"])
        self.assertEqual(boss_calendar.calendar_max(data, None, [], now), [])

    def test_tier_from_the_event_page(self):
        from test_raid import reference as raid_reference
        data = raid_reference()
        now = datetime(2026, 11, 29, 20, 0)
        event = {"type": "max-mondays", "status": "upcoming", "start": "2026-11-30T06:00", "end": "2026-11-30T21:00",
                 "name": "맥스 먼데이", "type_name": "맥스 먼데이", "link": None, "page_tier": "1", "bosses": [],
                 "featured": [{"dex": 2, "species": "물몬", "max": "다이맥스", "form": None}]}
        boss = boss_calendar.calendar_max(data, {"events": [event]}, [], now)[0]
        self.assertEqual((boss["tier"], boss["tier_source"], boss["tier_name"]), ("1", "page", "1성"))
        self.assertIn("이벤트 페이지", boss["notes"][0])
        chosen = boss_calendar.calendar_max(data, {"events": [event]}, [], now, chosen={"물몬|": "4"})[0]
        self.assertEqual((chosen["tier"], chosen["tier_source"]), ("4", "chosen"))  # what the user saw wins

    def test_tier_chosen_in_the_game_replaces_the_guess(self):
        from test_raid import reference as raid_reference
        data = raid_reference()
        now = datetime(2026, 11, 29, 20, 0)
        calendar = {"events": [{"type": "max-mondays", "status": "live", "start": "2026-11-29T18:00",
                                "end": "2026-11-29T21:00", "name": "맥스 먼데이", "type_name": "맥스배틀", "link": None,
                                "featured": [{"dex": 2, "species": "물몬", "max": "다이맥스", "form": None}], "bosses": []}]}
        with TemporaryDirectory() as folder:
            data_dir = Path(folder)
            self.assertEqual(boss_calendar.chosen_tiers(data_dir), {})
            boss_calendar.choose_tier(data_dir, "물몬", None, "1")
            chosen = boss_calendar.chosen_tiers(data_dir)
            self.assertEqual(chosen, {"물몬|": "1"})
            boss = boss_calendar.calendar_max(data, calendar, [], now, chosen=chosen)[0]
            self.assertEqual((boss["tier"], boss["tier_source"], boss["tier_name"]), ("1", "chosen", "1성 (직접 고름)"))
            self.assertIn("직접 고른", boss["notes"][0])
            with self.assertRaises(ValueError):
                boss_calendar.choose_tier(data_dir, "물몬", None, "7")
            boss_calendar.choose_tier(data_dir, "물몬", None, None)  # back to the guess
            boss = boss_calendar.calendar_max(data, calendar, [], now, chosen=boss_calendar.chosen_tiers(data_dir))[0]
            self.assertEqual((boss["tier"], boss["tier_source"]), ("3", "guess"))
