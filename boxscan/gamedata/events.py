"""Pokémon GO event calendar: events, raid hours, spotlight hours, community days, raid rotations.

A plain GET of a public JSON file (and of the public pages of near events, for Max Battle tiers and
1-/3-star raid bosses, and LeekDuck's raid lineup file, for 1-/3-star bosses of lineups without an
event), by itself when the calendar is old or when the user asks (battle/sources.py). A calendar that
differs from the one in use is kept under `data/events/` in a folder named after its UTC time with the
URL, SHA-256 and fetch time. A failed download or validation keeps the previous calendar.

Source: ScrapedDuck's `events.json` (LeekDuck's event list, scraped with LeekDuck's permission).
Its terms: credit ScrapedDuck and LeekDuck, no paywall, no advertising. Event names are English as
published; Pokémon names in raid, spotlight and community day details are mapped to Korean through
the reference data when the English name matches, and kept as published otherwise.

Times: most `start`/`end` values have no offset and are the local wall-clock time everywhere (the
way the game schedules events); values ending in `Z` are UTC and are converted to this computer's
local time.
"""
import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import download, snapshots
from .forms import display_name
from .reference import Reference

SOURCE_NAME = "ScrapedDuck"
SOURCE_HOME = "https://github.com/bigfoott/ScrapedDuck"
SOURCE_URL = "https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/events.json"
CREDIT = "ScrapedDuck · LeekDuck"
KEEP_VERSIONS = 10
FILE = "events.json"

TYPE_NAMES = {
    "raid-hour": "레이드 아워", "raid-day": "레이드 데이", "raid-battles": "레이드 보스",
    "raid-weekend": "레이드 위크엔드", "max-battles": "맥스배틀", "max-mondays": "맥스 먼데이",
    "pokemon-spotlight-hour": "스포트라이트 아워", "community-day": "커뮤니티 데이",
    "event": "이벤트", "season": "시즌", "go-pass": "GO 패스", "go-battle-league": "GO 배틀리그",
    "pokemon-go-tour": "GO 투어", "pokemon-go-fest": "GO Fest", "timed-research": "기간 한정 리서치",
    "research": "리서치", "special-research": "스페셜 리서치", "choose-your-path": "선택 이벤트",
    "research-day": "리서치 데이", "elite-raids": "엘리트 레이드", "safari-zone": "사파리존",
    "live-event": "현장 이벤트", "city-safari": "시티 사파리", "wild-area": "와일드 에어리어",
    "raid-lineup": "레이드 라인업",
}
# Types that are about raids or Max Battles: shown first and matched to the boss cards.
RAID_TYPES = {"raid-hour", "raid-day", "raid-battles", "raid-weekend", "max-battles", "max-mondays", "elite-raids"}
REGIONAL = {"Alolan": "알로라", "Galarian": "가라르", "Hisuian": "히스이", "Paldean": "팔데아"}


# A Max Battle event's own page (LeekDuck) often says the tier: "will appear in six-star Max Battles".
# An event's own page lists its 1- and 3-star raid bosses ("Raids" > "Three-Star Raids"), which the
# calendar file does not carry and the boss list source picks up only once the event starts in the
# Americas (2026-12-08: 한카리아스·고릴타 in 3-star raids from 10:00 in Seoul, the list still had 해무기).
# Only the pages of such events that are on or start within PAGE_DAYS are read, with the calendar. A Max Battle
# tier is kept only when the whole page names one tier (a page with several tiers is left to the guess).
MAX_TYPES = {"max-battles", "max-mondays"}
RAID_PAGE_TYPES = {"event", "community-day", "raid-day", "raid-weekend", "pokemon-go-tour", "pokemon-go-fest",
                   "live-event", "city-safari", "wild-area", "safari-zone"}
PAGE_DAYS = 7
PAGE_LIMIT = 15
PAGE_HOST = "https://leekduck.com/"
PAGES = PAGE_HOST + "events/"
PAGE_TIER_FILE = "max-tiers.json"
PAGE_RAID_FILE = "page-raids.json"
TIER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "gmax",
              "1": "1", "2": "2", "3": "3", "4": "4", "5": "5", "6": "gmax"}
