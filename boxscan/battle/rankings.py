"""Type rankings from the game data, like the "best attackers by type" charts players share, with the
user's own box marked on each line. Three lists:

- raid attackers by move type: the ER of each Pokémon's best moveset against a boss weak to that type, in
  two lists: "raid_all" ("전체") counts movesets with at least one move of the type, as community charts
  (Dittobase) do (블랙큐레무 드래곤테일/프리즈볼트, 메가뮤츠 염동력/냉동빔); "raid" ("같은 타입만") only
  those with both moves of it (화이트큐레무 얼음엄니/콜드플레어);
- Max Battle attackers by Max move type: the damage of one Max Attack;
- Max Battle tanks by incoming attack type: how much damage of that type a Pokémon can take.

These are the app's own estimates with fixed assumptions, the same for everyone, so they rank species
rather than individuals: level 40, IV 15/15/15, a generic boss. Numbers differ from sites that assume
other things (dodging, a real boss, energy from damage taken); the order should be close. Growth
decisions still come from the simulators with the user's own box (docs/growth-analysis.md).

ER (effective rating) = (DPS³ × TDO)^¼, as players use it:
- damage per hit = floor(0.5 × power × attack / BOSS_DEFENSE × STAB × effectiveness × mega boost) + 1,
  effectiveness SUPER_EFFECTIVE for moves of the type, 1 for others;
- DPS of a cycle: fast attacks until the charged attack's energy, then the charged attack (or fast attacks
  only, when that is more);
- TDO = DPS × HP ÷ (BOSS_DPS_SCALE ÷ defense): the boss's damage per second falls with the attacker's
  defense (the GamePress model).
Shadow Pokémon (attack ×1.2, defense ×0.83) and megas (own attacks ×1.3 for their boosted types, ×1.1
for others) are listed separately. A mega with a "+" charged attack in the game data (메가샹델라
괴상한바람+) can use it on its mega line, at the lowest unlocking mega level's multiplier, as in the raid
engine. Moves only an Elite TM teaches are marked.

Max Battles: a Max Attack's power does not depend on the moves, only on its level (Lv1 250, G-Max 350), and
its type is the fast attack's (G-Max: its own move). So the attack ranking is attack × STAB × power. The
game data does not say which species have been released as Dynamax, so the Max lists hold only species
known to be Dynamax: the release list (releases.py) and current Max Battle bosses, or before the first
refresh those with a G-Max move in the game data. The user's box does not change what is ranked.
검왕 자시안, 방패왕 자마젠타 and 무한다이노 cannot Dynamax but fight in Max Battles
with their own Max move (거수참·거수탄 at a Max Attack's power, 다이맥스포 at a G-Max move's): they are listed
when released, without the 다이맥스 prefix.

Only what is out in the game is listed when the lists are saved (they come with the raid boss refresh):
species, regional and other forms and Shadow forms by PvPoke's released flags (availability.py), Megas
and Dynamax·Gigantamax by Bulbapedia's release dates (releases.py). Forms that share another form's stats
(화이트큐레무, 게노세크트 카세트) are listed with their own moves, and a fusion or form change adds the move it
gives (화이트큐레무 콜드플레어, 블랙큐레무 프리즈볼트, 검왕 자시안 거수참).
"""
import math
import threading

from . import raid
from ..gamedata.forms import display_name
from .max_battle import GMAX_POWER, MAX_ATTACK_POWER, attack_power
from ..gamedata.reference import Reference

# Lines kept per list, and shown: the screen can hide Shadow and Mega lines and still show SHOW lines.
LIMIT = 60
SHOW = 30
LEVEL = 40.0
IV = 15
BOSS_DEFENSE = 180.0
BOSS_DPS_SCALE = 900.0
SUPER_EFFECTIVE = 1.6
TYPES = ["NORMAL", "FIGHTING", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL", "FIRE", "WATER",
         "GRASS", "ELECTRIC", "PSYCHIC", "ICE", "DRAGON", "DARK", "FAIRY"]
