"""Fetching the lists from outside (gamedata/download.py) from a made-up site: nothing here goes to the internet."""
import gzip
import http.client
import io
import os
import socket
import ssl
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from email.message import Message
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan.gamedata import download

PAGE = "https://lists.example/bosses.json"
OTHER = "https://lists.example/page/"


class Site:
    """What a source has under each address. It packs what it sends, and says "not changed" to whoever has it."""

    def __init__(self):
        self.pages: dict[str, tuple[bytes, dict[str, str]]] = {}
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.fault: BaseException | None = None  # what goes wrong with the next requests

    def open(self, request, timeout):
        headers = {name.lower(): value for name, value in request.header_items()}
        self.asked.append((request.full_url, headers))
        if self.fault is not None:
            raise self.fault
        content, marks = self.pages[request.full_url]
        if marks and (headers.get("if-none-match"), headers.get("if-modified-since")) == (
                marks.get("ETag"), marks.get("Last-Modified")):
            raise urllib.error.HTTPError(request.full_url, 304, "Not Modified", Message(), io.BytesIO())
        return answer(gzip.compress(content), {"Content-Encoding": "gzip", **marks})


def answer(body: bytes, headers: dict[str, str]):
    said = Message()
    for name, value in {"Content-Length": str(len(body)), **headers}.items():
        said[name] = value
    stream = io.BytesIO(body)
    stream.headers = said
    return stream


def refusal(status: int, **headers) -> urllib.error.HTTPError:
    said = Message()
    for name, value in headers.items():
        said[name.replace("_", "-")] = value
    return urllib.error.HTTPError(PAGE, status, "no", said, io.BytesIO(b"an error page"))


class DownloadTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "downloads"
        self.site = Site()
        for patched in (mock.patch("urllib.request.urlopen", self.site.open),
                        mock.patch.object(download, "FRESH", timedelta(0))):
            patched.start()
            self.addCleanup(patched.stop)

    def aged(self, url: str, **time_ago) -> None:
        """As if the source had last been asked that long ago."""
        then = time.time() - timedelta(**time_ago).total_seconds()
        os.utime(download.Downloads(self.folder)._path(url), (then, then))

    def test_a_request_says_nothing_about_who_asks(self):
        self.site.pages[PAGE] = (b"[1, 2]", {})
        self.assertEqual(download.Downloads(self.folder)(PAGE), b"[1, 2]")
        ((url, headers),) = self.site.asked
        self.assertEqual((url, sorted(headers)), (PAGE, ["accept-encoding", "user-agent"]))
        self.assertNotRegex(headers["user-agent"].lower(), "boxscan|pokemon|scan")
        with self.assertRaises(ValueError):
            download.get(PAGE.replace("https:", "http:"))
        self.assertEqual(len(self.site.asked), 1)

    def test_what_has_not_changed_is_not_sent_again(self):
        marks = {"ETag": '"abc"', "Last-Modified": "Tue, 29 Dec 2026 02:17:20 GMT"}
        self.site.pages[PAGE] = (b"first", marks)
        fetch = download.Downloads(self.folder)
        self.assertEqual([fetch(PAGE), fetch(PAGE)], [b"first", b"first"])
        self.assertEqual({k: v for k, v in self.site.asked[1][1].items() if k.startswith("if-")},
                         {"if-none-match": '"abc"', "if-modified-since": marks["Last-Modified"]})
        self.site.pages[PAGE] = (b"second", {**marks, "ETag": '"def"'})
        self.assertEqual([fetch(PAGE), fetch(PAGE)], [b"second", b"second"])
        self.assertEqual(self.site.asked[-1][1]["if-none-match"], '"def"')
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_a_copy_that_is_young_enough_is_taken_without_asking(self):
        """The page of an event has no mark: it would be sent whole each time."""
        self.site.pages |= {PAGE: (b"list", {}), OTHER: (b"page", {})}
        fetch = download.Downloads(self.folder, lambda url: timedelta(hours=24 if url == OTHER else 0))
        for _ in range(3):
            self.assertEqual((fetch(PAGE), fetch(OTHER)), (b"list", b"page"))
        self.assertEqual([url for url, _ in self.site.asked], [PAGE, OTHER, PAGE, PAGE])
        self.assertEqual(download.Downloads(self.folder)(OTHER), b"page")  # the user asks: anew
        self.assertEqual(self.site.asked[-1][0], OTHER)
        for hours in (25, -1):  # too old, and from a clock that was ahead then
            self.aged(OTHER, hours=hours)
            before = len(self.site.asked)
            self.assertEqual((fetch(OTHER), len(self.site.asked) - before), (b"page", 1))

    def test_no_address_is_asked_twice_within_minutes(self):
        """Whoever wants it: the button may be pressed again and again."""
        self.site.pages[PAGE] = (b"first", {"ETag": '"abc"'})
        with mock.patch.object(download, "FRESH", timedelta(minutes=5)):
            for fetch in (download.Downloads(self.folder), download.Downloads(self.folder, lambda _url: timedelta(0))):
                self.assertEqual([fetch(PAGE), fetch(PAGE)], [b"first", b"first"])
            self.assertEqual(len(self.site.asked), 1)
            for _ in range(2):  # a source that says "not changed" was asked too
                self.aged(PAGE, minutes=6)
                self.assertEqual([fetch(PAGE), fetch(PAGE)], [b"first", b"first"])
            self.assertEqual(len(self.site.asked), 3)

    def test_a_file_that_is_not_there_is_not_asked_for_at_every_look(self):
        self.site.fault = refusal(404)
        by_itself = download.Downloads(self.folder, lambda _url: timedelta(0))
        for _ in range(3):
            with self.assertRaises(download.Declined) as told:
                by_itself(PAGE)
            self.assertTrue(told.exception.gone)
        self.assertEqual(len(self.site.asked), 1)
        with self.assertRaises(download.NoConnection):
            by_itself.kept(PAGE)
        self.site.fault = None
        self.site.pages[PAGE] = (b"back", {})
        self.assertEqual(download.Downloads(self.folder)(PAGE), b"back")  # the user asks
        self.assertEqual(by_itself.kept(PAGE), b"back")
        self.site.fault = refusal(404)
        with self.assertRaises(download.Declined):
            by_itself(PAGE)
        self.site.fault = None
        self.aged(PAGE, hours=25)
        self.assertEqual(by_itself(PAGE), b"back")

    def test_the_copy_is_there_without_a_network_and_when_it_is_damaged_it_is_not(self):
        fetch = download.Downloads(self.folder)
        with self.assertRaises(download.NoConnection):
            fetch.kept(PAGE)
        self.site.pages[PAGE] = (b"list" * 1000, {"ETag": '"abc"'})
        fetch(PAGE)
        self.site.fault = urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))
        self.assertEqual(fetch.kept(PAGE), b"list" * 1000)
        with self.assertRaisesRegex(download.NoConnection, "연결하지 못했습니다"):
            fetch(PAGE)
        self.site.fault = None
        path = fetch._path(PAGE)
        whole = path.read_bytes()
        for damaged in (whole[:-9], whole.replace(b"{", b"["), whole[:-6] + b"??" + whole[-4:], b""):
            path.write_bytes(damaged)
            with self.assertRaises(download.NoConnection):
                fetch.kept(PAGE)
            self.assertEqual(fetch(PAGE), b"list" * 1000)
            self.assertNotIn("if-none-match", self.site.asked[-1][1])  # it asks for the whole again
            self.assertEqual(path.read_bytes().partition(b"\n")[2], whole.partition(b"\n")[2])

    def test_what_goes_wrong_is_told_apart_and_said_in_plain_words(self):
        no_connection = [
            (urllib.error.URLError(ConnectionRefusedError(10061, "refused")), "연결하지 못했습니다"),
            (urllib.error.URLError(TimeoutError("timed out")), "너무 늦습니다"), (TimeoutError("timed out"), "너무 늦습니다"),
            (urllib.error.URLError(ssl.SSLCertVerificationError(1, "expired")), "인증서"),
            (ConnectionResetError(10054, "reset"), "연결하지 못했습니다"),
            (http.client.RemoteDisconnected("closed"), "연결하지 못했습니다"),
            (http.client.BadStatusLine("?"), "연결하지 못했습니다")]
        for fault, said in no_connection:
            self.site.fault = fault
            with self.subTest(fault=fault), self.assertRaisesRegex(download.NoConnection, said):
                download.get(PAGE)
        later = datetime.now(timezone.utc) + timedelta(minutes=10)
        declined = [(refusal(404), True, None), (refusal(410), True, None), (refusal(500), False, None),
                    (refusal(429, Retry_After="120"), False, 120), (refusal(503, Retry_After="soon"), False, None),
                    (refusal(503, Retry_After=format_datetime(later, usegmt=True)), False, 600),
                    (refusal(503, Retry_After="Tue, 01 Dec 2020 00:00:00 GMT"), False, 0)]
        for fault, gone, wait in declined:
            self.site.fault = fault
            with self.subTest(fault=fault.code), self.assertRaisesRegex(download.Declined, str(fault.code)) as told:
                download.get(PAGE)
            self.assertEqual(told.exception.gone, gone)
            found = told.exception.retry_after
            self.assertEqual(found is None, wait is None)
            if wait is not None:
                self.assertAlmostEqual(found.total_seconds(), wait, delta=5)
        self.site.fault = download.Refused("not this one")  # the gate of a phone app (server/phone.py)
        with self.assertRaises(download.Refused):
            download.get(PAGE)

    def test_half_a_file_is_not_taken_for_a_whole_one(self):
        whole = gzip.compress(os.urandom(400))
        cut = answer(whole[:100], {"Content-Encoding": "gzip"})
        cut.headers.replace_header("Content-Length", str(len(whole)))
        unknown_length = answer(whole[:100], {"Content-Encoding": "gzip"})
        del unknown_length.headers["Content-Length"]
        plain = answer(b"half", {"Content-Length": "8"})
        for sent, error in ((cut, download.NoConnection), (unknown_length, ValueError), (plain, download.NoConnection)):
            with mock.patch("urllib.request.urlopen", lambda *_a, **_k: sent), self.assertRaises(error):
                download.Downloads(self.folder)(PAGE)
        self.assertFalse(self.folder.exists() and list(self.folder.iterdir()))
        with mock.patch("urllib.request.urlopen", lambda *_a, **_k: answer(b"as it is", {})):
            self.assertEqual(download.get(PAGE), (b"as it is", {}))
        with mock.patch("urllib.request.urlopen", lambda *_a, **_k: answer(b"?", {"Content-Encoding": "br"})), \
                self.assertRaisesRegex(ValueError, "br"):
            download.get(PAGE)

    def test_a_file_that_is_far_too_large_is_refused(self):
        for sent in (answer(b"x" * 2000, {}), answer(gzip.compress(b"x" * 100_000), {"Content-Encoding": "gzip"})):
            with mock.patch("urllib.request.urlopen", lambda *_a, **_k: sent), self.assertRaisesRegex(ValueError, "큰 파일"):
                download.get(PAGE, limit=1000)
        self.assertLessEqual(len(download.unpack(gzip.compress(b"x" * 100_000), 1000)), 1001)

    def test_the_copies_of_past_events_go(self):
        self.site.pages |= {PAGE: (b"list", {}), OTHER: (b"page", {})}
        fetch = download.Downloads(self.folder)
        fetch(PAGE), fetch(OTHER)
        long_ago = time.time() - (download.KEEP_DAYS + 1) * 86400
        os.utime(fetch._path(OTHER), (long_ago, long_ago))
        (self.folder / "left.partial").write_bytes(b"")
        os.utime(self.folder / "left.partial", (long_ago, long_ago))
        fetch.tidy()
        self.assertEqual(list(self.folder.iterdir()), [fetch._path(PAGE)])

    def test_a_python_without_certificates_takes_those_of_the_package(self):
        """The Python of an iPhone app finds none of the system's."""
        self.assertGreater(download.certificates().cert_store_stats()["x509_ca"], 0)
        with mock.patch("ssl.create_default_context", lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)):
            self.assertGreater(download.certificates().cert_store_stats()["x509_ca"], 100)


if __name__ == "__main__":
    unittest.main()
