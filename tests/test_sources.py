"""When the lists from outside are looked at again (battle/sources.py), and the thread that does it (battle/refresher.py).
The sources are made up; nothing here goes to the internet."""
import json
import os
import shutil
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from starlette.testclient import TestClient

from boxscan.battle import refresher, sources
from boxscan.battle.refresher import Refresher
from boxscan.gamedata import availability, download, events, releases, research, snapshots
from boxscan.server.app import create_app
from test_availability import gamemaster
from test_events import event_list
from test_raid_bosses import max_list, raid_item, raid_list
from test_releases import DYNAMAX, GIGANTAMAX, MEGA
from test_research import research_list

NOON = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
NAMES = [source.name for source in sources.LISTS]


class World:
    """The made-up sources and a clock."""

    def __init__(self):
        self.now = NOON
        text = lambda value: json.dumps(value).encode()  # noqa: E731
        wiki = dict(zip(releases.ADDRESSES.values(), (DYNAMAX.encode(), GIGANTAMAX.encode(), MEGA.encode())))
        raids, maxes = sources.bosses.SOURCES.values()
        self.pages = {raids: text(raid_list()), maxes: text(max_list()), events.SOURCE_URL: text(event_list()),
                      events.LINEUP_URL: b"{}", research.URL: text(research_list()), availability.URL: gamemaster(), **wiki}
        self.asked: list[str] = []
        self.fault: dict[str, Exception] = {}  # by the beginning of the address

    def fetch(self, url: str) -> bytes:
        self.asked.append(url)
        for beginning, fault in self.fault.items():
            if url.startswith(beginning):
                raise fault
        return self.pages[url]

    def later(self, **time) -> None:
        self.now += timedelta(**time)

    def another_boss(self, cp: int) -> None:
        listed = {"currentList": {"lvl5": [raid_item("FLAME", "FLAME", cp)]}}
        self.pages[sources.bosses.SOURCES["raidboss.json"]] = json.dumps(listed).encode()


class WorldTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.world = World()
        for patched in (mock.patch.object(sources, "_now", lambda: self.world.now),
                        mock.patch.dict(releases.MINIMUM, {"dynamax": 1, "gigantamax": 1, "mega": 1}),
                        mock.patch.object(availability, "MINIMUM", 1)):
            patched.start()
            self.addCleanup(patched.stop)
        for source in sources.LISTS:  # a version is named after the time that the module takes itself
            update = source.module.update
            patched = mock.patch.object(source.module, "update", self.at_the_worlds_time(update))
            patched.start()
            self.addCleanup(patched.stop)

    def at_the_worlds_time(self, update):
        def updated(data_dir, fetch=None, now=None, **more):
            return update(data_dir, fetch, now or self.world.now, **more)
        return updated

    def refresh(self, *names, **more):
        return sources.refresh(self.data, more.pop("fetch", self.world.fetch), names or None, **more)

    def due(self, back=False):
        names, wait = sources.due(self.data, back)
        return names, round(wait.total_seconds() / 60)

    def told(self, name):
        return next(item for item in sources.status(self.data) if item["name"] == name)


