"""The phone apps' rules and files: each app's copy of the reading rules is compared with cases that must hold Python's
current answers, and a scan file becomes an ordinary scan, also on a computer without an OCR engine."""
import io
import json
import os
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from starlette.testclient import TestClient

from boxscan import platforms
from boxscan.scan import analysis, cleanup, ocr, phone
from boxscan.scan.fields import HP, WINDOW_MARKS
from boxscan.scan.video import run_next
from boxscan.server.app import create_app
from boxscan.store import JobStore

sys.path.insert(0, str(Path(__file__).parents[1] / "harness"))
import phone_cases  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0 made up"


def line(text, x, y, width=200, height=30):
    return {"text": text, "confidence": 1.0, "box": [x, y, width, height]}


def detail(cp, hp, name):
    return [line(f"CP{cp}", 260, 100), line(name, 260, 640), line(f"{hp} / {hp} HP", 260, 725),
            line(f"이 {name}(을)를 잡은 날과 장소는 2024-03-02", 60, 1400, 600)]


MOVES = [line("체육관 배틀 & 레이드", 60, 480, 300), line("물기", 90, 540, 60), line("6", 610, 540, 20),
         line("스톤에지", 90, 740, 120), line("100", 610, 740, 60)]
MANIFEST = {"format": phone.FORMAT, "app": "0.1.0 (1)", "system": "iOS 27.0", "recognizer": "apple-vision-ko-en/rev4",
            "created": "2026-12-23T05:00:00Z", "seconds": 12.0, "ticks_per_second": 10, "all_shiny": False,
            "pokemon": [], "measured": {"text_runs": 4}, "unknown": "left out"}
SCREENS = {1: detail(3818, 187, "마기라스"), 3: MOVES, 5: detail(3818, 187, "마기라스"), 7: detail(3104, 158, "토게키스"),
           9: detail(3104, 158, "토게키스")}


def text_lines(screens):
    return [{"frame": number, "width": 720, "height": 1560, "lines": lines} for number, lines in screens.items()]


def bar_lines(start, end, iv):
    return [{"tick": tick, "iv": iv, "distance": [0.0, 0.2, 0.1]} for tick in range(start, end)]


def scan_file(changes=None, *, compress=zipfile.ZIP_STORED, extra=()):
    """What the app writes; `changes` replaces parts (None leaves one out)."""
    parts = {"manifest.json": json.dumps(MANIFEST),
             "ocr.jsonl": "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in text_lines(SCREENS)),
             "bars.jsonl": "".join(json.dumps(item) + "\n" for item in
                                   bar_lines(42, 55, [15, 14, 13]) + bar_lines(82, 95, [1, 12, 0])),
             **{f"frame-{number:03d}.jpg": JPEG + bytes([number]) for number in SCREENS}, **(changes or {})}
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compress) as archive:
        for name, part in [*parts.items(), *extra]:
            if part is not None:
                archive.writestr(name, part)
    return data.getvalue()


