"""Fetching the lists from outside (the boss list, the event calendar, the release lists, the field research): one plain
GET of a public file. Nothing about the user or the box goes along, and the name that the request gives itself says
nothing about who asks. Until 2026-12-29 four modules had a copy of this each.

A source's module asks with a `fetch(url) -> bytes`, and tests give it a made-up one. `Downloads` is the real one. It
keeps what came last from each address together with the mark that the source put on it (ETag, Last-Modified) and asks
with that mark the next time: a source whose file has not changed says so in a few hundred bytes ("304 Not Modified")
instead of sending it. That makes it cheap to look often, also on a phone (docs/data-sources.md has the numbers)."""
import contextlib
import gzip
import hashlib
import http.client
import io
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from ..files import replace_file

USER_AGENT = "Mozilla/5.0 (compatible; list-reader/1.0)"  # the same for everybody; without one some sources refuse
MAX_BYTES = 4 * 1024 * 1024  # unpacked; the largest list had 0.95 MB on 2026-12-29
TIMEOUT_SECONDS = 30
FOLDER = "downloads"
# No address is asked twice in this time, whoever wants it: ScrapedDuck's owner asks for that, and GitHub, where most of
# the lists are, answers from a copy of its own that is up to ten minutes old.
FRESH = timedelta(minutes=5)
MISSING = timedelta(days=1)  # how long a source's word that it has no such file is good for when nobody asks
KEEP_DAYS = 30  # the copy of an address that nobody asked for that long goes
MARKS = {"ETag": "If-None-Match", "Last-Modified": "If-Modified-Since"}


class NoConnection(OSError):
    """The source could not be reached. The message is shown to the user."""


class Declined(OSError):
    """The source was reached and answered with an error. The message is shown to the user."""

    def __init__(self, status: int, retry_after: timedelta | None = None):
        said = ("그 파일이 없다고" if status in (404, 410) else "잠시 뒤에 다시 하라고" if status in (429, 503)
                else "문제가 생겼다고" if status >= 500 else "내줄 수 없다고")
        super().__init__(f"받는 곳이 {said} 답했습니다({status}).")
        self.status, self.retry_after = status, retry_after

    @property
    def gone(self) -> bool:
        return self.status in (404, 410)


class Refused(OSError):
    """This program itself does not go to that address (server/phone.py). The message is shown to the user."""


def certificates() -> ssl.SSLContext:
    """What tells whether a source is who it says. The Python of an iPhone app does not find the system's certificates;
    there they come from a package (certifi, in pyproject.toml for the iPhone only)."""
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"]:
        try:
            import certifi
        except ImportError:
            return context  # some systems look a certificate up only when they need it
        context.load_verify_locations(certifi.where())
    return context


def get(url: str, marks: dict[str, str] | None = None, limit: int = MAX_BYTES) -> tuple[bytes | None, dict[str, str]]:
    """What an address has, and the marks to ask with the next time; None instead when it still has what these `marks`
    came with."""
    if not url.startswith("https://"):
        raise ValueError(f"https 주소가 아닙니다: {url}")
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(marks or {})}
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data, headers = response.read(limit + 1), response.headers
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 304 and marks:
            return None, marks
        raise Declined(error.code, _retry_after(error.headers.get("Retry-After"))) from error
    except Refused:
        raise
    except (OSError, http.client.HTTPException) as error:
        raise NoConnection(_reason(error)) from error
    length = headers.get("Content-Length") or ""
    if len(data) <= limit and length.isdigit() and len(data) < int(length):
        raise NoConnection("받다가 연결이 끊겼습니다.")
    packed = (headers.get("Content-Encoding") or "identity").lower()
    if packed == "gzip" and len(data) <= limit:
        data = unpack(data, limit)
    elif packed not in ("gzip", "identity"):
        raise ValueError(f"모르는 압축입니다({packed}): {url}")
    if len(data) > limit:
        raise ValueError(f"예상보다 큰 파일입니다: {url}")
    return data, {asked: headers[given] for given, asked in MARKS.items() if headers.get(given)}