class AgeTests(WorldTest):
    def test_a_list_is_looked_at_again_when_it_is_old_and_not_before(self):
        self.assertEqual(self.due(), (NAMES, 0))  # none is there yet
        found = self.refresh(asked=False)
        self.assertEqual((found["errors"], sorted(found)), ({}, sorted([*NAMES, "errors"])))
        hours = {source.name: source.hours for source in sources.LISTS}
        shortest = min(hours.values())
        self.assertEqual(self.due(), ([], shortest * 60))
        self.world.later(hours=shortest, minutes=-1)
        self.assertEqual(self.due(), ([], 1))
        self.world.later(minutes=1)
        first = [name for name in NAMES if hours[name] == shortest]
        self.assertEqual(self.due(), (first, 0))
        self.world.asked.clear()
        self.refresh(*first, asked=False)
        self.assertNotIn(availability.URL, self.world.asked)  # the others were not asked for
        self.assertEqual(self.due()[0], [])
        self.world.later(hours=max(hours.values()))
        self.assertEqual(self.due(), (NAMES, 0))

    def test_a_list_that_says_the_same_is_as_young_as_the_last_look(self):
        first = self.refresh()
        self.world.later(hours=30)
        again = self.refresh()
        self.assertEqual([again[name]["version"] for name in NAMES], [first[name]["version"] for name in NAMES])
        for source in sources.LISTS:
            self.assertEqual(len([p for p in source.module.root(self.data).iterdir() if p.is_dir()]), 1, source.name)
        self.assertEqual({self.told(name)["checked_at"] for name in NAMES}, {self.world.now.isoformat()})
        self.assertEqual(sources.checked_at(self.data, "bosses", first["bosses"]["version"]), self.world.now.isoformat())
        self.assertEqual(self.due()[0], [])
        self.world.another_boss(2000)
        self.world.later(hours=3)
        self.assertNotEqual(self.refresh("bosses")["bosses"]["version"], first["bosses"]["version"])

    def test_after_a_failure_the_old_list_stays_and_the_next_look_waits_longer_each_time(self):
        before = self.refresh()["bosses"]["version"]
        raids = sources.bosses.SOURCES["raidboss.json"]
        lost, refused = sources.AFTER["lost"], sources.AFTER["refused"]
        trouble = (*sources.AFTER["trouble"], sources.LISTS[0].hours * 60)  # then no more often than one that is well
        for fault, steps in ((download.NoConnection("끊김"), lost), (download.Declined(500), trouble),
                             (sources.bosses.BossListError("모르는 형식"), trouble), (download.Declined(403), refused),
                             (download.Declined(404), refused)):
            with self.subTest(fault=fault):
                self.world.fault = {}
                self.refresh("bosses")
                self.assertEqual((self.told("bosses")["error"], self.told("bosses")["failed_at"]), (None, None))
                checked = self.world.now
                self.world.later(hours=4)
                self.world.fault = {raids: fault}
                for minutes in (*steps, steps[-1]):
                    found = self.refresh("bosses")
                    self.assertEqual((found["bosses"], found["errors"]), (None, {"bosses": str(fault)}))
                    self.assertEqual(self.told("bosses"), {
                        "name": "bosses", "title": "보스 목록", "version": before, "checked_at": checked.isoformat(),
                        "error": str(fault), "failed_at": self.world.now.isoformat(),
                        "next_at": (self.world.now + timedelta(minutes=minutes)).isoformat()})
                    self.assertNotIn("bosses", self.due()[0])
                    self.world.later(minutes=minutes, seconds=-1)
                    self.assertNotIn("bosses", self.due()[0])
                    self.world.later(seconds=1)
                    self.assertIn("bosses", self.due()[0])
        self.world.fault = {raids: download.NoConnection("끊김")}  # another kind of failure: from the beginning
        self.refresh("bosses")
        until = datetime.fromisoformat(self.told("bosses")["next_at"]) - self.world.now
        self.assertEqual(until, timedelta(minutes=lost[0]))
        self.world.fault = {availability.URL: download.Declined(500)}
        for minutes in (*sources.AFTER["trouble"], 24 * 60, 24 * 60):  # a slow list is not asked eight times a day then
            self.refresh("availability")
            until = datetime.fromisoformat(self.told("availability")["next_at"]) - self.world.now
            self.assertEqual(until, timedelta(minutes=minutes))

    def test_a_source_that_asks_for_time_gets_it(self):
        raids = sources.bosses.SOURCES["raidboss.json"]
        for asked, waits in ((timedelta(hours=5), 300), (timedelta(seconds=10), sources.AFTER["trouble"][0]),
                             (timedelta(days=30), 24 * 60)):
            with self.subTest(asked=asked):
                (self.data / sources.STATE).unlink(missing_ok=True)
                self.world.fault = {raids: download.Declined(503, asked)}
                self.refresh("bosses")
                until = datetime.fromisoformat(self.told("bosses")["next_at"]) - self.world.now
                self.assertEqual(until, timedelta(minutes=waits))

    def test_whoever_comes_back_has_a_lost_connection_tried_again(self):
        self.refresh()
        self.world.later(hours=4)
        self.world.fault = {"https://": download.NoConnection("끊김")}
        self.refresh("bosses", "events")
        self.assertEqual((self.due()[0], self.due(back=True)[0]), ([], []))  # it has only just failed
        self.world.later(seconds=sources.AGAIN_SECONDS)
        self.assertEqual((self.due()[0], self.due(back=True)[0]), ([], ["bosses", "events"]))
        self.world.fault = {"https://": download.Declined(500)}  # a source in trouble is not helped by that
        self.refresh("bosses", "events")
        self.world.later(seconds=sources.AGAIN_SECONDS)
        self.assertEqual(self.due(back=True)[0], [])

    def test_without_a_network_not_every_address_is_tried(self):
        self.world.fault = {"https://": download.NoConnection("끊김")}
        found = self.refresh()
        self.assertEqual(sorted(found["errors"]), sorted(NAMES))
        self.assertEqual(len(self.world.asked), 2)
        self.assertEqual(self.due(), ([], sources.AFTER["lost"][0]))

    def test_a_connection_that_is_cut_because_the_user_leaves_is_no_failure(self):
        self.refresh()
        before = self.told("events")
        self.world.later(hours=4)
        there = [True]

        def left(url):
            there[0] = url != events.SOURCE_URL
            if not there[0]:
                raise download.NoConnection("끊김")
            return World.fetch(self.world, url)

        found = self.refresh(asked=False, fetch=left, going=lambda: there[0])
        self.assertEqual((found["errors"], sorted(found)), ({}, ["bosses", "errors"]))
        self.assertEqual(self.told("events"), before)
        self.assertIn("events", self.due()[0])  # at once when they are back

    def test_one_source_in_trouble_does_not_keep_the_others_from_being_fetched(self):
        self.world.fault = {events.SOURCE_URL: OSError("끊김"), availability.URL: download.NoConnection("끊김")}
        found = self.refresh()
        self.assertEqual(sorted(found["errors"]), ["availability", "events"])
        self.assertTrue(all(found[name] for name in ("bosses", "research", "releases")))

    def test_a_clock_that_was_set_back_stops_nothing(self):
        self.refresh()
        self.world.fault = {events.SOURCE_URL: OSError("끊김")}
        self.refresh("events")
        self.world.later(days=-3)
        self.assertEqual(self.due(), (NAMES, 0))

    def test_what_was_noted_cannot_be_read(self):
        self.refresh()
        for broken in ("", "[]", '{"lists": 5}', '{"lists": {"bosses": 5}}', '{"lists": {"bosses": {"checked_at": 5}}}'):
            (self.data / sources.STATE).write_text(broken, encoding="utf-8")
            self.assertEqual(self.due()[0], [], broken)  # the versions themselves say when they came
            self.assertEqual(self.told("bosses")["checked_at"], NOON.isoformat())

    def test_the_page_of_an_event_is_read_once_a_day_unless_the_user_asks(self):
        page = events.PAGES + "fest/"
        fest = {"eventID": "fest", "name": "Fest", "eventType": "event", "link": page,
                "start": "2026-12-28T10:00:00.000", "end": "2027-01-04T20:00:00.000"}
        self.world.pages |= {events.SOURCE_URL: json.dumps([fest]).encode(), page: b"<h2>Raids</h2>"}
        with mock.patch.object(download, "get", lambda url, marks=None: (self.world.fetch(url), {})), \
                mock.patch.object(download, "FRESH", timedelta(0)):
            for asked, pages in ((False, 1), (False, 1), (True, 2), (False, 2)):
                self.refresh("events", asked=asked, fetch=None)
                self.assertEqual((self.world.asked.count(page), self.world.asked.count(events.SOURCE_URL) > pages - 1),
                                 (pages, True))

    def test_a_look_that_asks_nobody_is_no_younger_for_it(self):
        """The button, pressed again a few minutes later: the copies are taken, and it says from when they are."""
        ask = mock.Mock(side_effect=lambda url, marks=None: (self.world.fetch(url), {}))
        with mock.patch.object(download, "get", ask):
            self.refresh("events", "research", fetch=None)
            asked = ask.call_count
            for path in (self.data / download.FOLDER).iterdir():
                then = path.stat().st_mtime - 180
                os.utime(path, (then, then))
            self.world.later(minutes=3)
            self.refresh("research", fetch=None)
            self.world.later(hours=1)
            self.refresh("events", asked=False, fetch=None)
        self.assertEqual(ask.call_count, asked)
        looked = {name: datetime.fromisoformat(self.told(name)["checked_at"]) for name in ("research", "events")}
        self.assertAlmostEqual((looked["research"] - NOON).total_seconds(), 0, delta=30)
        self.assertAlmostEqual((looked["events"] - NOON).total_seconds(), 3600, delta=30)


