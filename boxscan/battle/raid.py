"""Normal raid recommendation (spec v1.2 sections 7 and 8.1).

The goal is the strongest party for a solo raid: one that defeats the boss beats one that does not,
among those that defeat it the faster clear wins, and among those that do not the most damage before
the time limit ends or (without re-entry) everyone faints wins. The engine is a deterministic event
simulation:

- Damage: floor(0.5 * power * attack / defense * STAB * weather * type) + 1, values from the game
  master. Attack and defense are (base + IV) * CPM for my Pokémon and (base + 15) * tier CPM for
  the boss; boss HP comes from the tier table below.
- My Pokémon start at full HP with 0 energy, use the fast attack until the chosen charged attack is
  affordable, then use it. Damage lands at the move's damage window. Energy comes from my fast
  attacks and from damage taken (0.5 per HP). A fainted Pokémon's pending hit is lost. The next one
  enters after the swap time.
- Dodging (on by default, the way people play solo): every boss fast attack hits; every boss charged
  attack is dodged, so it deals the game's dodged share (1 - dodgeDamageReductionPercent) and my next
  action waits dodgeDurationMs. Without dodging every attack hits in full.
- The boss uses a move, then waits enemyAttackInterval + 0.5 s (the midpoint of the 1.5–2.5 s
  spread). It uses its charged attack on every second chance once it has the energy (about 50 %).
  It gains energy from its moves and from damage taken.
- Boss movesets that are not chosen are all simulated and reported as an even average with the
  lowest and highest result. That is a scenario average, not the game's real probabilities.

Party search: every eligible Pokémon picks the charged attack that does better in a solo run (by the
same ranking); the strongest candidates (by damage per second) are kept, every party of up to six
from them is estimated from the solo runs (damage up to the boss's HP and the time to get there), and
the best few are simulated in full. The search is exhaustive over
the kept candidates, not over every possible action, and the result says so.

Mega evolution (optional): box Pokémon that can mega evolve or reverse into a primal form are also
tried in that form (its stats and types, and the "+" move the game master gives that mega). Mode
"evolved" uses only individuals that have mega evolved before (the app assumes they can do it again
at any time; no energy or cooldown is tracked), mode "all" every one that can. A party holds
at most one of them, like the game's one active mega. While it is on the field its own attacks get
the game master's mega boost (same type x1.3, other types x1.1; primal Groudon, Kyogre and mega
Rayquaza boost their listed types). Alone in a raid my other Pokémon wait on the bench, so they do
not get the boost.
"""
import hashlib
import heapq
import json
import marshal
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from ..gamedata import level as level_rules
from ..gamedata.forms import display_name
from ..gamedata.reference import Reference
from ..gamedata.species import TEMP_NAMES, evolved_kinds, mega_evolved
from .common import (DODGE_MODES, DODGE_MS_DEFAULT, DODGE_REDUCTION_DEFAULT, TYPE_NAMES,  # noqa: F401
                     WEATHER_NAMES, Move, RaidError, damage, dodge_settings, find_move, rank, step, types_of)

ENGINE_VERSION = "raid-sim/5"
PARTY_SIZE = 6
CANDIDATE_LIMIT = 12  # best by each measure (damage per second, total damage)
SHORTLIST_LIMIT = 18  # at most this many are combined (18 choose 6 = 18,564 parties)
MEGA_CANDIDATE_LIMIT = 4
FULL_SIM_PARTIES = 8
ATTACKER_HIT, BOSS_HIT, ATTACKER_MOVE, BOSS_MOVE, CALM = range(5)  # what happens in a battle (simulate)
# "1~2마리 반복": one or two strong Pokémon go in, the last one flees before it can faint, is healed and
# rejoins. Fleeing is not possible in the last seconds of a raid (community reports, about 15 s).
LOOP_SIZES = (1, 2)
FLEE_LOCK_MS = 15_000
LOOP_REJOIN_DEFAULT_S = 10
PARTY_STYLES = ("party", "loop")
BOSS_EXTRA_DELAY_MS = 500

# Raid tiers. HP and CPM as listed on Bulbapedia's "Raid Battle (GO)" page (checked 2026-11-16);
# the 22,500 HP tier as listed by GamePress. Time limits are the app's scenario defaults, not
# confirmed game data, and can be changed per request.
RULESET = {
    "version": "raid-ruleset/2026-11-16",
    "tiers": {
        "1": {"name": "1성", "hp": 600, "cpm": 0.5974, "time_limit": 180},
        "3": {"name": "3성", "hp": 3600, "cpm": 0.73, "time_limit": 180},
        "mega": {"name": "메가", "hp": 9000, "cpm": 0.79, "time_limit": 300},
        "5": {"name": "5성 (전설)", "hp": 15000, "cpm": 0.79, "time_limit": 300},
        "mega_legendary": {"name": "메가 전설·원시회귀", "hp": 22500, "cpm": 0.79, "time_limit": 300},
    },
    "sources": [
        "https://bulbapedia.bulbagarden.net/wiki/Raid_Battle_(GO)",
        "https://gamepress.gg/pokemongo/q-a/raid-boss-cp-multiplier",
    ],
}


@dataclass
class Fighter:
    key: str
    name: str
    attack: float
    defense: float
    hp: int
    types: list[str]
    fast: Move
    charged: list[Move]
    info: dict = field(default_factory=dict)


def boss(reference: Reference, species: str, tier: str, form: str | None = None,
         temp: str | None = None) -> dict:
    """Boss stats and its possible movesets for a tier."""
    if tier not in RULESET["tiers"]:
        raise RaidError("레이드 등급을 다시 선택하세요.")
    options = level_rules._stat_options(reference, species, temp, form)
    if not options:
        raise RaidError("기준 데이터에서 보스를 찾지 못했습니다. 종·모습·메가진화를 확인하세요.")
    stats = options[0]
    rule = RULESET["tiers"][tier]
    pokemon_id = stats.pokemon_id
    learnset = (reference.learnsets or {}).get(f"{pokemon_id}|{form or 'Normal'}") \
        or (reference.learnsets or {}).get(f"{pokemon_id}|Normal") or {}
    fast = [m for m in (find_move(reference, i) for i in learnset.get("fast", [])) if m]
    charged = [m for m in (find_move(reference, i) for i in learnset.get("charged", [])) if m]
    if not fast or not charged:
        raise RaidError("보스의 기술 데이터를 찾지 못했습니다.")
    return {
        "species": species, "form": form, "form_name": display_name(pokemon_id, form), "temp": temp,
        "tier": tier, "tier_name": rule["name"], "hp": rule["hp"],
        "attack": (stats.attack + 15) * rule["cpm"], "defense": (stats.defense + 15) * rule["cpm"],
        "types": types_of(reference, pokemon_id, form, temp), "fast": fast, "charged": charged,
    }


def temp_name(species: str, temp: str) -> str:
    """The game's name of the mega / primal form: 메가리자몽X, 원시그란돈."""
    if temp == "PRIMAL":
        return f"원시{species}"
    return f"메가{species}" + temp.removeprefix("MEGA").removeprefix("_")


def mega_preview(reference: Reference | None, entry: dict) -> list[dict]:
    """What this box entry becomes when it mega evolves (or reverts): for each mega / primal form, its CP
    and max HP at the entry's level and IV, its types, and the moves it fights with (its own moves plus
    the mega-only "+" move), with each move's type and whether the mega's types boost it (자속).
    Empty when the species has no mega, the entry is shadow, or its level or IV is not known."""
    species, iv = entry.get("species"), entry.get("iv")
    lvl = (entry.get("level") or {}).get("value")
    if reference is None or not species or not iv or lvl is None or entry.get("shadow") is True:
        return []
    pokemon_id = reference.korean_names.get(species.strip())
    kinds = (reference.temp_stats or {}).get(pokemon_id) or {}
    cpm = reference.cpm.get(float(lvl))
    if not kinds or cpm is None:
        return []
    moves = entry.get("moves") or {}
    own = [("노말어택", moves.get("fast"))] + [("스페셜어택", m) for m in moves.get("charged") or []]
    forms = []
    for kind, stats in kinds.items():
        types = types_of(reference, pokemon_id, None, kind)
        listed = []
        for role, item in own:
            move = find_move(reference, (item or {}).get("move_id"))
            if move:
                listed.append({"role": role, "name": item.get("name") or move.name,
                               "type": TYPE_NAMES.get(move.type, move.type),
                               "power": move.power, "stab": move.type in types})
        plus = ((reference.mega_moves or {}).get(pokemon_id) or {}).get(kind)
        if plus and entry.get("mega_move_off") is not True:
            move = find_move(reference, plus["move_id"])
            listed.append({"role": "메가진화 추가", "name": plus.get("name") or plus["move_id"],
                           "type": TYPE_NAMES.get(move.type, move.type) if move else None,
                           "power": plus.get("power"), "stab": bool(move and move.type in types)})
        forms.append({"kind": kind, "name": temp_name(species, kind), "cp": level_rules.cp(stats, iv, cpm),
                      "max_hp": level_rules.hp(stats, iv, cpm), "types": [TYPE_NAMES.get(t, t) for t in types],
                      "moves": listed})
    return forms


