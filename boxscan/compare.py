"""같은 종 비교: is the Pokémon picked for a growth goal really the one of its species to grow?

Made after 테오키스 06 (11/15/14) was recommended over the 15/15/15 04 for a reason nobody had calculated
(2026-12-23). For each goal step every box entry that can become the same target (same species and form, or an
earlier stage of the family) is given the same level and moves on a copy of the box, and compared by IV, cost and
the damage of the whole party (raid.recommend, the user's rules in docs/growth-analysis.md) at the representative
bosses, those open now and those the event calendar has within four weeks. It only reads the box.

An assistant runs it before recommending or saving goals: `python -m boxscan compare` (docs/growth-analysis.md 3절).
"""
import copy
import math
from datetime import datetime, timedelta

from .battle import raid
from .box import evolution, growth
from .gamedata import events
from .gamedata.species import mega_evolved

# docs/growth-analysis.md 대표 보스: (species, tier, form, temp, shadow)
BOSSES = [
    ("칠색조", "5", None, None, False), ("이벨타르", "5", None, None, False), ("토네로스", "5", None, None, True),
    ("파이어", "5", None, None, False), ("레쿠쟈", "5", None, None, False), ("펄기아", "5", None, None, False),
    ("레시라무", "5", None, None, False), ("뮤츠", "5", None, None, False), ("테오키스", "5", None, None, False),
    ("기라티나", "5", None, None, False), ("메타그로스", "mega", None, "MEGA", False),
    ("다크라이", "5", None, None, False), ("테라키온", "5", None, None, False), ("히드런", "5", None, None, False),
    ("레지스틸", "5", None, None, False), ("레지아이스", "5", None, None, False), ("가이오가", "5", None, None, False),
    ("그란돈", "5", None, None, False), ("비리디온", "5", None, None, False), ("제르네아스", "5", None, None, False),
]
CANDY_DUST, TM_DUST = 3000, 4000  # what a missing candy and a TM count for (docs/growth-analysis.md 2026-12-15)
RIVAL_LIMIT = 5
AHEAD_DAYS = 28  # raid rotations that start within this many days are compared too
RAID_EVENTS = {"raid-battles", "raid-day", "raid-weekend", "elite-raids"}
FRUSTRATION = "FRUSTRATION"  # 화풀이
IV_KEYS = ("attack", "defense", "stamina")
BETTER, TRADE, SIMILAR, WORSE = "더 나음", "따져 볼 것", "비슷함", "못함"
READY, PLANNED = "이미 목표 상태", "다른 목표에 있음"  # rivals that cannot take the picked one's place


def _iv(entry: dict) -> tuple:
    return tuple((entry.get("iv") or {}).get(key) for key in IV_KEYS)


def _level(entry: dict) -> float | None:
    return (entry.get("level") or {}).get("value")


def _form(entry: dict) -> str:
    return entry.get("form") or "Normal"


def boss_name(boss: tuple) -> str:
    species, _, form, temp, shadow = boss
    form = {"Therian": "영물폼"}.get(form, form)
    return ("그림자 " if shadow else "") + (raid.temp_name(species, temp) if temp else species) + (
        f"({form})" if form else "")


def power_up_cost(data, entry: dict, level: float) -> dict:
    """Stardust, candy and candy XL from the entry's level to `level` (nothing when it is already there)."""
    table = data.upgrades
    own = (table.get("overrides") or {}).get(str(data.korean_names.get(entry["species"]))) or {}
    candy, xl = own.get("candy") or table["candy"], own.get("xl") or table["xl"]
    shadow = table["shadow"] if entry.get("shadow") is True else 1
    dust_rate = shadow * (0.5 if entry.get("lucky") is True else 1)
    cost = {"stardust": 0, "candy": 0, "xl": 0}
    for half in range(int(_level(entry) * 2), int(level * 2)):  # one power-up per half level
        now = half // 2
        cost["stardust"] += round(table["stardust"][now - 1] * dust_rate)
        if now >= table["xl_from"]:
            cost["xl"] += math.ceil(round(xl[now - int(table["xl_from"])] * shadow, 6))
        else:
            cost["candy"] += math.ceil(round(candy[now - 1] * shadow, 6))
    return cost