PAGE_TIER = re.compile(r"\b(one|two|three|four|five|six|[1-6])[\s-]*(?:star|★)\s+Max\s+Battles?", re.IGNORECASE)
# Raid tiers read from an event page. 5-star, mega and shadow bosses come from the calendar's own raid
# rotations: an event page also lists 5-star bosses that appear only on scheduled days.
PAGE_RAID_TIERS = {"one": "1", "1": "1", "three": "3", "3": "3"}
PAGE_RAID_HEADING = re.compile(r"^(one|three|1|3)[\s-]*star\s+raids?$", re.IGNORECASE)

# LeekDuck's raid lineups: the file its 현재 레이드 보스 page reads, with each lineup's local start and end
# and its bosses by tier in words ("Sableye, Meditite, Timburr, and Yamask in 1-star raids; Wobbuffet, …").
# A lineup without an event of its own (2026-12-15 06:00: 마자용·치렁·히스이 워글 in 3-star raids after the
# Champions event) is in neither the calendar nor an event page, and the boss list source kept the
# event's 3-star bosses. Only the 1- and 3-star bosses of regular (not shadow) lineups are used.
LINEUP_URL = PAGE_HOST + "raids/manifest.json"
LINEUP_FILE = "raid-lineups.json"
LINEUP_LINK = PAGE_HOST + "raid-bosses/"
LINEUP_TYPE = "raid-lineup"
LINEUP_TIER = re.compile(r"^(.+?)\s+in\s+([13])-star\s+raids?$", re.IGNORECASE)
# Not at the full stop of a name (Mr. Mime, Mr. Rime, Mime Jr.): 가라르 마임맨 was read as "Mime" (2026-12-30).
LINEUP_PART = re.compile(r";\s*|(?<!\bMr)(?<!\bJr)\.\s*")


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))).strip()


def page_tier(page: bytes) -> str | None:
    """The Max Battle tier an event page states ("1"–"5", "gmax" for six-star), or None."""
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page.decode("utf-8", "ignore")))
    tiers = {TIER_WORDS[word.lower()] for word in PAGE_TIER.findall(text)}
    return tiers.pop() if len(tiers) == 1 else None


def page_raids(page: bytes) -> dict[str, list[str]]:
    """The 1- and 3-star raid bosses an event page lists, by tier ({"3": ["Garchomp", "Rillaboom"]}):
    the Pokémon names under "One-Star Raids" and "Three-Star Raids" in the page's "Raids" section.
    Empty when the page has no such section."""
    text = page.decode("utf-8", "ignore")
    start = re.search(r"<h2[^>]*\bid=[\"']raids[\"'][^>]*>", text)
    if not start:
        return {}
    end = text.find("<h2", start.end())
    section = text[start.end():end if end >= 0 else len(text)]
    found: dict[str, list[str]] = {}
    for heading in re.finditer(r"<h3[^>]*>(.*?)</h3>(.*?)(?=<h3|$)", section, re.DOTALL):
        title = PAGE_RAID_HEADING.match(_text(heading[1]))
        if not title:
            continue
        names = found.setdefault(PAGE_RAID_TIERS[title[1].lower()], [])
        for name in re.findall(r"class=[\"']pkmn-name[\"'][^>]*>(.*?)</div>", heading[2], re.DOTALL):
            if (name := _text(name)) and name not in names:
                names.append(name)
    return {tier: names for tier, names in found.items() if names}


def lineup_raids(description: str) -> dict[str, list[str]]:
    """The 1- and 3-star bosses a lineup's description names, by tier ({"3": ["Wobbuffet", …]})."""
    found: dict[str, list[str]] = {}
    for part in LINEUP_PART.split(description or ""):
        match = LINEUP_TIER.match(part.strip())
        if not match:
            continue
        names = re.split(r",\s*(?:and\s+)?|\s+and\s+", match[1])
        found.setdefault(match[2], []).extend(n.strip() for n in names if n.strip())
    return found


