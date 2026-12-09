"""Current raid and max battle bosses, mapped to the reference data, with cached recommendations.

The list is downloaded only when the user asks for it (`python -m boxscan raids update` or the
refresh button on the 레이드 추천 and 이벤트 pages). Nothing about the user or the box is sent: the request is
a plain GET of a public JSON file. Each download is kept under `data/raid-bosses/` in a folder
named after its UTC time and source, with the raw files, their URL, SHA-256 and fetch time. The
previous list stays current if a download or validation fails.

Source (compared on 2026-11-25, see README): pokemon-go-api's `raidboss.json`, rebuilt about
eight times a day from LeekDuck's raid boss page, and `maxbattles.json`, rebuilt from Snacknap.
Its entries carry game master ids and forms (`TORNADUS_INCARNATE`, `BEEDRILL_MEGA`) and explicit
levels (`shadow_lvl5`, `legendary_mega`, `primal`), so they map onto the reference data without
parsing English display names.

Mapping never drops a boss quietly: every entry comes back with status "ok" or "failed" and a
reason. The source's catch CP range (level 20, IV 10-15) is checked against the reference stats;
it settles costume forms that the reference merges into the regular form.
"""
import hashlib
import json
import re
import shutil
import threading
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from datetime import datetime, timezone, tzinfo
from pathlib import Path

from ..gamedata import events
from ..gamedata import level as level_rules
from . import max_battle, raid
from ..gamedata.forms import display_name
from ..gamedata.reference import MAX_BYTES, Reference
from ..gamedata.species import TEMP_NAMES

SOURCE_NAME = "pokemon-go-api"
SOURCE_HOME = "https://github.com/pokemon-go-api/pokemon-go-api"
SOURCES = {
    "raidboss.json": "https://pokemon-go-api.github.io/pokemon-go-api/api/raidboss.json",
    "maxbattles.json": "https://pokemon-go-api.github.io/pokemon-go-api/api/maxbattles.json",
}
USER_AGENT = "boxscan-raid-bosses/0.1"
KEEP_VERSIONS = 20
KEEP_CACHE = 300
SUMMARY_VERSION = 6  # bump when summary() gains fields or names change (3: 테오키스 (어택폼), 4: mega parties, 5: rejoins, 6: 1~2마리 반복), so saved results are computed again
CATCH_LEVEL = 20.0  # raid and max battle catch CP is shown at level 20

# Source level -> (raid tier in raid.RULESET, shadow raid)
RAID_LEVELS = {
    "lvl1": ("1", False), "lvl3": ("3", False), "lvl5": ("5", False),
    "ex": ("5", False), "ultra_beast": ("5", False),
    "mega": ("mega", False), "legendary_mega": ("mega_legendary", False),
    "super_mega": ("mega_legendary", False), "primal": ("mega_legendary", False),
    "shadow_lvl1": ("1", True), "shadow_lvl3": ("3", True), "shadow_lvl5": ("5", True),
}
LEVEL_NOTES = {
    "ex": "출처 등급 EX 레이드: 5성 HP·CP 배율로 계산합니다.",
    "ultra_beast": "출처 등급 울트라비스트: 5성 HP·CP 배율로 계산합니다.",
    "super_mega": "출처 등급 슈퍼 메가: 메가 전설 HP·CP 배율로 계산합니다.",
}
MAX_LEVELS = {"tier_1": "1", "tier_2": "2", "tier_3": "3", "tier_4": "4", "tier_5": "5", "tier_6": "gmax"}
TEMP_SUFFIX = re.compile(r"_(MEGA_X|MEGA_Y|MEGA|PRIMAL)$")
REGIONAL_WORDS = {"Alolan": "Alola", "Galarian": "Galarian", "Hisuian": "Hisuian", "Paldean": "Paldea"}
TIER_ORDER = ["mega_legendary", "5", "mega", "3", "1"]


class BossListError(ValueError):
    """The downloaded list cannot be used. The message is shown to the user."""


def root(data_dir: Path) -> Path:
    return data_dir / "raid-bosses"


# ---------------------------------------------------------------- download and cache