def unpack(data: bytes, limit: int = MAX_BYTES) -> bytes:
    """Unpacked, at most one byte more than `limit`: enough to see that it is too much."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as packed:
            return packed.read(limit + 1)
    except (EOFError, gzip.BadGzipFile, zlib.error) as error:
        raise ValueError("받은 파일이 온전하지 않습니다.") from error


def _reason(error: BaseException) -> str:
    cause = getattr(error, "reason", error)  # urllib wraps what happened
    if isinstance(cause, ssl.SSLCertVerificationError):
        return "받는 곳의 인증서를 확인하지 못했습니다. 기기의 날짜와 시각이 맞는지 보세요."
    if isinstance(cause, TimeoutError):
        return "받는 곳의 답이 너무 늦습니다."
    return "받는 곳에 연결하지 못했습니다."


def _retry_after(value: str | None) -> timedelta | None:
    """How long the source asks to be left alone: "120" seconds, or a date."""
    value = (value or "").strip()
    if re.fullmatch(r"\d{1,9}", value):
        return timedelta(seconds=int(value))
    try:
        until = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    until = until if until.tzinfo else until.replace(tzinfo=timezone.utc)
    return max(until - datetime.now(timezone.utc), timedelta(0))


class Downloads:
    """fetch(url) for the sources' modules, with the last copy of each address kept in `folder`: a file with a line of
    JSON (the address, its marks) and the content, packed, which also tells when it was damaged. The file's time is when
    the source was last asked. `trusted`, for a look that nobody asked for, says for how long the copy of an address is
    taken without asking; a page without marks would be sent whole at every look. `age` is that of the oldest copy that
    was taken because its source had been asked minutes ago (FRESH): what is said about a look must not be younger."""

    def __init__(self, folder: Path, trusted: Callable[[str], timedelta] | None = None):
        self.folder, self.trusted, self.age = folder, trusted, timedelta(0)

    def __call__(self, url: str) -> bytes:
        known, about, age = self._read(url)
        gone, trusted = about.get("gone"), FRESH
        if self.trusted is not None:
            trusted = MISSING if gone else max(FRESH, self.trusted(url))
        if known is not None and timedelta(0) <= age < trusted:
            if age < FRESH:
                self.age = max(self.age, age)
            if gone:
                raise Declined(gone)
            return known
        try:
            data, marks = get(url, about.get("marks"))
        except Declined as declined:
            if declined.gone:
                self._write(url, b"", {"gone": declined.status})
            raise
        if data is None:
            with contextlib.suppress(OSError):
                os.utime(self._path(url))
            return known
        self._write(url, data, {"marks": marks})
        return data

    def kept(self, url: str) -> bytes:
        """The copy that is here, whatever its age; nobody is asked."""
        known, about, _age = self._read(url)
        if known is None or about.get("gone"):
            raise NoConnection("받아 둔 사본이 없습니다.")
        return known

    def tidy(self) -> None:
        """Removes the copies that were not asked for in KEEP_DAYS: the pages of past events."""
        oldest = time.time() - KEEP_DAYS * 86400
        for path in self.folder.glob("*.*"):
            with contextlib.suppress(OSError):
                if path.stat().st_mtime < oldest:
                    path.unlink()

    def _path(self, url: str) -> Path:
        return self.folder / f"{hashlib.sha256(url.encode()).hexdigest()[:24]}.download"

    def _read(self, url: str) -> tuple[bytes | None, dict, timedelta]:
        path = self._path(url)
        try:
            head, _, packed = path.read_bytes().partition(b"\n")
            return unpack(packed), dict(json.loads(head)), timedelta(seconds=time.time() - path.stat().st_mtime)
        except (OSError, ValueError, TypeError):
            return None, {}, timedelta(0)

    def _write(self, url: str, data: bytes, about: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(url)
        partial = path.with_suffix(f".{os.getpid()}.partial")
        partial.write_bytes(json.dumps({"url": url, **about}).encode() + b"\n" + gzip.compress(data, 6, mtime=0))
        replace_file(partial, path)
