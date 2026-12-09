"""OCR engine choice and the engine boundary. Synthetic only: no real OCR runs here."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan.scan import analysis, ocr, video
from boxscan import platforms
from boxscan.platforms import mac, windows
from boxscan.store import JobStore


class FakeEngine:
    name = "fake-ocr"
    label = "가짜 OCR"

    def __init__(self, reason=None):
        self.reason, self.prepared, self.calls = reason, 0, []

    def unavailable(self):
        return self.reason

    def version(self):
        return f"{self.name}/1"

    def prepare(self, tool_dir=platforms.TOOL_DIR):
        self.prepared += 1
        return "도구"

    def recognize(self, images, prepared):
        self.calls.append((list(images), prepared))
        return {path: {"path": str(path), "width": 10, "height": 20, "lines": [{"text": "CP100", "confidence": None,
                                                                              "box": [1, 2, 3, 4]}]}
                for path in images}


class EngineChoiceTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("BOXSCAN_OCR", None)

    def test_default_engine_follows_the_operating_system(self):
        self.assertEqual(platforms.default_engine_name("darwin"), "apple-vision")
        self.assertEqual(platforms.default_engine_name("win32"), "windows-media-ocr")
        self.assertEqual(platforms.default_engine_name("linux"), "none")

    def test_mac_engine_keeps_the_recorded_version(self):
        engine = platforms.ocr_engine("apple-vision")
        self.assertIsInstance(engine, mac.AppleVision)
        # Same name as before the split, so earlier analysis.json files and new ones agree.
        self.assertTrue(engine.version().startswith("apple-vision-accurate-ko-en/"))
        self.assertEqual(len(engine.version().split("/")[1]), 12)

    def test_windows_engine_off_windows_says_why(self):
        engine = platforms.ocr_engine("windows-media-ocr")
        self.assertIsInstance(engine, windows.WindowsMediaOcr)
        with mock.patch.object(windows.sys, "platform", "darwin"):
            self.assertIn("Windows", engine.unavailable())
            with self.assertRaises(RuntimeError):
                engine.prepare()

    def test_environment_picks_the_engine_and_unknown_names_are_explained(self):
        os.environ["BOXSCAN_OCR"] = "apple-vision"
        self.assertIsInstance(ocr.engine(), mac.AppleVision)
        os.environ["BOXSCAN_OCR"] = "tesseract"
        self.assertIn("tesseract", ocr.unavailable())

    def test_mac_engine_needs_swiftc_on_a_mac(self):
        with mock.patch.object(mac.sys, "platform", "win32"):
            self.assertIn("swiftc", mac.AppleVision().unavailable())


class FacadeTests(unittest.TestCase):
    def test_calls_go_to_the_current_engine(self):
        fake = FakeEngine()
        with mock.patch.object(ocr, "engine", return_value=fake):
            self.assertIsNone(ocr.unavailable())
            self.assertEqual(ocr.recognizer_version(), "fake-ocr/1")
            self.assertEqual(ocr.recognize([]), {})
            self.assertEqual(fake.prepared, 0)  # nothing to read: the engine is not even prepared
            result = ocr.recognize([Path("a.jpg")])
            self.assertEqual(fake.prepared, 1)
            ocr.recognize([Path("b.jpg")], "준비된 도구")
        self.assertEqual(result[Path("a.jpg")]["lines"][0]["text"], "CP100")
        self.assertEqual(fake.calls[-1], ([Path("b.jpg")], "준비된 도구"))

    def test_apple_vision_output_is_read_as_utf8(self):
        """Korean Windows defaults to cp949; the helpers write UTF-8."""
        line = json.dumps({"path": "a.jpg", "width": 1, "height": 1, "lines": [{"text": "망나뇽", "box": [0, 0, 1, 1]}]},
                          ensure_ascii=False)
        completed = subprocess.CompletedProcess([], 0, stdout=line + "\n", stderr="")
        with mock.patch.object(mac.subprocess, "run", return_value=completed) as run:
            result = mac.AppleVision().recognize([Path("a.jpg")], Path("vision_ocr"))
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(result[Path("a.jpg")]["lines"][0]["text"], "망나뇽")


class WindowsEngineTests(unittest.TestCase):
    def setUp(self):
        windows._language_check.cache_clear()
        self.addCleanup(windows._language_check.cache_clear)

    def test_helper_script_is_ascii(self):
        """Windows PowerShell 5.1 reads a script without a BOM in the system code page (cp949)."""
        self.assertTrue(windows.SCRIPT.read_bytes().isascii())

    def test_lines_come_top_to_bottom_like_vision_without_word_boxes(self):
        item = {"path": "a.jpg", "width": 332, "height": 720, "lines": [
            {"text": "역린", "confidence": None, "box": [35, 583, 34, 18], "words": [{"text": "역린"}]},
            {"text": "15", "confidence": None, "box": [279.5, 521.5, 18, 15], "words": []},  # top above the name's
            {"text": "드래곤테일", "confidence": None, "box": [39, 523.5, 92.5, 20.5], "words": []},
            {"text": "150", "confidence": None, "box": [270, 586, 28, 14], "words": []}]}
        lines = windows._like_vision(item)["lines"]
        self.assertEqual([line["text"] for line in lines], ["드래곤테일", "15", "역린", "150"])
        self.assertEqual(set(lines[0]), {"text", "confidence", "box"})

    def test_recognize_runs_the_bundled_script_and_reads_utf8(self):
        line = json.dumps({"path": "a.jpg", "width": 332, "height": 720,
                           "lines": [{"text": "망나뇽", "confidence": None, "box": [100, 300, 97, 33], "words": []}]},
                          ensure_ascii=False)
        completed = subprocess.CompletedProcess([], 0, stdout=line + "\n", stderr="")
        with mock.patch.object(windows.subprocess, "run", return_value=completed) as run:
            result = windows.WindowsMediaOcr().recognize([Path("a.jpg")], "powershell.exe")
        command = run.call_args.args[0]
        # a.jpg cannot be read, so its width is unknown: the narrow frames' scale
        self.assertEqual(command[command.index("-File") + 1:], [str(windows.SCRIPT), "ko", str(windows.NARROW_SCALE), "a.jpg"])
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(result[Path("a.jpg")]["lines"][0]["text"], "망나뇽")

    def test_missing_korean_ocr_explains_where_to_install_it(self):
        completed = subprocess.CompletedProcess([], windows.NOT_INSTALLED, stdout="", stderr="not installed")
        with (mock.patch.object(windows.sys, "platform", "win32"),
              mock.patch.object(windows.shutil, "which", return_value="powershell.exe"),
              mock.patch.object(windows.subprocess, "run", return_value=completed)):
            reason = windows.WindowsMediaOcr().unavailable()
        self.assertIn("광학 문자 인식", reason)

    def test_version_changes_with_the_reading_settings(self):
        engine = windows.WindowsMediaOcr()
        before = engine.version()
        self.assertTrue(before.startswith("windows-media-ocr-ko/"))
        with mock.patch.object(windows, "SCALE", windows.SCALE + 1):
            self.assertNotEqual(engine.version(), before)

    def test_frames_are_enlarged_by_their_width(self):
        """720 px wide review frames are read at 2x, narrow ones (332 px, older scans) at 3x (2026-12-08)."""
        def jpeg_header(width, height):  # just the start-of-frame marker the width is read from
            return (bytes([0xFF, 0xD8, 0xFF, 0xC0, 0, 17, 8]) + height.to_bytes(2, "big")
                    + width.to_bytes(2, "big") + bytes(12))
        with TemporaryDirectory() as folder:
            wide, narrow = Path(folder) / "wide.jpg", Path(folder) / "narrow.jpg"
            wide.write_bytes(jpeg_header(720, 1560))
            narrow.write_bytes(jpeg_header(332, 720))
            self.assertEqual((windows._jpeg_width(wide), windows._jpeg_width(narrow)), (720, 332))
            completed = subprocess.CompletedProcess([], 0, stdout="", stderr="")
            with mock.patch.object(windows.subprocess, "run", return_value=completed) as run:
                windows.WindowsMediaOcr().recognize([wide, narrow, wide], "powershell.exe")
            calls = [call.args[0][call.args[0].index("-File") + 2:] for call in run.call_args_list]
            self.assertEqual(calls, [["ko", "2", str(wide), str(wide)], ["ko", "3", str(narrow)]])


DRAW = """param([string]$Out)
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap 332, 720
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear([System.Drawing.Color]::White)
$small = New-Object System.Drawing.Font 'Malgun Gothic', 14
$big = New-Object System.Drawing.Font 'Malgun Gothic', 25, ([System.Drawing.FontStyle]::Bold)
$b = [System.Drawing.Brushes]::Black
$g.DrawString('CP2795', $big, $b, 90, 40)
$g.DrawString('망나뇽', $big, $b, 100, 300)
$g.DrawString('HP 165 / 165', $small, $b, 110, 360)
$g.DrawString('드래곤테일', $small, $b, 30, 520)
$g.DrawString('15', $small, $b, 270, 520)
$g.DrawString('역린', $small, $b, 30, 580)
$g.DrawString('150', $small, $b, 265, 580)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Jpeg)
"""


@unittest.skipUnless(sys.platform == "win32", "Windows OCR needs Windows")
class WindowsOcrOnThisComputerTests(unittest.TestCase):
    """A synthetic 332x720 frame drawn with a Korean font, read by the OCR built into Windows."""

    def test_reads_a_synthetic_frame_in_frame_pixels(self):
        engine = windows.WindowsMediaOcr()
        if reason := engine.unavailable():
            self.skipTest(reason)
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            script = folder / "draw.ps1"
            script.write_text(DRAW, encoding="utf-8-sig")  # BOM: Windows PowerShell 5.1 reads it as UTF-8
            image = folder / "frame.jpg"
            subprocess.run([engine.prepare(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-File", str(script), str(image)], check=True, capture_output=True, timeout=60)
            result = engine.recognize([image, folder / "missing.jpg"], engine.prepare())
        frame = result[image]
        self.assertEqual((frame["width"], frame["height"]), (332, 720))
        texts = [line["text"] for line in frame["lines"]]
        self.assertEqual(texts, ["CP2795", "망나뇽", "HP 165 / 165", "드래곤테일", "15", "역린", "150"])
        cp = frame["lines"][0]["box"]
        self.assertTrue(80 <= cp[0] <= 110 and 40 <= cp[1] <= 70, cp)  # drawn at (90, 40): frame pixels, not 2x
        self.assertEqual(result[folder / "missing.jpg"]["error"], "unreadable image")


class WorkerTests(unittest.TestCase):
    def test_worker_without_ocr_extracts_frames_only_and_says_why(self):
        with TemporaryDirectory() as temporary:
            store = JobStore(Path(temporary))
            with mock.patch.object(ocr, "engine", return_value=FakeEngine("이 컴퓨터에는 가짜 OCR이 없습니다.")):
                analyzer, message = analysis.make_analyzer(store, "ffmpeg")
        self.assertIsNone(analyzer)
        self.assertIn("가짜 OCR이 없습니다", message)

    def test_worker_with_ocr_names_the_engine(self):
        with TemporaryDirectory() as temporary:
            store = JobStore(Path(temporary))
            fake = FakeEngine()
            with mock.patch.object(ocr, "engine", return_value=fake):
                analyzer, message = analysis.make_analyzer(store, "ffmpeg")
        self.assertIsNotNone(analyzer)
        self.assertIn("가짜 OCR", message)
        self.assertEqual(fake.prepared, 1)  # prepared once for the worker, not per scan

    def test_skipped_analysis_points_to_doctor(self):
        self.assertIn("doctor", video.SKIPPED)
        self.assertNotIn("Mac", video.SKIPPED)


if __name__ == "__main__":
    unittest.main()