class UpdatedAppTests(WorldTest):
    """A new build of a phone app puts the lists that it was made with in the place of those that are there."""

    def setUp(self):
        super().setUp()
        self.world.now = NOON - timedelta(days=10)
        self.refresh()
        self.seed = self.data.parent / (self.data.name + "-seed")
        self.addCleanup(shutil.rmtree, self.seed, True)
        for source in sources.LISTS:
            name = source.module.root(self.data).name
            shutil.copytree(self.data / name, self.seed / name)
        self.world.now = NOON
        with mock.patch.object(download, "get", lambda url, marks=None: (self.world.fetch(url), {})):
            self.world.another_boss(2000)
            self.refresh(fetch=None)
        self.fetched = {source.name: snapshots.pointed(source.module.root(self.data)) for source in sources.LISTS}
        for folder in self.seed.iterdir():
            shutil.rmtree(self.data / folder.name)
            shutil.copytree(folder, self.data / folder.name)

    def in_use(self):
        return {source.name: snapshots.pointed(source.module.root(self.data)) for source in sources.LISTS}

    def test_the_newer_list_that_the_phone_fetched_itself_comes_back_without_a_network(self):
        self.assertNotEqual(self.in_use()["bosses"], self.fetched["bosses"])
        self.world.fault = {"https://": AssertionError("asked for")}
        self.assertEqual(sources.restore(self.data), ["bosses"])  # the others had not changed since the seed
        self.assertEqual(self.in_use(), self.fetched)
        self.assertEqual(len(sources.bosses.current(self.data)["raids"]), 1)
        self.assertEqual(self.told("bosses")["checked_at"], NOON.isoformat())
        self.assertEqual(sources.restore(self.data), [])

    def test_the_newer_list_of_the_app_stays(self):
        for source in sources.LISTS:
            root = source.module.root(self.data)
            old = snapshots.pointed(root)
            new = f"20270101T000000Z-{old.partition('-')[2]}"
            (root / old).rename(root / new)
            (root / "current").write_text(new, encoding="utf-8")
        before = self.in_use()
        self.assertEqual((sources.restore(self.data), self.in_use()), ([], before))

    def test_without_the_copies_the_list_of_the_app_does(self):
        shutil.rmtree(self.data / download.FOLDER)
        before = self.in_use()
        self.assertEqual((sources.restore(self.data), self.in_use()), ([], before))
        self.assertEqual(self.told("bosses")["checked_at"], (NOON - timedelta(days=10)).isoformat())


