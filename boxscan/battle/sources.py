"""The lists from outside in one place: which there are, how old each may get before it is looked at again, what came of
the last look, and fetching them. The raid and Max Battle bosses, the event calendar, the field research, the released
Dynamax, Gigantamax and Mega forms, and the released species, forms and Shadow forms. Nothing of the box is sent.

Until 2026-12-29 they were fetched only when the user asked (the 갱신 button, `raids update`). Since then a server that
runs looks by itself (refresher.py; the user's wish), so three things are kept apart:

- the version in use (gamedata/snapshots.py): made only when a list says something new;
- when a list was last looked at, and why a look failed: lists.json in the data folder. A list that was looked at an
  hour ago and had not changed for a week is an hour old, not a week;
- when to look again: after `hours`, and after a failure later and later (AFTER), so that a missing network or a source
  in trouble is not asked without a pause.

How often other apps do it, what the sources say about it and how often each list really changes was looked up on
2026-12-29 (docs/data-sources.md): the hours below come from there."""
import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

from ..files import read_file, replace_file, storage_full
from ..gamedata import availability, download, events, releases, research, snapshots
from . import bosses

STATE = "lists.json"
PAGE_HOURS = 24  # how long an event's page is good for when nobody asked for a new look: it is sent whole each time
# After a failure, in minutes: the first number after the first one, the last from then on.
AFTER = {
    "lost": (2, 5, 15, 60),  # no connection: a phone in a tunnel, a computer that has just woken up
    "trouble": (15, 60),  # the source has an error, or sent something that cannot be read; from the third one on it is
    # asked as often as one that is well, by its `hours`
    "refused": (15, 24 * 60),  # it does not want to give the file, or has it no more (REFUSALS)
}
REFUSALS = (401, 403, 404, 410)
AGAIN_SECONDS = 30  # somebody opens the app: a lost connection is tried again at once, but not twice in this time
LONGEST = timedelta(days=1)  # that a source may ask to be left alone
SLACK = timedelta(minutes=5)  # a time further ahead than this was written before the clock was set back


class Source(NamedTuple):
    name: str  # in lists.json and in the answers to the pages
    title: str
    module: ModuleType  # with update() and root()
    hours: float  # how old it may get


# In the order they are fetched: what a page needs first, the largest file last.
LISTS = (
    Source("bosses", "보스 목록", bosses, 3),  # made anew two to eight times a day
    Source("events", "이벤트 달력", events, 3),  # four times a day
    Source("research", "필드 리서치 목록", research, 12),  # changes about once a month
    Source("releases", "다이맥스·메가 출시 목록", releases, 72),  # a wiki that does not like programs; one page in a week
    Source("availability", "포켓몬·폼 출시 목록", availability, 24),  # every other day
)
# Every address that the lists are fetched from; one that ends in "/" stands for all below it. A phone app goes to no
# other one (server/phone.py).
ADDRESSES = (*bosses.SOURCES.values(), events.SOURCE_URL, events.LINEUP_URL, events.PAGES, research.URL,
             *releases.ADDRESSES.values(), availability.URL)


def refresh(data_dir: Path, fetch=None, names=None, asked: bool = True, going: Callable[[], bool] = lambda: True,
            keep: int | None = None) -> dict:
    """Looks at the lists (`names`, or all of them), one after the other. The result has each list's manifest under its
    name and, for one that could not be fetched, None there and the reason in "errors"; that one keeps its previous
    copy. When two sources in a row cannot be reached the network is gone, and the rest is not tried. `asked` says that
    the user asked: then the event pages are read anew too. `going` is asked before each list, and when one was lost: a
    phone cuts the connections of an app that is left, which is no failure. `keep` is how many versions of each stay (by
    default as many as its module says)."""
    copies = download.Downloads(data_dir / download.FOLDER, None if asked else _trusted)
    found, lost = {"errors": {}}, 0
    for source in LISTS:
        if names is not None and source.name not in names:
            continue
        if not going():
            break
        error, copies.age = None, timedelta(0)
        if lost < 2:
            try:
                found[source.name] = source.module.update(
                    data_dir, fetch=fetch or copies, **({} if keep is None else {"keep": keep}))
            except (OSError, ValueError) as raised:
                error = raised
            if isinstance(error, download.NoConnection) and not going():
                break
            lost = lost + 1 if isinstance(error, download.NoConnection) else 0
        else:
            error = download.NoConnection("받는 곳에 연결하지 못했습니다.")
            lost += 1
        if error is None:
            _note(data_dir, source.name, {"version": found[source.name]["version"],
                                          "checked_at": (_now() - copies.age).isoformat()})
        else:
            said = "저장할 공간이 없습니다." if storage_full(error) else str(error)
            found[source.name], found["errors"][source.name] = None, said
            _failed(data_dir, source, error, said)
    copies.tidy()
    return found


def _trusted(url: str) -> timedelta:
    return timedelta(hours=PAGE_HOURS) if url.startswith(events.PAGES) else timedelta(0)


