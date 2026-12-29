"""Replacing a saved file while another thread or process may be reading it. The writer finishes a .partial file and
then puts it in the old file's place, so a reader gets the old text or the new one, never half of it.

On a Mac or Linux that always works. Windows refuses (PermissionError) to replace a file that someone has open, and
for an instant refuses a reader the file that was just put there. Both pass in milliseconds, so on Windows they are
tried again for about a second. Until 2026-12-28 they were not: a scan was marked failed although everything had been
read, because its page asked for the result just as the next one was being saved.

Every package may use this module; it uses none of them (tests/test_layers.py)."""
import errno
import sqlite3
import sys
import time
from collections.abc import Callable
from pathlib import Path

WINDOWS = sys.platform == "win32"
RETRY_SECONDS = 1.0  # in all; a file refused for longer is blocked by something else, and the error is raised
RETRY_EVERY_SECONDS = 0.005


def replace_file(partial: Path, target: Path) -> None:
    """Put the finished partial file in the target's place."""
    _again_on_windows(partial.replace, target)


def read_file(path: Path) -> str:
    """The text of a file that replace_file may be replacing at this moment. For readers that would report the refusal
    as an error, or take the file for a missing one and then save without what is in it."""
    return _again_on_windows(path.read_text, "utf-8")


def storage_full(error: BaseException) -> bool:
    """Whether there was no room left to write, in a file or in a database: the fault that the user can mend."""
    return (getattr(error, "errno", None) == errno.ENOSPC
            or getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL)


def _again_on_windows(action: Callable, argument):
    deadline = time.monotonic() + RETRY_SECONDS
    while True:
        try:
            return action(argument)
        except PermissionError:
            if not WINDOWS or time.monotonic() >= deadline:
                raise
        time.sleep(RETRY_EVERY_SECONDS)