class RefresherTests(WorldTest):
    def setUp(self):
        super().setUp()
        self.changed, self.shown, self.said = 0, True, []
        self.refresher = Refresher(self.data, self.world.fetch, changed=self.count, shown=lambda: self.shown,
                                   log=self.said.append)
        self.addCleanup(self.refresher.stop)

    def count(self):
        self.changed += 1

    def until(self, condition):
        for _ in range(1000):
            if condition():
                return
            time.sleep(0.01)
        self.fail("it did not happen")

    def test_it_fetches_what_is_old_and_tells_only_of_something_new(self):
        self.assertEqual(self.refresher.run_once(), refresher.LONGEST_WAIT_SECONDS)
        self.assertEqual((self.changed, self.due()[0]), (1, []))
        fetched = len(self.world.asked)
        self.refresher.run_once()
        self.assertEqual(len(self.world.asked), fetched)  # nothing is old
        self.world.later(days=4)
        self.refresher.run_once()
        self.assertGreater(len(self.world.asked), fetched)
        self.assertEqual((self.changed, self.due()[0]), (1, []))  # looked at, and nothing was new
        self.world.another_boss(2000)
        self.world.later(hours=sources.LISTS[0].hours, minutes=-1)
        self.assertEqual(self.refresher.run_once(), 60)  # the next one is due in a minute
        self.world.later(minutes=1)
        self.refresher.run_once()
        self.assertEqual((self.changed, self.said), (2, []))

    def test_it_waits_as_long_as_nobody_has_the_app_before_them(self):
        self.shown = False
        self.assertEqual((self.refresher.run_once(), self.world.asked), (refresher.LONGEST_WAIT_SECONDS, []))
        self.world.fault = {"https://": download.NoConnection("끊김")}
        self.shown = True
        self.refresher.run_once()
        self.world.later(seconds=sources.AGAIN_SECONDS)
        self.assertEqual(self.due()[0], [])
        self.shown = False
        self.refresher.look(back=True)  # on their way
        self.refresher.run_once()
        self.shown, self.world.fault = True, {}
        self.refresher.run_once()
        self.assertEqual((self.changed, self.due()[0]), (1, []))

    def test_whoever_leaves_in_the_middle_has_the_rest_fetched_the_next_time(self):
        def leaving(url):
            self.shown = self.shown and url != events.SOURCE_URL
            return self.world.fetch(url)

        self.refresher.fetch = leaving
        self.refresher.run_once()
        self.assertEqual((self.changed, self.due()[0]), (1, ["research", "releases", "availability"]))
        self.shown, self.refresher.fetch = True, self.world.fetch
        self.refresher.run_once()
        self.assertEqual(self.due()[0], [])

    def test_the_button_waits_for_a_round_that_is_on_and_then_asks_anew(self):
        begun, go_on, fetch = threading.Event(), threading.Event(), self.world.fetch

        def slow(url):
            begun.set()
            go_on.wait(10)
            return fetch(url)

        self.refresher.fetch = slow
        by_itself = threading.Thread(target=self.refresher.run_once)
        by_itself.start()
        self.assertTrue(begun.wait(10))
        self.assertTrue(self.refresher.running)
        found = []
        pressed = threading.Thread(target=lambda: found.append(self.refresher.press()))
        pressed.start()
        go_on.set()
        by_itself.join(10)
        pressed.join(10)
        self.assertEqual((found[0]["errors"], self.refresher.running), ({}, False))
        self.assertEqual(self.world.asked.count(research.URL), 2)

    def test_a_failure_is_said_and_a_fault_of_the_computer_is_not_tried_again_at_once(self):
        self.world.fault = {research.URL: download.Declined(500)}
        self.assertEqual(self.refresher.run_once(), refresher.LONGEST_WAIT_SECONDS)
        self.assertEqual(self.said, ["필드 리서치 목록을 새로 받지 못했습니다. 있던 것을 그대로 씁니다: "
                                     "받는 곳이 문제가 생겼다고 답했습니다(500)."])
        self.world.later(hours=1)
        with mock.patch.object(sources, "refresh", side_effect=PermissionError("locked")):
            self.assertEqual(self.refresher.run_once(), refresher.AFTER_FAULT_SECONDS)
        self.assertEqual((len(self.said), self.refresher.running), (2, False))
        self.world.fault = {}
        self.refresher.run_once()
        self.assertEqual(self.due()[0], [])

    def test_the_thread_looks_by_itself_and_when_a_page_asks(self):
        self.assertEqual((self.refresher.on, self.refresher.look()), (False, False))  # nobody looks by themselves
        with mock.patch.object(refresher, "START_SECONDS", 0.05):
            self.refresher.start()
            self.assertTrue(self.refresher.look())  # new ones are on their way, whether it has begun or not
            self.until(lambda: self.changed == 1 and not self.refresher.running)
        self.assertEqual((self.refresher.on, self.refresher.look()), (True, False))
        self.world.another_boss(2000)
        self.world.later(hours=4)
        self.shown = False
        self.assertFalse(self.refresher.look())
        self.shown = True
        self.assertTrue(self.refresher.look())
        self.until(lambda: self.changed == 2)
        self.refresher.stop()
        self.assertFalse(self.refresher._thread.is_alive())