KINDS = {"raid": "레이드 어태커", "max": "맥스배틀 어태커", "tank": "맥스배틀 탱커"}
# Raid attacker lists by moveset rule: "raid" both moves of the type, "raid_all" at least one of them.
RAID_LISTS = ("raid", "raid_all")

_cache: dict[tuple, dict] = {}
_cache_lock = threading.Lock()


def _forms(reference: Reference):
    """(pokemon_id, form, BaseStats, Korean species) for every form with stats and a Korean name, and
    the forms that share another form's stats (their own types or moves)."""
    korean = {}
    for name, pokemon_id in reference.korean_names.items():
        korean.setdefault(pokemon_id, name)
    shared: dict[int, list[tuple[str, str]]] = {}
    for key, same in list((reference.type_forms or {}).items()) + list((reference.move_forms or {}).items()):
        pokemon_id, form = key.split("|", 1)
        shared.setdefault(int(pokemon_id), []).append((form, same))
    for pokemon_id, forms in sorted(reference.stats.items()):
        if pokemon_id not in korean:
            continue
        seen = set()
        for stats in forms:
            form = stats.form or "Normal"
            if form in seen:
                continue
            seen.add(form)
            yield pokemon_id, form, stats, korean[pokemon_id]
        for form, same in shared.get(pokemon_id, []):
            stats = next((s for s in forms if (s.form or "Normal") == same), None)
            if stats is not None and form not in seen:
                seen.add(form)
                yield pokemon_id, form, stats, korean[pokemon_id]


def _learnset(reference: Reference, pokemon_id: int, form: str) -> dict[str, list[str]]:
    """The form's moves plus what a fusion or form change into it gives. A move that replaces an Elite TM
    move (큐레무's 얼어붙은세계 -> 콜드플레어) is marked elite too; one that comes with the change itself
    (네크로즈마 합체, 자시안 검왕의 모습 from 아이언헤드) is not."""
    learnset = {role: list(moves)
                for role, moves in ((reference.learnsets or {}).get(f"{pokemon_id}|{form}") or {}).items()
                if isinstance(moves, list)}
    if (reference.learnsets or {}).get(f"{pokemon_id}|{form}", {}).get("shadow"):
        learnset["shadow"] = True
    regular = (reference.learnsets or {}).get(f"{pokemon_id}|Normal") or {}
    elite = set(regular.get("elite_fast") or []) | set(regular.get("elite_charged") or [])
    for change in (reference.form_changes or {}).get(pokemon_id, []):
        if change.get("target") != form:
            continue
        from_elite = bool(change.get("existing_moves")) and set(change["existing_moves"]) <= elite
        for move_id in change.get("replacement_moves") or []:
            role = "fast" if move_id.endswith("_FAST") else "charged"
            if move_id in (learnset.get(role) or []) + (learnset.get("elite_" + role) or []):
                continue
            learnset.setdefault(("elite_" if from_elite else "") + role, []).append(move_id)
    return learnset


# 잠재파워 has a random type per Pokémon; the game data calls it Normal.
RANDOM_TYPE = {"HIDDEN_POWER_FAST"}


def _moves(reference: Reference, ids) -> list[raid.Move]:
    return [m for m in (raid.find_move(reference, move_id) for move_id in ids if move_id not in RANDOM_TYPE) if m]


def _label(species: str, pokemon_id: int, form: str, temp: str | None = None, shadow: bool = False) -> str:
    form_name = display_name(pokemon_id, form)
    name = raid.temp_name(species, temp) if temp else (
        form_name if form_name and species in form_name else f"{species} ({form_name})" if form_name else species)
    return ("그림자 " if shadow else "") + name


def _hit(reference: Reference, move: raid.Move, attack: float, types: list[str], target: str,
         boost: dict | None) -> int:
    stab = reference.battle.get("sameTypeAttackBonusMultiplier", 1.2) if move.type in types else 1.0
    effective = SUPER_EFFECTIVE if move.type == target else 1.0
    mega = 1.0
    if boost:
        mega = boost["same_type"] if move.type in boost["types"] else boost["different_type"]
    return math.floor(0.5 * move.power * attack / BOSS_DEFENSE * stab * effective * mega * move.bonus) + 1


