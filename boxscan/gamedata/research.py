"""Field research: the tasks from PokéStops and the Pokémon each can give (2026-12-15 사용자 요청).

Downloaded only when the user asks (the 갱신 button, `raids update`), with the boss list and the event
calendar: a plain GET of ScrapedDuck's public `research.json` (LeekDuck's field research list, scraped
with LeekDuck's permission; same terms as the calendar: credit ScrapedDuck and LeekDuck). Kept under
`data/research/` in a folder named after its UTC time with the URL, SHA-256 and fetch time; a failed
download or a file of the wrong shape keeps the previous copy. Nothing of the box is sent.

Only Pokémon encounters are listed: the file carries no item or stardust rewards. Each reward has the CP
range of its encounter (level 15, IV 10–15), so its highest CP is the 100% Pokémon. Its shiny flag
was false for all 226 rewards on 2026-12-15 (미뇽 and 아공이 included), so the page offers the shiny
filter only when some reward is marked. Task texts are
English as published; the common ones are put into Korean by the patterns below and the rest stay
English. Pokémon names are mapped to Korean like the event calendar's.
"""
import hashlib
import html
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import events
from ..files import replace_file
from .reference import Reference

SOURCE_NAME = "ScrapedDuck"
SOURCE_HOME = events.SOURCE_HOME
URL = "https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/research.json"
CREDIT = events.CREDIT
FILE = "research.json"
KEEP_VERSIONS = 5

CATEGORY_NAMES = {"catch": "잡기", "throw": "던지기", "battle": "배틀", "explore": "탐험", "training": "트레이닝",
                  "buddy": "파트너·친구", "rocket": "로켓단", "sponsored": "스폰서", "event": "이벤트"}
CATEGORY_ORDER = ["event", "catch", "throw", "battle", "explore", "training", "buddy", "rocket"]

TYPES = {"normal": "노말", "fire": "불꽃", "water": "물", "grass": "풀", "electric": "전기", "ice": "얼음",
         "fighting": "격투", "poison": "독", "ground": "땅", "flying": "비행", "psychic": "에스퍼", "bug": "벌레",
         "rock": "바위", "ghost": "고스트", "dragon": "드래곤", "dark": "악", "steel": "강철", "fairy": "페어리"}
THROWS = {"nice": "나이스", "great": "그레이트", "excellent": "엑설런트"}


class ResearchError(ValueError):
    """The downloaded research list cannot be used. The message is shown to the user."""


def _count(word: str) -> int:
    return 1 if word.lower() in ("a", "an") else int(word)


def _throw(match: re.Match) -> str:
    kind = THROWS.get((match["kind"] or "").lower())
    name = " ".join(part for part in (kind, "커브볼" if match["curve"] else None) if part) or "커브볼"
    return f"{name} 스로 {_count(match['n'])}번{' 연속' if match['row'] else ''}"