def update(data_dir: Path, fetch=None, now: datetime | None = None) -> dict:
    """Download the lists, validate them, keep them in a dated folder and make it current."""
    fetch = fetch or _fetch
    now = now or datetime.now(timezone.utc)
    files, errors = {}, {}
    for name, url in SOURCES.items():
        try:
            files[name] = fetch(url)
        except (OSError, ValueError) as error:
            if name == "raidboss.json":
                raise
            errors[name] = str(error)  # the max battle list is optional
    raw = {name: _decode(name, data) for name, data in files.items()}
    raids = parse_raids(raw["raidboss.json"])
    max_list = parse_max(raw["maxbattles.json"]) if "maxbattles.json" in raw else []
    if not raids:
        raise BossListError("받은 레이드 보스 목록이 비어 있습니다. 기존 목록을 유지합니다.")
    version = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{SOURCE_NAME}"
    folder = root(data_dir) / version
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    manifest = {
        "version": version,
        "source": SOURCE_NAME,
        "source_home": SOURCE_HOME,
        "fetched_at": now.isoformat(timespec="seconds"),
        "files": {name: {"url": SOURCES[name], "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                  for name, data in files.items()},
        "errors": errors,
        "counts": {"raids": len(raids), "max_battles": len(max_list)},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    partial = root(data_dir) / "current.partial"
    partial.write_text(version, encoding="utf-8")
    partial.replace(root(data_dir) / "current")
    _prune_versions(data_dir, version)
    return manifest


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"예상보다 큰 파일입니다: {url}")
    return data


def _decode(name: str, data: bytes) -> dict:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BossListError(f"{name}을(를) JSON으로 읽지 못했습니다.") from None
    if not isinstance(value, dict) or not isinstance(value.get("currentList"), (dict, list)):
        raise BossListError(f"{name}의 형식이 예상과 다릅니다(currentList 없음).")
    return value


def _prune_versions(data_dir: Path, keep: str) -> None:
    folders = sorted((p for p in root(data_dir).iterdir() if p.is_dir() and p.name != "cache"
                      and (p / "manifest.json").is_file()), key=lambda p: p.name, reverse=True)
    for folder in folders[KEEP_VERSIONS:]:
        if folder.name != keep:
            shutil.rmtree(folder, ignore_errors=True)


def current(data_dir: Path) -> dict | None:
    """The current download: manifest plus parsed (unmapped) raid and max battle entries."""
    pointer = root(data_dir) / "current"
    if not pointer.is_file():
        return None
    folder = root(data_dir) / pointer.read_text(encoding="utf-8").strip()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    raids = parse_raids(_decode("raidboss.json", (folder / "raidboss.json").read_bytes()))
    max_path = folder / "maxbattles.json"
    max_list = parse_max(_decode("maxbattles.json", max_path.read_bytes())) if max_path.is_file() else []
    return {"manifest": manifest, "raids": raids, "max_battles": max_list}


# ---------------------------------------------------------------- parsing

def _items(current_list) -> list[tuple[str, dict]]:
    if isinstance(current_list, list):  # PHP writes an empty object as []
        return [(str(item.get("level", "")), item) for item in current_list if isinstance(item, dict)]
    return [(str(level), item) for level, items in current_list.items() if isinstance(items, list)
            for item in items if isinstance(item, dict)]


def _entry(level: str, item: dict) -> dict:
    names = item.get("names") if isinstance(item.get("names"), dict) else {}
    cp_range = item.get("cpRange")
    return {
        "level": level,
        "id": str(item.get("id") or "").upper(),
        "form": str(item["form"]).upper() if item.get("form") else None,
        "costume": item.get("costume"),
        "name_en": names.get("English"),
        "name_ko": names.get("Korean"),
        "types": [str(t) for t in item.get("types") or []],
        "cp_range": cp_range if isinstance(cp_range, list) and len(cp_range) == 2 else None,
        "shiny": item.get("shiny"),
    }


def parse_raids(raw: dict) -> list[dict]:
    return [_entry(level, item) for level, item in _items(raw["currentList"])]


def parse_max(raw: dict) -> list[dict]:
    return [_entry(level, item) for level, item in _items(raw["currentList"])]


# ---------------------------------------------------------------- mapping

def _enum_ids(reference: Reference) -> dict[str, int]:
    """Game master pokemonId (BULBASAUR, MR_MIME) -> dex number, from the reference stats."""
    return {forms[0].name.upper(): pokemon_id for pokemon_id, forms in reference.stats.items() if forms}


def _korean(reference: Reference, pokemon_id: int) -> str | None:
    return next((name for name, number in reference.korean_names.items() if number == pokemon_id), None)


def _catch_cp(reference: Reference, base) -> int | None:
    cpm = reference.cpm.get(CATCH_LEVEL)
    if not cpm or base is None:
        return None
    return level_rules.cp(base, {"attack": 15, "defense": 15, "stamina": 15}, cpm)


def _form_stats(reference: Reference, species: str, form: str | None):
    options = level_rules._stat_options(reference, species, None, form)
    return options[0] if options else None


def _known_form(reference: Reference, pokemon_id: int, form: str) -> bool:
    if any(f.form == form for f in reference.stats.get(pokemon_id, [])):
        return True
    return any(c["target"] == form and c.get("stats") for c in (reference.form_changes or {}).get(pokemon_id, []))


def _failed(entry: dict, kind: str, reason: str, **extra) -> dict:
    return {"kind": kind, "status": "failed", "reason": reason, "source": entry,
            "label": entry.get("name_ko") or entry.get("name_en") or entry.get("id") or "이름 없음", **extra}


def map_boss(reference: Reference, entry: dict, kind: str = "raid") -> dict:
    """Map one source entry to species, form, mega state, tier and shadow, or say why it failed."""
    notes: list[str] = []
    if kind == "raid":
        if entry["level"] not in RAID_LEVELS:
            return _failed(entry, kind, f"모르는 레이드 등급입니다: {entry['level'] or '없음'}")
        tier, shadow = RAID_LEVELS[entry["level"]]
        if entry["level"] in LEVEL_NOTES:
            notes.append(LEVEL_NOTES[entry["level"]])
    else:
        if entry["level"] not in MAX_LEVELS:
            return _failed(entry, kind, f"모르는 맥스배틀 등급입니다: {entry['level'] or '없음'}")
        tier, shadow = MAX_LEVELS[entry["level"]], False
    pokemon_id = _enum_ids(reference).get(entry["id"])
    if pokemon_id is None:
        return _failed(entry, kind, f"기준 데이터에서 {entry['id'] or '이름 없는'} 종을 찾지 못했습니다.")
    species = _korean(reference, pokemon_id)
    if species is None:
        return _failed(entry, kind, f"도감 번호 {pokemon_id}의 한국어 이름이 기준 데이터에 없습니다.")

    temp = None
    rest = entry["form"] or entry["id"]
    match = TEMP_SUFFIX.search(rest)
    if match:
        temp, rest = match[1], rest[:match.start()]
        if kind != "raid":
            return _failed(entry, kind, "맥스배틀 보스에 메가진화 모습이 붙어 있습니다.")
        if temp not in (reference.temp_stats or {}).get(pokemon_id, {}):
            return _failed(entry, kind, f"기준 데이터에 {raid.temp_name(species, temp)}의 능력치가 없습니다.")
        if shadow:
            return _failed(entry, kind, "그림자 레이드 보스에 메가진화 모습이 붙어 있습니다.")
    code = _form_code(entry["id"], rest)
    if kind == "max" and code == "Normal" and entry.get("name_en"):
        code = next((form for word, form in REGIONAL_WORDS.items() if word in entry["name_en"]), "Normal")
    expected = entry["cp_range"][1] if entry.get("cp_range") else None

    form, variant = None, None
    if code != "Normal":
        if _known_form(reference, pokemon_id, code):
            form = code
        else:
            regular = _catch_cp(reference, _form_stats(reference, species, None))
            if expected is not None and regular is not None and abs(regular - expected) <= 1:
                variant = code
                notes.append(f"모습 {code}은(는) 기준 데이터에 따로 없어 기본 모습 능력치로 계산합니다(출처 CP 범위 일치).")
            else:
                return _failed(entry, kind, f"모습 {code}을(를) 기준 데이터에서 찾지 못했습니다.", species=species)
    if expected is not None:
        calculated = _catch_cp(reference, _form_stats(reference, species, form))
        if calculated is not None and abs(calculated - expected) > 1:
            other = [f.form for f in reference.stats.get(pokemon_id, [])
                     if abs((_catch_cp(reference, f) or 0) - expected) <= 1]
            if kind == "max" and form is None and len(other) == 1:
                form = None if other[0] == "Normal" else other[0]
                notes.append(f"출처에 모습 정보가 없어 CP 범위가 맞는 {display_name(pokemon_id, form) or '기본 모습'}으로 계산합니다.")
            else:
                notes.append(f"출처 최대 CP {expected}와 기준 데이터로 계산한 CP {calculated}가 다릅니다. 모습·능력치를 확인하세요.")

    tiers = raid.RULESET["tiers"] if kind == "raid" else max_battle.RULESET["tiers"]
    form_name = display_name(pokemon_id, form)
    name = (raid.temp_name(species, temp) if temp else species) + (f" ({form_name})" if form_name else "")
    return {
        "kind": kind, "status": "ok", "reason": None, "source": entry, "notes": notes,
        "label": ("그림자 " if shadow else "") + name,
        "species": species, "pokemon_id": pokemon_id, "form": form, "form_name": form_name,
        "temp": temp, "temp_name": TEMP_NAMES.get(temp) if temp else None, "variant": variant,
        "tier": tier, "tier_name": tiers[tier]["name"], "shadow": shadow,
        "types": [raid.TYPE_NAMES.get(t, t) for t in raid.types_of(reference, pokemon_id, form, temp)],
    }


def _order(boss: dict) -> tuple:
    """Raid tabs order: regular bosses before shadow ones, highest tier first, then the list's order."""
    tier = boss.get("tier")
    return (boss.get("shadow", False), TIER_ORDER.index(tier) if tier in TIER_ORDER else len(TIER_ORDER),
            boss["index"])


def _form_code(name: str, form: str | None) -> str:
    form = str(form or "Normal")
    form = form.removeprefix(f"{name}_") if form.startswith(f"{name}_") else form
    if form == name:
        return "Normal"
    return "Normal" if form.upper() == "NORMAL" else form.title()


def mapped(reference: Reference, listing: dict) -> dict:
    """Every boss of the current list with its mapping, raids grouped in tier order."""
    raids = [map_boss(reference, entry, "raid") for entry in listing["raids"]]
    for index, boss in enumerate(raids):
        boss["index"] = index
    max_list = [map_boss(reference, entry, "max") for entry in listing["max_battles"]]
    for index, boss in enumerate(max_list):
        boss["index"] = index

    manifest = listing["manifest"]
    return {
        "version": manifest["version"], "source": manifest["source"], "source_home": manifest.get("source_home"),
        "fetched_at": manifest["fetched_at"], "urls": {k: v["url"] for k, v in manifest["files"].items()},
        "errors": manifest.get("errors") or {},
        "raids": sorted(raids, key=_order),
        "max_battles": sorted(max_list, key=lambda b: (-list(MAX_LEVELS.values()).index(b["tier"])
                                                     if b.get("tier") in MAX_LEVELS.values() else 1, b["index"])),
        "failed": sum(1 for b in raids + max_list if b["status"] != "ok"),
    }


CALENDAR_INDEX = 1000  # calendar bosses come after the source list's own indexes
CALENDAR_MAX_DAYS = 7
MAX_EVENT_TYPES = {"max-battles", "max-mondays"}


MAX_TIER_FILE = "max-tiers.json"


def _tier_key(species: str, form: str | None) -> str:
    return f"{species}|{form or ''}"


def listing_now(data_dir: Path, reference: Reference | None) -> dict:
    """The current bosses as every page and the command line show them: the saved source list, put right
    with the saved event calendar in this computer's local time (bosses that ended drop out, new ones join),
    plus the calendar's Max Battles and the tiers the user chose. Never downloads. Before 2026-12-09 this
    lived in the web server only, and `raids show` listed 14 raids and no Max Battle where the pages had 22
    and 이브이. Raises OSError, ValueError or KeyError when the saved list cannot be read."""
    listing = current(data_dir)
    if listing is None:
        return {"version": None, "raids": [], "max_battles": [], "failed": 0, "errors": {}}
    result = mapped(reference, listing)
    try:
        saved = events.current(data_dir)
    except (OSError, ValueError, KeyError):
        saved = None
    with_calendar(result, saved, reference)
    try:
        calendar = events.view(saved, reference) if saved is not None else None
    except (OSError, ValueError, KeyError):
        calendar = None
    # Max Battles the source does not list (its list can be empty) come from the event calendar.
    result["max_battles"] += calendar_max(reference, calendar, result["max_battles"], chosen=chosen_tiers(data_dir))
    return result


def chosen_tiers(data_dir: Path) -> dict[str, str]:
    """Tiers the user read in the game for calendar max battle bosses ({"species|form": tier})."""
    try:
        data = json.loads((root(data_dir) / MAX_TIER_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    tiers = max_battle.RULESET["tiers"]
    return {k: v for k, v in data.items() if isinstance(k, str) and v in tiers} if isinstance(data, dict) else {}


def choose_tier(data_dir: Path, species: str, form: str | None, tier: str | None) -> dict[str, str]:
    """Save (or with tier None, forget) the tier seen in the game for a calendar max battle boss."""
    if not isinstance(species, str) or not species.strip():
        raise ValueError("보스 이름이 없습니다.")
    if tier is not None and tier not in max_battle.RULESET["tiers"]:
        raise ValueError(f"모르는 맥스배틀 등급입니다: {tier}")
    tiers = chosen_tiers(data_dir)
    key = _tier_key(species.strip(), form)
    if tier is None:
        tiers.pop(key, None)
    else:
        tiers[key] = tier
    path = root(data_dir) / MAX_TIER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(tiers, ensure_ascii=False, indent=1), encoding="utf-8")
    partial.replace(path)
    return tiers


def calendar_max(reference: Reference, calendar: dict | None, listed: list[dict], now: datetime | None = None,
                 chosen: dict[str, str] | None = None) -> list[dict]:
    """Max battle bosses from the event calendar, for when the source's current list has none (it was
    empty on 2026-11-29): Pokémon named in a Max Battle Day or Max Monday that is on now or starts
    within a week. Gigantamax is the 거다이맥스 tier; a Dynamax boss's tier is not published, so it is
    calculated as 3성 and said to be a guess, unless the event's page states the tier (page_tier from
    the calendar view) or the user chose the tier seen in the game (chosen, from chosen_tiers, first). Bosses the source already lists are skipped."""
    if not calendar or reference is None:
        return []
    chosen = chosen or {}
    now = now or datetime.now()
    taken = {(b.get("species"), b.get("form")) for b in listed if b.get("status") == "ok"}
    found = []
    for event in calendar.get("events", []):
        if event.get("type") not in MAX_EVENT_TYPES or event.get("status") == "ended":
            continue
        start = datetime.fromisoformat(event["start"]) if event.get("start") else None
        if event.get("status") == "upcoming" and (start is None or (start - now).days >= CALENDAR_MAX_DAYS):
            continue
        for pokemon in event.get("featured") or event.get("bosses") or []:
            pokemon_id = pokemon.get("dex")
            if not pokemon_id or not pokemon.get("species"):
                continue
            form = pokemon.get("form") if pokemon.get("form") and _known_form(reference, pokemon_id, pokemon["form"]) else None
            if (pokemon["species"], form) in taken:
                continue
            taken.add((pokemon["species"], form))
            gmax = pokemon.get("max") == "거다이맥스"
            picked = chosen.get(_tier_key(pokemon["species"], form))
            page = event.get("page_tier") if event.get("page_tier") in max_battle.RULESET["tiers"] else None
            tier = picked or page or ("gmax" if gmax else "3")
            tier_source = "chosen" if picked else "page" if page else "calendar" if gmax else "guess"
            page_name = max_battle.RULESET["tiers"][page]["name"] if page else ""
            tier_note = {"chosen": " 등급은 게임에서 보고 직접 고른 값입니다.",
                         "page": f" 등급은 이벤트 페이지(LeekDuck)에 적힌 {page_name}입니다.", "calendar": "",
                         "guess": " 등급은 달력에 없어 3성으로 짐작해 계산합니다. 게임의 파워스폿에서 별 개수를 보고 고를 수 있습니다."}
            form_name = display_name(pokemon_id, form)
            found.append({
                "kind": "max", "status": "ok", "reason": None, "index": CALENDAR_INDEX + len(found),
                "source": {"level": "calendar", "id": pokemon["species"], "form": form, "cp_range": None,
                           "name_en": event["name"]},
                "notes": [f"이벤트 달력의 '{event['name']}' 일정에서 가져온 보스입니다(출처의 현재 맥스배틀 목록에는 없음)." +
                          tier_note[tier_source]],
                "label": pokemon["species"] + (f" ({form_name})" if form_name else ""),
                "species": pokemon["species"], "pokemon_id": pokemon_id, "form": form, "form_name": form_name,
                "temp": None, "temp_name": None, "variant": None, "tier": tier,
                "tier_name": max_battle.RULESET["tiers"][tier]["name"] + {"chosen": " (직접 고름)", "page": "",
                                                                           "calendar": "", "guess": " (짐작)"}[tier_source],
                "tier_source": tier_source, "shadow": False,
                "types": [raid.TYPE_NAMES.get(t, t) for t in raid.types_of(reference, pokemon_id, form)],
                "calendar_event": {k: event.get(k) for k in ("name", "type_name", "start", "end", "status", "link")},
            })
    return found


# ---------------------------------------------------------------- the list against the event calendar

def _group(tier: str | None, temp: str | None, shadow: bool) -> str | None:
    """The kind of raid a calendar rotation announces: 5-star, mega or shadow 5-star. The calendar
    does not list 1- and 3-star bosses, so those are never compared."""
    if shadow:
        return "shadow" if tier in (None, "5") else None
    if temp or tier in ("mega", "mega_legendary"):
        return "mega"
    return "5" if tier in (None, "5") else None


def _key(boss: dict) -> tuple:
    return boss["species"], boss.get("temp"), bool(boss.get("shadow"))


def _local(value: str, tz: tzinfo | None) -> datetime:
    """A naive local time from a stored ISO time, like the calendar's own times."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(tz).replace(tzinfo=None)


def _minutes(value: datetime | None) -> str | None:
    return value.isoformat(timespec="minutes") if value else None


def calendar_check(listing: dict, calendar: dict | None, reference: Reference | None,
                   now: datetime | None = None, tz: tzinfo | None = None) -> dict | None:
    """Compare the saved boss list (mapped()) with the saved event calendar (events.current()), in
    this computer's local time. Nothing is downloaded: both are the copies the user last fetched.

    - started_after_fetch: raid rotations on now that started after the list was fetched.
    - missing: bosses of raid rotations on now that the list does not have.
    - not_in_calendar: 5-star, mega and shadow 5-star bosses of the list that no rotation on now
      names, while the calendar has a rotation of that kind on now, or that an ended rotation named
      (the list keeps them until its source updates: 2026-12-01 테오키스 and 메가메타그로스 ended at
      22:00 and nothing of their kind started before 06:00); with that ended rotation when there is one.
    - replaced: 1- and 3-star bosses of the list that an event on now replaced: its page (page_raids)
      lists bosses of that tier and the list has none of them, so the list is from before the event.
    - unmapped: calendar bosses whose name could not be mapped, so they were not compared.
    1- and 3-star bosses come from the pages of events on now (events.page_raids); missing ones carry
    their tier. Bosses are matched by Korean species, mega state and shadow; forms are not compared."""
    if not listing.get("version") or calendar is None:
        return None
    now = now or datetime.now(tz).replace(tzinfo=None)
    fetched = _local(listing["fetched_at"], tz)
    english = events.english_names(reference)
    rotations = [e for e in calendar["events"] if e["type"] == "raid-battles"]

    def live(event):
        return (event["start"] is None or event["start"] <= now) and (event["end"] is None or event["end"] > now)

    listed = {_key(b) for b in listing["raids"] if b["status"] == "ok"}
    started, missing, unmapped = [], [], []
    live_keys, live_groups = set(), set()
    for event in sorted((e for e in rotations if live(e)), key=lambda e: (e["start"] or now, e["name"])):
        bosses = events.raid_bosses(event, reference, english)
        names = []
        for boss in bosses:
            if not boss["mapped"]:
                if boss["name"] not in unmapped:
                    unmapped.append(boss["name"])
                continue
            key = _key(boss)
            live_keys.add(key)
            live_groups.add(_group(None, boss["temp"], boss["shadow"]))
            if boss["name"] not in names:
                names.append(boss["name"])
            if key not in listed and all(m["name"] != boss["name"] for m in missing):
                missing.append({"name": boss["name"], "dex": boss["dex"], "temp": boss["temp"], "event": event["name"],
                                "start": _minutes(event["start"]), "end": _minutes(event["end"]),
                                "species": boss["species"], "shadow": boss["shadow"], "form": boss.get("form"),
                                "link": event.get("link")})
        if event["start"] is not None and event["start"] > fetched:
            started.append({"name": event["name"], "bosses": names or [b["name"] for b in bosses],
                            "start": _minutes(event["start"]), "end": _minutes(event["end"])})

    # 1- and 3-star bosses from the pages of events on now (2026-12-08: 한카리아스·고릴타 from 10:00 in Seoul
    # while the source still listed 해무기 alone).
    pages = calendar.get("page_raids") or {}
    replaced = []
    paged = [e for e in calendar["events"] if e["id"] in pages and e["type"] != "raid-battles" and live(e)]
    for event in sorted(paged, key=lambda e: (e["start"] or now, e["name"])):
        bosses = events.page_raid_bosses(event, pages, reference, english)
        names = []
        for tier in ("1", "3"):
            on_page = [b for b in bosses if b["tier"] == tier]
            for boss in on_page:
                if not boss["mapped"] and boss["name"] not in unmapped:
                    unmapped.append(boss["name"])
            keys = {_key(b) for b in on_page if b["mapped"]}
            source = [b for b in listing["raids"] if b["status"] == "ok" and b["tier"] == tier and not b["shadow"]]
            if keys and not keys & {_key(b) for b in source}:
                for boss in source:
                    if all(r["label"] != boss["label"] for r in replaced):  # 탱그릴 and its female form: one line
                        replaced.append({"label": boss["label"], "index": boss["index"], "event": event["name"],
                                         "start": _minutes(event["start"])})
            for boss in (b for b in on_page if b["mapped"]):
                names.append(boss["name"])
                if _key(boss) not in listed and all(m["name"] != boss["name"] for m in missing):
                    missing.append({"name": boss["name"], "dex": boss["dex"], "temp": boss["temp"], "event": event["name"],
                                    "start": _minutes(event["start"]), "end": _minutes(event["end"]),
                                    "species": boss["species"], "shadow": boss["shadow"], "form": boss.get("form"),
                                    "link": event.get("link"), "tier": tier, "event_type": event["type"]})
        if names and event["start"] is not None and event["start"] > fetched:
            started.append({"name": event["name"], "bosses": names,
                            "start": _minutes(event["start"]), "end": _minutes(event["end"])})

    ended = sorted((e for e in rotations if e["end"] is not None and e["end"] <= now), key=lambda e: e["end"],
                   reverse=True)
    ended_keys = [(e, {_key(b) for b in events.raid_bosses(e, reference, english) if b["mapped"]}) for e in ended]
    extra = []
    for boss in listing["raids"]:
        if boss["status"] != "ok" or _key(boss) in live_keys or any(item["label"] == boss["label"] for item in extra):
            continue
        group = _group(boss["tier"], boss["temp"], boss["shadow"])
        if group is None:  # 1- and 3-star bosses: the calendar does not list them
            continue
        last = next((e for e, keys in ended_keys if _key(boss) in keys), None)
        if last is None and group not in live_groups:
            continue
        extra.append({"label": boss["label"], "index": boss["index"],
                      "ended": {"name": last["name"], "end": _minutes(last["end"])} if last else None})

    manifest = calendar["manifest"]
    return {
        "now": _minutes(now), "list_fetched_at": _minutes(fetched),
        "calendar_version": manifest.get("version"), "calendar_fetched_at": _minutes(_local(manifest["fetched_at"], tz)),
        "live_rotations": sum(1 for e in rotations if live(e)),
        "started_after_fetch": started, "missing": missing, "not_in_calendar": extra, "replaced": replaced,
        "unmapped": unmapped,
    }


MEGA_LEGENDARY_DEX = {150, 380, 381, 384, 719}  # 뮤츠, 라티아스, 라티오스, 레쿠쟈, 디안시: mega legendary raids


def _calendar_tier(event_name: str, pokemon_id: int, temp: str | None, shadow: bool) -> str:
    """The raid tier of a calendar rotation's boss: the rotation name says the kind ("in 5-star Raid
    Battles", "in Mega Raids", "in Shadow Raids"); shadow rotations are 5-star."""
    if temp:
        return "mega_legendary" if temp == "PRIMAL" or pokemon_id in MEGA_LEGENDARY_DEX else "mega"
    star = re.search(r"\b([135])-star\b", event_name)
    return star[1] if star and not shadow else "5"


def _calendar_raid(reference: Reference, missing: dict, index: int) -> dict | None:
    """A boss that a raid rotation on now names but the source list lacks, in the list's own shape."""
    pokemon_id, species, temp, shadow = missing["dex"], missing["species"], missing["temp"], bool(missing["shadow"])
    if not pokemon_id or not species or (temp and shadow):
        return None
    if temp and temp not in (reference.temp_stats or {}).get(pokemon_id, {}):
        return None
    form = missing.get("form") if missing.get("form") and _known_form(reference, pokemon_id, missing["form"]) else None
    tier = missing.get("tier") or _calendar_tier(missing["event"], pokemon_id, temp, shadow)
    kind = missing.get("event_type") or "raid-battles"
    form_name = display_name(pokemon_id, form)
    name = (raid.temp_name(species, temp) if temp else species) + (f" ({form_name})" if form_name else "")
    return {
        "kind": "raid", "status": "ok", "reason": None, "index": index,
        "source": {"level": "calendar", "id": species, "form": form, "cp_range": None, "name_en": missing["event"]},
        "notes": [f"이벤트 '{missing['event']}'의 페이지(LeekDuck)에 실린 {raid.RULESET['tiers'][tier]['name']} 보스입니다. "
                  "출처 목록은 아직 바뀌지 않았습니다." if missing.get("tier") else
                  f"이벤트 달력의 '{missing['event']}' 일정에서 가져온 보스입니다. 출처 목록은 아직 바뀌지 않았습니다."],
        "label": ("그림자 " if shadow else "") + name,
        "species": species, "pokemon_id": pokemon_id, "form": form, "form_name": form_name,
        "temp": temp, "temp_name": TEMP_NAMES.get(temp) if temp else None, "variant": None,
        "tier": tier, "tier_name": raid.RULESET["tiers"][tier]["name"], "shadow": shadow,
        "types": [raid.TYPE_NAMES.get(t, t) for t in raid.types_of(reference, pokemon_id, form, temp)],
        "calendar_event": {"name": missing["event"], "type_name": events.TYPE_NAMES.get(kind, kind),
                           "start": missing["start"], "end": missing["end"], "status": "live", "link": missing.get("link")},
    }


def with_calendar(listing: dict, calendar: dict | None, reference: Reference | None,
                  now: datetime | None = None, tz: tzinfo | None = None) -> dict:
    """The source list (mapped()) made to match the raids on now in this computer's local time, which is
    the time zone the calendar's local times are meant in (Seoul for the user).

    The source (pokemon-go-api, from LeekDuck) follows the Americas and its scheduled builds can be a
    day apart, so after a rotation in Korea it still lists the bosses that ended and lacks the new ones
    (2026-12-02: 테오키스·메가메타그로스 instead of 레지드래고·메가야도란 until evening). The event calendar
    has each rotation's local start and end, so:
    - bosses of 5-star, mega and shadow rotations that ended are left out (ended_raids keeps them);
    - bosses of rotations on now that the list lacks are added (calendar_added), from CALENDAR_INDEX.
    - 1- and 3-star bosses that the page of an event on now lists are added the same way, and the list's
      bosses of that tier are left out when the list has none of them (replaced). Other 1- and 3-star
      bosses still come only from the source.
    The comparison stays in calendar_check (taken before these changes)."""
    check = calendar_check(listing, calendar, reference, now, tz)
    listing["calendar_check"] = check
    listing["ended_raids"], listing["calendar_added"] = [], []
    if not check or reference is None:
        return listing
    ended = {b["label"]: b["ended"] for b in check["not_in_calendar"] if b["ended"]}
    ended |= {b["label"]: {"name": b["event"], "end": b["start"], "replaced": True} for b in check["replaced"]}
    listing["ended_raids"] = [{"label": b["label"], "ended": ended[b["label"]]}
                              for b in listing["raids"] if b["label"] in ended]
    added = []
    for missing in check["missing"]:
        boss = _calendar_raid(reference, missing, CALENDAR_INDEX + len(added))
        if boss is not None:
            added.append(boss)
    listing["calendar_added"] = [b["label"] for b in added]
    listing["raids"] = sorted([b for b in listing["raids"] if b["label"] not in ended] + added, key=_order)
    return listing


# ---------------------------------------------------------------- recommendations with a cache

# Fields that never change a recommendation: editing only these keeps the saved results.
UNUSED_FIELDS = ("revision", "created_at", "updated_at", "cp_source", "background", "lucky", "candy_family")


def box_fingerprint(entries: list[dict], kind: str = "raid") -> str:
    """Changes when the box changes in a way that can change a recommendation: an entry added,
    removed, renumbered or edited in a field the calculation or the party shown uses. A Max Battle
    uses only Dynamax and Gigantamax entries, so other entries do not count for it."""
    used = [{k: v for k, v in entry.items() if k not in UNUSED_FIELDS} for entry in entries
            if kind != "max" or entry.get("max_state")]
    return hashlib.sha256(json.dumps(used, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _options(kind: str, raw: dict) -> dict:
    weather = raw.get("weather") or ""
    if weather not in raid.WEATHER_NAMES:
        raise raid.RaidError("날씨를 다시 선택하세요.")
    trainers = raw.get("trainers", 1)
    if isinstance(trainers, str) and trainers.strip().isdigit():
        trainers = int(trainers)
    if not isinstance(trainers, int) or isinstance(trainers, bool) or not 1 <= trainers <= 20:
        raise raid.RaidError("함께하는 트레이너는 1~20명으로 입력하세요.")
    if kind == "max":
        return {"weather": weather, "trainers": min(trainers, 4)}
    options = {"weather": weather, "trainers": trainers, "mega": mega_mode(raw)}
    rejoin = raw.get("rejoin_delay_s")
    if rejoin is not None:  # only when asked, so the cache keys of the 레이드 추천 cards stay as they were
        if isinstance(rejoin, bool) or not isinstance(rejoin, (int, float)) or not 0 <= rejoin <= 120:
            raise raid.RaidError("재입장 지연은 0~120초 사이로 입력하세요.")
        options["rejoin_delay_s"] = rejoin
    style = raw.get("style") or "party"
    if style not in raid.PARTY_STYLES:
        raise raid.RaidError("파티 방식을 다시 선택하세요.")
    if style != "party":  # only when asked, like the rejoin delay
        options["style"] = style
    return options


def mega_mode(raw: dict) -> str:
    """The mega choice: "off", "evolved" or "all"; the older include_mega=True means "all"."""
    mode = raw.get("mega") or ("all" if raw.get("include_mega") is True else "off")
    if mode not in raid.MEGA_MODES:
        raise raid.RaidError("메가진화 방식을 다시 선택하세요.")
    return mode


# Settings of the 레이드 추천 and 맥스배틀 추천 pages when they open (raids.js readOptions), calculated ahead.
DEFAULT_OPTIONS = {"raid": {"weather": "", "trainers": 1, "mega": "off", "rejoin_delay_s": 10},
                   "max": {"weather": "", "trainers": 1}}
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_pool: ProcessPoolExecutor | None = None
_pool_guard = threading.Lock()


def use_processes(workers: int) -> None:
    """Calculate recommendations in `workers` child processes; 0 calculates in this process (tests, the
    command line). The server uses them (2026-12-09): a boss calculated in the server's own process held
    Python's lock, and every other page took 7-21 s instead of 0.3-0.5 s while it ran. Results are saved
    files either way, so the server reads them as before. Each child keeps its own simulation memo
    (raid._remembered)."""
    global _pool
    with _pool_guard:
        old, _pool = _pool, (ProcessPoolExecutor(max_workers=workers) if workers > 0 else None)
    if old is not None:
        # Stop at once: a running calculation would otherwise hold the server's exit for up to minutes.
        # Its result is written to a .partial file first, so nothing half-written is read later.
        processes = list((getattr(old, "_processes", None) or {}).values())
        old.shutdown(wait=False, cancel_futures=True)
        for process in processes:
            process.terminate()


def _run(path: Path, reference: Reference, entries: list[dict], boss: dict, kind: str, options: dict) -> dict:
    pool = _pool
    if pool is not None:
        try:
            return pool.submit(_calculate, path, reference, entries, boss, kind, options).result()
        except (BrokenProcessPool, RuntimeError) as error:  # a child died or the pool is shutting down
            print(f"추천을 따로 계산하지 못해 서버에서 계산합니다: {error}", flush=True)
    return _calculate(path, reference, entries, boss, kind, options)


def compute(function, *args, **kwargs):
    """Run one calculation of the 다른 보스 계산 forms (raid.recommend, raid.compare_weather,
    max_battle.recommend) in a calculation process when the server has them, else here. Before 2026-12-09
    these ran in the server's own process, and every other page waited for them (1.5-15 s). The function's
    own errors (raid.RaidError) come back as they are."""
    pool = _pool
    if pool is not None:
        try:
            future = pool.submit(function, *args, **kwargs)
        except RuntimeError as error:  # the pool is shutting down
            print(f"추천을 따로 계산하지 못해 서버에서 계산합니다: {error}", flush=True)
        else:
            try:
                return future.result()
            except BrokenProcessPool as error:  # a child died
                print(f"추천을 따로 계산하지 못해 서버에서 계산합니다: {error}", flush=True)
    return function(*args, **kwargs)


def _cache_path(data_dir: Path, reference: Reference, entries: list[dict], boss: dict, options: dict,
                prints: dict | None = None) -> Path:
    kind = boss["kind"]
    if prints is None:
        prints = {}
    if kind not in prints:  # one box fingerprint per kind, shared by the bosses of one request (cached())
        prints[kind] = box_fingerprint(entries, kind)
    key_data = {
        "engine": raid.ENGINE_VERSION if kind == "raid" else max_battle.ENGINE_VERSION,
        "ruleset": raid.RULESET["version"] if kind == "raid" else max_battle.RULESET["version"],
        "reference": reference.version, "box": prints[kind], "options": options,
        "summary": SUMMARY_VERSION,
        "boss": {k: boss[k] for k in ("kind", "species", "form", "temp", "tier", "shadow")},
    }
    key = hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()[:32]
    return root(data_dir) / "cache" / f"{key}.json"


def _read(path: Path) -> dict | None:
    if path.is_file():
        try:
            return {**json.loads(path.read_text(encoding="utf-8")), "cached": True}
        except (OSError, ValueError):
            pass
    return None


def cached(data_dir: Path, reference: Reference, entries: list[dict], boss: dict, raw_options: dict,
           prints: dict | None = None) -> dict | None:
    """The saved recommendation for one mapped boss, or None; never calculates. Pass the same empty dict as
    prints for every boss of one box: the box's fingerprint (13 ms for 910 entries) is then made once per kind,
    not once per boss (2026-12-09: the 레이드 추천 page's saved results took 0.39 s for 22 bosses)."""
    if boss["status"] != "ok":
        return None
    try:
        options = _options(boss["kind"], raw_options)
    except raid.RaidError:
        return None
    return _read(_cache_path(data_dir, reference, entries, boss, options, prints))


def recommend(data_dir: Path, reference: Reference, entries: list[dict], boss: dict, raw_options: dict) -> dict:
    """The recommendation for one mapped boss, from the cache when nothing it depends on changed. The same
    recommendation is calculated once at a time: a request waits for the background round (prewarm) that is
    already calculating it, and then reads its result."""
    if boss["status"] != "ok":
        raise raid.RaidError(boss["reason"])
    kind = boss["kind"]
    options = _options(kind, raw_options)
    path = _cache_path(data_dir, reference, entries, boss, options)
    if (saved := _read(path)) is not None:
        return saved
    with _locks_guard:
        lock = _locks.setdefault(path.name, threading.Lock())
        if len(_locks) > 2000:
            for name in [n for n, held in _locks.items() if not held.locked() and n != path.name]:
                del _locks[name]
    with lock:
        if (saved := _read(path)) is not None:
            return saved
        return _run(path, reference, entries, boss, kind, options)


def _calculate(path: Path, reference: Reference, entries: list[dict], boss: dict, kind: str, options: dict) -> dict:
    cache = path.parent
    if kind == "raid":
        report = raid.recommend(reference, entries, boss["species"], boss["tier"], form=boss["form"],
                                temp=boss["temp"], weather=options["weather"], mega=options["mega"],
                                shadow={} if boss["shadow"] else None, trainers=options["trainers"],
                                rejoin_delay_s=options.get("rejoin_delay_s"), style=options.get("style", "party"))
    else:
        report = max_battle.recommend(reference, entries, boss["species"], boss["tier"], form=boss["form"],
                                      weather=options["weather"], trainers=options["trainers"])
    result = {"options": options, "summary": summary(kind, report), "computed_at":
              datetime.now(timezone.utc).isoformat(timespec="seconds")}
    cache.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    partial.replace(path)
    _prune_cache(cache)
    return {**result, "cached": False}


def _prune_cache(cache: Path) -> None:
    files = sorted(cache.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files[KEEP_CACHE:]:
        path.unlink(missing_ok=True)


def summary(kind: str, report: dict) -> dict:
    """What the current bosses on the 레이드 추천 page show: the party, the expected damage and the versions."""
    members = []
    for member in report["party"]:
        item = {k: member.get(k) for k in ("order", "name", "code", "level", "iv", "shadow", "fast", "charged",
                                           "damage", "dex", "form", "shiny")}
        if kind == "raid":
            mega = member.get("mega")
            item["mega"] = mega.get("name") if mega else None
            item["mega_evolved"] = mega.get("evolved") if mega else None
            item["temp"] = mega.get("kind") if mega else None
        else:
            item["max_move"] = (member.get("max_attack") or {}).get("name")
            item["plan"] = member.get("plan")
        members.append(item)
    result = report.get("result")
    out = {
        "party": members,
        "boss_moves": report["boss"].get("moves"),
        "damage": result["damage"] if result else None,
        "clear_s": result.get("clear_s") if result else None,
        "boss_hp": report["boss"]["hp"],
        "defeated_scenarios": result.get("defeated_scenarios") if result else None,
        "scenarios": len(report.get("scenarios") or []),
        "excluded": len(report.get("excluded") or []),
        "shortfall": report.get("shortfall"),
        "search_approximate": (report.get("search") or {}).get("approximate"),
        "engine": report["engine"], "ruleset": report["ruleset"], "reference": report["reference"],
        "weather_name": report.get("weather_name"), "trainers": report.get("trainers"),
        "dodge_comparison": report.get("dodge_comparison"),
        "rejoin_delay_s": report.get("rejoin_delay_s"),
        "rejoins": result.get("rejoins") if result else None,
        "flees": result.get("flees") if result else None,
        "faints": result.get("faints") if result else None,
        "style": report.get("style"),
    }
    if kind == "raid":
        out["mega_comparison"] = report.get("mega_comparison")
        out["loop_comparison"] = report.get("loop_comparison")
        shadow = report.get("shadow")
        out["shadow"] = None if not shadow else {k: shadow.get(k) for k in (
            "enrage_at", "attack", "defense", "enraged_s", "enraged_runs", "runs", "comparison")}
    return out