class ListsApiTests(WorldTest):
    def test_the_pages_learn_how_the_lists_stand(self):
        with TestClient(create_app(self.data, raid_fetch=self.world.fetch), base_url="http://localhost") as client:
            empty = client.get("/api/lists").json()
            self.assertEqual((empty["auto"], empty["running"]), (False, False))
            self.assertEqual([(item["name"], item["version"], item["checked_at"]) for item in empty["lists"]],
                             [(name, None, None) for name in NAMES])
            self.assertEqual(self.world.asked, [])  # without the thread nothing is fetched
        refresher.START_SECONDS, before = 0, refresher.START_SECONDS
        self.addCleanup(setattr, refresher, "START_SECONDS", before)
        with TestClient(create_app(self.data, raid_fetch=self.world.fetch, auto_refresh=True),
                        base_url="http://localhost") as client:
            for _ in range(1000):
                told = client.get("/api/lists?back=1").json()
                if not told["running"] and all(item["version"] for item in told["lists"]):
                    break
                time.sleep(0.01)
            self.assertTrue(told["auto"])
            self.assertEqual({item["checked_at"] for item in told["lists"]}, {NOON.isoformat()})
            self.assertEqual(told["lists"][0]["next_at"], (NOON + timedelta(hours=sources.LISTS[0].hours)).isoformat())


if __name__ == "__main__":
    unittest.main()