def _lineup_time(value) -> datetime | None:
    """"2026-12-15 06:00:00 -0800" as a naive local time: the wall-clock part when the lineup is in
    local time everywhere, otherwise converted to this computer's time."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return None


def lineups(data: bytes) -> list[dict]:
    """The regular raid lineups of LeekDuck's lineup file that name 1- or 3-star bosses, shaped like
    calendar events ("raids" holds the bosses by tier). Empty when the file cannot be read."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return []
    found = []
    for item in (value.get("regular_raids") if isinstance(value, dict) else None) or []:
        if not isinstance(item, dict) or not item.get("slug"):
            continue
        times = []
        for key in ("start_date", "end_date"):
            moment = _lineup_time(item.get(key))
            if moment is not None:
                moment = (moment.replace(tzinfo=None) if item.get("local_time") is not False
                          else moment.astimezone().replace(tzinfo=None))
            times.append(moment)
        raids = lineup_raids(str(item.get("description") or ""))
        if not raids or times[0] is None:
            continue
        found.append({"id": f"lineup:{item['slug']}", "name": str(item.get("title") or item["slug"]),
                      "type": LINEUP_TYPE, "link": LINEUP_LINK, "start": times[0], "end": times[1],
                      "raids": raids})
    return found


def _pages(events: list[dict], fetch, now: datetime, previous: dict) -> tuple[dict[str, str], dict[str, dict]]:
    """Max Battle tiers and 1-/3-star raid bosses read from the pages of upcoming and live events,
    soonest first; a page that cannot be read keeps what the previous download found for that event."""
    tiers, raids = {}, {}
    wanted = [e for e in events if e["type"] in MAX_TYPES | RAID_PAGE_TYPES and isinstance(e.get("link"), str)
              and e["link"].startswith(PAGES) and (e["end"] is None or e["end"] > now)
              and (e["start"] is None or e["start"] - now < timedelta(days=PAGE_DAYS))]
    wanted.sort(key=lambda e: e["start"] or now)
    for event in wanted[:PAGE_LIMIT]:
        try:
            page = fetch(event["link"])
        except (OSError, ValueError):
            page = None
        if event["type"] in MAX_TYPES:
            tier = page_tier(page) if page is not None else (previous.get("page_tiers") or {}).get(event["id"])
            if tier:
                tiers[event["id"]] = tier
        else:
            bosses = page_raids(page) if page is not None else (previous.get("page_raids") or {}).get(event["id"])
            if bosses:
                raids[event["id"]] = bosses
    return tiers, raids


class EventListError(ValueError):
    """The downloaded calendar cannot be used. The message is shown to the user."""


def root(data_dir: Path) -> Path:
    return data_dir / "events"


def update(data_dir: Path, fetch=None, now: datetime | None = None, keep: int = KEEP_VERSIONS) -> dict:
    """Download the calendar with the pages of near events and the raid lineups, and make it the one in use. One that
    says the same as the one in use makes no new version: that one's manifest is returned."""
    fetch = fetch or download.Downloads(data_dir / download.FOLDER)
    now = now or datetime.now(timezone.utc)
    data = fetch(SOURCE_URL)
    events = parse(data)
    if not events:
        raise EventListError("받은 이벤트 목록이 비어 있습니다. 기존 달력을 유지합니다.")
    try:
        previous = current(data_dir) or {}
    except (OSError, ValueError, KeyError):
        previous = {}
    tiers, raids = _pages(events, fetch, now.astimezone().replace(tzinfo=None), previous)
    try:
        lineup_data = fetch(LINEUP_URL)
        json.loads(lineup_data.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        lineup_data = previous.get("lineup_data")  # a failed download keeps the previous lineups
    found = {"events": events, "page_tiers": tiers, "page_raids": raids,
             "lineups": lineups(lineup_data) if lineup_data is not None else []}
    if previous and all(previous[name] == value for name, value in found.items()):
        return previous["manifest"]
    files = {FILE: data, PAGE_TIER_FILE: snapshots.text(tiers), PAGE_RAID_FILE: snapshots.text(raids)}
    if lineup_data is not None:
        files[LINEUP_FILE] = lineup_data
    return snapshots.save(root(data_dir), SOURCE_NAME, now, files, {
        "source_home": SOURCE_HOME, "credit": CREDIT,
        "file": {"url": SOURCE_URL, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)},
        "count": len(events), "page_tiers": len(tiers), "page_raids": len(raids),
        "raid_lineups": len(found["lineups"])}, keep)


