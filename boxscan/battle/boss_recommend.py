"""Recommendations for the current bosses: the settings a card asks with, the results saved per boss, box
and settings, the calculation processes that keep the pages quick meanwhile, and the summary a card
shows. Part of raid_bosses until 2026-12-09.
"""
import hashlib
import json
import threading
from concurrent.futures import BrokenExecutor, Executor
from datetime import datetime, timezone
from pathlib import Path

from ..files import replace_file
from ..gamedata.reference import Reference
from . import max_battle, raid
from .bosses import root

KEEP_CACHE = 300
# Bump when summary() gains fields or names change, so saved results are computed again
# (3: 테오키스 (어택폼), 4: mega parties, 5: rejoins, 6: 1~2마리 반복, 7: stronger twins take the seat,
# 8: levels and moves in the other parties).
SUMMARY_VERSION = 8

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
_pool: Executor | None = None
_pool_guard = threading.Lock()


def use_processes(workers: int) -> None:
    """Calculate recommendations in `workers` child processes; 0 calculates in this process (tests, the
    command line). The server uses them (2026-12-09): a boss calculated in the server's own process held
    Python's lock, and every other page took 7-21 s instead of 0.3-0.5 s while it ran. Results are saved
    files either way, so the server reads them as before. Each child keeps its own simulation memo
    (raid._remembered)."""
    global _pool
    if workers > 0:
        # Loaded only when processes are asked for: a phone's Python may not have multiprocessing (an iPhone's
        # 3.12 does not, docs/phone-apps.md 8.3), and with 0 this module does not need it.
        from concurrent.futures import ProcessPoolExecutor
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
        except (BrokenExecutor, RuntimeError) as error:  # a child died or the pool is shutting down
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
            except BrokenExecutor as error:  # a child died (BrokenProcessPool, by the name that loads nothing)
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
    replace_file(partial, path)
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
