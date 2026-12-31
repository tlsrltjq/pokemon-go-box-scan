"""The calls that a phone app makes of its own Python (boxscan/server/phone.py), made here the way an app makes
them, on the made-up data folder that the app's trial starts with (harness/phone_seed.py)."""
import contextlib
import errno
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import unittest
import urllib.error
import urllib.request
import urllib.response
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.parse import urlsplit

from starlette.testclient import TestClient

from boxscan.battle import common, max_battle, raid, refresher, sources
from boxscan.box.box import BoxStore
from boxscan.gamedata import download, level, reference, sprites
from boxscan.scan import analysis, video
from boxscan.scan import phone as scan_files
from boxscan.server import phone
from boxscan.server.app import create_app
from boxscan.store import JobStore
from test_phone import SCREENS, detail, scan_file, text_lines
from test_raid_bosses import reference as bosses_reference
from test_sources import WorldTest

sys.path.insert(0, str(Path(__file__).parents[1] / "harness"))
import phone_seed  # noqa: E402

ORIGIN = "boxscan://localhost"  # the address an app's web view gives the app's own pages
WEB = Path(__file__).parents[1] / "boxscan" / "server" / "web"


def ask(method: str, target: str, headers=(), body: bytes = b"", apart=False, **more) -> tuple[int, dict, bytes]:
    """One request as an app packs it: a line of JSON, a line feed, the body. The answer comes back the same way. The
    iPhone gives the body `apart` from the line."""
    head = json.dumps({"method": method, "target": target, "headers": [list(pair) for pair in headers], **more}).encode()
    packed = phone.request(head, body) if apart else phone.request(head + b"\n" + body)
    answered, _, content = packed.partition(b"\n")
    answer = json.loads(answered)
    return answer["status"], {name.lower(): value for name, value in answer["headers"]}, content


def call(function, **values) -> dict:
    return json.loads(function(json.dumps(values, ensure_ascii=False).encode("utf-8")))


class PhoneServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.data = Path(temporary.name) / "data"
        cls.seed = phone_seed.made_up(cls.data, species=12, box=24)
        cls.before = ask("GET", "/api/health")
        cls.started = call(phone.start, data=str(cls.data), origin=ORIGIN)
        cls.addClassCleanup(phone.stop)  # before the folder is removed
        cls.home = cls.started["home"]

    def test_nothing_answers_before_the_start(self):
        status, _headers, body = self.before
        self.assertEqual(status, 503)
        self.assertIn("켜지지 않았습니다", json.loads(body)["detail"])

    def test_the_start_reports_what_the_app_shows(self):
        self.assertRegex(self.home, r"^/p/p-[0-9a-f]{6}/$")
        self.assertEqual((self.started["reference"], self.started["profiles"]), (phone_seed.MADE_UP, 1))
        self.assertRegex(self.started["python"], r"^3\.\d+\.\d+")
        # Asked again, even for another folder, it reports the server that is running.
        again = call(phone.start, data=str(self.data.parent / "another"), origin="other://app")
        self.assertEqual((again["data"], again["home"]), (self.started["data"], self.home))
        self.assertFalse((self.data.parent / "another").exists())

    def test_a_page_and_its_files(self):
        status, headers, body = ask("GET", f"{self.home}raid")
        self.assertEqual((status, headers["content-type"].split(";")[0]), (200, "text/html"))
        self.assertIn("/assets/raid.js", body.decode("utf-8"))
        # A page without the profile in its address is sent on to the first profile's, as on the computer.
        status, headers, _body = ask("GET", "/raid")
        self.assertEqual((status, headers["location"]), (307, f"{self.home}raid"))
        # A web view cannot unpack what an app hands to it: the style sheet comes as it is, however it is asked for.
        status, headers, body = ask("GET", "/assets/style.css", [("Accept-Encoding", "gzip, deflate, br")])
        self.assertEqual((status, headers.get("content-encoding")), (200, None))
        self.assertGreater(len(body), 20_000)
        self.assertIn(":root", body.decode("utf-8"))

    def test_every_page_is_marked_as_being_in_an_app(self):
        """The style sheet and the scripts leave out what the app has bars of its own for (html.in-app)."""
        pages = sorted(path.name for path in WEB.glob("*.html"))
        self.assertGreater(len(pages), 7)
        for page in pages:
            with self.subTest(page):
                written = (WEB / page).read_bytes()
                name = "" if page == "index.html" else page.removesuffix(".html")
                status, headers, body = ask("GET", self.home + name)
                self.assertEqual((status, headers["content-length"]), (200, str(len(body))))
                for own, shown in phone.IN_APP.items():
                    self.assertEqual((written.count(own), body.count(shown)), (1, 1), own)
                    body = body.replace(shown, own)
                self.assertEqual(body, written)
        # The computer's own pages stay as they are written.
        with TestClient(create_app(self.data), base_url="http://localhost") as computer:
            self.assertNotIn("in-app", computer.get(f"{self.home}box").text)

    def test_only_the_apps_own_pages_change_things(self):
        setting = (f"{self.home}api/settings", [("Content-Type", "application/json")], b'{"auto_save": false}')
        target, headers, body = setting
        self.assertEqual(ask("PUT", target, [*headers, ("Origin", ORIGIN)], body)[0], 200)
        # Without an origin: the app itself asking, and the web view's own pages too (seen in the iPhone
        # simulator, 2026-12-24: a POST of a page to its own address carries no Origin).
        self.assertEqual(ask("PUT", target, headers, body)[0], 200)
        status, _headers, answer = ask("PUT", target, [*headers, ("Origin", "https://example.com")], body)
        self.assertEqual((status, json.loads(answer)["detail"]), (403, "다른 사이트의 요청입니다."))
        # The host is the server's own whatever a page says, so no page can be refused for its name.
        self.assertEqual(ask("GET", "/api/health", [("Host", "elsewhere.example")])[0], 200)

    def test_a_request_that_cannot_be_read_is_answered(self):
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            answered, _, content = phone.request(b"not json\n").partition(b"\n")
        self.assertEqual(json.loads(answered)["status"], 500)
        self.assertIn("JSONDecodeError", json.loads(content)["detail"])
        self.assertIn("JSONDecodeError", log.getvalue())  # the error itself goes to the log

    def test_a_recommendation_is_timed(self):
        server, did = phone._server, []
        answer, wait = server.request, server.wait_idle

        def request(method, *rest):
            did.append((method, json.loads(rest[2]) if method == "POST" else None))
            return answer(method, *rest)

        def wait_idle(*limit):
            did.append(("idle", None))
            return wait(*limit)

        with mock.patch.object(server, "request", request), mock.patch.object(server, "wait_idle", wait_idle):
            timed = call(phone.measure, species=self.seed["boss"], tier=self.seed["tier"], runs=2)
        # What is timed is what the battle screen asks for as it opens, and each run begins when nothing else is
        # being answered. The screen's own settings: back in after 10 s (raid.html), which makes the battle longer.
        page = (WEB / "raid.html").read_text(encoding="utf-8")
        self.assertRegex(page, r'<input type="checkbox" name="rejoin" checked>')
        self.assertRegex(page, r'<input name="rejoin_delay_s"[^>]* value="10">')
        asked = {"species": self.seed["boss"], "tier": self.seed["tier"], "weather": "", "trainers": 1, "mega": "off",
                 "rejoin_delay_s": 10}
        self.assertEqual(did[:4], [("idle", None), ("POST", asked)] * 2)
        self.assertEqual([run["status"] for run in timed["runs"]], [200, 200])
        self.assertTrue(all(run["seconds"] > 0 for run in timed["runs"]))
        self.assertEqual((timed["box"], timed["detail"]), (24, None))
        self.assertTrue(timed["party"])
        self.assertTrue(all(re.fullmatch(r"가상몬\d+", name) for name in timed["party"]))
        unknown = call(phone.measure, species="없는보스", runs=1)
        self.assertEqual((unknown["runs"][0]["status"], unknown["party"]), (422, []))
        self.assertTrue(unknown["detail"])

    def test_a_calculation_ends_when_nobody_waits_for_it_any_more(self):
        """The longest one on the battle screens, 모든 날씨와 비교, is stopped in the third of eight weathers."""
        begun, go_on, weathers, simulate = threading.Event(), threading.Event(), [], raid.simulate

        def slow(*how, **more):
            weathers.append(how[6])
            if how[6] == "RAINY":
                begun.set()
                go_on.wait(60)
            return simulate(*how, **more)

        wanted = json.dumps({"species": self.seed["boss"], "tier": self.seed["tier"], "compare_weather": True})
        question = ("POST", f"{self.home}api/raid/recommend", [("content-type", "application/json")], wanted.encode())
        raid.clear_memo()
        with mock.patch.object(raid, "simulate", slow), ThreadPoolExecutor(1) as page:
            answer = page.submit(ask, *question, id="one")
            self.assertTrue(begun.wait(60))
            self.assertEqual(call(phone.progress, id="one"), {"done": 3, "of": 8})
            self.assertEqual(call(phone.progress, id="two"), {"done": 0, "of": 0})
            self.assertEqual(call(phone.give_up, id="two"), {"known": False})
            self.assertEqual(call(phone.give_up, id="one"), {"known": True})
            before = len(weathers)
            go_on.set()
            status, _, content = answer.result(60)
        self.assertEqual((status, json.loads(content)["detail"]), (422, "계산을 멈췄습니다."))
        self.assertLessEqual(len(weathers) - before, 40)  # the Pokémon it was at, against each of the boss's moves
        self.assertEqual(list(dict.fromkeys(weathers)), ["", "CLEAR", "RAINY"])
        self.assertEqual((call(phone.give_up, id="one"), phone._waits), ({"known": False}, {}))
        status, _, content = ask(*question)  # the same question again, by somebody who waits
        self.assertEqual((status, len(json.loads(content)["weather_comparison"])), (200, 8))

    def test_both_engines_look_whether_somebody_waits(self):
        data = reference.load_or_none(self.data)
        box = BoxStore(self.data / "profiles" / self.home.split("/")[2]).list()
        held = common.waiting.set(common.Wait(given_up=True))
        self.addCleanup(common.waiting.reset, held)
        with self.assertRaises(common.GivenUp):
            raid.recommend(data, box, self.seed["boss"], self.seed["tier"])
        with self.assertRaises(common.GivenUp):
            max_battle.recommend(data, box, self.seed["boss"], "3")

    def test_the_app_has_the_web_apps_menu(self):
        """Each tab of both apps has the pages of one section of the web app's menu, under the same names."""
        menu = re.search(r"const NAV_SECTIONS = \[\n(.*?)\n\];", (WEB / "common.js").read_text(encoding="utf-8"), re.S)
        sections = [(part, name, re.findall(r'\["([a-z]*)", "([^"]+)"\]', pages)) for part, name, pages in
                    re.findall(r'id: "(\w+)", label: "([^"]+)", pages: \[(.*)\] \}', menu[1])]
        self.assertEqual(len(sections), len(menu[1].splitlines()))
        tabs = (Path(__file__).parents[1] / "ios/ScanCore/Sources/ScanCore/Place.swift").read_text(encoding="utf-8")
        order = re.search(r"case (scan, .*)", tabs)[1].split(", ")
        names = dict(re.findall(r'case \.(\w+): "([^"]+)"', tabs))
        pages = {part: re.findall(r'Page\(path: "([a-z]*)", name: "([^"]+)"\)', listed)
                 for part, listed in re.findall(r"case \.(\w+): \[(.*)\]", tabs)}
        self.assertEqual([(part, names[part], pages[part]) for part in order], sections)
        kotlin = (Path(__file__).parents[1] / "android/core/src/main/kotlin/app/boxscan/core/Place.kt").read_text(
            encoding="utf-8")
        self.assertEqual([(part.lower(), name, re.findall(r'Page\("([a-z]*)", "([^"]+)"\)', listed))
                          for part, name, listed in re.findall(r'^    ([A-Z]\w+)\("([^"]+)", (Page\(.*)\)[,;]$', kotlin,
                                                               re.M)], sections)

    def test_only_the_lists_come_from_the_internet(self):
        change, refused = [("Origin", ORIGIN)], phone.CLOSED
        lists = [address + "a-raid-day/" * address.endswith("/") for address in sources.ADDRESSES]
        others = ["https://example.com/", "https://leekduck.com/", "http://leekduck.com/events/a-raid-day/",
                  "https://leekduck.com.example/events/", "https://leekduck.com@example.com/events/", lists[0] + "?box=1",
                  "https://leekduck.com:8443/events/", "file:///etc/hosts", "ftp://leekduck.com/events/",
                  *reference.SOURCES.values(), sprites.BASE_URL + "pm1.icon.png"]
        # A name looked up or a connection made would be the first step out.
        with mock.patch("socket.getaddrinfo") as looked_up, \
                mock.patch("socket.create_connection", side_effect=OSError("there is no network in a test")) as connected:
            for address in others:
                with self.subTest(address), self.assertRaisesRegex(download.Refused, refused):
                    urllib.request.urlopen(address, timeout=5)
            # The two larger downloads of the computer: reference data and the images.
            status, _headers, body = ask("POST", "/api/reference/update", change)
            self.assertEqual(status, 502)
            self.assertIn(refused, json.loads(body)["detail"])
            status, _headers, body = ask("POST", f"{self.home}api/sprites/download", change)
            self.assertEqual((status, json.loads(body)["saved"]), (200, 0))
            self.assertEqual((looked_up.call_count, connected.call_count), (0, 0))
            for address in lists:
                with self.subTest(address), self.assertRaisesRegex(urllib.error.URLError, "no network in a test"):
                    urllib.request.urlopen(address, timeout=5)
            self.assertEqual([told.args[0] for told in connected.call_args_list],
                             [(urlsplit(address).hostname, 443) for address in lists])
        self.assertEqual(self.started["reference"], reference.current_version(self.data))  # what was there stays

    def test_a_source_that_sends_it_elsewhere_is_not_followed(self):
        asked = []

        def sent_on(_handler, request):
            asked.append(request.full_url)
            said = Message()
            said["Location"] = "/events/another/" if len(asked) == 1 else "https://example.com/"
            answer = urllib.response.addinfourl(io.BytesIO(b""), said, request.full_url, 302)
            answer.msg = "Found"
            return answer

        with mock.patch.object(urllib.request.HTTPSHandler, "https_open", sent_on), self.assertRaises(download.Refused):
            urllib.request.urlopen("https://leekduck.com/events/one/", timeout=5)
        self.assertEqual(asked, ["https://leekduck.com/events/one/", "https://leekduck.com/events/another/"])

    def test_the_lists_do_not_belong_to_made_up_data(self):
        self.assertFalse(json.loads(ask("GET", "/api/lists")[2])["auto"])
        status, _headers, body = ask("POST", f"{self.home}api/raids/current/refresh", [("Origin", ORIGIN)])
        self.assertEqual((status, phone.MADE_UP in json.loads(body)["detail"]), (502, True))

    def test_every_download_goes_through_the_gate(self):
        """The app's Python reaches the internet at urllib.request.urlopen, where phone.py looks at the address. A
        download written another way would get past that: watch it in boxscan/server/phone.py too, then name its file
        here."""
        code = Path(phone.__file__).parents[1]
        reaching = {path.relative_to(code).as_posix() for path in code.rglob("*.py")
                    if re.search(r"\burlopen\b|\bsocket\b|\bhttp\.client\b|\bftplib\b|\bsmtplib\b|\basyncio\.open_",
                                 path.read_text(encoding="utf-8"))}
        self.assertEqual(reaching, {"gamedata/download.py", "gamedata/reference.py", "gamedata/sprites.py",
                                    "server/inprocess.py", "server/phone.py"})
        for name in reaching - {"server/inprocess.py", "server/phone.py"}:  # these two only write about it
            lines = [line.strip() for line in (code / name).read_text(encoding="utf-8").splitlines()
                     if re.search(r"\burlopen\b|\bsocket\b", line)]
            self.assertTrue(all(re.fullmatch(
                r"with urllib\.request\.urlopen\(request, timeout=(\d+|TIMEOUT_SECONDS)\) as response:", line)
                for line in lines), (name, lines))