def tm_cost(data, entry: dict, target: dict) -> dict:
    """Expected TMs for the target moves. A TM gives a random other move of the regular list, so on average as many
    as there are other moves. Moves only an elite TM teaches are named in `elite`; moves in neither list in
    `unknown`. A Pokémon still to evolve gets random moves then, so each is missing with chance (n-1)/n.
    A shadow's 화풀이 stays through evolution and TMs replace it only during Team GO Rocket events: `event`."""
    learn = (data.learnsets or {}).get(f"{data.korean_names.get(target['species'])}|{_form(target)}") or {}
    evolves = entry["species"] != target["species"]
    fast, charged = growth._move_ids(entry)
    want_fast, want_charged = growth._move_ids(target)
    cost = {"fast": 0.0, "charged": 0.0, "elite": [], "unknown": [], "event": []}
    if FRUSTRATION in charged and set(want_charged) - set(charged):
        cost["event"].append(FRUSTRATION)
    for slot, wanted, have in [("fast", [want_fast], [fast])] + [("charged", want_charged, charged)]:
        for move in wanted:
            if not evolves and move in have:
                continue
            regular = learn.get(slot) or []
            if move in (learn.get(f"elite_{slot}") or []) and move not in regular:
                cost["elite"].append(move)
            elif move not in regular:
                cost["unknown"].append(move)
            else:
                others = len(regular) - 1
                cost[slot] += others * others / len(regular) if evolves else max(others, 1)
    return {**cost, "fast": round(cost["fast"], 1), "charged": round(cost["charged"], 1)}


def _special(tms: dict) -> int:
    """Moves an ordinary TM cannot settle now: elite moves and a 화풀이 to replace."""
    return len(tms["elite"]) + len(tms["event"])


def target_of(data, entry: dict, step: dict, picked: dict) -> dict:
    """The entry as the goal wants it: species, level and moves. Moves the goal leaves open are the picked one's,
    so every entry is compared in the same role."""
    out = copy.deepcopy(entry)
    species = step.get("species") or picked["species"]
    if species != entry["species"]:
        known = data.form_names(species)
        out.update(species=species, form=_form(entry) if _form(entry) in known else "Normal", form_name=None)
    now = _level(entry)
    out["level"] = {"value": max(now, float(step["level"])) if step.get("level") else max(now, _level(picked))}
    fast, charged = growth._move_ids(picked)
    fast, charged = step.get("fast") or fast, step.get("charged") or charged
    if not fast or not any(charged):
        raise ValueError(f"{growth._label(picked)}: 기술이 기록되지 않았습니다. 목표 기술(fast, charged)을 적어 주세요.")
    out["moves"] = {"fast": {"move_id": fast}, "charged": [{"move_id": move} for move in charged if move]}
    out.pop("max_hp", None)  # it belongs to the old level and species
    return out


