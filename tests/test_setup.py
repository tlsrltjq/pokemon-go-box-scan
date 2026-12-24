"""The first-run checklist (2026-12-23): is the game data there, is the worker running, and the download button."""
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from starlette.testclient import TestClient

from boxscan import heartbeat
from boxscan.gamedata import reference
from boxscan.server.app import create_app
from test_reference_level import synthetic_files

WEB = Path(__file__).resolve().parents[1] / "boxscan" / "server" / "web"


class HeartbeatTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_running_only_while_the_worker_runs(self):
        self.assertFalse(heartbeat.status(self.root)["running"])
        with heartbeat.beating(self.root):
            self.assertEqual(heartbeat.status(self.root), {"running": True, "ocr_problem": None})
        self.assertFalse(heartbeat.status(self.root)["running"])

    def test_a_killed_worker_is_off_after_a_while(self):
        path = self.root / heartbeat.NAME
        path.write_text("{}", encoding="utf-8")
        self.assertTrue(heartbeat.status(self.root)["running"])
        old = time.time() - heartbeat.STALE_SECONDS - 1
        os.utime(path, (old, old))
        self.assertFalse(heartbeat.status(self.root)["running"])

    def test_keeps_beating_during_a_long_scan(self):
        with mock.patch.object(heartbeat, "EVERY_SECONDS", 0.02), heartbeat.beating(self.root):
            path = self.root / heartbeat.NAME
            os.utime(path, (1, 1))
            limit = time.time() + 5
            while not heartbeat.status(self.root)["running"] and time.time() < limit:
                time.sleep(0.02)
            self.assertTrue(heartbeat.status(self.root)["running"])

    def test_tells_why_it_cannot_read(self):
        with heartbeat.beating(self.root, "OCR을 사용할 수 없습니다."):
            self.assertEqual(heartbeat.status(self.root)["ocr_problem"], "OCR을 사용할 수 없습니다.")


class SetupApiTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        files = synthetic_files()
        self.fetch = {url: files[name] for name, url in reference.SOURCES.items()}.__getitem__
        self.client = TestClient(create_app(self.root, reference_fetch=lambda url: self.fetch(url)),
                                 base_url="http://localhost")

    def test_empty_folder_needs_both(self):
        state = self.client.get("/api/setup").json()
        self.assertFalse(state["reference"]["ready"])
        self.assertFalse(state["worker"]["running"])

    def test_button_downloads_the_game_data(self):
        response = self.client.post("/api/reference/update")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["reference"]["ready"])
        self.assertIsNotNone(reference.load(self.root))
        self.assertTrue(self.client.get("/api/setup").json()["reference"]["ready"])

    def test_failed_download_says_so_and_can_be_tried_again(self):
        good = self.fetch

        def offline(url):
            raise OSError("연결 안 됨")
        self.fetch = offline
        response = self.client.post("/api/reference/update")
        self.assertEqual(response.status_code, 502)
        self.assertIn("다시 눌러", response.json()["detail"])
        self.assertFalse(self.client.get("/api/setup").json()["reference"]["ready"])
        self.fetch = good
        self.assertEqual(self.client.post("/api/reference/update").status_code, 200)

    def test_other_sites_cannot_start_the_download(self):
        response = self.client.post("/api/reference/update", headers={"origin": "http://example.com"})
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(reference.current_version(self.root))

    def test_running_worker_is_seen(self):
        with heartbeat.beating(self.root):
            self.assertTrue(self.client.get("/api/setup").json()["worker"]["running"])


class FirstRunTextTests(unittest.TestCase):
    def test_upload_tab_shows_what_to_record(self):
        page = (WEB / "index.html").read_text(encoding="utf-8")
        upload = page[page.index('<form id="upload"'):]
        self.assertIn('class="steps"', upload[:upload.index("</form>")])

    def test_pages_do_not_ask_for_a_command_there_is_a_button_for(self):
        for path in [*WEB.glob("*.js"), *WEB.glob("*.html"), *(WEB.parent / "routes").glob("*.py")]:
            with self.subTest(path=path.name):
                self.assertNotIn("reference update를 실행", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