# Published task text -> Korean, first match wins. "a"/"an" count as 1.
N = r"(?P<n>an?|\d+)"
PATTERNS = [
    (rf"Catch {N} Pokémon while in a party", lambda m: f"파티 플레이 중 포켓몬 {_count(m['n'])}마리 잡기"),
    (rf"Catch {N} different species of Pokémon", lambda m: f"서로 다른 포켓몬 {_count(m['n'])}종 잡기"),
    (rf"Catch {N} Pokémon with Weather Boost", lambda m: f"날씨 부스트 포켓몬 {_count(m['n'])}마리 잡기"),
    (rf"Catch {N} (?P<type>\w+)-type Pokémon",
     lambda m: f"{TYPES[m['type'].lower()]} 타입 포켓몬 {_count(m['n'])}마리 잡기" if m["type"].lower() in TYPES else None),
    (rf"Catch {N} Pokémon", lambda m: f"포켓몬 {_count(m['n'])}마리 잡기"),
    (rf"Make {N} (?:(?P<kind>Nice|Great|Excellent) )?(?P<curve>Curveball )?Throws?(?P<row> in a row)?", _throw),
    (rf"Win {N} (?:three|3)-star raids? or higher", lambda m: f"3성 이상 레이드 {_count(m['n'])}번 이기기"),
    (rf"Win {N} raids?", lambda m: f"레이드 {_count(m['n'])}번 이기기"),
    (rf"Win {N} Trainer Battles? in (?:the )?GO Battle League", lambda m: f"GO 배틀리그 {_count(m['n'])}번 이기기"),
    (r"Explore (?P<km>[\d.]+) ?km", lambda m: f"{m['km']}km 걷기"),
    (rf"Hatch {N} Eggs?", lambda m: f"알 {_count(m['n'])}개 부화시키기"),
    (rf"Spin {N} PokéStops? or Gyms?", lambda m: f"포켓스톱이나 체육관 {_count(m['n'])}곳 돌리기"),
    (rf"Spin {N} PokéStops?", lambda m: f"포켓스톱 {_count(m['n'])}곳 돌리기"),
    (r"Take a snapshot of a wild Pokémon", lambda m: "야생 포켓몬 사진 찍기"),
    (rf"Take {N} snapshots? of (?:wild )?Pokémon", lambda m: f"포켓몬 사진 {_count(m['n'])}장 찍기"),
    (rf"Evolve {N} Pokémon", lambda m: f"포켓몬 {_count(m['n'])}마리 진화시키기"),
    (rf"Power up Pokémon {N} times?", lambda m: f"포켓몬 {_count(m['n'])}번 강화하기"),
    (rf"Earn {N} Cand(?:y|ies) walking with your buddy", lambda m: f"파트너와 걸어서 사탕 {_count(m['n'])}개 얻기"),
    (rf"Send {N} Gifts? and add a sticker to each", lambda m: f"스티커를 붙여 선물 {_count(m['n'])}개 보내기"),
    (rf"Send {N} Gifts? to friends", lambda m: f"친구에게 선물 {_count(m['n'])}개 보내기"),
    (rf"Trade {N} Pokémon", lambda m: f"포켓몬 {_count(m['n'])}번 교환하기"),
    (rf"Defeat {N} Team GO Rocket Grunts?", lambda m: f"로켓단 조무래기 {_count(m['n'])}번 이기기"),
    (rf"Use {N} (?:(?P<berry>Razz|Nanab|Pinap|Golden Razz|Silver Pinap) )?Berr(?:y|ies) to help catch Pokémon",
     lambda m: f"{'열매' if not m['berry'] else m['berry'] + ' 열매'} {_count(m['n'])}개 써서 포켓몬 잡기"),
]
COMPILED = [(re.compile(rf"^{pattern}$", re.IGNORECASE), make) for pattern, make in PATTERNS]


def korean_task(text: str) -> str | None:
    """The task in Korean, or None when no pattern knows it."""
    for pattern, make in COMPILED:
        match = pattern.match(text.strip())
        if match:
            return make(match)
    return None