def attacker(reference: Reference, entry: dict, temp: str | None = None) -> tuple[Fighter | None, str | None]:
    """A box entry as a fighter, or the reason it cannot be used. With temp, the same Pokémon mega
    evolved (or in primal reversion)."""
    species, iv, lvl = entry.get("species"), entry.get("iv"), (entry.get("level") or {}).get("value")
    if not species or not reference.forms(species):
        return None, "종을 기준 데이터에서 찾지 못함"
    if not iv:
        return None, "IV 없음"
    if lvl is None:
        return None, "레벨이 하나로 정해지지 않음"
    form = entry.get("form") or "Normal"
    options = level_rules._stat_options(reference, species, temp, None if temp else form)
    if not options:
        return None, "메가진화 종족값을 찾지 못함" if temp else "모습의 종족값을 찾지 못함"
    stats = options[0]
    moves = entry.get("moves") or {}
    fast = find_move(reference, (moves.get("fast") or {}).get("move_id"))
    charged = [m for m in (find_move(reference, (c or {}).get("move_id")) for c in moves.get("charged") or []) if m]
    if fast is None:
        return None, "노말어택을 기술 사전과 연결하지 못함"
    if not charged:
        return None, "스페셜어택을 기술 사전과 연결하지 못함"
    cpm = reference.cpm.get(float(lvl))
    if cpm is None:
        return None, "레벨의 CP 배율이 없음"
    shadow = entry.get("shadow") is True
    if temp and shadow:
        return None, "그림자 포켓몬은 메가진화할 수 없음"
    # The box keeps the regular form's max HP; a mega's HP comes from its own stamina.
    hp = (None if temp else entry.get("max_hp")) or max(10, math.floor((stats.stamina + iv["stamina"]) * cpm))
    # Fused or other forms show their own name (블랙큐레무), like the box does.
    # A fused form has its own name (블랙큐레무); other forms are shown after the species.
    form_name = entry.get("form_name") if form != "Normal" else None
    marks = "".join(mark for key, mark in (("shiny", "*"), ("lucky", "♣"), ("background", "◆"))
                    if entry.get(key) is True)
    name = temp_name(species, temp) + marks if temp else (
        # 블랙큐레무 already names the species; 어택폼 or 방패왕의 모습 alone would hide it (테오키스 (어택폼)).
        form_name + marks if form_name and species in form_name else
        f"{species}{marks} ({form_name})" if form_name else species + marks)
    attack, defense = (stats.attack + iv["attack"]) * cpm, (stats.defense + iv["defense"]) * cpm
    if shadow:  # shadow bonus from the game's battle settings: more attack, less defense
        attack *= reference.battle.get("shadowPokemonAttackBonusMultiplier", 1.2)
        defense *= reference.battle.get("shadowPokemonDefenseBonusMultiplier", 0.8333333)
        name += " (그림자)"
    types = types_of(reference, stats.pokemon_id, None if temp else form, temp)
    info = {"code": entry.get("code"), "revision": entry.get("revision"), "level": lvl, "iv": iv, "shadow": shadow,
            "mega": None, "dex": stats.pokemon_id, "form": None if temp or form == "Normal" else form,
            "shiny": entry.get("shiny") is True}
    if temp:
        boosts = reference.temp_boosts or {}
        boosted = (boosts.get("types") or {}).get(str(stats.pokemon_id)) or types
        plus, confirmed = mega_plus_move(reference, entry, stats.pokemon_id, temp)
        if plus:
            charged = [*charged, plus]
        info["mega"] = {"kind": temp, "name": TEMP_NAMES.get(temp, temp), "boost_types": boosted,
                        "same_type": boosts.get("same_type", 1.0), "different_type": boosts.get("different_type", 1.0),
                        "plus_move": plus.name if plus else None, "plus_confirmed": confirmed,
                        "evolved": temp in evolved_kinds(
                            entry, list((reference.temp_stats or {}).get(stats.pokemon_id, {}))),
                        "level": entry.get("mega_level")}
    return Fighter(entry["id"], name, attack, defense, int(hp), types, fast, charged, info), None


def mega_plus_move(reference: Reference, entry: dict, pokemon_id: int, temp: str) -> tuple[Move | None, bool]:
    """The mega's "+" charged attack and whether a scan confirmed it. A mega that gets one in the game
    master is assumed to have it unless the user turned it off; a "+" move read while mega evolved
    confirms it. Its multiplier follows the saved mega level (game master values); without one the
    lowest level that unlocks it is assumed."""
    data = (reference.mega_moves or {}).get(pokemon_id, {}).get(temp) or {}
    if not data.get("move_id") or entry.get("mega_move_off") is True:
        return None, False
    move = find_move(reference, data["move_id"])
    if move is None:
        return None, False
    confirmed = (entry.get("mega_move") or {}).get("move_id") == data["move_id"]
    levels = (reference.temp_boosts or {}).get("special_move") or [1.0]
    level = entry.get("mega_level")
    index = level if isinstance(level, int) and 1 <= level < len(levels) else min(1, len(levels) - 1)
    move.name, move.bonus = data.get("name") or move.name, levels[index]
    return move, confirmed


def mega_bonus(fighter: Fighter, move: Move) -> float:
    """The attack multiplier while this fighter is the active mega (1.0 for others)."""
    mega = fighter.info.get("mega")
    boost = 1.0
    if mega:
        boost = mega["same_type"] if move.type in mega["boost_types"] else mega["different_type"]
    return boost * move.bonus