class AttendedTests(WorldTest):
    """What the app's Python does unasked, with game data and lists that are not made up as far as it can tell: it keeps
    the lists fresh and calculates ahead, only while the user has the app before them."""

    def setUp(self):
        super().setUp()
        for patched in (mock.patch.object(download, "get", lambda url, marks=None: (self.world.fetch(url), {})),
                        mock.patch.object(download, "FRESH", timedelta(0)),
                        mock.patch.object(refresher, "START_SECONDS", 0.05)):
            patched.start()
            self.addCleanup(patched.stop)
        folder = self.data / "reference" / "t"
        folder.mkdir(parents=True)
        (folder / "reference.json").write_text(json.dumps(reference.to_json(bosses_reference())), encoding="utf-8")
        (self.data / "reference" / "current").write_text("t", encoding="utf-8")
        BoxStore(self.data).approve(
            "scan", 1, {"species": "물몬", "iv": {"attack": 15, "defense": 15, "stamina": 15}, "level": {"value": 40.0},
                        "moves": {"fast": {"move_id": "SPLASH_FAST"}, "charged": [{"move_id": "WAVE"}]}},
            {"scan_id": "scan", "individual": 1})
        self.addCleanup(phone.stop)

    def start(self):
        call(phone.start, data=str(self.data), origin=ORIGIN)
        self.warmer = phone._server.app.state.warmer
        self.warmer.quiet = 0.05

    def until(self, condition):
        for _ in range(1000):
            if (found := condition()):
                return found
            time.sleep(0.01)
        self.fail("it did not happen")

    def lists(self):
        return {item["name"]: item for item in json.loads(ask("GET", "/api/lists")[2])["lists"]}

    def saved(self):
        options = b'{"weather": "", "trainers": "1", "mega": "off", "rejoin_delay_s": 10}'
        return json.loads(ask("POST", "/api/raids/current/cached", [("content-type", "application/json")],
                              options)[2])["results"]

    def test_the_lists_come_by_themselves_and_then_the_recommendations(self):
        self.start()
        self.until(lambda: all(item["version"] for item in self.lists().values()))
        listing = json.loads(ask("GET", "/api/raids/current")[2])
        ok = [boss for boss in listing["raids"] + listing["max_battles"] if boss["status"] == "ok"]
        self.assertGreater(len(ok), 3)
        self.until(lambda: len(self.saved()) == len(ok))  # nobody has asked for one
        self.assertEqual(self.world.asked.count(sources.bosses.SOURCES["raidboss.json"]), 1)
        kept = [p for p in (self.data / "raid-bosses").iterdir() if p.is_dir()]
        for day in range(1, 4):
            self.world.another_boss(2000 + day)
            self.world.later(days=1)
            ask("POST", "/api/raids/current/refresh", [("Origin", ORIGIN)])
            kept = [p for p in (self.data / "raid-bosses").iterdir() if p.is_dir() and p.name != "cache"]
        self.assertEqual(len(kept), 2)  # a phone keeps fewer

    def test_nothing_is_done_unasked_while_the_app_is_left_or_scans(self):
        with mock.patch.object(refresher, "START_SECONDS", 0.5):
            self.start()
            self.assertEqual(call(phone.attend, shown=False, scanning=True), {"at_work": False})
        time.sleep(0.7)
        self.assertEqual((self.world.asked, self.warmer.rounds), ([], 0))
        self.assertEqual(call(phone.attend, shown=True, scanning=True), {"at_work": False})
        self.lists()  # a page asks although the app scans
        time.sleep(0.2)
        self.assertEqual(self.world.asked, [])
        self.assertEqual(call(phone.attend, shown=True, scanning=False), {"at_work": True})
        self.until(lambda: all(item["version"] for item in self.lists().values()))
        self.until(lambda: self.saved())
        # The user presses the button while the app scans: that is done.
        call(phone.attend, shown=True, scanning=True)
        before = len(self.world.asked)
        self.assertEqual(ask("POST", "/api/raids/current/refresh", [("Origin", ORIGIN)])[0], 200)
        self.assertGreater(len(self.world.asked), before)

    def test_the_newer_list_of_the_phone_is_put_back_before_the_first_page(self):
        with mock.patch.object(sources, "restore") as restored:
            self.start()
        restored.assert_called_once_with(self.data)


