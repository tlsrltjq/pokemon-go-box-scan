"""The bosses on now, as every page and the command line show them: the saved list put right with the
event calendar in this computer's local time, the calendar's Max Battles with the tiers the user chose,
and the comparison of the list with the calendar. Never downloads. Part of raid_bosses until 2026-12-09.
"""
import json
import re
from datetime import datetime, timezone, tzinfo
from pathlib import Path

from ..files import read_file, replace_file
from ..gamedata import events
from ..gamedata.forms import display_name
from ..gamedata.reference import Reference
from ..gamedata.species import TEMP_NAMES
from . import max_battle, raid, sources
from .bosses import current, known_form, mapped, order_key, root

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
    result["checked_at"] = sources.checked_at(data_dir, "bosses", result["version"])
    try:
        saved = events.current(data_dir)
    except (OSError, ValueError, KeyError):
        saved = None
    result["until"] = events.next_change(saved)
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
        data = json.loads(read_file(root(data_dir) / MAX_TIER_FILE))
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
    replace_file(partial, path)
    return tiers


def calendar_max(reference: Reference, calendar: dict | None, listed: list[dict], now: datetime | None = None,
                 chosen: dict[str, str] | None = None) -> list[dict]:
    """Max battle bosses from the event calendar, for when the source's current list has none (it was
    empty on 2026-11-29): Pokémon named in a Max Battle Day or Max Monday that is on now or starts
    within a week. Gigantamax is the 거다이맥스 tier; a Dynamax boss's tier is not published, so it is
    calculated as 3성 and said to be a guess, unless the event's page states the tier (page_tier from
    the calendar view) or the user chose the tier seen in the game (chosen, from chosen_tiers, first).
    Bosses the source already lists are skipped."""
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
            form = (pokemon.get("form") if pokemon.get("form") and known_form(reference, pokemon_id, pokemon["form"])
                    else None)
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
                "tier_name": max_battle.RULESET["tiers"][tier]["name"]
                    + {"chosen": " (직접 고름)", "page": "", "calendar": "", "guess": " (짐작)"}[tier_source],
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