def _dps(reference, fast, charged, attack, types, target, boost) -> float:
    fast_hit = _hit(reference, fast, attack, types, target, boost)
    only_fast = fast_hit / fast.duration_ms * 1000
    if not fast.energy or not charged.energy:
        return only_fast
    uses = abs(charged.energy) / fast.energy
    cycle = (uses * fast_hit + _hit(reference, charged, attack, types, target, boost)) / (
        (uses * fast.duration_ms + charged.duration_ms) / 1000)
    return max(cycle, only_fast)


def raid_attackers(reference: Reference, megas: set | None = None, available=None,
                   mixed: bool = False) -> dict[str, list[dict]]:
    """megas: the released (pokemon id, temp) pairs; None lists every mega form in the game data (or
    those `available` knows). available: an availability.Checker; None lists every form. mixed: count
    movesets with only one move of the type too (the "전체" list); otherwise both moves must be."""
    return raid_lists(reference, megas, available)[1 if mixed else 0]


def raid_lists(reference: Reference, megas: set | None = None,
               available=None) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """(both moves of the type, at least one move of the type), from one pass over the movesets. A move of
    another type hits the boss for neutral damage, as community charts assume."""
    cpm = reference.cpm[LEVEL]
    boosts = reference.temp_boosts or {}
    shadow_attack = reference.battle.get("shadowPokemonAttackBonusMultiplier", 1.2)
    shadow_defense = reference.battle.get("shadowPokemonDefenseBonusMultiplier", 0.8333333)
    pure: dict[str, list[dict]] = {t: [] for t in TYPES}
    every: dict[str, list[dict]] = {t: [] for t in TYPES}
    for pokemon_id, form, stats, species in _forms(reference):
        if available is not None and not available.released(pokemon_id, form):
            continue
        learnset = _learnset(reference, pokemon_id, form)
        fasts = [(m, m.move_id in learnset.get("elite_fast", [])) for m in _moves(
            reference, learnset.get("fast", []) + learnset.get("elite_fast", []))]
        chargeds = [(m, m.move_id in learnset.get("elite_charged", [])) for m in _moves(
            reference, learnset.get("charged", []) + learnset.get("elite_charged", []))]
        if not fasts or not chargeds:
            continue
        types = raid.types_of(reference, pokemon_id, form)
        variants = [(None, False, stats, types, None)]
        if learnset.get("shadow") and (available is None or available.released(pokemon_id, form, shadow=True)):
            variants.append((None, True, stats, types, None))
        if form == "Normal":
            for temp, temp_stats in ((reference.temp_stats or {}).get(pokemon_id) or {}).items():
                if megas is not None and (pokemon_id, temp) not in megas:
                    continue
                if megas is None and available is not None and not available.released(pokemon_id, temp=temp):
                    continue
                temp_types = raid.types_of(reference, pokemon_id, None, temp)
                boosted = (boosts.get("types") or {}).get(str(pokemon_id)) or temp_types
                variants.append((temp, False, temp_stats, temp_types,
                                 {"types": boosted, "same_type": boosts.get("same_type", 1.0),
                                  "different_type": boosts.get("different_type", 1.0)}))
        for temp, shadow, base, kinds, boost in variants:
            # A mega with a "+" charged attack in the game data gets it while mega evolved, as in the raid
            # engine (its lowest unlocking mega level's multiplier).
            plus = raid.mega_plus_move(reference, {}, pokemon_id, temp)[0] if temp else None
            options = chargeds + [(plus, False)] if plus else chargeds
            attack = (base.attack + IV) * cpm * (shadow_attack if shadow else 1.0)
            defense = (base.defense + IV) * cpm * (shadow_defense if shadow else 1.0)
            hp = math.floor((base.stamina + IV) * cpm)
            for target in TYPES:
                best: dict[str, dict | None] = {"pure": None, "every": None}
                for fast, fast_elite in fasts:
                    for charged, charged_elite in options:
                        if fast.type != target and charged.type != target:
                            continue
                        dps = _dps(reference, fast, charged, attack, kinds, target, boost)
                        tdo = dps * hp / (BOSS_DPS_SCALE / defense)
                        er = (dps ** 3 * tdo) ** 0.25
                        both = fast.type == target and charged.type == target
                        for rule in ("pure", "every") if both else ("every",):
                            if best[rule] is None or er > best[rule]["score"]:
                                best[rule] = {"score": er, "dps": dps, "tdo": tdo, "fast": fast, "charged": charged,
                                              "elite": [m.name for m, e in ((fast, fast_elite),
                                                                            (charged, charged_elite)) if e]}
                for rule, found in (("pure", pure), ("every", every)):
                    line = best[rule]
                    if line:
                        found[target].append({
                            "label": _label(species, pokemon_id, form, temp, shadow), "species": species,
                            "dex": pokemon_id, "form": None if form == "Normal" else form, "temp": temp,
                            "shadow": shadow, "types": [raid.TYPE_NAMES.get(t, t) for t in kinds],
                            "fast": line["fast"].name, "charged": line["charged"].name, "elite": line["elite"],
                            # a move of another type is named with its type on the screen
                            "fast_type": None if line["fast"].type == target else
                            raid.TYPE_NAMES.get(line["fast"].type, line["fast"].type),
                            "charged_type": None if line["charged"].type == target else
                            raid.TYPE_NAMES.get(line["charged"].type, line["charged"].type),
                            "score": round(line["score"], 1), "dps": round(line["dps"], 1),
                            "tdo": round(line["tdo"])})
    return pure, every