def _plain(value) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def parse(data: bytes) -> list[dict]:
    """The tasks of a download that have a text and at least one Pokémon reward."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ResearchError("리서치 목록을 JSON으로 읽지 못했습니다.") from None
    if not isinstance(value, list):
        raise ResearchError("리서치 목록의 형식이 예상과 다릅니다(배열이 아님).")
    tasks = []
    for item in value:
        if not isinstance(item, dict) or not _plain(item.get("text")):
            continue
        rewards = []
        for reward in item.get("rewards") or []:
            if not isinstance(reward, dict) or not reward.get("name"):
                continue
            power = reward.get("combatPower") if isinstance(reward.get("combatPower"), dict) else {}
            cp = [power.get("min"), power.get("max")]
            rewards.append({"name": str(reward["name"]), "shiny": reward.get("canBeShiny") is True,
                            "cp_min": cp[0] if isinstance(cp[0], int) and cp[0] > 0 else None,
                            "cp_max": cp[1] if isinstance(cp[1], int) and cp[1] > 0 else None})
        if rewards:
            tasks.append({"text": _plain(item["text"]), "type": str(item.get("type") or "event"), "rewards": rewards})
    return tasks


def root(data_dir: Path) -> Path:
    return data_dir / "research"


def update(data_dir: Path, fetch=None, now: datetime | None = None) -> dict:
    """Download the research list and save it as a new version; a failure raises and keeps the previous."""
    fetch = fetch or events._fetch
    now = now or datetime.now(timezone.utc)
    data = fetch(URL)
    tasks = parse(data)
    if not tasks:
        raise ResearchError("받은 리서치 목록에 포켓몬 보상이 있는 과제가 없습니다. 기존 목록을 유지합니다.")
    version = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{SOURCE_NAME}"
    folder = root(data_dir) / version
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FILE).write_bytes(data)
    manifest = {"version": version, "source": SOURCE_NAME, "source_home": SOURCE_HOME, "credit": CREDIT,
                "fetched_at": now.isoformat(timespec="seconds"),
                "file": {"url": URL, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)},
                "count": len(tasks), "rewards": sum(len(t["rewards"]) for t in tasks)}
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
    """{"manifest", "tasks"} of the saved version, or None before the first download."""
    pointer = root(data_dir) / "current"
    if not pointer.is_file():
        return None
    folder = root(data_dir) / pointer.read_text(encoding="utf-8").strip()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return {"manifest": manifest, "tasks": parse((folder / FILE).read_bytes())}


def _types(reference: Reference | None, dex: int | None, form: str | None) -> list[str]:
    """The reward's types for the page's colours (like battle.common.types_of)."""
    types = (reference.types or {}) if reference is not None and dex else {}
    return types.get(f"{dex}|{form or 'Normal'}") or types.get(f"{dex}|Normal") or []


def _numbered(mapped: dict, published: str) -> str:
    """The Korean name with the number a published name ends in: 얼루기 patterns are told apart by
    number ("Spinda 6" -> "얼루기 (무늬 6)"), and each pattern is one the player collects (사용자, 2026-12-15)."""
    number = re.search(r"\s(\d+)$", published)
    if not number or not mapped["mapped"]:
        return mapped["name"]
    return f"{mapped['name']} (무늬 {number[1]})" if mapped["species"] == "얼루기" else f"{mapped['name']} {number[1]}"


def view(listing: dict | None, reference: Reference | None) -> dict:
    """The tasks for the page, grouped by kind in CATEGORY_ORDER, with Korean task texts where known
    and rewards mapped to Korean (species, dex and form for the images; "best_cp" is the 100% CP)."""
    if listing is None:
        return {"version": None, "groups": [], "count": 0}
    english = events.english_names(reference)
    groups: dict[str, list[dict]] = {}
    for task in listing["tasks"]:
        rewards, seen = [], set()
        for reward in task["rewards"]:
            if reward["name"] in seen:
                continue  # the same published name twice
            seen.add(reward["name"])
            mapped = events.pokemon(reward["name"], reference, english)
            rewards.append({"name": _numbered(mapped, reward["name"]), "english": reward["name"],
                            "species": mapped["species"], "dex": mapped["dex"], "form": mapped["form"],
                            "mapped": mapped["mapped"], "types": _types(reference, mapped["dex"], mapped["form"]),
                            "shiny": reward["shiny"], "cp_min": reward["cp_min"], "best_cp": reward["cp_max"]})
        groups.setdefault(task["type"], []).append(
            {"text": korean_task(task["text"]) or task["text"], "english": task["text"], "rewards": rewards})
    order = CATEGORY_ORDER + sorted(k for k in groups if k not in CATEGORY_ORDER)
    manifest = listing["manifest"]
    return {"version": manifest["version"], "source": manifest["source"], "source_home": manifest["source_home"],
            "credit": manifest.get("credit", CREDIT), "fetched_at": manifest["fetched_at"],
            "count": sum(len(tasks) for tasks in groups.values()),
            "groups": [{"type": kind, "name": CATEGORY_NAMES.get(kind, kind), "tasks": groups[kind]}
                       for kind in order if kind in groups]}