def _same(boss: dict, other: dict) -> bool:
    """The same boss apart from a costume, which only its name tells."""
    return _key(boss) == _key(other) and boss.get("form") == other.get("form")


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
    this computer's local time. Nothing is downloaded: both are the saved copies.

    - started_after_fetch: raid rotations on now that started after the list was last looked at.
    - missing: bosses of raid rotations on now that the list does not have.
    - not_in_calendar: 5-star, mega and shadow 5-star bosses of the list that no rotation on now
      names, while the calendar has a rotation of that kind on now, or that an ended rotation named
      (the list keeps them until its source updates: 2026-12-01 테오키스 and 메가메타그로스 ended at
      22:00 and nothing of their kind started before 06:00); with that ended rotation when there is one.
    - replaced: 1- and 3-star bosses of the list that a raid lineup or an event on now replaced: the
      lineup (events.lineups) or the event's page (page_raids) lists bosses of that tier and the list has
      none of them, so the list is from before it. A lineup counts before an event page for a tier.
    - unmapped: calendar bosses whose name could not be mapped, so they were not compared.
    1- and 3-star bosses come from the raid lineups and the pages of events on now; missing ones carry
    their tier. Bosses are matched by Korean species, mega state and shadow; forms are not compared."""
    if not listing.get("version") or calendar is None:
        return None
    now = now or datetime.now(tz).replace(tzinfo=None)
    fetched = _local(listing.get("checked_at") or listing["fetched_at"], tz)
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
            if key not in listed and not any(_same(m, boss) for m in missing):
                missing.append({"name": boss["name"], "dex": boss["dex"], "temp": boss["temp"], "event": event["name"],
                                "start": _minutes(event["start"]), "end": _minutes(event["end"]),
                                "species": boss["species"], "shadow": boss["shadow"], "form": boss.get("form"),
                                "link": event.get("link")})
        if event["start"] is not None and event["start"] > fetched:
            started.append({"name": event["name"], "bosses": names or [b["name"] for b in bosses],
                            "start": _minutes(event["start"]), "end": _minutes(event["end"])})

    # 1- and 3-star bosses from LeekDuck's raid lineups on now (2026-12-15: 마자용·치렁·히스이 워글 from 06:00
    # with no event of their own), then from the pages of events on now for the tiers no lineup lists
    # (2026-12-08: 한카리아스·고릴타 from 10:00 in Seoul while the source still listed 해무기 alone).
    lineups = [e for e in calendar.get("lineups") or [] if live(e)]
    pages = (calendar.get("page_raids") or {}) | {e["id"]: e["raids"] for e in lineups}
    replaced, covered = [], set()
    paged = [e for e in calendar["events"] if e["id"] in pages and e["type"] != "raid-battles" and live(e)]
    by_start = lambda e: (e["start"] or now, e["name"])  # noqa: E731
    for event in sorted(lineups, key=by_start) + sorted(paged, key=by_start):
        bosses = events.page_raid_bosses(event, pages, reference, english)
        names = []
        for tier in ("1", "3"):
            on_page = [b for b in bosses if b["tier"] == tier]
            if on_page and tier in covered:
                continue  # an earlier lineup already set this tier
            if on_page:
                covered.add(tier)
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
                if _key(boss) not in listed and not any(_same(m, boss) for m in missing):
                    missing.append({"name": boss["name"], "dex": boss["dex"], "temp": boss["temp"],
                                    "event": event["name"],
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
        "calendar_version": manifest.get("version"),
        "calendar_fetched_at": _minutes(_local(manifest["fetched_at"], tz)),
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
    form = missing.get("form") if missing.get("form") and known_form(reference, pokemon_id, missing["form"]) else None
    tier = missing.get("tier") or _calendar_tier(missing["event"], pokemon_id, temp, shadow)
    kind = missing.get("event_type") or "raid-battles"
    form_name = display_name(pokemon_id, form)
    name = (raid.temp_name(species, temp) if temp else species) + (f" ({form_name})" if form_name else "")
    return {
        "kind": "raid", "status": "ok", "reason": None, "index": index,
        "source": {"level": "calendar", "id": species, "form": form, "cp_range": None, "name_en": missing["event"]},
        "notes": [f"LeekDuck 레이드 라인업 '{missing['event']}'에 실린 {raid.RULESET['tiers'][tier]['name']} 보스입니다. "
                  "출처 목록은 아직 바뀌지 않았습니다." if kind == events.LINEUP_TYPE else
                  f"이벤트 '{missing['event']}'의 페이지(LeekDuck)에 실린 {raid.RULESET['tiers'][tier]['name']} 보스입니다. "
                  "출처 목록은 아직 바뀌지 않았습니다." if missing.get("tier") else
                  f"이벤트 달력의 '{missing['event']}' 일정에서 가져온 보스입니다. 출처 목록은 아직 바뀌지 않았습니다."],
        "label": ("그림자 " if shadow else "") + name,
        "species": species, "pokemon_id": pokemon_id, "form": form, "form_name": form_name,
        "temp": temp, "temp_name": TEMP_NAMES.get(temp) if temp else None, "variant": None,
        "tier": tier, "tier_name": raid.RULESET["tiers"][tier]["name"], "shadow": shadow,
        "types": [raid.TYPE_NAMES.get(t, t) for t in raid.types_of(reference, pokemon_id, form, temp)],
        "calendar_event": {"name": missing["event"], "type_name": events.TYPE_NAMES.get(kind, kind),
                           "start": missing["start"], "end": missing["end"], "status": "live",
                           "link": missing.get("link")},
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
    listing["raids"] = sorted([b for b in listing["raids"] if b["label"] not in ended] + added, key=order_key)
    return listing