def parse(data: bytes) -> list[dict]:
    """The usable events of a download: each needs an id, a name and at least a start or an end."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise EventListError("이벤트 목록을 JSON으로 읽지 못했습니다.") from None
    if not isinstance(value, list):
        raise EventListError("이벤트 목록의 형식이 예상과 다릅니다(배열이 아님).")
    events = []
    for item in value:
        if not isinstance(item, dict) or not item.get("eventID") or not item.get("name"):
            continue
        start, end = _time(item.get("start")), _time(item.get("end"))
        if start is None and end is None:
            continue  # announced without a date yet
        events.append({"id": str(item["eventID"]), "name": str(item["name"]), "type": str(item.get("eventType") or ""),
                       "heading": item.get("heading"), "link": item.get("link"), "image": item.get("image"),
                       "start": start, "end": end, "extra": item.get("extraData") or {}})
    return events


def _time(value) -> datetime | None:
    """A naive local datetime: offset-less values are local wall-clock time, "Z" values are UTC."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo else parsed


def current(data_dir: Path) -> dict | None:
    version = snapshots.pointed(root(data_dir))
    if version is None:
        return None
    folder = root(data_dir) / version
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    pages = {}
    for key, name in (("page_tiers", PAGE_TIER_FILE), ("page_raids", PAGE_RAID_FILE)):
        try:
            value = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = {}  # downloaded before the event pages were read
        pages[key] = value if isinstance(value, dict) else {}
    try:
        lineup_data = (folder / LINEUP_FILE).read_bytes()
    except OSError:
        lineup_data = None  # downloaded before the lineups were read
    return {"manifest": manifest, "events": parse((folder / FILE).read_bytes()), **pages,
            "lineup_data": lineup_data, "lineups": lineups(lineup_data) if lineup_data is not None else []}


def next_change(listing: dict | None, now: datetime | None = None) -> str | None:
    """When the next event or raid lineup of the saved calendar begins or ends, in local time: until then a page
    shows what is right, and from then on it has to ask again, although no new list was fetched."""
    now = now or datetime.now()
    times = (event[side] for name in ("events", "lineups") for event in (listing or {}).get(name) or []
             for side in ("start", "end"))
    later = min((time for time in times if time is not None and time > now), default=None)
    return later.isoformat(timespec="minutes") if later else None


def english_names(reference: Reference | None) -> dict[str, int]:
    """English species name (letters only, lower case) -> pokemon id, from the game master names."""
    if reference is None:
        return {}
    return {re.sub(r"[^a-z]", "", forms[0].name.lower()): pokemon_id
            for pokemon_id, forms in reference.stats.items() if forms}


# How the source writes a Pokémon in a costume: "Costumed Dedenne", "Holiday Wooloo", "Winter Attire
# Tangrowth", "Delibird wearing a holiday ribbon". A costume does not change the species or its stats.
COSTUME = re.compile(r"^(?:(?:[a-z'-]+ )+attire|costumed|holiday)\s+|\s+wearing\s.+$", re.IGNORECASE)


def _written_form(name: str, reference: Reference, species: str) -> str | None:
    """The game data code of the form a published name gives in brackets: "Tornadus (Therian)" and
    "Tornadus (Therian Forme)" -> "Therian". None for the regular form and for one the game data does not have."""
    written = re.search(r"\(([^)]*)\)", name)
    if not written:
        return None
    letters = lambda text: re.sub(r"[^a-z0-9]", "", text.lower())  # noqa: E731
    wanted = letters(re.sub(r"\s+form(?:e?s|e)?\s*$", "", written[1], flags=re.IGNORECASE))
    return next((form for form in reference.form_names(species)
                 if form != "Normal" and wanted and letters(form) == wanted), None)


