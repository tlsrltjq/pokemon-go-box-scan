"""Whether the user has a phone app before them, and whether a page of it is being answered at this moment.

What the server does unasked (recommendations calculated ahead, battle/prewarm.py; a look for new lists,
battle/refresher.py) it does on a phone only while the user looks at the app, for the sake of the battery and of the
game, and it lets the pages go first. An Android app says when it comes to the screen, leaves it, and scans
(server/phone.py, attend). An app that says nothing (the iPhone's, 2026-12-29) counts as looked at for as long as its
pages ask for something: a visible page with a list asks once a minute (server/web/lists.js)."""
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

SILENT_SECONDS = 90  # without a request: longer than the minute between two questions of a visible page
PROFILE = re.compile(r"/p/([^/?]+)")


class Presence:
    def __init__(self):
        self.answering = 0  # requests of the pages that are being answered
        self.profile: str | None = None  # whose pages were asked for last
        self.came: Callable[[], None] = lambda: None  # what to do when the user is back, and when they are gone
        self.left: Callable[[], None] = lambda: None
        self._guard = threading.Lock()
        self._told: bool | None = None  # what the app said last; None as long as it says nothing
        self._heard = time.time()  # the start counts: somebody has just opened the app

    def there(self) -> bool:
        if self._told is not None:
            return self._told
        return 0 <= time.time() - self._heard < SILENT_SECONDS

    def tell(self, shown: bool, scanning: bool) -> None:
        """The app says how it is with it. While it scans it is not looked at, whatever is on the screen: the game is
        being played and the processor reads its picture."""
        before, self._told = self.there(), shown and not scanning
        if self._told != before:
            (self.came if self._told else self.left)()

    @contextmanager
    def request(self, target: str) -> Iterator[None]:
        """Around the answer to a request of a page."""
        before, self._heard = self.there(), time.time()
        found = PROFILE.match(target)
        with self._guard:
            other = bool(found) and self.profile not in (None, found[1])
            self.profile = found[1] if found else self.profile
            self.answering += 1
        try:
            if self.there() and (other or not before):
                self.came()
            yield
        finally:
            with self._guard:
                self.answering -= 1