class RuleTests(unittest.TestCase):
    def test_the_app_is_compared_with_pythons_current_answers(self):
        for kind, cases in phone_cases.read().items():
            for number, case in enumerate(cases):
                with self.subTest(kind=kind, number=number):
                    self.assertEqual(json.loads(json.dumps(phone_cases.answer(kind, case))), case["answer"],
                                     "a rule changed: change ios/ScanCore and android/core too and run harness/phone_cases.py")

    def test_the_apps_own_window_in_a_corner_is_not_read_as_the_game(self):
        """The iPhone app's window over the game is in the captured picture too (ios/BoxScan/StatusWindow.swift); the
        Android app's is marked secure and leaves a black box there. This is about its words only: whether it covers
        the game's is seen on a phone."""
        def real(case):  # not the cases that only try a pattern, with every line in the top left corner
            return case["width"] >= 300 and all(h >= 12 and (y > case["width"] / 2 or not HP.search(text))
                                                for text, _, y, _, h in case["lines"])

        screens = [case for case in phone_cases.read()["screens"] if case["lines"] and real(case)]
        self.assertGreater(len(screens), 40)
        for case in screens:
            width, read = case["width"], phone_cases.answer("screens", case)
            for x, y in [(.03, .12), (.55, .12), (.03, 1.82), (.55, 1.82)]:
                for title in ["마기라스", "토게키스 다 읽음", "앞 포켓몬: 기술·조사 못 읽음", "상세 화면을 열어 주세요",
                              "앞: 기술·조사 빠짐", "상세 화면 열기", "밀린 화면은 나중에 읽음", "나중에 읽음"]:
                    window = [[title, (x + .02) * width, y * width, .36 * width, .03 * width]]
                    window += [[word, (x + .02 + n * .1) * width, (y + .08) * width, .07 * width, .03 * width]
                               for n, word in enumerate(["상세", "기술", "조사", "맥스"])]
                    # The strip, here 0.42 of the screen wide, has its marks to the left of the title, on the same row:
                    # in what was read they may lie a little above it.
                    strip = [[word, (x + .01 + n * .055) * width, (y + .006) * width, .035 * width, .018 * width]
                             for n, word in enumerate(["상세", "기술", "조사", "맥스"])]
                    strip += [[title, (x + .23) * width, (y + .008) * width, .14 * width, .02 * width]]
                    for shape, lines in (("window", window), ("strip", strip)):
                        with self.subTest(screen=case["lines"][0][0], x=x, y=y, title=title, shape=shape):
                            self.assertEqual(phone_cases.answer("screens", {**case, "lines": case["lines"] + lines}),
                                             read)
            if any(text in WINDOW_MARKS or text.startswith("상세 ") for text, *_ in case["lines"]):
                continue  # there is a window in this one already
            # The upright strip: 36 of 390 points wide and 368 long, its marks one above the other, and above them on
            # brown what the Pokémon before lacks. It has no other words. The game's rows go on right beside it.
            for x, y in [(.026, .12), (.882, .12), (.026, 1.13), (.882, 1.13)]:
                for missed, marks in [((), 3), ((), 4), (("조사",), 3), (("기술", "조사", "맥스"), 4)]:
                    top = .067 + (.077 + .049 * len(missed) if missed else 0)
                    step = (.877 - top) / marks
                    lines = [[word, (x + .01) * width, (y + .13 + n * .049) * width, .072 * width, .036 * width]
                             for n, word in enumerate(missed)]
                    lines += [[word, (x + .01) * width, (y + top + (n + .5) * step - .018) * width, .072 * width,
                               .036 * width] for n, word in enumerate(["상세", "기술", "조사", "맥스"][:marks])]
                    with self.subTest(screen=case["lines"][0][0], x=x, y=y, missed=missed, marks=marks, shape="side"):
                        self.assertEqual(phone_cases.answer("screens", {**case, "lines": case["lines"] + lines}), read)