def simulate(reference: Reference, party: list[tuple[Fighter, int]], foe: dict, boss_fast: Move,
             boss_charged: Move, time_limit_s: float, weather: str = "", rejoin_delay_s: float | None = None,
             trainers: int = 1, dodge: bool = False, flee: bool = False) -> dict:
    """Run one battle. party = [(fighter, index of the charged attack to use)], in order.

    With trainers > 1 the others are assumed to deal as much as I do at the same moments, so the boss
    loses HP that many times faster; only my share is counted as my damage. With dodge, every boss
    charged attack is dodged: only the dodged share lands and my next action waits the dodge time.
    With flee (and a rejoin delay), the last Pokémon still standing flees once one more boss attack could
    knock it out, unless less than FLEE_LOCK_MS is left; the party is healed and rejoins after the delay."""
    weather_types = (reference.weather or {}).get(weather, []) if weather else []
    settings = reference.battle
    limit = int(time_limit_s * 1000)
    max_energy = settings["maximumEnergy"]
    swap = settings["swapDurationMs"]
    boss_delay = int(settings["enemyAttackInterval"] * 1000) + BOSS_EXTRA_DELAY_MS
    shadow = foe.get("shadow")
    dodged_share, dodge_ms, _ = dodge_settings(reference)
    dodge_wait = 0  # ms my next action is held back by a dodge

    def tables(attack_scale: float, defense_scale: float):
        defense, attack = foe["defense"] * defense_scale, foe["attack"] * attack_scale
        return ([damage(reference, f.fast, f.attack, defense, f.types, foe["types"], weather_types,
                        mega_bonus(f, f.fast)) for f, _ in party],
                [damage(reference, f.charged[c], f.attack, defense, f.types, foe["types"], weather_types,
                        mega_bonus(f, f.charged[c])) for f, c in party],
                [(damage(reference, boss_fast, attack, f.defense, foe["types"], f.types, weather_types),
                  damage(reference, boss_charged, attack, f.defense, foe["types"], f.types, weather_types))
                 for f, _ in party])

    # A shadow raid boss turns enraged (more attack and defense) once its HP falls to the threshold,
    # and calms again only in the scenario where the user uses Purified Gems.
    normal = tables(1.0, 1.0)
    angry = tables(shadow["attack"], shadow["defense"]) if shadow else normal
    enraged, enraged_ms, calmed_ms = False, None, None
    stats = [{"damage": 0, "time_ms": 0, "faints": 0, "charged_uses": 0} for _ in party]
    boss_hp, boss_energy, boss_charge_turn = foe["hp"], 0, False
    current, hp, energy, entered = 0, party[0][0].hp, 0, 0
    alive_hp = [f.hp for f, _ in party]
    rejoins, flees, generation = 0, 0, 0
    # A recommendation runs thousands of battles, and a phone's Python is slow, so the inside of this loop is
    # written for speed: what is asked at every hit has a name of its own, and the kinds of events are numbers.
    # At the same moment a hit counts before a move; otherwise what was set off first goes first.
    push, pop, ceil = heapq.heappush, heapq.heappop, math.ceil
    boss_gain, my_gain = settings["bossEnergyRegenerationPerHealthLost"], settings["energyDeltaPerHealthLost"]
    boss_cost = -boss_charged.energy
    table, member = normal, stats[0]
    fast, charge = party[0][0].fast, party[0][0].charged[party[0][1]]
    events: list = [(0, 1, 0, ATTACKER_MOVE, 0), (boss_delay, 1, 1, BOSS_MOVE, 0)]
    order = 2
    end_time, defeated, active = limit, False, True
    while events:
        time, _, _, kind, data = pop(events)
        if time >= limit or boss_hp <= 0:
            break
        if kind == ATTACKER_MOVE:
            if data != generation:
                continue
            if dodge_wait:
                push(events, (time + dodge_wait, 1, order, ATTACKER_MOVE, generation))
                order += 1
                dodge_wait = 0
                continue
            if energy >= -charge.energy:
                move, hit = charge, (generation, 1, 0)
                energy += move.energy
                member["charged_uses"] += 1
            else:
                move, hit = fast, (generation, 0, fast.energy)
            push(events, (time + move.damage_ms, 0, order, ATTACKER_HIT, hit))
            push(events, (time + move.duration_ms, 1, order + 1, ATTACKER_MOVE, generation))
            order += 2
        elif kind == ATTACKER_HIT:
            hit_generation, which, gained = data
            if hit_generation != generation:
                continue
            total = table[which][current] * trainers
            if total > boss_hp:
                total = boss_hp
            dealt = total / trainers
            boss_hp -= total
            member["damage"] += dealt
            energy += gained
            if energy > max_energy:
                energy = max_energy
            boss_energy += ceil(dealt * boss_gain)
            if boss_energy > max_energy:
                boss_energy = max_energy
            if boss_hp <= 0:
                defeated, end_time = True, time
            elif shadow and enraged_ms is None and boss_hp <= shadow["enrage_at"] * foe["hp"]:
                enraged_ms, table = time, angry
                if shadow.get("calm_after_ms") is not None:
                    push(events, (time + shadow["calm_after_ms"], 1, order, CALM, 0))
                    order += 1
        elif kind == CALM:
            calmed_ms, table = time, normal
        elif kind == BOSS_MOVE:
            move, use_charged = boss_fast, False
            if boss_energy >= boss_cost:
                if boss_charge_turn:
                    move, use_charged = boss_charged, True
                    boss_energy -= boss_cost
                boss_charge_turn = not boss_charge_turn
            push(events, (time + move.damage_ms, 0, order, BOSS_HIT, use_charged))
            push(events, (time + move.duration_ms + boss_delay, 1, order + 1, BOSS_MOVE, 0))
            order += 2
        else:  # a hit of the boss
            if not data:
                boss_energy += boss_fast.energy
                if boss_energy > max_energy:
                    boss_energy = max_energy
            if time < entered:
                continue  # nobody on the field during a swap or a re-entry
            dealt = table[2][current][data]
            if data and dodge:
                dealt = max(1, math.floor(dealt * dodged_share))
                dodge_wait += dodge_ms
            hp -= dealt
            energy += ceil(dealt * my_gain)
            if energy > max_energy:
                energy = max_energy
            following = None  # who fights next; None: back to the first one, all healed
            if hp > 0:
                if not flee or rejoin_delay_s is None or limit - time <= FLEE_LOCK_MS:
                    continue
                fast_hit, charged_hit = table[2][current]
                if dodge:
                    charged_hit = max(1, math.floor(charged_hit * dodged_share))
                if hp > max(fast_hit, charged_hit) or any(left > 0 for left in alive_hp[current + 1:]):
                    continue
                flees += 1
            else:
                member["faints"] += 1
                alive_hp[current] = 0
                following = next((i for i in range(current + 1, len(party)) if alive_hp[i] > 0), None)
                if following is None and rejoin_delay_s is not None:
                    rejoins += 1
            member["time_ms"] += time - entered
            if following is not None:
                start = time + swap
            elif rejoin_delay_s is not None:
                alive_hp = [f.hp for f, _ in party]
                following, start = 0, time + int(rejoin_delay_s * 1000)
            else:  # nobody left, and no way back: all that can still happen is that the boss calms down
                active, end_time = False, time
                calmed_ms = next((at for at, _, _, kind, _ in events if kind == CALM and at < limit), calmed_ms)
                break
            generation += 1
            current, hp, energy, entered, dodge_wait = following, party[following][0].hp, 0, start, 0
            member, fast, charge = stats[current], party[current][0].fast, party[current][0].charged[party[current][1]]
            push(events, (start, 1, order, ATTACKER_MOVE, generation))
            order += 1
    if active:
        stats[current]["time_ms"] += min(end_time, limit) - entered
    for s in stats:
        s["damage"] = round(s["damage"])
    total = sum(s["damage"] for s in stats)
    return {"damage": total, "defeated": defeated, "end_ms": min(end_time, limit),
            "faints": sum(s["faints"] for s in stats), "rejoins": rejoins + flees, "flees": flees, "members": stats,
            "enraged_ms": enraged_ms, "calmed_ms": calmed_ms}


def _scenarios(foe: dict, boss_fast: str | None, boss_charged: str | None) -> list[tuple[Move, Move]]:
    fast = [m for m in foe["fast"] if not boss_fast or m.move_id == boss_fast]
    charged = [m for m in foe["charged"] if not boss_charged or m.move_id == boss_charged]
    if not fast or not charged:
        raise RaidError("선택한 보스 기술이 보스의 기술 목록에 없습니다.")
    return [(f, c) for f in fast for c in charged]


def _run_rank(runs: list[dict]) -> tuple:
    return rank([(r["defeated"], r["damage"], r["end_ms"]) for r in runs])


