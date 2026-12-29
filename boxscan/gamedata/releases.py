"""Which Dynamax, Gigantamax and Mega forms are out in Pokémon GO, with their release dates.

The game data holds forms that are not released yet (Mega forms) and has no list of released Dynamax
species at all, so the rankings could only show Dynamax species seen in a box or a Max Battle list. This
module reads the dated release tables of Bulbapedia (community wiki, CC BY-NC-SA), downloaded with the
raid boss list (battle/sources.py), like the event calendar:

- Dynamax (GO): "List of Pokémon capable of Dynamaxing by release date" — each row a date and the
  Pokémon that became able to Dynamax that day (whole evolution lines);
- Gigantamax (GO): "List of Gigantamax Pokémon" — one row per Pokémon with its release date (unreleased
  rows are in HTML comments or have no date);
- Mega Evolution (GO): "List of Mega-Evolved Pokémon" and "List of Primal Pokémon" — one row per form,
  the date shared by X and Y forms (rowspan).

Rows dated after today are kept as upcoming. A form is a game data form code: a regional form from the
row's text (Alolan -> Alola), "*" for any other form the wiki tells apart (Toxtricity's two forms), and
"Normal" otherwise. The wiki is edited by people: if a table yields fewer rows than expected, the update
fails and the previous list stays.
"""
import hashlib
import json
import re
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path

from . import download, snapshots
from .events import REGION_FORMS

SOURCE_NAME = "Bulbapedia"
CREDIT = "Bulbapedia (CC BY-NC-SA)"
PAGES = {"dynamax": "Dynamax_(GO)", "gigantamax": "Gigantamax_(GO)", "mega": "Mega_Evolution_(GO)"}
RAW_URL = "https://bulbapedia.bulbagarden.net/w/index.php?title={title}&action=raw"
ADDRESSES = {kind: RAW_URL.format(title=urllib.parse.quote(title)) for kind, title in PAGES.items()}
PAGE_URL = "https://bulbapedia.bulbagarden.net/wiki/{title}"
KEEP_VERSIONS = 5
MINIMUM = {"dynamax": 50, "gigantamax": 10, "mega": 40}  # fewer rows means the table changed shape
FILE = "releases.json"
TEMP = {"M": "MEGA", "MX": "MEGA_X", "MY": "MEGA_Y", "P": "PRIMAL"}
SPRITE = re.compile(r"\{\{MSP/GO\|(\d{4})([^|}]*)\|([^|}]+)(?:\|([^}]+))?\}\}")
LONG_DATE = re.compile(r"^\|\s*([A-Z][a-z]{2}) (\d{1,2}), (\d{4})\s*$", re.M)
SORT_DATE = re.compile(r'data-sort-value="(\d{4}-\d{2}-\d{2})"')


class ReleaseListError(ValueError):
    pass


def _form(code: str, note: str | None) -> str:
    for word, form in REGION_FORMS.items():
        if note and word in note:
            return form
    return "*" if code.strip() else "Normal"


def _section(text: str, start: str, end: str | None = None) -> str:
    if start not in text:
        raise ReleaseListError(f"표 제목을 찾지 못했습니다: {start}")
    text = text[text.index(start):]
    if end and end in text:
        text = text[:text.index(end)]
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def parse_dynamax(text: str) -> list[dict]:
    rows = []
    for row in _section(text, "==List of Pokémon capable of Dynamaxing", "\n==Bugs").split("\n|-"):
        found = LONG_DATE.search(row)
        if not found and "| TBA" not in row:
            continue
        day = datetime.strptime(" ".join(found.groups()), "%b %d %Y").date().isoformat() if found else None
        for dex, code, name, note in SPRITE.findall(row):
            rows.append({"dex": int(dex), "form": _form(code, note), "name": name, "date": day})
    return rows


def parse_gigantamax(text: str) -> list[dict]:
    rows = []
    for row in _section(text, "==List of Gigantamax Pokémon", "\n==References").split("\n|-"):
        found = SORT_DATE.search(row)
        for dex, code, name, note in SPRITE.findall(row):
            if "GMax" in code:
                rows.append({"dex": int(dex), "form": _form(code.replace("GMax", ""), note), "name": name,
                             "date": found.group(1) if found else None})
    return rows


def parse_mega(text: str) -> list[dict]:
    rows, last = [], None
    for row in _section(text, "==List of Mega-Evolved Pokémon", "\n==Updates").split("\n|-"):
        found = SORT_DATE.search(row)
        if found:
            last = found.group(1)
        for dex, code, name, note in SPRITE.findall(row):
            temp = TEMP.get(code.strip())
            if temp:
                # a row without its own date shares the one above (X and Y forms, rowspan)
                rows.append({"dex": int(dex), "temp": temp, "name": name,
                             "date": last if not found else found.group(1)})
    return rows


PARSERS = {"dynamax": parse_dynamax, "gigantamax": parse_gigantamax, "mega": parse_mega}


def root(data_dir: Path) -> Path:
    return data_dir / "releases"


def update(data_dir: Path, fetch=None, now: datetime | None = None, keep: int = KEEP_VERSIONS) -> dict:
    """Download the three wiki pages, read their tables and save them as a new version when they say something else
    than the version in use. Any page that fails or reads too few rows keeps the previous list (nothing is saved)."""
    fetch = fetch or download.Downloads(data_dir / download.FOLDER)
    now = now or datetime.now(timezone.utc)
    raw, lists = {}, {}
    for kind, title in PAGES.items():
        raw[kind] = fetch(ADDRESSES[kind])
        lists[kind] = PARSERS[kind](raw[kind].decode("utf-8"))
        if len(lists[kind]) < MINIMUM[kind]:
            raise ReleaseListError(f"{title}에서 읽은 줄이 {len(lists[kind])}개뿐입니다. 위키 표 형식이 바뀐 것 같습니다.")
    try:
        before = current(data_dir)
    except (OSError, ValueError, KeyError):
        before = None
    if before and all(before.get(kind) == rows for kind, rows in lists.items()):
        return before["manifest"]
    files = {f"{kind}.wiki.txt": data for kind, data in raw.items()} | {FILE: snapshots.text(lists)}
    return snapshots.save(root(data_dir), SOURCE_NAME, now, files, {
        "credit": CREDIT,
        "files": {kind: {"url": PAGE_URL.format(title=PAGES[kind]), "sha256": hashlib.sha256(data).hexdigest(),
                         "bytes": len(data)} for kind, data in raw.items()},
        "counts": {kind: len(rows) for kind, rows in lists.items()}}, keep)


def current(data_dir: Path) -> dict | None:
    """{"manifest", "dynamax", "gigantamax", "mega"} of the saved version, or None."""
    version = snapshots.pointed(root(data_dir))
    if version is None:
        return None
    folder = root(data_dir) / version
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return {"manifest": manifest, **json.loads((folder / FILE).read_text(encoding="utf-8"))}


def released(listing: dict | None, today: date | None = None) -> dict | None:
    """The forms out by today: {"dynamax": {(dex, form)}, "gigantamax": {(dex, form)},
    "mega": {(dex, temp)}}; form "*" is any form. None without a saved list."""
    if not listing:
        return None
    today = (today or date.today()).isoformat()
    out = {}
    for kind in PARSERS:
        key = "temp" if kind == "mega" else "form"
        out[kind] = {(row["dex"], row[key]) for row in listing.get(kind, [])
                     if row.get("date") and row["date"] <= today}
    return out