class Fixture(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = JobStore(Path(temporary.name) / "data")
        self.client = TestClient(create_app(self.store.root), base_url="http://localhost")
        self.addCleanup(self.client.close)

    def upload(self, data, name="박스 스캔 2026-12-23 140501.boxscan", **params):
        response = self.client.post("/api/scans", params={"filename": name, **params}, content=data,
                                    headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()["id"]

    def read(self, data, icons=False, **params):
        """Uploads the file and lets a worker without an OCR engine read it. With `icons` (on a Mac) the mega level
        icons are read from the pictures the way the iPhone app does it."""
        scan_id = self.upload(data, **params)
        automatic = mock.Mock()
        opener = mock.patch.object(platforms, "picture_opener", return_value=platforms.picture_opener("ios"))
        with (mock.patch.object(ocr, "recognize", side_effect=AssertionError("read again here")),
              opener if icons else mock.patch.object(analysis.megaicons, "attach")):
            self.assertTrue(run_next(self.store, "no-ffmpeg", None, after=automatic,
                                     phone_analyzer=lambda scan: analysis.analyze_scan(self.store, scan, "no-ffmpeg")))
        automatic.assert_not_called()  # the automatic save: the app's readings are always looked at first
        return self.client.get(f"/api/scans/{scan_id}").json()


class ScanFileTests(Fixture):
    def test_a_file_becomes_a_scan_without_an_ocr_engine(self):
        scan = self.read(scan_file())
        self.assertEqual((scan["status"], scan["error"], scan["notice"]), ("ready", None, None))
        self.assertEqual(scan["analysis"]["status"], "done", scan["analysis"]["error"])
        first, second = scan["analysis"]["individuals"]
        self.assertEqual([p["species"]["value"] for p in (first, second)], ["마기라스", "토게키스"])
        self.assertEqual([p["cp"]["value"] for p in (first, second)], [3818, 3104])
        self.assertEqual([p["max_hp"]["value"] for p in (first, second)], [187, 158])
        self.assertEqual(first["moves"]["fast"]["value"], "물기")
        self.assertEqual([move["value"] for move in first["moves"]["charged"]], ["스톤에지"])
        self.assertEqual([list(p["appraisals"][0]["iv"].values()) for p in (first, second)], [[15, 14, 13], [1, 12, 0]])
        self.assertIsNone(first["shiny"])
        # The evidence is the last picture before the bars went away.
        folder = self.store.root / scan["id"]
        self.assertEqual((folder / "iv-01.jpg").read_bytes(), JPEG + bytes([5]))
        self.assertEqual(self.client.get(second["appraisals"][0]["evidence"]).content, JPEG + bytes([9]))
        self.assertEqual(self.client.get(first["detail_frame"]).content[:3], JPEG[:3])
        self.assertEqual(scan["analysis"]["recognizer"]["ocr"], "apple-vision-ko-en/rev4")
        self.assertEqual({path.name for path in folder.iterdir() if path.suffix != ".jpg"},
                         {"phone.json", "ocr.jsonl", "bars.jsonl", "analysis.json"})
        kept = json.loads((folder / "phone.json").read_text(encoding="utf-8"))
        self.assertEqual(kept["measured"], {"text_runs": 4})
        self.assertNotIn("unknown", kept)

    def test_a_file_of_the_android_app_is_read_the_same(self):
        """Only the manifest tells the apps apart: the engine that read the text, the system and the phone's model."""
        manifest = {**MANIFEST, "app": "0.1.0 (1)", "system": "Android 16 (API 36)", "recognizer": "mlkit-ko/16.0.1",
                    "measured": {"device": "made-up phone", "text_runs": 4}}
        scan = self.read(scan_file({"manifest.json": json.dumps(manifest)}))
        self.assertEqual((scan["status"], scan["error"], scan["notice"]), ("ready", None, None))
        self.assertEqual(scan["analysis"]["status"], "done", scan["analysis"]["error"])
        self.assertEqual(scan["analysis"]["recognizer"]["ocr"], "mlkit-ko/16.0.1")
        self.assertEqual([p["species"]["value"] for p in scan["analysis"]["individuals"]], ["마기라스", "토게키스"])
        kept = json.loads((self.store.root / scan["id"] / "phone.json").read_text(encoding="utf-8"))
        self.assertEqual((kept["app"], kept["system"]), ("0.1.0 (1)", "Android 16 (API 36)"))
        self.assertEqual(kept["measured"], {"device": "made-up phone", "text_runs": 4})

    def test_all_shiny_from_the_app_or_the_page(self):
        for scan in (self.read(scan_file({"manifest.json": json.dumps({**MANIFEST, "all_shiny": True})})),
                     self.read(scan_file(), all_shiny=True)):
            self.assertTrue(scan["options"]["all_shiny"])
            self.assertTrue(all(p["shiny"]["value"] for p in scan["analysis"]["individuals"]))

    def test_bars_of_the_next_pokemon_are_not_given_to_this_one(self):
        # The appraisal stays open while swiping: the second window starts while the first Pokémon's frame still lasts.
        bars = bar_lines(42, 55, [15, 14, 13]) + bar_lines(55, 75, [1, 12, 0])
        screens = {1: SCREENS[1], 5: SCREENS[1], 7: SCREENS[7], 9: SCREENS[7]}
        scan = self.read(scan_file({
            "bars.jsonl": "".join(json.dumps(item) + "\n" for item in bars), "frame-003.jpg": None,
            "ocr.jsonl": "".join(json.dumps(item) + "\n" for item in text_lines(screens))}))
        found = [[list(a["iv"].values()) for a in p["appraisals"]] for p in scan["analysis"]["individuals"]]
        self.assertEqual(found, [[[15, 14, 13]], [[1, 12, 0]]])

    def test_a_scan_file_can_be_cleaned_up(self):
        scan = self.read(scan_file())
        (row,) = cleanup.scans(self.store, {})
        self.assertEqual((row["video"], row["live"], row["frames"], row["individuals"]), (False, False, 5, 2))
        self.assertGreater(cleanup.trim(self.store, scan["id"]), 0)
        after = self.client.get(f"/api/scans/{scan['id']}").json()
        self.assertEqual(len(after["analysis"]["individuals"]), 2)

    def test_whatever_the_app_does_not_write_is_refused_and_leaves_nothing(self):
        def lines(*items):
            return "".join(json.dumps(item) + "\n" for item in items)
        screen = text_lines(SCREENS)[0]
        bar = bar_lines(3, 4, [1, 2, 3])[0]
        broken = {
            "cut off": scan_file()[:-30],
            "compressed": scan_file(compress=zipfile.ZIP_DEFLATED),
            "another file": scan_file(extra=[("notes.txt", "x")]),
            "a way out": scan_file(extra=[("../frame-002.jpg", JPEG)]),
            "a folder": scan_file(extra=[("x/frame-002.jpg", JPEG)]),
            "frame 0": scan_file(extra=[("frame-000.jpg", JPEG)]),
            "frame 601": scan_file(extra=[("frame-601.jpg", JPEG)]),
            "no text": scan_file({"ocr.jsonl": None}),
            "no picture": scan_file({"frame-003.jpg": b"<svg>"}),
            "text of a missing frame": scan_file({"ocr.jsonl": lines({**screen, "frame": 2})}),
            "text twice": scan_file({"ocr.jsonl": lines(screen, screen)}),
            "a box of three": scan_file({"ocr.jsonl": lines({**screen, "lines": [
                {"text": "a", "confidence": 1, "box": [1, 2, 3]}]})}),
            "not a number": scan_file({"ocr.jsonl": lines(screen).replace("1.0", "NaN")}),
            "a value of 16": scan_file({"bars.jsonl": lines({**bar, "iv": [16, 0, 0]})}),
            "back in time": scan_file({"bars.jsonl": lines(bar, bar)}),
            "after ten minutes": scan_file({"bars.jsonl": lines({**bar, "tick": 6000})}),
            "a list": scan_file({"manifest.json": "[]"}),
            "deep": scan_file({"manifest.json": "[" * 100_000}),
            "another sampling": scan_file({"manifest.json": json.dumps({**MANIFEST, "ticks_per_second": 24})}),
            "a strange engine": scan_file({"manifest.json": json.dumps({**MANIFEST, "recognizer": "<b>"})}),
        }
        messages = {name: phone.BROKEN for name in broken}
        broken["newer"] = scan_file({"manifest.json": json.dumps({**MANIFEST, "format": "boxscan-phone/2"})})
        messages["newer"] = phone.NEWER
        nothing = {f"frame-{number:03d}.jpg": None for number in SCREENS}
        broken["no screens"] = scan_file({**nothing, "ocr.jsonl": "", "bars.jsonl": ""})
        messages["no screens"] = phone.EMPTY
        for name, data in broken.items():
            with self.subTest(name):
                scan = self.read(data)
                self.assertEqual((scan["status"], scan["error"]), ("failed", messages[name]))
                self.assertEqual([path.name for path in (self.store.root / scan["id"]).iterdir()], ["source"])

    def test_a_video_with_the_wrong_name_is_still_a_video(self):
        scan = self.read(b"\0\0\0\x18ftypqt  ")
        self.assertEqual(scan["status"], "failed")
        self.assertIn("FFmpeg", scan["error"])


@unittest.skipUnless(os.environ.get("BOXSCAN_PHONE_FILE"), "the file that an app's own tests leave")
class AppFileTests(Fixture):
    """ScanTests.swift (ios/ScanCore, on a Mac) drew two made-up Pokémon, scanned the pictures and wrote the file. The
    Kotlin test (android/core, ScanTest) leaves such a file too, and so does the Android app's test on an emulator
    (android/app, ReadingTest), where the app's own text engine read the pictures."""

    def test_the_app_and_the_computer_read_the_same(self):
        data = Path(os.environ["BOXSCAN_PHONE_FILE"]).read_bytes()
        # Each of them draws a row of mega level icons for the first one. Android's opener works on a phone only.
        icons = sys.platform == "darwin" and "메가진화로".encode() in data
        scan = self.read(data, icons)
        self.assertEqual(scan["analysis"]["status"], "done", scan["error"] or scan["analysis"]["error"])
        found = [(p["species"]["value"], p["cp"]["value"], p["max_hp"]["value"], p["moves"]["fast"]["value"],
                  [move["value"] for move in p["moves"]["charged"]], list(p["appraisals"][0]["iv"].values()))
                 for p in scan["analysis"]["individuals"]]
        self.assertEqual(found, [("마기라스", 3818, 187, "물기", ["스톤에지"], [15, 14, 13]),
                                 ("토게키스", 3104, 158, "애교부리기", ["에어슬래시"], [1, 12, 0])])
        levels = [(p.get("mega_level") or {}).get("value") for p in scan["analysis"]["individuals"]]
        self.assertEqual(levels, [2 if icons else None, None])


@unittest.skipUnless(os.environ.get("BOXSCAN_CAPTURED_FILE"), "a scan of an emulator's own screen")
class CapturedFileTests(Fixture):
    """The Android app's test on an emulator (android/app, CaptureTest) scanned whatever was on the emulator's screen:
    pictures from a real capture and what the app's text engine made of them. No Pokémon is on them."""

    def test_a_scan_of_a_real_capture_is_accepted(self):
        scan = self.read(Path(os.environ["BOXSCAN_CAPTURED_FILE"]).read_bytes())
        self.assertIsNone(scan["error"])
        self.assertEqual(scan["analysis"]["status"], "done", scan["analysis"]["error"])
        self.assertEqual(scan["analysis"]["individuals"], [])
        self.assertTrue(scan["analysis"]["recognizer"]["ocr"].startswith("mlkit-ko/"))


if __name__ == "__main__":
    unittest.main()