def known_dynamax(reference: Reference, extra: list[tuple[str, str | None, str]] = (),
                  released: dict | None = None) -> dict[tuple[int, str], set]:
    """{(pokemon_id, form): {"dynamax", "gigantamax"}} known to exist: the released lists
    (releases.released: {"dynamax": {(dex, form)}, "gigantamax": ...}, form "*" = every form) or, without
    them, G-Max moves in the game data; plus (species, form, state) of the current Max Battle lists."""
    known: dict[tuple[int, str], set] = {}
    for state, kind in (("dynamax", "dynamax"), ("gigantamax", "gigantamax")):
        for dex, form in (released or {}).get(kind, ()):
            shared = [key.split("|", 1)[1]
                      for key in list(reference.type_forms or {}) + list(reference.move_forms or {})
                      if key.startswith(f"{dex}|")]
            forms = [s.form or "Normal" for s in reference.stats.get(dex, [])] + shared if form == "*" else [form]
            for each in forms:
                known.setdefault((dex, each), set()).add(state)
    moves = reference.max_moves or {}
    # The game data has G-Max moves for Gigantamax forms not out yet (이올브, 다태우지네 on 2026-12-08):
    # with a release list, only the list says which are out.
    for key, move_id in ({} if released else reference.species_max_moves or {}).items():
        if (moves.get(move_id) or {}).get("kind") == "gmax":
            pokemon_id, form = key.split("|")
            known.setdefault((int(pokemon_id), "Normal" if form == "*" else form), set()).add("gigantamax")
    for species, form, state in extra:
        pokemon_id = reference.korean_names.get((species or "").strip())
        if pokemon_id is not None and state in ("dynamax", "gigantamax"):
            known.setdefault((pokemon_id, form or "Normal"), set()).add(state)
    return known


def _gmax_move(reference: Reference, pokemon_id: int, form: str) -> str | None:
    """The form's G-Max move; else the species' (the game data gives 스트린더's only to its 하이한·로우한
    forms, while the game and PvPoke treat 스트린더 as one)."""
    moves = reference.species_max_moves or {}
    found = moves.get(f"{pokemon_id}|{form}") or moves.get(f"{pokemon_id}|*")
    if found or form != "Normal":
        return found
    gmax = [move for key, move in sorted(moves.items()) if key.startswith(f"{pokemon_id}|")
            and ((reference.max_moves or {}).get(move) or {}).get("kind") == "gmax"]
    return gmax[0] if len(set(gmax)) == 1 else None