def _estimate(members: list[tuple[int, int]], limit_ms: int, swap_ms: int, rejoin_ms: int | None,
              target: float) -> tuple[bool, float, float]:
    """(defeated, damage, end ms) of a party, estimated from solo runs (damage, alive ms, at least 1) per member in
    order. target is my share of the boss's HP; damage stops there."""
    remaining, total, elapsed = limit_ms, 0.0, 0.0
    if rejoin_ms is not None:
        # The rounds in which everybody fights to the end and the boss still stands differ in nothing: all at once.
        # Only whole numbers are added up here, so it comes to the same as one round after the other.
        whole, length = 0, swap_ms * (len(members) - 1)
        for dealt, alive in members:
            whole += dealt
            length += alive
        if whole and length <= limit_ms:
            rounds = min(int(target // whole), (limit_ms - length) // (length + rejoin_ms) + 1)
            if rounds * whole >= target:
                rounds -= 1
            if rounds > 0:
                total, elapsed = float(rounds * whole), float(rounds * (length + rejoin_ms))
                remaining -= rounds * (length + rejoin_ms)
    while remaining > 0:
        for dealt, alive in members:
            if remaining <= 0:
                return False, total, limit_ms
            span = alive if alive < remaining else remaining
            gained = dealt * span / alive
            if dealt > 0 and total + gained >= target:
                return True, target, elapsed + (target - total) * alive / dealt
            total += gained
            if span < alive:
                return False, total, limit_ms
            elapsed += span + swap_ms
            remaining -= span + swap_ms
        if rejoin_ms is None:
            break
        elapsed += rejoin_ms - swap_ms
        remaining -= rejoin_ms - swap_ms
    return False, total, min(elapsed, limit_ms)


def _best_parties(considered: list[dict], sizes: list[int], limit_ms: int, swap_ms: int, rejoin_ms: int | None,
                  target: float) -> tuple[int, list[list[int]]]:
    """(how many parties there are, the best FULL_SIM_PARTIES of them), a party as positions in considered, its best
    damage per second first. One Pokémon joins once, and one mega at a time. The best are those that rank() puts
    first by what _estimate says for every scenario; among equals the earlier one in the list of combinations.

    There are ten thousands of parties, and estimating each took most of a recommendation's time. So they are walked
    through member by member in the order they fight, and where even the most that can still come would not be among
    the best, the walk turns back. What it leaves out could not have changed the answer."""
    order = sorted(range(len(considered)), key=lambda i: considered[i]["dps"], reverse=True)
    keys = [c["fighter"].key for c in considered]
    megas = [bool(c["fighter"].info.get("mega")) for c in considered]
    solos = [[(dealt, max(alive, 1)) for dealt, alive in c["solo"]] for c in considered]
    scenarios = range(len(solos[0]))
    # rest[at]: for each scenario the most damage per ms, the shortest stay and the most damage among order[at:].
    rest = [[(0.0, limit_ms, 0)] * len(scenarios)]
    for i in reversed(order):
        rest.append([(max(rate, dealt / alive), min(stay, alive), max(whole, dealt))
                     for (rate, stay, whole), (dealt, alive) in zip(rest[-1], solos[i])])
    rest.reverse()
    best: list = []  # a heap: the worst of the best first, as (score, minus its place in the list, party)

    def hopeless(at, left, first, states):
        """Whether no party that begins like this, with `left` more members out of order[at:], can be among the best.
        Its first member is order[first], so nobody in it is better than the best of order[first:]."""
        if len(best) < FULL_SIM_PARTIES:
            return False
        cleared, damage, ends = 0, 0.0, 0.0
        for (total, elapsed), (rate, stay, whole), (top, _, _) in zip(states, rest[at], rest[first]):
            remaining = max(0, limit_ms - elapsed)
            now = min(remaining, left * stay)  # those who join now fight for so long at least
            soon = now * rate
            most = remaining * rate  # they last until the time runs out
            again = 0 if rejoin_ms is None else remaining - left * (stay + swap_ms) + swap_ms - rejoin_ms
            if again > 0:  # or all faint, and the party rejoins: first the members it has now, who did `total`
                most = max(most, soon + (again * top if again * top <= total else
                                         total + max((again - total / top) * rate, (again - elapsed) * top)))
            if total + most < target - 1:
                damage += total + most
                continue
            cleared += 1
            missing = target - total
            if missing <= 0:
                ends += elapsed
                continue
            # Either the boss falls before the party has to rejoin, if those who join now can do that much.
            end = elapsed + missing / rate if rate and missing <= left * whole + 1 else limit_ms
            if rejoin_ms is not None and top:
                # Or later. At the best rate of all and without a pause it would take target / top. Every time that all
                # have fainted, this much more is gone: by the weaker ones, by the swaps and by the way back in.
                lost = elapsed - total / top + left * (stay * (1 - rate / top) + swap_ms) + rejoin_ms - swap_ms
                times = max(1, int((target - 1) / (total + left * whole or 1)))
                end = min(end, target / top + times * lost)
            ends += end
        (most_cleared, most_damage, soonest), _, _ = best[0]
        if cleared != most_cleared:
            return cleared < most_cleared
        # 1 of damage or 1 ms is far more than what rounding can do.
        return damage + 1 < most_damage or cleared == len(scenarios) and ends - 1 > -soonest

    def walk(start, left, team, used, mega, states):
        step()  # all of these can take seconds: whoever is to go first must not wait for the last one
        first = order.index(team[0]) if team else None
        before = [[solos[n][s] for n in team] for s in scenarios] if left == 1 else []
        for at in range(start, len(order) - left + 1):
            if hopeless(at, left, at if first is None else first, states):
                return  # and those after this one are no better
            i = order[at]
            if keys[i] in used or mega and megas[i]:
                continue
            joined = team + [i]
            if left == 1:
                score = rank([_estimate([*others, own], limit_ms, swap_ms, rejoin_ms, target)
                              for others, own in zip(before, solos[i])])
                item = score, (-len(joined), *[-n for n in sorted(joined)]), joined
                if len(best) < FULL_SIM_PARTIES:
                    heapq.heappush(best, item)
                elif item > best[0]:
                    heapq.heapreplace(best, item)
                continue
            after = []
            for (total, elapsed), (dealt, alive) in zip(states, solos[i]):
                remaining = limit_ms - elapsed
                if total < target and remaining > 0:
                    gained = dealt * min(alive, remaining) / alive
                    if dealt > 0 and total + gained >= target:
                        total, elapsed = target, elapsed + (target - total) * alive / dealt
                    else:
                        total, elapsed = total + gained, elapsed + alive + swap_ms
                after.append((total, elapsed))
            walk(at + 1, left - 1, joined, used | {keys[i]}, mega or megas[i], after)

    for size in sizes:
        walk(0, size, [], frozenset(), False, [(0.0, 0)] * len(scenarios))
    plain = {key for key, is_mega in zip(keys, megas) if not is_mega}
    parties = sum(math.comb(len(plain), size)
                  + sum(math.comb(len(plain - {key}), size - 1) for key, is_mega in zip(keys, megas) if is_mega)
                  for size in sizes)
    return parties, [team for _, _, team in sorted(best, reverse=True)]


# Simulation results kept in memory and reused (2026-12-08: one 3-star boss against a box of 910 took 44 s;
# 30 s of it simulated each Pokémon alone, the same simulations again in each of the five runs a
# recommendation makes: dodge and tank, the mega modes, the loop). A result depends only on the numbers
# a battle uses: the game data's battle settings, type chart and weather, the boss, its movesets, the time
# limit, the weather, the trainers, dodging, and each party member's stats, types and moves (never its
# name or box id). So a box edit simulates only the Pokémon that changed, and parties that are the same as
# before come back at once. Kept for this process only, the newest MEMO_SIZE, as marshal's bytes: whoever asks gets a
# copy of its own, and copy.deepcopy took most of the time when nothing had to fight again.
MEMO_SIZE = 200_000
_memo: OrderedDict[str, bytes] = OrderedDict()
_memo_lock = threading.Lock()


def _remembered(key: str, calculate):
    step()
    with _memo_lock:
        if key in _memo:
            _memo.move_to_end(key)
            return marshal.loads(_memo[key])
    value = calculate()
    with _memo_lock:
        _memo[key] = marshal.dumps(value)
        while len(_memo) > MEMO_SIZE:
            _memo.popitem(last=False)
    return value


def clear_memo() -> None:
    with _memo_lock:
        _memo.clear()


def _fighter_key(fighter: Fighter) -> str:
    """What a battle uses of a fighter: stats, types, moves and its mega boost."""
    mega = fighter.info.get("mega") or {}
    return repr((fighter.attack, fighter.defense, fighter.hp, fighter.types, fighter.fast, fighter.charged,
                 mega.get("boost_types"), mega.get("same_type"), mega.get("different_type")))


def _battle_key(reference: Reference, foe: dict, scenarios, limit_s: float, weather: str, trainers: int,
                dodge: bool) -> str:
    """Everything else a simulation depends on, as one digest."""
    data = json.dumps([ENGINE_VERSION, reference.version, reference.battle, reference.type_chart, reference.weather,
                       repr(foe), repr(scenarios), limit_s, weather, trainers, dodge], sort_keys=True, default=repr)
    return hashlib.sha256(data.encode()).hexdigest()


def _recommend(reference: Reference, entries: list[dict], species: str, tier: str, form: str | None = None,
              temp: str | None = None, weather: str = "", time_limit_s: float | None = None,
              rejoin_delay_s: float | None = None, boss_fast: str | None = None,
              boss_charged: str | None = None, mega: str = "off",
              shadow: dict | None = None, compare_shadow: bool = True, trainers: int = 1,
              dodge: bool = True, style: str = "party") -> dict:
    """style "party": six Pokémon, and with a rejoin delay the same six again once all have fainted.
    style "loop": one or two Pokémon; the last one flees before it can faint and they rejoin healed."""
    if style not in PARTY_STYLES:
        raise RaidError("파티 방식을 다시 선택하세요.")
    loop = style == "loop"
    if mega != "off" and not reference.temp_boosts:
        raise RaidError("기준 데이터에 메가진화 보너스가 없습니다. `python -m boxscan reference rebuild`를 실행하세요.")
    if weather not in WEATHER_NAMES:
        raise RaidError("날씨를 다시 선택하세요.")
    foe = boss(reference, species, tier, form, temp)
    if shadow is not None:
        foe["shadow"] = _shadow_settings(shadow, tier, temp)
    limit_s = time_limit_s or RULESET["tiers"][tier]["time_limit"]
    if not 30 <= limit_s <= 600:
        raise RaidError("제한 시간은 30~600초 사이로 입력하세요.")
    if not isinstance(trainers, int) or isinstance(trainers, bool) or not 1 <= trainers <= 20:
        raise RaidError("함께하는 트레이너는 1~20명으로 입력하세요.")
    if rejoin_delay_s is not None and not 0 <= rejoin_delay_s <= 120:
        raise RaidError("재입장 지연은 0~120초 사이로 입력하세요.")
    if loop and rejoin_delay_s is None:
        rejoin_delay_s = LOOP_REJOIN_DEFAULT_S
    scenarios = _scenarios(foe, boss_fast, boss_charged)
    battle = _battle_key(reference, foe, scenarios, limit_s, weather, trainers, dodge)

    def candidate(fighter):
        options = _remembered(f"solo|{battle}|{_fighter_key(fighter)}", lambda: solo_options(fighter))
        best = options[0]
        dps = sum(d / t for d, t in best["solo"]) / len(best["solo"]) * 1000
        return {"fighter": fighter, "choice": best["index"], "solo": best["solo"], "dps": dps, "options": options}

    def solo_options(fighter):
        options = []
        for index, _ in enumerate(fighter.charged):
            runs = [simulate(reference, [(fighter, index)], foe, f, c, limit_s, weather, trainers=trainers,
                             dodge=dodge) for f, c in scenarios]
            solo = [(r["damage"], max(r["members"][0]["time_ms"], 1)) for r in runs]
            cleared = [r["end_ms"] for r in runs if r["defeated"]]
            options.append({"rank": _run_rank(runs), "index": index, "solo": solo,
                            "damage": sum(d for d, _ in solo) / len(solo),
                            "clear_s": sum(cleared) / len(cleared) / 1000 if len(cleared) == len(runs) else None})
        options.sort(key=lambda option: option["rank"], reverse=True)
        return options

    excluded, candidates, megas = [], [], []
    for entry in entries:
        fighter, reason = attacker(reference, entry)
        if fighter is None:
            excluded.append({"code": entry.get("code"), "name": entry.get("species") or "종 미확인", "reason": reason})
            continue
        candidates.append(candidate(fighter))
        if mega in ("all", "evolved"):
            pokemon_id = reference.korean_names.get(entry["species"].strip())
            kinds = list((reference.temp_stats or {}).get(pokemon_id, {}))
            # With "evolved", only the forms this one has evolved into (메가뮤츠X but not Y, say).
            for kind in kinds if mega == "all" else evolved_kinds(entry, kinds):
                form_fighter, _ = attacker(reference, entry, kind)
                if form_fighter is not None:
                    megas.append(candidate(form_fighter))
    if not candidates:
        return _report(reference, foe, limit_s, weather, rejoin_delay_s, scenarios, [], [], excluded,
                       {"candidates": 0, "considered": 0, "combinations": 0, "approximate": False,
                        "mega_candidates": 0}, mega=mega, style=style)

    candidates.sort(key=lambda c: c["dps"], reverse=True)
    megas.sort(key=lambda c: c["dps"], reverse=True)
    considered = _shortlist(candidates) + _shortlist(megas, MEGA_CANDIDATE_LIMIT, MEGA_CANDIDATE_LIMIT)
    distinct = len({c["fighter"].key for c in considered})
    sizes = [n for n in LOOP_SIZES if n <= distinct] if loop else [min(PARTY_SIZE, distinct)]
    swap = reference.battle["swapDurationMs"]
    rejoin_ms = None if rejoin_delay_s is None else int(rejoin_delay_s * 1000)

    target = foe["hp"] / trainers  # my share of the boss's HP

    def pick():
        return _best_parties(considered, sizes, int(limit_s * 1000), swap, rejoin_ms, target)

    # The same shortlist (same numbers, the same Pokémon appearing twice as itself and its mega) gives the
    # same parties: after a box edit that does not reach the shortlist they come back at once.
    owners, first = [], {}
    for i, c in enumerate(considered):
        owners.append(first.setdefault(c["fighter"].key, i))
    shortlist = "|".join(f"{_fighter_key(c['fighter'])}#{c['choice']}" for c in considered)
    combinations, picked = _remembered(f"pick|{battle}|{rejoin_ms}|{loop}|{sizes}|{owners}|{shortlist}", pick)

    def play(team):
        party = [(c["fighter"], c["choice"]) for c in team]
        key = (f"party|{battle}|{rejoin_delay_s}|{loop}|"
               + "|".join(f"{_fighter_key(f)}#{choice}" for f, choice in party))
        return _remembered(key, lambda: [simulate(reference, party, foe, f, ch, limit_s, weather, rejoin_delay_s,
                                                  trainers, dodge, loop) for f, ch in scenarios])

    best = None
    teams = [[considered[i] for i in team] for team in picked]
    if loop:  # with two, the first one faints and the second flees: try both orders
        teams += [team[::-1] for team in teams if len(team) == 2]
    for team in teams:
        runs = play(team)
        score = _run_rank(runs)
        if best is None or score > best[0]:
            best = (score, team, runs)
    _, team, runs = best
    stronger = _stronger_twins(team, candidates)
    if [c["fighter"].key for c in stronger] != [c["fighter"].key for c in team]:
        team, runs = stronger, play(stronger)
    search = {"candidates": len(candidates), "considered": len(considered), "combinations": combinations,
              "fully_simulated": len(teams), "mega_candidates": len(megas),
              "approximate": len(candidates) > len(considered) - len([c for c in considered if c in megas])
              or len(megas) > MEGA_CANDIDATE_LIMIT}
    report = _report(reference, foe, limit_s, weather, rejoin_delay_s, scenarios, team, runs, excluded, search,
                     shortfall=not loop and len(candidates) < PARTY_SIZE, mega=mega, dodge=dodge, style=style)
    report["trainers"] = trainers
    if trainers > 1:
        report["assumptions"].insert(0, f"함께하는 트레이너 {trainers}명: 다른 트레이너도 나와 같은 피해를 같은 때 준다고 보고 "
                                     "보스 HP가 그만큼 빨리 줄어듭니다. 결과의 피해는 내 몫입니다.")
    if foe.get("shadow") and runs:
        settings = foe["shadow"]
        enraged = [r["enraged_ms"] for r in runs if r["enraged_ms"] is not None]
        report["shadow"] = {**settings, "enraged_runs": len(enraged), "runs": len(runs),
                            "enraged_s": round(sum(enraged) / len(enraged) / 1000, 1) if enraged else None}
        if compare_shadow:
            # The same party when the boss is calmed right away (or, if the user chose calming, never).
            other = {**settings, "calm_after_ms": 0 if settings.get("calm_after_ms") is None else None}
            other_foe = {**foe, "shadow": other}
            other_runs = [simulate(reference, [(c["fighter"], c["choice"]) for c in team], other_foe, f, ch, limit_s,
                                   weather, rejoin_delay_s, trainers, dodge, loop) for f, ch in scenarios]
            cleared = [r["end_ms"] / 1000 for r in other_runs if r["defeated"]]
            report["shadow"]["comparison"] = {
                "calm_after_s": None if other["calm_after_ms"] is None else other["calm_after_ms"] / 1000,
                "damage": round(sum(r["damage"] for r in other_runs) / len(other_runs), 1),
                "clear_s": round(sum(cleared) / len(cleared), 1) if len(cleared) == len(other_runs) else None}
    return report


MEGA_MODES = ("off", "evolved", "all")


def recommend(reference: Reference, entries: list[dict], species: str, tier: str, *args,
              dodge: str | bool = "auto", mega: str = "off", include_mega: bool | None = None,
              compare_mega: bool = True, style: str = "party", compare_loop: bool = True, **kwargs) -> dict:
    """The solo raid recommendation with the dodge choice, and how mega evolution would change it.

    mega: "off" (no mega), "evolved" (one individual that has mega evolved before may join as its mega)
    or "all" (any individual that can). include_mega=True is the older name for "all". With
    compare_mega the other modes are calculated too and reported in mega_comparison.
    style: "party" (six) or "loop" (one or two going in and out, see _recommend). With compare_loop a
    party recommendation also reports the loop in loop_comparison (megas that have evolved before allowed)."""
    if include_mega and mega == "off":
        mega = "all"
    if mega not in MEGA_MODES:
        raise RaidError("메가진화 방식을 다시 선택하세요.")
    if style not in PARTY_STYLES:
        raise RaidError("파티 방식을 다시 선택하세요.")
    report = _recommend_dodge(reference, entries, species, tier, *args, dodge=dodge, mega=mega, style=style, **kwargs)
    report["mega_mode"] = mega
    if not report["result"]:
        return report
    if compare_mega and reference.temp_boosts:
        report["mega_comparison"] = _mega_comparison(reference, entries, species, tier, args, kwargs, mega,
                                                     report if style == "party" else None, report["dodge"])
    if style == "loop":
        report["loop_comparison"] = _brief(report)
    elif compare_loop:
        loop_mega = "evolved" if reference.temp_boosts else "off"
        loop = _recommend(reference, entries, species, tier, *args,
                          **{**kwargs, "mega": loop_mega, "dodge": report["dodge"], "compare_shadow": False,
                             "style": "loop"})
        report["loop_comparison"] = _brief(loop)
    return report


def _mega_member(report: dict) -> dict | None:
    return next((m for m in report["party"] if m.get("mega")), None)


def _mega_pool(reference: Reference, entries: list[dict]) -> list[dict]:
    """Box entries that can join as a mega (usable in at least one mega / primal form)."""
    pool = []
    for entry in entries:
        kinds = (reference.temp_stats or {}).get(reference.korean_names.get((entry.get("species") or "").strip()), {})
        if any(attacker(reference, entry, kind)[0] is not None for kind in kinds):
            pool.append(entry)
    return pool


def _brief(report: dict | None) -> dict | None:
    """One recommendation in a few fields: its result, its mega member and the party in order."""
    if report is None or not report["result"]:
        return None
    r, member = report["result"], _mega_member(report)
    info = (member or {}).get("mega") or {}
    return {"member": member["name"] if member else None, "code": (member or {}).get("code"),
            "evolved": info.get("evolved"),
            "level": info.get("level"), "plus_move": info.get("plus_move"),
            "plus_confirmed": info.get("plus_confirmed"), "damage": r["damage"]["avg"],
            "clear_s": (r.get("clear_s") or {}).get("avg"), "defeated_scenarios": r["defeated_scenarios"],
            "style": report.get("style", "party"), "rejoin_delay_s": report.get("rejoin_delay_s"),
            "faints": r["faints"]["avg"], "flees": (r.get("flees") or {}).get("avg", 0),
            "rejoins": r["rejoins"]["avg"],
            "party": [m["name"] for m in report["party"]],
            # Enough of each member to show the party itself (with and without a mega side by side).
            "members": [{"order": m.get("order"), "name": m["name"], "code": m.get("code"), "dex": m.get("dex"),
                         "form": m.get("form"), "shiny": m.get("shiny"), "temp": (m.get("mega") or {}).get("kind"),
                         "level": m.get("level"), "iv": m.get("iv"), "fast": m.get("fast"), "charged": m.get("charged")}
                        for m in report["party"]]}


def _mega_comparison(reference, entries, species, tier, args, kwargs, mode, chosen, dodge) -> dict:
    """The recommendation in every mega mode, with the same dodge choice. Runs that cannot differ are
    reused: when the best party with any mega uses one that has mega evolved before (or none), it is
    also the best with mega-evolved individuals only, and with no mega member it is the plain party.
    chosen is the six-Pokémon report already calculated in mode, or None (a loop was asked for)."""
    pool = _mega_pool(reference, entries)
    def kinds(entry):
        return list((reference.temp_stats or {}).get(
            reference.korean_names.get((entry.get("species") or "").strip()), {}))
    counts = {"all": len(pool), "evolved": sum(1 for entry in pool if evolved_kinds(entry, kinds(entry)))}
    outcomes = {} if chosen is None else {mode: chosen}

    def run(mega):
        return _recommend(reference, entries, species, tier, *args,
                          **{**kwargs, "mega": mega, "dodge": dodge, "compare_shadow": False, "style": "party"})

    if counts["all"]:
        if "all" not in outcomes:
            same = mode == "evolved" and counts["all"] == counts["evolved"] and "evolved" in outcomes
            outcomes["all"] = outcomes["evolved"] if same else run("all")
        member = _mega_member(outcomes["all"])
        if "evolved" not in outcomes:
            outcomes["evolved"] = (outcomes["all"] if member is None or member["mega"]["evolved"]
                                   else run("evolved") if counts["evolved"] else None)
        if "off" not in outcomes:
            outcomes["off"] = outcomes["all"] if member is None else run("off")
    elif "off" not in outcomes:  # no mega in the box: every mode gives the same party
        outcomes["off"] = chosen if chosen is not None else run("off")

    return {"mode": mode, "candidates": counts, "options": {m: _brief(outcomes.get(m)) for m in MEGA_MODES}}


def _recommend_dodge(reference: Reference, entries: list[dict], species: str, tier: str, *args,
                     dodge: str | bool = "auto", **kwargs) -> dict:
    """dodge: "dodge" (boss charged attacks dodged), "tank" (every attack taken), or "auto": both are
    calculated and tanking is recommended only when it does better before time runs out (more boss
    movesets cleared, or more damage where the boss survives). When both clear, dodging stays the
    recommendation and the time tanking would save is reported."""
    mode = {True: "dodge", False: "tank"}.get(dodge, dodge) if isinstance(dodge, bool) else dodge
    if mode not in DODGE_MODES:
        raise RaidError("회피 방식을 다시 선택하세요.")
    if mode != "auto":
        report = _recommend(reference, entries, species, tier, *args, dodge=mode == "dodge", **kwargs)
        report["dodge_mode"] = mode
        return report
    dodging = _recommend(reference, entries, species, tier, *args, dodge=True, **kwargs)
    if not dodging["result"]:
        dodging["dodge_mode"] = "auto"
        return dodging
    tanking = _recommend(reference, entries, species, tier, *args, dodge=False, **kwargs)

    def outcome(report):
        return _run_rank([{"defeated": s["defeated"], "damage": s["damage"], "end_ms": s["battle_s"] * 1000}
                          for s in report["by_scenario"]])

    tank_better = outcome(tanking)[:2] > outcome(dodging)[:2]  # clears or damage, not just a faster clear
    chosen, other = (tanking, dodging) if tank_better else (dodging, tanking)
    r = other["result"]
    chosen["dodge_mode"] = "auto"
    chosen["dodge_comparison"] = {
        "chosen": "tank" if tank_better else "dodge",
        "other": {"mode": "dodge" if tank_better else "tank", "damage": r["damage"], "clear_s": r["clear_s"],
                  "defeated_scenarios": r["defeated_scenarios"], "party": [m["name"] for m in other["party"]]},
    }
    return chosen


# Shadow raid enrage, community estimates (the official help gives no numbers): enraged around 60 %
# HP left, Attack about x1.81, Defense about x3. They are inputs, shown in every result.
SHADOW_DEFAULTS = {"enrage_at": 0.6, "attack": 1.81, "defense": 3.0}
SHADOW_SOURCES = ["https://scopelyexplore.helpshift.com/hc/en/5-pokemon-go/faq/1187-what-are-shadow-raids/?hl=en",
                  "https://bulbapedia.bulbagarden.net/wiki/Shadow_Raid"]


def _shadow_settings(raw: dict, tier: str, temp: str | None) -> dict:
    if tier not in ("1", "3", "5"):
        raise RaidError("그림자 레이드는 1성·3성·5성만 계산합니다.")
    if temp:
        raise RaidError("그림자 레이드 보스는 메가진화하지 않습니다.")

    def number(key, low, high, label):
        value = raw.get(key, SHADOW_DEFAULTS.get(key))
        if value is None:
            return None
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise RaidError(f"{label}을(를) 숫자로 입력하세요.") from None
        if not low <= value <= high:
            raise RaidError(f"{label}은(는) {low:g}~{high:g} 사이로 입력하세요.")
        return value

    calm = raw.get("calm_after_s")
    calm = number("calm_after_s", 0, 600, "진정 시점") if calm not in (None, "") else None
    return {"enrage_at": number("enrage_at", 0.05, 0.95, "격앙 시점(남은 HP 비율)"),
            "attack": number("attack", 1, 5, "격앙 공격 배율"),
            "defense": number("defense", 1, 6, "격앙 방어 배율"),
            "calm_after_ms": None if calm is None else int(calm * 1000)}


def _stronger_twins(team: list[dict], pool: list[dict]) -> list[dict]:
    """The party with each member swapped for a stronger twin from the box, if there is one: the same species,
    form and shadow state, the same moves in use, and at least as much attack, defense and HP (more of one).
    The search tells near-equal parties apart by an estimate, so a seat that barely fights could keep the
    weaker twin (괴력몬 02 instead of the stronger 04 at 그림자 디아루가, 2026-12-16). Megas stay as they are."""
    used = {c["fighter"].key for c in team}
    swapped = []
    for member in team:
        fighter, best = member["fighter"], member
        if not fighter.info.get("mega"):
            kind = (fighter.info.get("dex"), fighter.info.get("form"), fighter.info.get("shadow"), fighter.fast.move_id)
            move = fighter.charged[member["choice"]].move_id
            for other in pool:
                twin, top = other["fighter"], best["fighter"]
                if twin.key in used or twin.info.get("mega") or kind != (
                        twin.info.get("dex"), twin.info.get("form"), twin.info.get("shadow"), twin.fast.move_id):
                    continue
                index = next((i for i, m in enumerate(twin.charged) if m.move_id == move), None)
                mine, theirs = (top.attack, top.defense, top.hp), (twin.attack, twin.defense, twin.hp)
                if index is not None and theirs != mine and all(t >= m for t, m in zip(theirs, mine)):
                    best = {**other, "choice": index}
        if best is not member:
            used.discard(fighter.key)
            used.add(best["fighter"].key)
        swapped.append(best)
    return swapped


def _shortlist(candidates: list[dict], per_measure: int | None = None, limit: int | None = None) -> list[dict]:
    """The candidates worth combining: the best by damage per second and the best by total damage
    before fainting (a bulky Pokémon can outlast a faster one), without duplicates."""
    per_measure = per_measure or CANDIDATE_LIMIT
    limit = limit or SHORTLIST_LIMIT
    total = lambda c: sum(d for d, _ in c["solo"])
    picked = []
    for candidate in (sorted(candidates, key=lambda c: c["dps"], reverse=True)[:per_measure]
                      + sorted(candidates, key=total, reverse=True)[:per_measure]):
        if candidate not in picked:
            picked.append(candidate)
    return picked[:limit]


def compare_weather(reference: Reference, entries: list[dict], species: str, tier: str, **options) -> list[dict]:
    """The same request in every weather, strongest first, with the party each weather picks."""
    rows = []
    for place, (weather, name) in enumerate(WEATHER_NAMES.items(), 1):
        step(place, len(WEATHER_NAMES))
        result = recommend(reference, entries, species, tier,
                           **{**options, "weather": weather, "compare_mega": False, "compare_loop": False,
                              "compare_shadow": False})
        if result["result"]:
            r = result["result"]
            rows.append({"weather": weather, "name": name, "damage": r["damage"], "clear_s": r["clear_s"],
                         "defeated_scenarios": r["defeated_scenarios"],
                         "party": [member["name"] for member in result["party"]],
                         "_rank": _run_rank([{"defeated": s["defeated"], "damage": s["damage"],
                                              "end_ms": s["battle_s"] * 1000} for s in result["by_scenario"]])})
    rows.sort(key=lambda row: row["_rank"], reverse=True)
    for row in rows:
        del row["_rank"]
    return rows


def _theoretical_dps(reference: Reference, fighter: Fighter, choice: int, foe: dict, weather: str) -> float:
    """Damage per second of one fast/charged cycle against the boss, ignoring the boss's attacks."""
    weather_types = (reference.weather or {}).get(weather, []) if weather else []
    fast, charged = fighter.fast, fighter.charged[choice]
    fast_damage = damage(reference, fast, fighter.attack, foe["defense"], fighter.types, foe["types"], weather_types,
                         mega_bonus(fighter, fast))
    charged_damage = damage(reference, charged, fighter.attack, foe["defense"], fighter.types, foe["types"],
                            weather_types, mega_bonus(fighter, charged))
    count = math.ceil(-charged.energy / max(fast.energy, 1))
    return (count * fast_damage + charged_damage) / ((count * fast.duration_ms + charged.duration_ms) / 1000)


def _summary(values: list[float]) -> dict:
    return {"avg": round(sum(values) / len(values), 1), "min": round(min(values), 1), "max": round(max(values), 1)}


def _dodge_note(reference: Reference, dodge: bool) -> str:
    if not dodge:
        return "회피하지 않습니다. 보스의 노말어택과 스페셜어택을 모두 맞습니다."
    share, wait, known = dodge_settings(reference)
    return (f"보스 노말어택은 모두 맞고, 스페셜어택은 모두 피합니다. 피하면 피해의 {share * 100:g}%만 받고, "
            f"피하는 동안 {wait / 1000:g}초 공격하지 못합니다"
            + ("(게임 전투 설정 값)." if known else
               "(게임 전투 설정의 일반 값. `python -m boxscan reference rebuild`를 실행하면 받은 기준 데이터에서 읽습니다).")
            + " 피할 타이밍을 기다리느라 실제로는 더 잃을 수 있습니다.")


def _boss_moves(foe: dict) -> dict:
    """The moves the boss can use (unknown until the battle starts), for display."""
    return {slot: [{"name": m.name, "type": TYPE_NAMES.get(m.type, m.type)} for m in foe[slot]]
            for slot in ("fast", "charged")}


def _charged_note(fighter: Fighter, options: list[dict]) -> str | None:
    if len(options) < 2:
        return None
    best, other = options[0], options[1]
    name = fighter.charged[other["index"]].name
    if best["clear_s"] is not None and other["clear_s"] is not None:
        return f"{name}보다 혼자 싸울 때 {other['clear_s'] - best['clear_s']:.1f}초 빨리 쓰러뜨려 선택"
    if best["clear_s"] is not None:
        return f"{name}로는 혼자 쓰러뜨리지 못하는 보스 기술이 있어 선택"
    return f"{name}보다 혼자 싸울 때 평균 피해가 {best['damage'] - other['damage']:.0f} 많아 선택"


def _report(reference, foe, limit_s, weather, rejoin_delay_s, scenarios, team, runs, excluded, search,
            shortfall=False, mega="off", dodge=True, style="party") -> dict:
    shadow = foe.get("shadow")
    shadow_notes = [] if not shadow else [
        f"그림자 레이드: 보스 HP가 {shadow['enrage_at'] * 100:.0f}% 남으면 격앙해 "
        f"공격 ×{shadow['attack']:g}, 방어 ×{shadow['defense']:g}가 됩니다. "
        "공식 안내에는 수치가 없어 커뮤니티 추정값을 기본으로 쓰며, 화면에서 바꿀 수 있습니다.",
        "격앙 시점은 내 피해만으로 계산합니다. 다른 트레이너가 함께 때리면 더 빨리 격앙합니다.",
        ("정화 크리스탈로 진정하지 않는 경우입니다." if shadow.get("calm_after_ms") is None
         else f"격앙 {shadow['calm_after_ms'] / 1000:g}초 뒤 정화 크리스탈로 진정한다고 보고 계산했습니다(사용자가 정한 값)."),
        "격앙 중 HP 회복과 그림자 보스 자체의 공격 보정은 넣지 않았습니다.",
    ]
    party = []
    for position, candidate in enumerate(team):
        fighter, choice = candidate["fighter"], candidate["choice"]
        member_runs = [r["members"][position] for r in runs]
        note = _charged_note(fighter, candidate["options"])
        party.append({
            "order": position + 1, "id": fighter.key, **fighter.info, "name": fighter.name,
            "types": [TYPE_NAMES.get(t, t) for t in fighter.types],
            "fast": fighter.fast.name, "charged": fighter.charged[choice].name,
            "charged_type": TYPE_NAMES.get(fighter.charged[choice].type), "charged_note": note,
            "damage": _summary([m["damage"] for m in member_runs]),
            "alive_s": _summary([m["time_ms"] / 1000 for m in member_runs]),
            "theoretical_dps": round(_theoretical_dps(reference, fighter, choice, foe, weather), 1),
        })
        if fighter.info.get("mega"):
            info = fighter.info["mega"]
            party[-1]["mega"] = info | {"boost_types": [TYPE_NAMES.get(t, t) for t in info["boost_types"]]}
    result = None
    if runs:
        cleared = [r["end_ms"] / 1000 for r in runs if r["defeated"]]
        result = {
            "damage": _summary([r["damage"] for r in runs]),
            "boss_hp": foe["hp"],
            "defeated_scenarios": len(cleared),
            # Clear time over the boss movesets where the party defeats the boss.
            "clear_s": _summary(cleared) if cleared else None,
            "battle_s": _summary([r["end_ms"] / 1000 for r in runs]),
            "faints": _summary([r["faints"] for r in runs]),
            "rejoins": _summary([r["rejoins"] for r in runs]),
            "flees": _summary([r.get("flees", 0) for r in runs]),
            "dps": _summary([r["damage"] / max(r["end_ms"] / 1000, 1) for r in runs]),
        }
    return {
        "engine": ENGINE_VERSION, "ruleset": RULESET["version"], "reference": reference.version,
        "boss": {k: foe[k] for k in ("species", "form", "form_name", "temp", "tier", "tier_name", "hp")}
        | {"shadow": bool(shadow)}
        | {"dex": reference.korean_names.get(foe["species"])}
        | {"types": [TYPE_NAMES.get(t, t) for t in foe["types"]],
           "attack": round(foe["attack"], 1), "defense": round(foe["defense"], 1), "moves": _boss_moves(foe)},
        "weather": weather, "weather_name": WEATHER_NAMES[weather],
        "time_limit_s": limit_s, "rejoin_delay_s": rejoin_delay_s, "dodge": dodge, "style": style,
        "scenarios": [{"fast": f.name, "charged": c.name} for f, c in scenarios],
        "by_scenario": [{"fast": f.name, "charged": c.name, "damage": r["damage"], "defeated": r["defeated"],
                         "battle_s": r["end_ms"] / 1000} for (f, c), r in zip(scenarios, runs)],
        "party": party, "result": result, "excluded": excluded, "search": search,
        "shortfall": (f"추천에 쓸 수 있는 개체가 {len(team)}마리라 6마리를 채우지 못했습니다." if shortfall else None),
        "assumptions": [
            "혼자 하는 레이드 기준 순위: 보스를 쓰러뜨리는 파티가 먼저이고, 쓰러뜨리는 파티끼리는 처치 시간이 짧은 순, "
            "못 쓰러뜨리면 준 피해가 큰 순입니다. 보스 기술은 들어가기 전에 모르므로 가능한 조합을 모두 계산해 비교합니다.",
            "전원 체력 가득·에너지 0으로 시작합니다.",
            _dodge_note(reference, dodge),
            "스페셜어택은 에너지가 모이면 바로 씁니다. 두 스페셜어택 중 한 가지만 계속 씁니다.",
            "보스는 기술 사이에 평균 2초를 쉬고, 스페셜어택은 쓸 수 있을 때 약 절반만 씁니다(번갈아 사용으로 근사).",
            "보스 기술을 정하지 않으면 가능한 조합을 모두 계산해 같은 비중으로 평균합니다. 실제 확률이 아닙니다.",
            *(_loop_notes(rejoin_delay_s) if style == "loop" else [
                "재입장 없음: 6마리가 모두 기절하면 내 피해는 거기서 끝납니다." if rejoin_delay_s is None
                else f"재입장: 모두 기절하면 {rejoin_delay_s:g}초 뒤 같은 파티로 다시 들어갑니다(사용자가 정한 값)."]),
            "날씨 보너스는 내 기술과 보스 기술 모두에 같은 규칙(해당 타입 ×1.2)으로 적용합니다.",
            "박스에 그림자로 표시한 개체는 공격 ×1.2, 방어 ×0.833(게임 전투 설정 값)을 적용합니다. 표시하지 않은 개체는 일반 개체로 계산합니다.",
            *shadow_notes,
            *([_MEGA_MODE_NOTES[mega], *_MEGA_ASSUMPTIONS] if mega != "off" else [_MEGA_MODE_NOTES["off"]]),
            "친구·파티 파워·다른 트레이너의 메가 보너스는 넣지 않았습니다.",
            f"보스 HP·CP 배율은 {RULESET['version']} 표를 쓰고, 제한 시간 기본값은 앱이 정한 시나리오 값입니다.",
        ],
    }


def _loop_notes(rejoin_delay_s):
    return [
        "1~2마리 반복: 강한 포켓몬 1~2마리만 넣습니다. 두 마리면 앞의 개체는 기절할 때까지 싸우고, 마지막 개체는 보스 공격 "
        f"한 번에 쓰러질 수 있을 만큼 체력이 줄면 도망칩니다. 회복하고 {rejoin_delay_s:g}초 뒤 체력 가득으로 다시 들어갑니다"
        "(나가서 다시 싸우기까지 걸리는 시간, 사용자가 정한 값).",
        f"남은 시간이 {FLEE_LOCK_MS // 1000}초 이하면 도망치지 못한다는 커뮤니티 제보에 따라 그때는 끝까지 싸웁니다.",
        "회복 아이템(기력의조각·상처약) 수는 기절·도망 횟수로 어림하며 추천 순위에는 쓰지 않습니다.",
    ]


_MEGA_MODE_NOTES = {
    "off": "메가진화는 넣지 않았습니다. 메가진화를 넣었을 때 얼마나 달라지는지는 결과에 따로 비교합니다.",
    "evolved": "메가진화: 메가진화해 본 개체(메가 상태로 스캔했거나 메가 레벨이 있거나 직접 표시한 개체)만 그 모습으로도 후보에 넣습니다. "
               "한 번 메가진화한 개체는 언제든 다시 할 수 있다고 보고, 메가에너지·재사용 대기 시간은 따지지 않습니다.",
    "all": "메가진화: 메가진화·원시회귀할 수 있는 개체는 아직 메가진화해 보지 않았어도 그 모습으로 후보에 넣습니다. 메가에너지는 충분하다고 가정합니다.",
}
_MEGA_ASSUMPTIONS = [
    "메가진화 개체는 그 모습(종족값·타입)으로 계산하고 파티에는 최대 1마리만 넣습니다.",
    "메가진화한 개체가 싸우는 동안 그 개체의 공격은 같은 타입 ×1.3, 다른 타입 ×1.1입니다(게임 마스터 값). 원시그란돈·원시가이오가·메가레쿠쟈는 게임 마스터에 적힌 세 타입이 ×1.3입니다.",
    "혼자 싸우면 다른 내 포켓몬은 대기 중이라 메가 보너스를 받지 않습니다. 메가 개체 자신의 공격에도 보너스가 붙는다는 점은 커뮤니티 자료 기준입니다.",
    "메가 레벨이 달라도 메가 보너스(×1.3·×1.1)는 같습니다. 게임 데이터에 '+' 스페셜어택이 있는 메가는 그 기술을 쓸 수 있다고 보고 계산합니다"
    "(메가 상태로 스캔해 화면에서 확인하지 않았으면 가정으로 표시, 내 박스 수정에서 끌 수 있음). 위력 배율은 저장한 메가 레벨을 쓰고, "
    "메가 레벨이 없으면 쓸 수 있는 가장 낮은 레벨의 배율로 계산합니다.",
]