def pokemon(name: str, reference: Reference | None, english: dict[str, int] | None = None) -> dict:
    """Map a published name ("Shadow Tornadus (Therian)", "Mega Charizard Y", "Alolan Raichu",
    "Winter Attire Tangrowth") to the Korean species name and its state. Unknown names keep the
    published text."""
    english = english_names(reference) if english is None else english
    published = re.sub(r"\s*\(.*?\)\s*", " ", name).strip()
    text = COSTUME.sub("", published)
    words = text.split()
    shadow = bool(words) and words[0] == "Shadow"
    words = words[1:] if shadow else words
    temp = None
    if words and words[0] in ("Mega", "Primal"):
        temp = "PRIMAL" if words[0] == "Primal" else "MEGA"
        words = words[1:]
        if temp == "MEGA" and words and words[-1] in ("X", "Y"):
            temp = f"MEGA_{words[-1]}"
            words = words[:-1]
    region = REGIONAL.get(words[0]) if words else None
    form = REGION_FORMS.get(words[0]) if region else None
    words = words[1:] if region else words
    key = re.sub(r"[^a-z]", "", " ".join(words).lower())
    pokemon_id = english.get(key)
    korean = None
    if pokemon_id is not None and reference is not None:
        korean = next((k for k, v in reference.korean_names.items() if v == pokemon_id), None)
    if korean is None:
        return {"name": name, "species": None, "dex": None, "temp": temp, "shadow": shadow, "form": form,
                "mapped": False}
    label = korean
    if temp == "PRIMAL":
        label = f"원시{korean}"
    elif temp:
        label = f"메가{korean}" + temp.removeprefix("MEGA").removeprefix("_")
    if region:
        label = f"{label} ({region})"
    elif temp is None and (form := _written_form(name, reference, korean)):
        # Dropped until 2026-12-23: 영물 토네로스 would have been shown and fought as the regular form.
        label = f"{label} ({display_name(pokemon_id, form)})"
    if text != published:
        label = f"{label} (의상)"
    return {"name": ("그림자 " if shadow else "") + label, "species": korean, "dex": pokemon_id, "temp": temp,
            "shadow": shadow, "form": form, "mapped": True}


PREFIXES = {"Mega", "Primal", "Shadow", *REGIONAL}
MAX_WORDS = {"Dynamax": "다이맥스", "Gigantamax": "거다이맥스"}
# Game data form codes of the regional prefixes
REGION_FORMS = {"Alolan": "Alola", "Galarian": "Galarian", "Hisuian": "Hisuian", "Paldean": "Paldea"}


# "Tornadus, Thundurus, and Landorus (Therian Formes)": said once, of every name before it.
SHARED_FORM = re.compile(r"\(([^()]+?)\s+Forme?s\)")


def featured(name: str, reference: Reference | None, english: dict[str, int] | None = None,
             limit: int | None = 3) -> list[dict]:
    """The Pokémon an event is named after when its details list none ("Regidrago Raid Hour",
    "Dynamax Cryogonal during Max Monday", "Tornadus, Thundurus and Landorus … Raid Hour"), so the page
    can show them in Korean. Whole words only, longer names first, in the order they appear (at most limit)."""
    english = english_names(reference) if english is None else english
    found_words = list(re.finditer(r"[A-Za-z][A-Za-z'.\-]*", name))
    words = [word[0] for word in found_words]
    shared = SHARED_FORM.search(name)
    used, found = set(), []
    for size in (3, 2, 1):
        for i in range(len(words) - size + 1):
            span = set(range(i, i + size))
            if span & used or re.sub(r"[^a-z]", "", "".join(words[i:i + size]).lower()) not in english:
                continue
            start = i
            while start > 0 and words[start - 1] in PREFIXES and start - 1 not in used:
                start -= 1
            end = found_words[i + size - 1].end()
            written = re.match(r"\s*\([^)]*\)", name[end:])  # "Tornadus (Therian Forme)"
            brackets = written[0] if written else ""
            if shared and end <= shared.start() and (not brackets or shared[0] in brackets):
                brackets = f" ({shared[1]})"
            hit = pokemon(" ".join(words[start:i + size]) + brackets, reference, english)
            if hit["mapped"]:
                used |= set(range(start, i + size))
                state = next((MAX_WORDS[w] for w in words[max(0, start - 1):start] if w in MAX_WORDS), None)
                region = next((REGION_FORMS[w] for w in words[start:i] if w in REGION_FORMS), None)
                found.append((start, {**hit, "name": f"{state} {hit['name']}" if state else hit["name"], "max": state,
                                      "form": region or hit["form"]}))
    return [item for _, item in sorted(found, key=lambda pair: pair[0])][:limit]


def shadow_event(event: dict) -> bool:
    """A shadow raid rotation ("Shadow Dialga in Shadow Raids"): its bosses are published without the
    "Shadow" word, so the event name says they are shadow bosses."""
    return bool(re.search(r"\bShadow Raids?\b", event["name"])) or event["name"].startswith("Shadow ")


