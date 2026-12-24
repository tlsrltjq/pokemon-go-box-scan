"""The calls that a phone app makes of its own Python (boxscan/server/phone.py), made here the way an app makes
them, on the made-up data folder that the app's trial starts with (harness/phone_seed.py)."""
import contextlib
import io
import json
import re
import sqlite3
import sys
import unittest
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan.gamedata import reference
from boxscan.server import phone

sys.path.insert(0, str(Path(__file__).parents[1] / "harness"))
import phone_seed  # noqa: E402

ORIGIN = "boxscan://localhost"  # the address an app's web view gives the app's own pages
WEB = Path(__file__).parents[1] / "boxscan" / "server" / "web"


def ask(method: str, target: str, headers=(), body: bytes = b"") -> tuple[int, dict, bytes]:
    """One request as an app packs it: a line of JSON, a line feed, the body. The answer comes back the same way."""
    head = json.dumps({"method": method, "target": target, "headers": [list(pair) for pair in headers]})
    answered, _, content = phone.request(head.encode() + b"\n" + body).partition(b"\n")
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
        self.assertEqual((self.started["reference"], self.started["profiles"]), ("made-up", 1))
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


    def test_nothing_goes_to_the_internet(self):
        refused = "휴대폰 앱의 시험판은 인터넷에서 자료를 받지 않습니다."
        change = [("Origin", ORIGIN)]
        # A name looked up or a connection made would be the first step out; neither happens.
        with mock.patch("socket.getaddrinfo") as looked_up, mock.patch("socket.create_connection") as connected:
            with self.assertRaisesRegex(OSError, refused):
                urllib.request.urlopen("https://example.com/", timeout=5)
            # The three buttons that download on the computer: reference data, the boss list, the images.
            status, _headers, body = ask("POST", "/api/reference/update", change)
            self.assertEqual(status, 502)
            self.assertIn(refused, json.loads(body)["detail"])
            status, _headers, body = ask("POST", f"{self.home}api/raids/current/refresh", change)
            self.assertEqual(status, 502)
            self.assertIn(refused, json.loads(body)["detail"])
            status, _headers, body = ask("POST", f"{self.home}api/sprites/download", change)
            self.assertEqual((status, json.loads(body)["saved"]), (200, 0))
        self.assertEqual((looked_up.call_count, connected.call_count), (0, 0))
        self.assertEqual(self.started["reference"], reference.current_version(self.data))  # what was there stays

    def test_every_download_goes_through_the_way_that_is_closed(self):
        """The app's Python is kept from the internet at urllib.request.urlopen. A download written another way
        would get past that: close it in boxscan/server/phone.py too, then name its file here."""
        code = Path(phone.__file__).parents[1]
        reaching = {path.relative_to(code).as_posix() for path in code.rglob("*.py")
                    if re.search(r"\burlopen\b|\bsocket\b|\bhttp\.client\b|\bftplib\b|\bsmtplib\b|\basyncio\.open_",
                                 path.read_text(encoding="utf-8"))}
        self.assertEqual(reaching, {"battle/bosses.py", "gamedata/events.py", "gamedata/reference.py",
                                    "gamedata/releases.py", "gamedata/sprites.py", "server/inprocess.py",
                                    "server/phone.py"})
        for name in reaching - {"server/inprocess.py", "server/phone.py"}:  # these two only write about it
            lines = [line.strip() for line in (code / name).read_text(encoding="utf-8").splitlines()
                     if re.search(r"\burlopen\b|\bsocket\b", line)]
            self.assertTrue(all(re.fullmatch(r"with urllib\.request\.urlopen\(request, timeout=\d+\) as response:",
                                             line) for line in lines), (name, lines))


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
        self.assertEqual((info["made_up"], info["box"], info["boss"], info["reference"]), (True, 10, "가상몬9", "made-up"))
        self.assertEqual(json.loads((self.root / "seed" / "seed.json").read_text(encoding="utf-8")), info)
        data = reference.load(self.root / "seed")
        self.assertEqual(len(data.stats), 9)
        self.assertTrue(data.move_stats and data.forms(info["boss"]))
        self.assertEqual(self.rows(self.root / "seed"), 10)
        # The same seed gives the same game data, so times of different days are of the same work.
        again = phone_seed.made_up(self.root / "again", species=8, box=10)
        self.assertEqual(reference.to_json(reference.load(self.root / "again")), reference.to_json(data))
        self.assertEqual(again["boss"], info["boss"])

    def test_a_copy_takes_what_a_phone_needs_and_leaves_the_rest(self):
        data = self.root / "data"
        phone_seed.made_up(data, species=8, box=10)
        (data / "seed.json").unlink()  # a computer's data folder has none
        (data / "reference" / "made-up" / "game_master.json").write_text("the downloaded original", encoding="utf-8")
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

        info = phone_seed.copy(data, self.root / "seed")
        # The box is counted as it is listed: the removed entry comes along in the file but is not one of the box.
        self.assertEqual((info["made_up"], info["box"], info["reference"]), (False, 9, "made-up"))
        self.assertEqual(info["boss"], "가상몬1")  # the made-up game data has no 그란돈: the first species by name
        copied = sorted(path.relative_to(self.root / "seed").as_posix()
                        for path in (self.root / "seed").rglob("*") if path.is_file())
        profile = next((data / "profiles").iterdir()).name
        self.assertEqual(copied, sorted([
            "seed.json", "profiles.json", f"profiles/{profile}/box.sqlite3",
            "reference/current", "reference/made-up/reference.json",
            "events/current", "events/20261223T001937Z-made-up/events.json",
            "raid-bosses/current", "raid-bosses/20261223T001937Z-made-up/raidboss.json", "raid-bosses/max-tiers.json",
            "sprites/1.png"]))
        self.assertEqual(self.rows(self.root / "seed"), 10)
        self.assertEqual(reference.to_json(reference.load(self.root / "seed")), reference.to_json(reference.load(data)))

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
