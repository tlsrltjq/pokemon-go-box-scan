"""Replacing a saved file while it is being read (boxscan/files.py). Windows refuses that for as long as the reader has
the file open, and refuses a reader the file that was just put there, so on Windows the tests with a real reader fail
without the helper; a Mac or Linux lets both through at once. Made-up data in temporary folders."""
import contextlib
import errno
import itertools
import json
import sqlite3
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from starlette.testclient import TestClient

from boxscan import files
from boxscan.box import autosave
from boxscan.scan import analysis
from boxscan.server.app import create_app
from boxscan.store import JobStore


def refusal() -> PermissionError:
    return PermissionError(13, "Permission denied")


@contextlib.contextmanager
def being_read(path: Path, seconds: float = 0.1):
    """Another thread has the file open for a moment, as the server has when the scan page asks for a result.
    Gives the list its text is put into."""
    opened, texts = threading.Event(), []

    def reader():
        with path.open(encoding="utf-8") as file:
            opened.set()
            time.sleep(seconds)
            texts.append(file.read())
    thread = threading.Thread(target=reader)
    thread.start()
    try:
        if not opened.wait(30):
            raise RuntimeError("the reader did not start")
        yield texts
    finally:
        thread.join()


class FilesTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.target, self.partial = self.folder / "made-up.json", self.folder / "made-up.partial"
        self.target.write_text("old", encoding="utf-8")
        self.partial.write_text("new", encoding="utf-8")

    def test_a_full_disk_is_told_from_other_errors(self):
        database = sqlite3.OperationalError("database or disk is full")
        self.assertFalse(files.storage_full(database))  # known by its number, not by its words
        database.sqlite_errorcode = sqlite3.SQLITE_FULL
        self.assertTrue(files.storage_full(database))
        self.assertTrue(files.storage_full(OSError(errno.ENOSPC, "No space left on device")))
        self.assertFalse(files.storage_full(OSError(errno.EACCES, "Permission denied")))
        self.assertFalse(files.storage_full(ValueError()))

    def patient(self, seconds: float = 30):
        """A busy computer may be slow to let the other thread finish: these tests are not about how long."""
        return mock.patch.object(files, "RETRY_SECONDS", seconds)

    def test_a_file_being_read_is_replaced_once_the_reader_is_done(self):
        with self.patient(), being_read(self.target) as texts:
            files.replace_file(self.partial, self.target)
        self.assertEqual((texts, self.target.read_text(encoding="utf-8")), (["old"], "new"))
        self.assertFalse(self.partial.exists())

    def test_a_scan_result_is_saved_while_the_page_reads_the_one_before(self):
        analysis.write_result(self.folder, {"made up": 1})
        with self.patient(), being_read(self.folder / analysis.RESULT):
            analysis.write_result(self.folder, {"made up": 2})
        self.assertEqual(json.loads((self.folder / analysis.RESULT).read_text(encoding="utf-8")), {"made up": 2})

    @unittest.skipUnless(files.WINDOWS, "열려 있는 파일을 바꾸지 못하는 것은 Windows뿐")
    def test_a_file_that_stays_open_is_an_error(self):
        with self.patient(0.2), self.target.open(encoding="utf-8"):
            started = time.perf_counter()
            with self.assertRaises(PermissionError):
                files.replace_file(self.partial, self.target)
            self.assertGreater(time.perf_counter() - started, 0.1)  # not at the first refusal
        # Both files are as they were, so nothing is lost and the next save can go on from here.
        self.assertEqual((self.target.read_text(encoding="utf-8"), self.partial.read_text(encoding="utf-8")),
                         ("old", "new"))

    def test_a_reader_gets_the_old_text_or_the_new_one_and_no_error(self):
        texts = ["old" * 5000, "new" * 5000]
        self.target.write_text(texts[0], encoding="utf-8")

        def replace_again_and_again():
            for number in range(100):
                self.partial.write_text(texts[number % 2], encoding="utf-8")
                files.replace_file(self.partial, self.target)

        with self.patient(), ThreadPoolExecutor(max_workers=1) as pool:
            writing = pool.submit(replace_again_and_again)
            while not writing.done():
                self.assertIn(files.read_file(self.target), texts)
            writing.result()

    def test_only_windows_tries_again(self):
        """On a Mac or Linux a refusal is about the user's rights, not about a reader: said at once, as before."""
        for windows, tries in ((True, 3), (False, 1)):
            partial = mock.Mock(**{"replace.side_effect": [refusal(), refusal(), None]})
            saved = mock.Mock(**{"read_text.side_effect": [refusal(), refusal(), "text"]})
            with self.subTest(windows=windows), mock.patch.object(files, "WINDOWS", windows), self.patient():
                if windows:
                    files.replace_file(partial, self.target)
                    self.assertEqual(files.read_file(saved), "text")
                else:
                    self.assertRaises(PermissionError, files.replace_file, partial, self.target)
                    self.assertRaises(PermissionError, files.read_file, saved)
                self.assertEqual((partial.replace.call_count, saved.read_text.call_count), (tries, tries))


class ScanResultReaderTests(unittest.TestCase):
    """Everything on the server that reads a scan's result, at the moment a new one is put in its place."""

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = JobStore(Path(temporary.name) / "data")
        self.client = TestClient(create_app(self.store.root), base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.scan_id = "11111111-1111-4111-8111-111111111111"
        self.store.create(self.scan_id, "made-up.mp4", status="ready")
        (self.store.root / self.scan_id).mkdir()
        individual = {"frames": [1], "start_seconds": 0, "end_seconds": 1, "max_hp": None,
                      "cp": {"value": 100, "votes": 1, "observations": 1},
                      "species": {"value": "하나몬", "votes": 1, "observations": 1}}
        analysis.write_result(self.store.root / self.scan_id, {
            "individuals": [individual], "frames": [], "unassigned_appraisals": [], "recognizer": {"ocr": "fake"},
            "created_at": "2026-01-01T00:00:00+00:00"})
        self.store.set_analysis(self.scan_id, "done")

    def test_each_reads_it_a_moment_later(self):
        read_text, refuse = Path.read_text, itertools.cycle([True, False])

        def refused_at_first(path, *args, **options):
            if path.name == analysis.RESULT and next(refuse):
                raise refusal()
            return read_text(path, *args, **options)

        scan = f"/api/scans/{self.scan_id}"
        with mock.patch.object(files, "WINDOWS", True), mock.patch.object(Path, "read_text", refused_at_first):
            self.assertEqual(self.client.get("/api/scans").json()["scans"][0]["individuals"], 1)
            self.assertEqual(len(self.client.get(scan).json()["analysis"]["individuals"]), 1)
            self.assertEqual(self.client.get(f"{scan}/box-list").json()["tiles"], [])
            saved = self.client.post(f"{scan}/individuals/0/approve", json={"values": {"species": "하나몬", "cp": 100}})
            self.assertEqual(saved.status_code, 200, saved.text)
            again = autosave.run(self.store, mock.Mock(**{"approval.return_value": {}}), self.scan_id, None)
            self.assertEqual((again["saved"], again["check"]), ([], []))  # approved above: nothing left to save


if __name__ == "__main__":
    unittest.main()
