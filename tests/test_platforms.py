"""OCR engine choice and the engine boundary. Synthetic only: no real OCR runs here."""
import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan import analysis, ocr, platforms, video
from boxscan.platforms import mac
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

    def test_windows_without_its_module_says_why(self):
        engine = platforms.ocr_engine("windows-media-ocr")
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
