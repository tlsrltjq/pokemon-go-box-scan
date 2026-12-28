"""Which Dynamax, Gigantamax and Mega forms are out in Pokémon GO, with their release dates.

The game data holds forms that are not released yet (Mega forms) and has no list of released Dynamax
species at all, so the rankings could only show Dynamax species seen in a box or a Max Battle list. This
module reads the dated release tables of Bulbapedia (community wiki, CC BY-NC-SA), downloaded only when
the user refreshes (with the raid boss list), like the event calendar:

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
import shutil
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from ..files import replace_file
from .events import REGION_FORMS

SOURCE_NAME = "Bulbapedia"
CREDIT = "Bulbapedia (CC BY-NC-SA)"
PAGES = {"dynamax": "Dynamax_(GO)", "gigantamax": "Gigantamax_(GO)", "mega": "Mega_Evolution_(GO)"}
RAW_URL = "https://bulbapedia.bulbagarden.net/w/index.php?title={title}&action=raw"
PAGE_URL = "https://bulbapedia.bulbagarden.net/wiki/{title}"
USER_AGENT = "boxscan-releases/0.1"
MAX_BYTES = 2 * 1024 * 1024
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


def fetch_limited(url: str, limit: int = MAX_BYTES) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"예상보다 큰 파일입니다: {url}")
    return data


def update(data_dir: Path, fetch=None, now: datetime | None = None) -> dict:
    """Download the three wiki pages, read their tables and save them as a new version. Any page that
    fails or reads too few rows keeps the previous list (nothing is saved)."""
    fetch = fetch or fetch_limited
    now = now or datetime.now(timezone.utc)
    raw, lists = {}, {}
    for kind, title in PAGES.items():
        url = RAW_URL.format(title=urllib.parse.quote(title))
        raw[kind] = fetch(url)
        lists[kind] = PARSERS[kind](raw[kind].decode("utf-8"))
        if len(lists[kind]) < MINIMUM[kind]:
            raise ReleaseListError(f"{title}에서 읽은 줄이 {len(lists[kind])}개뿐입니다. 위키 표 형식이 바뀐 것 같습니다.")
    version = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{SOURCE_NAME}"
    folder = root(data_dir) / version
    folder.mkdir(parents=True, exist_ok=True)
    for kind, data in raw.items():
        (folder / f"{kind}.wiki.txt").write_bytes(data)
    (folder / FILE).write_text(json.dumps(lists, ensure_ascii=False, indent=1), encoding="utf-8")
    manifest = {"version": version, "source": SOURCE_NAME, "credit": CREDIT,
                "fetched_at": now.isoformat(timespec="seconds"),
                "files": {kind: {"url": PAGE_URL.format(title=PAGES[kind]),
                                 "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                          for kind, data in raw.items()},
                "counts": {kind: len(rows) for kind, rows in lists.items()}}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    partial = root(data_dir) / "current.partial"
    partial.write_text(version, encoding="utf-8")
    replace_file(partial, root(data_dir) / "current")
    folders = sorted((p for p in root(data_dir).iterdir() if p.is_dir() and (p / "manifest.json").is_file()),
                     key=lambda p: p.name, reverse=True)
    for old in folders[KEEP_VERSIONS:]:
        if old.name != version:
            shutil.rmtree(old, ignore_errors=True)
    return manifest


def current(data_dir: Path) -> dict | None:
    """{"manifest", "dynamax", "gigantamax", "mega"} of the saved version, or None."""
    pointer = root(data_dir) / "current"
    if not pointer.is_file():
        return None
    folder = root(data_dir) / pointer.read_text(encoding="utf-8").strip()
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