def _special_move(reference: Reference, pokemon_id: int, form: str) -> dict | None:
    """The Max move of a form that fights in Max Battles without Dynamaxing (검왕 자시안 거수참, 무한다이노
    다이맥스포): the game data gives it to that form only, and it is not a G-Max move."""
    move_id = (reference.species_max_moves or {}).get(f"{pokemon_id}|{form}")
    data = (reference.max_moves or {}).get(move_id or "")
    return data if data and data.get("kind") == "attack" else None


def max_lists(reference: Reference, known: dict[tuple[int, str], set], available=None) -> tuple[dict, dict]:
    cpm = reference.cpm[LEVEL]
    stab_rate = reference.battle.get("sameTypeAttackBonusMultiplier", 1.2)
    moves = reference.max_moves or {}
    attackers: dict[str, list[dict]] = {t: [] for t in TYPES}
    tanks: dict[str, list[dict]] = {t: [] for t in TYPES}
    for pokemon_id, form, stats, species in _forms(reference):
        special = _special_move(reference, pokemon_id, form)
        states = known.get((pokemon_id, form))
        if special and (states or (available is not None and available.released(pokemon_id, form))):
            states = {"dynamax"}  # the state a box records for them (they use Max moves); 무한다이노 무한다이맥스 is not out
        if not states or (available is not None and not available.released(pokemon_id, form)):
            continue
        learnset = _learnset(reference, pokemon_id, form)
        types = raid.types_of(reference, pokemon_id, form)
        attack = (stats.attack + IV) * cpm
        defense = (stats.defense + IV) * cpm
        hp = math.floor((stats.stamina + IV) * cpm)
        base = {"species": species, "dex": pokemon_id, "form": None if form == "Normal" else form, "temp": None,
                "shadow": False, "types": [raid.TYPE_NAMES.get(t, t) for t in types]}
        for state in sorted(states):
            gmax = state == "gigantamax"
            label = ("" if special else "거다이맥스 " if gmax else "다이맥스 ") + _label(species, pokemon_id, form)
            options = []
            if special:
                options.append((special["type"], special.get("name") or "전용 맥스 기술", None,
                                attack_power(special, False)[1]))
            elif gmax:
                move_id = _gmax_move(reference, pokemon_id, form)
                data = moves.get(move_id or "")
                if data:
                    options.append((data["type"], data.get("name") or "거다이맥스 기술", None, GMAX_POWER[1]))
            else:
                for fast in _moves(reference, learnset.get("fast", []) + learnset.get("elite_fast", [])):
                    data = moves.get((reference.max_move_by_type or {}).get(fast.type, "")) or {}
                    options.append((fast.type, data.get("name") or "맥스어택", fast.name, MAX_ATTACK_POWER[1]))
            best: dict[str, tuple] = {}
            for move_type, name, fast_name, power in options:
                stab = stab_rate if move_type in types else 1.0
                hit = 0.5 * power * attack / BOSS_DEFENSE * stab * SUPER_EFFECTIVE
                if move_type not in best or hit > best[move_type][0]:
                    best[move_type] = (hit, name, fast_name)
            for move_type, (hit, name, fast_name) in best.items():
                attackers[move_type].append({**base, "label": label, "state": state, "fast": fast_name, "charged": name,
                                             "elite": [], "score": round(hit), "special": bool(special)})
            for incoming in TYPES:
                effective = math.prod(reference.type_chart[incoming][t] for t in types)
                tanks[incoming].append({**base, "label": label, "state": state, "fast": None, "charged": None,
                                        "special": bool(special),
                                        "elite": [], "score": round(hp * defense / effective / 100, 1),
                                        "effective": round(effective, 3), "hp": hp, "defense": round(defense, 1)})
    return attackers, tanks