class TakeTests(unittest.TestCase):
    """A scan file that the app has written becomes a scan of its own Python: read there, looked at in the web view
    and saved one by one, as on the computer."""

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "data"
        phone_seed.made_up(self.data, species=12, box=5)
        self.addCleanup(phone.stop)
        self.start()

    def start(self):
        self.home = call(phone.start, data=str(self.data), origin=ORIGIN)["home"]

    def written(self, name="박스 스캔 2026-12-28 211305.boxscan", content=None) -> Path:
        """What the app leaves in its folder: two Pokémon of the made-up game data."""
        screens = {**SCREENS, 1: detail(3818, 187, "가상몬3"), 5: detail(3818, 187, "가상몬3"),
                   7: detail(3104, 158, "가상몬5"), 9: detail(3104, 158, "가상몬5")}
        lines = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in text_lines(screens))
        path = self.root / name
        path.write_bytes(scan_file({"ocr.jsonl": lines}) if content is None else content)
        return path

    def read(self, scan_id: str) -> dict:
        """The scan as its page asks for it, once it is read."""
        for _ in range(400):
            status, _headers, body = ask("GET", f"{self.home}api/scans/{scan_id}")
            self.assertEqual(status, 200)
            scan = json.loads(body)
            if scan["status"] == "failed" or (scan.get("analysis") or {}).get("status") in ("done", "failed"):
                return scan
            time.sleep(0.02)
        self.fail(f"not read: {scan}")

    def box(self) -> int:
        return len(json.loads(ask("GET", f"{self.home}api/pokemon")[2])["pokemon"])

    def test_a_file_is_read_in_the_app_and_saved_one_by_one(self):
        path = self.written()
        with mock.patch.object(analysis.ocr, "recognize", side_effect=AssertionError("read again here")):
            taken = call(phone.take, path=str(path))
            scan = self.read(taken["id"])
        self.assertTrue(taken["new"])
        self.assertEqual((scan["status"], scan["error"], scan["analysis"]["status"]), ("ready", None, "done"),
                         scan["analysis"]["error"])
        self.assertEqual([p["species"]["value"] for p in scan["analysis"]["individuals"]], ["가상몬3", "가상몬5"])
        self.assertEqual(self.box(), 5)  # nothing is saved on its own
        self.assertTrue(path.is_file())  # the app's file stays: it can still be sent to a computer
        # Asked again for the same file, also with its name written in parts, it is the same scan.
        parts = path.with_name(unicodedata.normalize("NFD", path.name))
        self.assertNotEqual(parts.name, path.name)
        self.assertEqual(call(phone.take, path=str(path)), {"id": taken["id"], "new": False})
        self.assertEqual(call(phone.take, path=str(parts)), {"id": taken["id"], "new": False})
        # The page saves the first one; the scan taken again still knows of it.
        entry = {"values": {"species": "가상몬3", "cp": 3818, "max_hp": 187}}
        status, _headers, body = ask("POST", f"{self.home}api/scans/{taken['id']}/individuals/0/approve",
                                     [("Content-Type", "application/json"), ("Origin", ORIGIN)],
                                     json.dumps(entry, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(status, 200, body.decode("utf-8"))
        self.assertEqual(self.box(), 6)
        self.assertEqual(call(phone.take, path=str(path))["new"], False)
        (row,) = json.loads(ask("GET", f"{self.home}api/scans")[2])["scans"]
        self.assertEqual((row["id"], row["filename"], row["individuals"], row["saved"]), (taken["id"], path.name, 2, 1))

    def test_asked_between_two_steps_a_scan_is_still_being_read(self):
        """2026-12-29: whoever asked after the unpacking and before the analysis was told that the scan is done and has
        nothing in it. The app's list said so and asked no more, and the page would have done the same."""
        seen, record = [], video.record_analysis

        def asked_before(store, scan_id, *given, **named):
            (row,) = json.loads(ask("GET", f"{self.home}api/scans")[2])["scans"]
            page = json.loads(ask("GET", f"{self.home}api/scans/{scan_id}")[2])
            seen.append((row["busy"], row["individuals"], page["status"], page["analysis"]["status"]))
            record(store, scan_id, *given, **named)

        with mock.patch.object(video, "record_analysis", asked_before):
            self.read(call(phone.take, path=str(self.written()))["id"])
        self.assertEqual(seen, [(True, None, "ready", "queued")])

    def test_a_backup_goes_out_of_the_app_and_comes_back(self):
        """How a box moves between the phone and the computer. A web view hands an app no body that is a file, so the
        page reads it first (box.js)."""
        sent = [("Content-Type", "application/json"), ("Origin", ORIGIN)]
        status, _headers, body = ask("POST", f"{self.home}api/backups", sent, b"{}")
        self.assertEqual(status, 200, body.decode("utf-8"))
        made = json.loads(body)
        status, headers, backup = ask("GET", f"{self.home}api/backups/{made['name']}")
        self.assertEqual((status, headers["content-length"]), (200, str(made["bytes"])))
        self.assertIn(made["name"], headers["content-disposition"])
        gone = json.loads(ask("GET", f"{self.home}api/pokemon")[2])["pokemon"][0]
        target = f"{self.home}api/pokemon/{gone['id']}?revision={gone['revision']}"
        self.assertEqual(ask("DELETE", target, [("Origin", ORIGIN)])[0], 204)
        self.assertEqual(self.box(), 4)
        self.assertIn(b"\n", backup)
        for apart in (False, True):
            status, _headers, body = ask("POST", f"{self.home}api/backups/preview",
                                         [("Content-Type", "application/octet-stream"), ("Origin", ORIGIN)], backup, apart)
            self.assertEqual(status, 200, body.decode("utf-8"))
            found = json.loads(body)
            self.assertEqual(found["summary"]["box"]["pokemon"], 5)
        self.assertEqual(self.box(), 4)  # only looked at so far
        status, _headers, body = ask("POST", f"{self.home}api/backups/restore", sent,
                                     json.dumps({"token": found["token"]}).encode("utf-8"))
        self.assertEqual(status, 200, body.decode("utf-8"))
        self.assertEqual(self.box(), 5)
        page = (WEB / "box.js").read_text(encoding="utf-8")
        self.assertIn("body: IN_APP ? await file.arrayBuffer() : file,", page)
        limit = re.search(r"APP_FILE_BYTES = ([\d* ]+);", page)[1]
        app = (Path(__file__).parents[1] / "ios" / "BoxScan" / "WebScreen.swift").read_text(encoding="utf-8")
        self.assertIn(f"let limit = {limit}\n", app)
        bridge = Path(__file__).parents[1] / "android" / "app" / "src" / "main" / "assets" / "bridge.js"
        self.assertIn(f"const LIMIT = {limit};\n", bridge.read_text(encoding="utf-8"))

    def test_a_scan_that_was_deleted_or_refused_is_read_anew(self):
        path = self.written(content=b"PK\x03\x04 cut off")
        first = call(phone.take, path=str(path))["id"]
        self.assertEqual(self.read(first)["error"], scan_files.BROKEN)
        self.written()  # the same name, now a whole file
        second = call(phone.take, path=str(path))
        self.assertEqual((second["new"], self.read(second["id"])["status"]), (True, "ready"))
        self.assertFalse((self.data / first).exists())
        self.assertEqual(ask("DELETE", f"{self.home}api/scans/{second['id']}", [("Origin", ORIGIN)])[0], 200)
        third = call(phone.take, path=str(path))
        self.assertTrue(third["new"])
        self.assertEqual(len({first, second["id"], third["id"]}), 3)

    def test_each_profile_has_its_own_scan_of_a_file(self):
        status, _headers, body = ask("POST", "/api/profiles", [("Content-Type", "application/json"), ("Origin", ORIGIN)],
                                     '{"name": "둘째"}'.encode("utf-8"))
        self.assertEqual(status, 201, body.decode("utf-8"))
        first = self.home.strip("/").removeprefix("p/")
        other = next(p["id"] for p in json.loads(ask("GET", "/api/profiles")[2])["profiles"] if p["id"] != first)
        path = self.written()
        ids = [call(phone.take, path=str(path), profile=profile)["id"] for profile in (first, other)]
        self.assertNotEqual(*ids)
        self.read(ids[0])
        self.home = f"/p/{other}/"
        self.assertEqual([row["id"] for row in json.loads(ask("GET", f"{self.home}api/scans")[2])["scans"]], [ids[1]])
        self.read(ids[1])

    def test_what_cannot_be_taken_is_said_and_leaves_nothing(self):
        before = sorted(path.name for path in self.data.iterdir())
        missing = call(phone.take, path=str(self.root / "없는 파일.boxscan"))
        self.assertIn("스캔 파일을 열지 못했습니다", missing["detail"])
        self.assertEqual(call(phone.take, path=str(self.written()), profile="p-000000")["detail"], "알 수 없는 프로필입니다.")
        self.assertEqual(sorted(path.name for path in self.data.iterdir()), before)
        phone.stop()
        self.assertIn("켜지지 않았습니다", call(phone.take, path=str(self.written()))["detail"])

    def test_an_error_in_the_reading_is_told_without_a_workers_log(self):
        with mock.patch.object(analysis, "assemble", side_effect=ValueError("made up")), \
                contextlib.redirect_stderr(io.StringIO()):
            scan = self.read(call(phone.take, path=str(self.written()))["id"])
        self.assertEqual((scan["analysis"]["status"], scan["analysis"]["error"]), ("failed", phone.FAILED))
        self.assertNotIn("워커", phone.FAILED)
        again = call(phone.take, path=str(self.written()))
        self.assertEqual((again["new"], self.read(again["id"])["analysis"]["status"]), (True, "done"))

    def test_a_full_phone_leaves_no_scan_that_is_read_for_ever(self):
        """2026-12-29: when not even the failure could be written down, the scan's page said "being read" until the app
        was started again, and the scan could not be deleted."""
        full, told, fail = sqlite3.OperationalError("database or disk is full"), [], JobStore.fail_unfinished

        def later(store, error):
            told.append(error)
            if len(told) < 3:
                raise full
            fail(store, error)

        path, home = self.written(), self.home
        with mock.patch.object(JobStore, "finish", side_effect=full), mock.patch.object(phone, "RETRY_SECONDS", 0.05), \
                mock.patch.object(JobStore, "fail_unfinished", later), contextlib.redirect_stderr(io.StringIO()):
            first = self.read(call(phone.take, path=str(path))["id"])
        self.assertEqual((first["status"], first["error"], told), ("failed", phone.FAILED, [phone.FAILED] * 3))
        with mock.patch.object(JobStore, "set_analysis", side_effect=full), contextlib.redirect_stderr(io.StringIO()):
            second = self.read(call(phone.take, path=str(path))["id"])
        self.assertEqual((second["status"], second["analysis"]["status"], second["analysis"]["error"]),
                         ("ready", "failed", phone.FAILED))
        again = call(phone.take, path=str(path))
        self.assertEqual((again["new"], self.read(again["id"])["analysis"]["status"]), (True, "done"))
        self.assertEqual(len(json.loads(ask("GET", f"{home}api/scans")[2])["scans"]), 1)

    def test_a_full_phone_does_not_call_a_good_file_broken(self):
        path, write = self.written(), Path.write_bytes

        def full(place, data):
            if place.name == "frame-007.jpg":
                raise OSError(errno.ENOSPC, "No space left on device")
            return write(place, data)

        with mock.patch.object(Path, "write_bytes", full):
            scan = self.read(call(phone.take, path=str(path))["id"])
        self.assertEqual((scan["status"], scan["error"]), ("failed", scan_files.UNWRITTEN))
        self.assertEqual([place.name for place in (self.data / scan["id"]).iterdir()], ["source"])
        with mock.patch.object(Path, "mkdir", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.assertEqual(call(phone.take, path=str(path)), {"detail": scan_files.UNWRITTEN})
        database = sqlite3.OperationalError("database or disk is full")
        database.sqlite_errorcode = sqlite3.SQLITE_FULL
        with mock.patch.object(JobStore, "create", side_effect=database):
            self.assertEqual(call(phone.take, path=str(path)), {"detail": scan_files.UNWRITTEN})
        with mock.patch.object(JobStore, "create", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(call(phone.take, path=str(path)), {"detail": "스캔 파일을 열지 못했습니다: database is locked"})
        self.assertEqual(self.read(call(phone.take, path=str(path))["id"])["analysis"]["status"], "done")

    def test_what_the_app_was_ended_in_the_middle_of_is_read_on(self):
        """An app is ended without a word: during the unpacking, between two steps or during the analysis."""
        path = self.written()
        taken = call(phone.take, path=str(path))["id"]
        self.read(taken)
        phone.stop()
        folder, store = self.data / taken, JobStore(self.data)
        states = {"while it was unpacked": ("running", None, True), "after it was unpacked": ("ready", None, False),
                  "during the analysis": ("ready", "running", False), "in line": ("queued", None, True)}
        for name, (status, analyzed, with_file) in states.items():
            with self.subTest(name):
                (folder / "analysis.json").unlink()
                if with_file:
                    (folder / "source").write_bytes(path.read_bytes())
                with contextlib.closing(sqlite3.connect(store.database)) as db, db:
                    db.execute("UPDATE scans SET status = ?, analysis_status = ?", (status, analyzed))
                self.start()
                scan = self.read(taken)
                self.assertEqual((scan["analysis"]["status"], len(scan["analysis"]["individuals"])), ("done", 2))
                self.assertFalse((folder / "source").exists())
                phone.stop()

    def test_pages_are_answered_while_a_recommendation_is_calculated(self):
        """A phone calculates in the same Python as it answers from (no processes of its own there): it looks at who
        else waits often enough. The time itself is for harness and device; here only that the setting is made and
        taken back."""
        self.assertAlmostEqual(sys.getswitchinterval(), phone.SWITCH_SECONDS, places=5)
        self.assertIn("boxscan-scans", {thread.name for thread in threading.enumerate()})
        phone.stop()
        self.assertAlmostEqual(sys.getswitchinterval(), 0.005, places=5)
        self.assertNotIn("boxscan-scans", {thread.name for thread in threading.enumerate()})


class OpenAgainTests(unittest.TestCase):
    def test_after_the_stop_the_usual_way_out_is_back(self):
        with TemporaryDirectory() as folder:
            phone_seed.made_up(Path(folder) / "data", species=6, box=6)
            call(phone.start, data=str(Path(folder) / "data"), origin=ORIGIN)
            self.assertIsNotNone(urllib.request._opener)
            phone.stop()
        self.assertIsNone(urllib.request._opener)


class SeedTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def rows(self, folder: Path) -> int:
        box = next((folder / "profiles").glob("*/box.sqlite3"))
        with contextlib.closing(sqlite3.connect(box)) as db:
            return db.execute("SELECT count(*) FROM pokemon").fetchone()[0]

    def test_the_made_up_folder_is_what_the_program_reads(self):
        info = phone_seed.made_up(self.root / "seed", species=8, box=10)
        self.assertEqual((info["made_up"], info["box"], info["boss"], info["reference"]),
                         (True, 10, "가상몬9", phone_seed.MADE_UP))
        self.assertEqual(json.loads((self.root / "seed" / "seed.json").read_text(encoding="utf-8")), info)
        data = reference.load(self.root / "seed")
        self.assertEqual(len(data.stats), 9)
        self.assertTrue(data.move_stats and data.forms(info["boss"]))
        self.assertEqual(self.rows(self.root / "seed"), 10)
        # Each entry is whole, as one from a scan is: its CP and HP are the ones of its level, its moves have names.
        for entry in BoxStore(next((self.root / "seed" / "profiles").iterdir())).list():
            (base,), at = data.forms(entry["species"]), entry["level"]["value"]
            self.assertEqual((entry["cp"], entry["max_hp"]), (level.cp(base, entry["iv"], data.cpm[at]),
                                                              level.hp(base, entry["iv"], data.cpm[at])))
            self.assertTrue(entry["moves"]["fast"]["name"] and all(m["name"] for m in entry["moves"]["charged"]))
        # The same seed gives the same game data, so times of different days are of the same work.
        again = phone_seed.made_up(self.root / "again", species=8, box=10)
        self.assertEqual(reference.to_json(reference.load(self.root / "again")), reference.to_json(data))
        self.assertEqual(again["boss"], info["boss"])

    def computer(self) -> Path:
        """A computer's data folder: a box of 10, one of them removed, game data, lists, pictures, a scan."""
        data = self.root / "data"
        phone_seed.made_up(data, species=8, box=10)
        (data / "seed.json").unlink()  # a computer's data folder has none
        original = data / "reference" / phone_seed.MADE_UP / "game_master.json"
        original.write_text("the downloaded original", encoding="utf-8")
        for name, files in (("events", ["events.json"]), ("raid-bosses", ["raidboss.json"])):
            (data / name / "20261223T001937Z-made-up").mkdir(parents=True)
            for file in files:
                (data / name / "20261223T001937Z-made-up" / file).write_text("{}", encoding="utf-8")
            (data / name / "20261201T000000Z-older").mkdir()
            (data / name / "current").write_text("20261223T001937Z-made-up\n", encoding="utf-8")
        (data / "raid-bosses" / "cache").mkdir()
        (data / "raid-bosses" / "cache" / "saved.json").write_text("{}", encoding="utf-8")
        (data / "raid-bosses" / "max-tiers.json").write_text("{}", encoding="utf-8")
        (data / "research").mkdir()
        (data / "research" / "current").write_text("../events\n", encoding="utf-8")  # not a plain name: left out
        (data / "sprites").mkdir()
        (data / "sprites" / "1.png").write_bytes(b"png")
        (data / "0b3d915d-scan").mkdir()
        (data / "0b3d915d-scan" / "frame-001.jpg").write_bytes(b"jpg")
        (data / "scans.sqlite3").write_bytes(b"")
        with contextlib.closing(sqlite3.connect(next((data / "profiles").glob("*/box.sqlite3")))) as db, db:
            db.execute("UPDATE pokemon SET deleted_at = '2026-12-24T00:00:00+00:00' "
                       "WHERE id = (SELECT id FROM pokemon LIMIT 1)")
        return data

    def seeded(self) -> list[str]:
        return sorted(path.relative_to(self.root / "seed").as_posix()
                      for path in (self.root / "seed").rglob("*") if path.is_file())

    # What anybody's app has the same of; the pictures are not among it.
    GAME = ["seed.json", "reference/current", f"reference/{phone_seed.MADE_UP}/reference.json",
            "events/current", "events/20261223T001937Z-made-up/events.json",
            "raid-bosses/current", "raid-bosses/20261223T001937Z-made-up/raidboss.json"]

    def test_a_copy_takes_what_a_phone_needs_and_leaves_the_rest(self):
        data = self.computer()
        info = phone_seed.copy(data, self.root / "seed")
        # The box is counted as it is listed: the removed entry comes along in the file but is not one of the box.
        self.assertEqual((info["made_up"], info["box"], info["reference"]), (False, 9, phone_seed.MADE_UP))
        self.assertEqual(info["boss"], "가상몬1")  # the made-up game data has no 그란돈: the first species by name
        profile = next((data / "profiles").iterdir()).name
        self.assertEqual(self.seeded(), sorted([
            *self.GAME, "profiles.json", f"profiles/{profile}/box.sqlite3", "raid-bosses/max-tiers.json",
            "sprites/1.png"]))
        self.assertEqual(self.rows(self.root / "seed"), 10)
        self.assertEqual(reference.to_json(reference.load(self.root / "seed")), reference.to_json(reference.load(data)))

    def test_whoever_builds_the_app_hears_of_missing_pictures(self):
        """The app fetches none itself. The build goes on, also where the console does not know the letters."""
        data = self.computer()
        left = 2 * len(reference.load(data).stats) - 1  # plain and shiny; one is there
        for console in ("utf-8", "cp949", "ascii"):
            made = subprocess.run(
                [sys.executable, str(Path(phone_seed.__file__)), "copy", str(data), str(self.root / "seed")],
                capture_output=True, env={**os.environ, "PYTHONIOENCODING": console})
            self.assertEqual(made.returncode, 0, made.stderr)
            self.assertTrue(made.stderr.startswith(f"{left} pictures are not in it".encode()), made.stderr)

    def test_made_up_raids_can_be_calculated(self):
        phone_seed.made_up(self.root / "seed", species=8, box=10)
        self.assertFalse((self.root / "seed" / "raid-bosses").exists())  # as before, unless it is asked for them
        phone_seed.made_up(self.root / "seed", species=8, box=10, raids=5)
        home = call(phone.start, data=str(self.root / "seed"), origin=ORIGIN)["home"]
        self.addCleanup(phone.stop)
        raids = json.loads(ask("GET", f"{home}api/raids/current")[2])["raids"]
        self.assertEqual([(boss["status"], boss["tier"], boss["species"]) for boss in raids],
                         [("ok", tier, f"가상몬{number}") for tier, number in
                          (("5", 8), ("5", 5), ("3", 7), ("3", 4), ("1", 6))])
        wanted = {name: raids[0][name] for name in ("kind", "species", "form", "temp", "shadow", "tier")}
        status, _headers, body = ask("POST", f"{home}api/raids/current/recommend", [("content-type", "application/json")],
                                     json.dumps({**wanted, "trainers": "1", "mega": "off"}).encode())
        self.assertEqual((status, len(json.loads(body)["summary"]["party"])), (200, 6))

    def test_an_app_for_others_brings_game_data_and_nobodys_box(self):
        data = self.computer()
        info = phone_seed.game(data, self.root / "seed")
        self.assertEqual((info["made_up"], info["box"], info["boss"], info["reference"]),
                         (False, 0, "가상몬1", phone_seed.MADE_UP))
        self.assertEqual(self.seeded(), sorted(self.GAME))
        self.assertEqual(reference.to_json(reference.load(self.root / "seed")), reference.to_json(reference.load(data)))
        # The program begins without a profile, and the app makes the first one: an empty box.
        started = call(phone.start, data=str(self.root / "seed"), origin=ORIGIN)
        self.addCleanup(phone.stop)
        self.assertEqual((started["home"], started["profiles"]), ("/", 0))
        status, _, made = ask("POST", "/api/profiles", [("content-type", "application/json"), ("origin", ORIGIN)],
                              json.dumps({"name": "내 박스"}).encode())
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(ask("GET", f"/p/{json.loads(made)['id']}/api/pokemon")[2]), {"pokemon": []})

    def test_game_data_of_an_older_program_is_derived_anew_for_the_app(self):
        """The app cannot do it itself, and the computer's own file is left to the computer's program."""
        data = self.computer()
        kept = data / "reference" / phone_seed.MADE_UP / "reference.json"
        older = json.loads(kept.read_text(encoding="utf-8"))
        del older["evolutions"]
        kept.write_text(json.dumps(older), encoding="utf-8")

        def rebuild(_data_dir, out):
            (out / "reference.json").write_text(json.dumps({**older, "evolutions": {"1|Normal": []}}), encoding="utf-8")

        with mock.patch.object(reference, "rebuild", side_effect=rebuild) as called:
            phone_seed.game(data, self.root / "seed")
        self.assertEqual(called.call_count, 1)
        self.assertEqual(json.loads(kept.read_text(encoding="utf-8")), older)
        self.assertEqual(reference.load(self.root / "seed").evolutions, {"1|Normal": []})

    def test_only_an_empty_folder_or_an_older_seed_is_written_over(self):
        phone_seed.made_up(self.root / "seed", species=4, box=2)
        self.assertEqual(phone_seed.made_up(self.root / "seed", species=4, box=3)["box"], 3)  # an older seed: replaced
        (self.root / "mine").mkdir()
        (self.root / "mine" / "note.txt").write_text("the owner's own file", encoding="utf-8")
        with self.assertRaises(ValueError):
            phone_seed.made_up(self.root / "mine")
        self.assertEqual([path.name for path in (self.root / "mine").iterdir()], ["note.txt"])
        with self.assertRaises(ValueError):  # no game data to copy
            phone_seed.copy(self.root / "mine", self.root / "out")
        self.assertFalse((self.root / "out").exists())


if __name__ == "__main__":
    unittest.main()