def status(data_dir: Path) -> list[dict]:
    """Every list: the version in use, when it was last looked at, why the last look failed, and when the next is due.
    Times are UTC, as text."""
    now, state, found = _now(), _state(data_dir), []
    for source in LISTS:
        noted, version = state.get(source.name) or {}, snapshots.pointed(source.module.root(data_dir))
        text = lambda moment: moment.isoformat(timespec="seconds") if moment else None  # noqa: E731
        failed = bool(noted.get("failures"))
        found.append({"name": source.name, "title": source.title, "version": version,
                      "checked_at": text(_checked(noted, version)),
                      "error": noted.get("error") if failed else None,
                      "failed_at": text(_time(noted.get("failed_at"))) if failed else None,
                      "next_at": text(_next(source, noted, version, now))})
    return found


def checked_at(data_dir: Path, name: str, version: str | None) -> str | None:
    """When the list was last looked at and had this version; the time it came at when nothing was noted since."""
    moment = _checked(_state(data_dir).get(name) or {}, version)
    return moment.isoformat(timespec="seconds") if moment else None


def due(data_dir: Path, back: bool = False) -> tuple[list[str], timedelta]:
    """The lists to look at now, and how long until the next one is due (0 when there are some). `back` says that the
    user has just come back to the app: what failed for want of a connection is tried again."""
    now, state, names, wait = _now(), _state(data_dir), [], LONGEST
    for source in LISTS:
        noted, version = state.get(source.name) or {}, snapshots.pointed(source.module.root(data_dir))
        until = _next(source, noted, version, now) - now
        ago = now - (_time(noted.get("failed_at")) or now)
        if back and noted.get("kind") == "lost" and ago >= timedelta(seconds=AGAIN_SECONDS):
            until = timedelta(0)
        if until <= timedelta(0):
            names.append(source.name)
        wait = min(wait, max(until, timedelta(0)))
    return names, wait


def restore(data_dir: Path) -> list[str]:
    """Puts back the lists that this device fetched itself, where a new build of a phone app has put its own older ones
    in their place (DataFolder.swift, DataFolder.kt). They are read anew from the copies of the downloads, so it needs
    no network. Returns the names of those that were put back."""
    copies, restored = download.Downloads(data_dir / download.FOLDER), []
    for name, noted in _state(data_dir).items():
        source = next((s for s in LISTS if s.name == name), None)
        came = _came(noted.get("version"))
        if source is None or came is None:
            continue
        there = _came(snapshots.pointed(source.module.root(data_dir)))
        if there is not None and there >= came:
            continue
        try:
            manifest = source.module.update(data_dir, fetch=copies.kept, now=came)
        except (OSError, ValueError):
            continue  # the older one is good enough until the next look
        _note(data_dir, name, {**noted, "version": manifest["version"]})
        restored.append(name)
    return restored


# ---------------------------------------------------------------- what is noted about the looks

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _time(text) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _came(version) -> datetime | None:
    """A version is named after the time it came at: "20261229T021720Z-pokemon-go-api"."""
    match = re.match(r"\d{8}T\d{6}Z", version) if isinstance(version, str) else None
    return datetime.strptime(match[0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) if match else None


def _checked(noted: dict, version: str | None) -> datetime | None:
    came = _came(version)
    looked = _time(noted.get("checked_at")) if version and noted.get("version") == version else None
    return max(came, looked) if came and looked else looked or came


def _next(source: Source, noted: dict, version: str | None, now: datetime) -> datetime:
    checked, failed = _checked(noted, version), _time(noted.get("failed_at"))
    if noted.get("failures") and failed and failed <= now + SLACK:
        kind = noted.get("kind")
        steps = (*AFTER["trouble"], source.hours * 60) if kind not in AFTER or kind == "trouble" else AFTER[kind]
        wait = timedelta(minutes=steps[min(int(noted["failures"]), len(steps)) - 1])
        return failed + max(wait, min(timedelta(seconds=noted.get("wait_s") or 0), LONGEST))
    if checked is None or checked > now + SLACK:
        return now
    return checked + timedelta(hours=source.hours)


def _state(data_dir: Path) -> dict[str, dict]:
    try:
        lists = json.loads(read_file(data_dir / STATE))["lists"]
        return {name: noted for name, noted in lists.items() if isinstance(noted, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _note(data_dir: Path, name: str, noted: dict) -> None:
    lists = {**_state(data_dir), name: noted}
    partial = data_dir / f"{STATE}.partial"
    partial.write_text(json.dumps({"lists": lists}, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_file(partial, data_dir / STATE)


def _failed(data_dir: Path, source: Source, error: Exception, said: str) -> None:
    noted = _state(data_dir).get(source.name) or {}
    kind = ("lost" if isinstance(error, download.NoConnection)
            else "refused" if getattr(error, "status", None) in REFUSALS else "trouble")
    failures = int(noted.get("failures") or 0) + 1 if noted.get("kind") == kind else 1
    wait = getattr(error, "retry_after", None)
    _note(data_dir, source.name, {**{k: noted[k] for k in ("version", "checked_at") if k in noted},
                                  "failed_at": _now().isoformat(), "failures": failures, "kind": kind,
                                  "error": said, **({"wait_s": int(wait.total_seconds())} if wait else {})})