def compute(reference: Reference, known: dict[tuple[int, str], set], megas: set | None = None,
            available=None) -> dict:
    """All three lists, sorted and cut to LIMIT, cached per game data, known Dynamax set, released megas
    and released forms (availability.Checker)."""
    key = (reference.version, tuple(sorted((k, tuple(sorted(v))) for k, v in known.items())),
           None if megas is None else tuple(sorted(megas)), None if available is None else available.version)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    attackers, tanks = max_lists(reference, known, available)
    pure, every = raid_lists(reference, megas, available)
    lists = {"raid": pure, "raid_all": every, "max": attackers, "tank": tanks}
    result = {kind: {t: _top(items) for t, items in by_type.items()} for kind, by_type in lists.items()}
    with _cache_lock:
        _cache.clear()
        _cache[key] = result
    return result


def _top(items: list[dict]) -> list[dict]:
    """The best LIMIT, one line per Pokémon (its best variant of the same label)."""
    seen, top = set(), []
    for item in sorted(items, key=lambda i: i["score"], reverse=True):
        if item["label"] in seen:
            continue
        seen.add(item["label"])
        top.append(item)
        if len(top) == LIMIT:
            break
    return top


def _iv_sum(entry: dict) -> int:
    iv = entry.get("iv") or {}
    return sum(iv.get(k) or 0 for k in ("attack", "defense", "stamina"))


def with_box(lists: dict, entries: list[dict], reference: Reference | None = None) -> dict:
    """Each line with the box's matching individuals: same species and form; shadow lines only shadow ones;
    mega lines the individuals that can be that mega; Max lines only Dynamax (or Gigantamax) ones.
    With the game data, also "evolve": individuals of an earlier stage of the same candy family that still
    evolve (shadow for shadow lines, the same Dynamax state for Max lines), best IV then level first, so the
    user can evolve one instead of catching the line's Pokemon. Branches and evolution conditions (이브이,
    a male 킬리아 for 엘레이드) are not checked: the screen says to check them in the game."""
    families = (reference.families or {}) if reference else {}
    names = reference.korean_names if reference else {}

    def family(species):
        pokemon_id = names.get(species or "")
        return families.get(pokemon_id, pokemon_id) if pokemon_id else None

    # The box grouped once, in its order: by species, and the individuals that still evolve by candy family
    # (2026-12-09: checking every individual for each of the ~4,300 lines took ~4 s with a 910 box).
    by_species: dict = {}
    growing: dict = {}
    for entry in entries:
        species = entry.get("species")
        by_species.setdefault(species, []).append(entry)
        if reference is not None and family(species) is not None and \
                reference.can_evolve(species, entry.get("form") or None):
            growing.setdefault(family(species), []).append(entry)

    def evolve(item, kind):
        if reference is None or family(item["species"]) is None:
            return []
        found = []
        for entry in growing.get(family(item["species"]), []):
            species = entry.get("species")
            if species == item["species"]:
                continue
            if kind in RAID_LISTS and bool(entry.get("shadow")) != item["shadow"]:
                continue
            if kind not in RAID_LISTS and entry.get("max_state") != item.get("state"):
                continue
            found.append({"species": species, "code": entry.get("code"),
                          "level": (entry.get("level") or {}).get("value"), "iv": entry.get("iv")})
        found.sort(key=lambda f: (-_iv_sum(f), -(f["level"] or 0)))
        return found

    def owned(item, kind):
        found = []
        for entry in by_species.get(item["species"], []):
            if (entry.get("form") or "Normal").upper() != (item["form"] or "Normal").upper():
                continue
            if kind in RAID_LISTS and bool(entry.get("shadow")) != item["shadow"]:
                continue
            if kind not in RAID_LISTS and entry.get("max_state") != item.get("state"):
                continue
            found.append({"code": entry.get("code"), "level": (entry.get("level") or {}).get("value"),
                          "iv": entry.get("iv")})
        return sorted(found, key=lambda f: (-(f["level"] or 0), -_iv_sum(f)))

    return {kind: {t: [{**item, "owned": owned(item, kind), "evolve": evolve(item, kind)} for item in items]
                   for t, items in by_type.items()}
            for kind, by_type in lists.items()}