def page_raid_bosses(event: dict, pages: dict | None, reference: Reference | None,
                     english: dict[str, int] | None = None) -> list[dict]:
    """The 1- and 3-star raid bosses read from an event's page (PAGE_RAID_FILE), mapped like pokemon(),
    each with its tier."""
    english = english_names(reference) if english is None else english
    found = (pages or {}).get(event["id"]) or {}
    return [pokemon(str(name), reference, english) | {"tier": tier}
            for tier in ("1", "3") for name in found.get(tier) or [] if isinstance(name, str) and name]


def raid_bosses(event: dict, reference: Reference | None, english: dict[str, int] | None = None) -> list[dict]:
    """The raid bosses an event lists, mapped like pokemon(), shadow when the event is a shadow raid.
    A rotation published with an empty boss list has those its title names (2026-12-30: 영물폼 토네로스·
    볼트로스·랜드로스 were on, but in the title and the shiny list only, and missing from the 5-star raids)."""
    english = english_names(reference) if english is None else english
    raid = event["extra"].get("raidbattles") or {}
    shadow = shadow_event(event)
    bosses = []
    for item in raid.get("bosses") or []:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        boss = pokemon(str(item["name"]), reference, english) | {"shiny": item.get("canBeShiny") is True}
        if shadow and not boss["shadow"]:
            boss["shadow"] = True
            if boss["mapped"]:
                boss["name"] = f"그림자 {boss['name']}"
        bosses.append(boss)
    if not bosses and event["type"] == "raid-battles":
        same = lambda p: (p["species"], p["temp"], p["form"])  # noqa: E731
        shinies = {same(pokemon(str(s["name"]), reference, english)) for s in raid.get("shinies") or []
                   if isinstance(s, dict) and s.get("name")}
        for boss in featured(event["name"], reference, english, limit=None):
            if shadow and not boss["shadow"]:
                boss |= {"shadow": True, "name": f"그림자 {boss['name']}"}
            bosses.append({k: v for k, v in boss.items() if k != "max"} | {"shiny": same(boss) in shinies})
    return bosses


def view(listing: dict | None, reference: Reference | None, now: datetime | None = None,
         keep_past_days: int = 1) -> dict:
    """The calendar for the page: events that are on now or still to come (and the last day's),
    soonest first, with Korean type names and mapped Pokémon."""
    if listing is None:
        return {"version": None, "events": []}
    now = now or datetime.now()
    english = english_names(reference)
    shown = []
    for event in listing["events"]:
        start, end = event["start"], event["end"]
        if end is not None and end < now - timedelta(days=keep_past_days):
            continue
        status = ("ended" if end is not None and end <= now
                  else "live" if start is None or start <= now else "upcoming")
        extra = event["extra"]
        spotlight = extra.get("spotlight") or {}
        community = extra.get("communityday") or {}
        item = {
            "id": event["id"], "name": event["name"], "type": event["type"],
            "type_name": TYPE_NAMES.get(event["type"], event.get("heading") or event["type"] or "이벤트"),
            "raid": event["type"] in RAID_TYPES, "link": event["link"], "status": status,
            "start": start.isoformat(timespec="minutes") if start else None,
            "end": end.isoformat(timespec="minutes") if end else None,
            "bosses": raid_bosses(event, reference, english),
            "spotlight": ({**pokemon(str(spotlight["name"]), reference, english), "bonus": spotlight.get("bonus")}
                          if spotlight.get("name") else None),
            "spawns": [pokemon(str(s.get("name", "")), reference, english)["name"]
                       for s in community.get("spawns") or [] if isinstance(s, dict) and s.get("name")],
            "bonuses": [str(b.get("text")) for b in community.get("bonuses") or []
                        if isinstance(b, dict) and b.get("text")],
        }
        item["page_tier"] = (listing.get("page_tiers") or {}).get(event["id"])
        item["page_raids"] = page_raid_bosses(event, listing.get("page_raids"), reference, english)
        item["featured"] = (featured(event["name"], reference, english)
                            if not item["bosses"] and not item["spotlight"] and not item["spawns"] else [])
        shown.append(item)
    shown.sort(key=lambda e: (e["status"] == "ended", e["start"] or "", e["end"] or ""))
    manifest = listing["manifest"]
    return {"version": manifest["version"], "source": manifest["source"], "source_home": manifest["source_home"],
            "credit": manifest.get("credit", CREDIT), "fetched_at": manifest["fetched_at"],
            "now": now.isoformat(timespec="minutes"), "until": next_change(listing, now), "events": shown}