def siblings(data, entries: list[dict], step: dict, picked: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """The other entries that can become the goal's target: (comparable, without IV or level, of another form)."""
    species = step.get("species") or picked["species"]
    usable, incomplete, other_form = [], [], []
    for entry in entries:
        if entry["id"] == picked["id"] or entry.get("deleted") or not entry.get("species"):
            continue
        earlier = evolution.same_family(data, entry["species"], species) \
            and data.can_evolve(entry["species"], entry.get("form")) and not _later(data, entry["species"], species)
        if entry["species"] != species and not earlier:
            continue
        # The picked one's form is what counts; an entry of another species is compared with it before evolving.
        if _form(entry) != _form(picked):
            other_form.append(entry)
        elif None in _iv(entry) or _level(entry) is None:
            incomplete.append(entry)
        else:
            usable.append(entry)
    return usable, incomplete, other_form


def _later(data, species: str, target: str) -> bool:
    """Whether `species` has at least the target's base stats, so it is not an earlier stage of it."""
    total = lambda name: sum(getattr(data.forms(name)[0], key) for key in IV_KEYS) if data.forms(name) else 0
    return total(species) >= total(target)


def _cost(data, entry: dict, target: dict, candies: dict) -> dict:
    power, tms = power_up_cost(data, entry, _level(target)), tm_cost(data, entry, target)
    have = (candies.get(data.candy_name(entry["species"])) or {}).get("candy") or 0
    missing = max(0, power["candy"] - have)
    return {**power, "tms": tms, "missing_candy": missing,
            "total": power["stardust"] + missing * CANDY_DUST + round((tms["fast"] + tms["charged"]) * TM_DUST)}


def _dominated(row: dict, pick: dict) -> bool:
    """Whether the picked one is at least as good in every IV and every cost, so nothing needs calculating."""
    price = lambda r: (r["cost"]["stardust"], r["cost"]["candy"], r["cost"]["xl"],
                       r["cost"]["tms"]["fast"] + r["cost"]["tms"]["charged"], _special(r["cost"]["tms"]))
    same = (row["entry"].get("shadow") is True) == (pick["entry"].get("shadow") is True) and \
        mega_evolved(row["entry"]) == mega_evolved(pick["entry"])
    return same and all(a <= b for a, b in zip(_iv(row["entry"]), _iv(pick["entry"]))) \
        and all(a >= b for a, b in zip(price(row), price(pick)))


def prepare(data, entries: list[dict], candies: dict, step: dict, limit: int = RIVAL_LIMIT) -> dict:
    """One goal step's rows before any battle: the picked entry, the rivals worth calculating, and the rest."""
    picked = next(entry for entry in entries if entry["id"] == step["pokemon_id"])
    if None in _iv(picked) or _level(picked) is None:
        raise ValueError(f"{growth._label(picked)}: IV나 레벨이 없어 비교할 수 없습니다.")

    def row(entry):
        target = target_of(data, entry, step, picked)
        return {"entry": entry, "target": target, "cost": _cost(data, entry, target, candies)}

    pick = row(picked)
    usable, incomplete, other_form = siblings(data, entries, step, picked)
    rows = [row(entry) for entry in usable]
    beaten = [r for r in rows if _dominated(r, pick)]
    rivals = [r for r in rows if r not in beaten]
    by_iv = sorted(rivals, key=lambda r: (-sum(_iv(r["entry"])), r["cost"]["total"]))
    by_cost = sorted(rivals, key=lambda r: (r["cost"]["total"], -sum(_iv(r["entry"]))))
    chosen = []
    for r in (r for pair in zip(by_iv, by_cost) for r in pair):  # the best IVs and the cheapest in turn
        if r not in chosen and len(chosen) < limit:
            chosen.append(r)
    return {"pick": pick, "rivals": chosen, "beaten": beaten, "skipped": [r for r in rivals if r not in chosen],
            "incomplete": incomplete, "other_form": other_form}


def report(data, entries: list[dict], boss: tuple) -> dict:
    """The recommendation at one boss by the user's rules: alone, back in ten seconds after all have fainted, with one
    that has mega evolved before (docs/growth-analysis.md 1)."""
    species, tier, form, temp, shadow = boss
    options = {"shadow": {}, "compare_shadow": False} if shadow else {}
    return raid.recommend(data, entries, species, tier, form, temp, mega="evolved" if data.temp_boosts else "off",
                          trainers=1, rejoin_delay_s=10, compare_mega=False, compare_loop=False, **options)


def _value(report: dict) -> float:
    """Damage within the time limit in % of the boss's HP; a boss beaten early counts for more than 100."""
    boss, limit = report["boss"], report["time_limit_s"]
    values = [limit / max(s["battle_s"], 1) if s["defeated"] else s["damage"] / boss["hp"]
              for s in report["by_scenario"]]
    return sum(values) / len(values) * 100


def _ready(entry: dict, target: dict) -> bool:
    """Whether the entry already is what the goal asks for, so choosing it would leave nothing to do."""
    (fast, charged), (want_fast, want_charged) = growth._move_ids(entry), growth._move_ids(target)
    return entry["species"] == target["species"] and _level(entry) >= _level(target) and fast == want_fast \
        and set(want_charged) <= set(charged)


_shared: tuple = ()


def _share(data, entries, groups) -> None:
    global _shared
    _shared = (data, entries, groups)


def _fight(boss: tuple) -> dict:
    """The party's value at one boss with the box as it is (None), before each goal (index, None) and with each of
    its targets in place of the entry (index, id).

    `groups` holds each goal's targets, the picked one first, and every goal starts from a box where the picked
    ones of the goals before it are grown. The picked one gets a full party search. A rival has the same species
    and moves, so it takes the picked one's seat in that party (or the party before the goal stays, if that is
    stronger): searching again for every rival took minutes and told equal ones apart by chance. Only when that
    seat says nothing is the rival searched for as well: the picked one is not in the party, either of them has a
    seat already before the goal (growing the rival keeps the picked one as it is: 테오키스 04 looked 10 %p
    weaker at 메가대여르 while 07 was the picked one, 2026-12-23), or the rival fights there in its old role.
    One that is at its target already changes nothing."""
    data, entries, groups = _shared

    def play(box):
        found = report(data, box, boss)
        return {"value": _value(found) if found["result"] else 0.0,
                "party": [member["id"] for member in found["party"]]}

    def grown(target):
        return [target if entry["id"] == target["id"] else entry for entry in box]

    def searched(target):
        if _ready(by_id[target["id"]], target):
            return now
        found = play(grown(target))
        same_moves = growth._move_ids(target) == growth._move_ids(by_id[target["id"]])
        # The present party can still be fielded, so growing it cannot do harm: the search looks at a shortlist and
        # sometimes ends lower (비리디온 -1.1 %p for a 레시라무 that is not in the party, 2026-12-23).
        if target["id"] not in now["party"] or same_moves:
            return max(found, now, key=lambda result: result["value"])
        return found

    box, now = entries, play(entries)
    out = {None: now}
    for index, (pick, *rivals) in enumerate(groups):
        by_id = {entry["id"]: entry for entry in box}
        out[index, None] = now
        best = out[index, pick["id"]] = searched(pick)
        for rival in rivals:
            if pick["id"] in best["party"] and rival["id"] not in best["party"] \
                    and not {pick["id"], rival["id"]} & set(now["party"]) and not _ready(by_id[rival["id"]], rival):
                party = [rival if member == pick["id"] else by_id[member] for member in best["party"]]
                out[index, rival["id"]] = max(play(party), now, key=lambda result: result["value"])
            else:
                out[index, rival["id"]] = searched(rival)
        box, now = grown(pick), best
    return out


def fight(data, entries: list[dict], groups: list[list[dict]], bosses: list[tuple], workers: int = 0,
          progress=lambda done, total: None) -> dict:
    """{boss: _fight's result}, one boss per process at a time; workers=0 calculates here."""
    results = {}
    if not workers:
        _share(data, entries, groups)
        for boss in bosses:
            results[boss] = _fight(boss)
            progress(len(results), len(bosses))
        return results
    from concurrent.futures import ProcessPoolExecutor  # only with workers, as in boss_recommend.use_processes
    with ProcessPoolExecutor(workers, initializer=_share, initargs=(data, entries, groups)) as pool:
        for boss, result in zip(bosses, pool.map(_fight, bosses)):
            results[boss] = result
            progress(len(results), len(bosses))
    return results


def judge(row: dict, pick: dict) -> str:
    """Compared with the picked one. Gains within a tenth (or 0.5 %p) and costs within a tenth count as equal.
    A weaker but cheaper one is worth asking about only when it gains more for its cost."""
    margin = max(0.5, abs(pick["gain"]) * 0.1)
    stronger, weaker = row["gain"] > pick["gain"] + margin, row["gain"] < pick["gain"] - margin
    price, other = row["cost"]["total"], pick["cost"]["total"]
    cheaper, dearer = price < other * 0.9, price > other * 1.1
    special, others = _special(row["cost"]["tms"]), _special(pick["cost"]["tms"])
    if special != others:
        more = special > others
        cheaper, dearer = cheaper and not more, dearer or more
    if (stronger and not dearer) or (not weaker and cheaper):
        return BETTER
    if not weaker and not dearer and sum(_iv(row["entry"])) > sum(_iv(pick["entry"])):
        return BETTER
    if stronger or (cheaper and row["gain"] >= 0.5 and row["gain"] * other > pick["gain"] * price):
        return TRADE
    return WORSE if weaker or dearer else SIMILAR


def compare(data, entries: list[dict], candies: dict, steps: list[tuple[str, dict]], bosses: list[tuple] = BOSSES,
            workers: int = 0, limit: int = RIVAL_LIMIT, progress=lambda done, total: None) -> list[dict]:
    """Every (title, step) with its rows, gains (sum over the bosses, in % of boss HP) and verdict:
    "keep", "change" (a rival is better) or "ask" (a rival is stronger but dearer, or cheaper but weaker).
    Steps are done in order: each one is compared on a box, and paid from the candy, that the steps before it
    leave. Two goals that want the same seat would otherwise both count its whole gain."""
    entries = box = [entry for entry in entries if not entry.get("deleted")]
    found = []
    for title, step in steps:
        try:
            item = prepare(data, box, candies, step, limit)
        except ValueError as error:
            found.append({"title": title, "error": str(error)})
            continue
        found.append({"title": title, **item})
        target, family = item["pick"]["target"], data.candy_name(item["pick"]["entry"]["species"])
        own = candies.get(family) or {}
        candies = {**candies, family: {**own, "candy": max(0, (own.get("candy") or 0) - item["pick"]["cost"]["candy"])}}
        box = [target if entry["id"] == target["id"] else entry for entry in box]
    ready = [item for item in found if "error" not in item]
    planned = {item["pick"]["entry"]["id"] for item in ready}
    groups = [[row["target"] for row in [item["pick"], *item["rivals"]]] for item in ready]
    results = fight(data, entries, groups, bosses, workers, progress) if groups else {}
    for index, item in enumerate(ready):
        for row in [item["pick"], *item["rivals"]]:
            own = row["entry"]["id"]
            row["bosses"] = {boss: result[index, own]["value"] - result[index, None]["value"]
                             for boss, result in results.items()}
            row["gain"] = sum(row["bosses"].values())
            row["used_now"] = [boss for boss, result in results.items() if own in result[index, None]["party"]]
        for row in item["rivals"]:
            row["verdict"] = READY if _ready(row["entry"], row["target"]) else judge(row, item["pick"])
            if row["verdict"] in (BETTER, TRADE) and row["entry"]["id"] in planned - {item["pick"]["entry"]["id"]}:
                row["verdict"] = PLANNED
        verdicts = {row["verdict"] for row in item["rivals"]}
        item["verdict"] = "change" if BETTER in verdicts else "ask" if TRADE in verdicts else "keep"
    return found


def _now(data, entry: dict) -> str:
    names = data.move_names or {}
    fast, charged = growth._move_ids(entry)
    moves = "/".join(names.get(move, move) for move in [fast, *charged] if move) or "기술 모름"
    return moves + (" 반짝반짝" if entry.get("lucky") is True else "") + (" 메가" if mega_evolved(entry) else "")


def _price(data, cost: dict) -> list[str]:
    tms, names = cost["tms"], data.move_names or {}
    parts = [f"{what} {tms[key]:g}" for key, what in (("fast", "노말"), ("charged", "스페셜")) if tms[key]]
    parts += [f"대단한 기술머신({names.get(move, move)})" for move in tms["elite"]]
    parts += [f"배우는지 모름({names.get(move, move)})" for move in tms["unknown"]]
    parts += [f"{names.get(move, move)}는 로켓단 이벤트 때만 바꿀 수 있음" for move in tms["event"]]
    candy = f"{cost['candy']}" + (f"({cost['missing_candy']} 모자람)" if cost["missing_candy"] else "")
    return [f"{cost['stardust']:,}", candy + (f" + XL {cost['xl']}" if cost["xl"] else ""), ", ".join(parts) or "-"]


def format_report(data, found: list[dict], when: dict | None = None) -> list[str]:
    """Markdown tables an assistant can put in its answer. `when`: the dates of the calendar's bosses."""
    dated = lambda boss: boss_name(boss) + (f" [{when[boss]}]" if boss in (when or {}) else "")
    lines = []
    for item in found:
        lines += [f"## {item['title']}", ""]
        if "error" in item:
            lines += [f"비교하지 못함: {item['error']}", ""]
            continue
        pick, rows = item["pick"], [item["pick"], *item["rivals"]]
        target = pick["target"]
        names = data.move_names or {}
        fast, charged = growth._move_ids(target)
        lines += [f"목표: {target['species']} Lv{_level(target):g}, "
                  + "/".join(names.get(move, move) for move in [fast, *charged]), "",
                  "| 개체 | 지금 | 별의모래 | 강화 사탕 | 기술머신(평균) | 늘어난 피해 합 | 지금 파티에 드는 보스 | 판정 |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for row in rows:
            used = ", ".join(map(boss_name, row["used_now"])) or "없음"
            cells = [growth._label(row["entry"]), _now(data, row["entry"]), *_price(data, row["cost"]),
                     f"{row['gain']:+.1f}%p", used, "**고른 개체**" if row is pick else row["verdict"]]
            lines.append("| " + " | ".join(cells) + " |")
        changed = [boss for boss in pick["bosses"] if any(abs(row["bosses"][boss]) >= 0.1 for row in rows)]
        lines.append("")
        for boss in changed:
            lines.append(f"- {dated(boss)}: " + ", ".join(
                f"{growth._label(row['entry']).split(' (Lv')[0]} {row['bosses'][boss]:+.1f}" for row in rows))
        if not changed:
            lines.append("- 어느 개체를 키워도 이 보스들의 파티 피해가 바뀌지 않습니다.")
        for key, what in (("beaten", "IV와 비용이 모두 고른 개체보다 낫지 않아 계산하지 않음"),
                          ("skipped", "수가 많아 계산하지 않음(--limit)")):
            if item[key]:
                lines.append(f"- {what}: " + ", ".join(growth._label(row["entry"]) for row in item[key]))
        for key, what in (("incomplete", "IV나 레벨이 없어 비교하지 못함"), ("other_form", "모습이 달라 뺌")):
            if item[key]:
                lines.append(f"- {what}: " + ", ".join(map(growth._label, item[key])))
        better = [growth._label(row["entry"]) for row in item["rivals"] if row["verdict"] == BETTER]
        trade = [growth._label(row["entry"]) for row in item["rivals"] if row["verdict"] == TRADE]
        lines += ["", {"change": f"**다시 고르세요:** {', '.join(better)} 쪽이 더 낫습니다.",
                       "ask": f"**사용자에게 함께 보여 주세요:** {', '.join(trade)}. 더 세지만 비싸거나, 약하지만 비용에 비해 낫습니다.",
                       "keep": "**그대로 둬도 됩니다:** 더 나은 같은 종이 없습니다."}[item["verdict"]], ""]
    if any("error" not in item for item in found):
        lines.append("혼자, 10초 뒤 재입장, 메가진화해 본 개체 포함. 목표가 여럿이면 앞 목표를 이룬 박스와 남은 사탕으로 계산하며 "
                     "실전에서 확인하지 않았습니다. 진화 사탕과 두 번째 스페셜 기술 해금 비용은 넣지 않았습니다.")
    return lines


def current_bosses(data_dir, data) -> list[tuple]:
    """The five-star, mega and shadow five-star bosses open now, as BOSSES lists them."""
    from .battle import boss_calendar
    listing = boss_calendar.listing_now(data_dir, data)
    return [(b["species"], b["tier"], b["form"], b["temp"], bool(b["shadow"])) for b in listing.get("raids") or []
            if b["status"] == "ok" and b["tier"] not in ("1", "3")]


def calendar_bosses(data_dir, data, days: int = AHEAD_DAYS, now: datetime | None = None) -> tuple[dict, list[str]]:
    """The five-star, mega and shadow raid bosses of the saved event calendar that are on now or start within
    `days`, with their dates ({boss: "12/30~1/5"}), and the raid events whose bosses cannot be calculated.
    A goal for a boss still to come gains nothing at the bosses open now (메가대여르, 2026-12-23)."""
    from .battle import boss_calendar
    try:
        saved = events.current(data_dir)
    except (OSError, ValueError, KeyError):
        saved = None
    now, found, unknown = now or datetime.now(), {}, []
    if saved is None or days <= 0:
        return found, unknown
    english = events.english_names(data)
    span = lambda event: "~".join(f"{t.month}/{t.day}" for t in dict.fromkeys(
        t.replace(hour=0, minute=0, second=0, microsecond=0) for t in (event["start"], event["end"])))
    for event in sorted((e for e in saved["events"] if e["start"] and e["end"]), key=lambda e: e["start"]):
        if event["type"] not in RAID_EVENTS or event["end"] <= now or event["start"] > now + timedelta(days=days):
            continue
        listed = (event["extra"].get("raidbattles") or {}).get("bosses") or []
        names = [str(item["name"]) for item in listed if isinstance(item, dict) and item.get("name")]
        known = 0
        for boss in events.raid_bosses(event, data, english):
            if not boss["mapped"]:
                continue
            missing = {**boss, "event": event["name"], "start": None, "end": None}
            raid_boss = boss_calendar._calendar_raid(data, missing, 0)
            if raid_boss is None:
                continue
            known += 1
            if raid_boss["tier"] not in ("1", "3"):
                key = tuple(raid_boss[part] for part in ("species", "tier", "form", "temp", "shadow"))
                found.setdefault(key, span(event))
        if known < max(1, len(names)):
            unknown.append(f"{event['name']} ({span(event)})")
    return found, unknown
