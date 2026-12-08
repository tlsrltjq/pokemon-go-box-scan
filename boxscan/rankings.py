"""Type rankings from the game data, like the "best attackers by type" charts players share, with the
user's own box marked on each line. Three lists:

- raid attackers by move type: the ER of each Pokémon's best moveset against a boss weak to that type;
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
for others) are listed separately. Moves only an Elite TM teaches are marked.

Max Battles: a Max Attack's power does not depend on the moves, only on its level (Lv1 250, G-Max 350), and
its type is the fast attack's (G-Max: its own move). So the attack ranking is attack × STAB × power. The
game data does not say which species have been released as Dynamax, so the Max lists hold only species
known to be Dynamax: those with a G-Max move in the game data, those recorded as Dynamax in a box, and
current Max Battle bosses.
"""
import math
import threading

from . import raid
from .forms import display_name
from .max_battle import GMAX_POWER, MAX_ATTACK_POWER
from .reference import Reference

LIMIT = 30
LEVEL = 40.0
IV = 15
BOSS_DEFENSE = 180.0
BOSS_DPS_SCALE = 900.0
SUPER_EFFECTIVE = 1.6
TYPES = ["NORMAL", "FIGHTING", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL", "FIRE", "WATER",
         "GRASS", "ELECTRIC", "PSYCHIC", "ICE", "DRAGON", "DARK", "FAIRY"]
KINDS = {"raid": "레이드 어태커", "max": "맥스배틀 어태커", "tank": "맥스배틀 탱커"}

_cache: dict[tuple, dict] = {}
_cache_lock = threading.Lock()


def _forms(reference: Reference):
    """(pokemon_id, form, BaseStats, Korean species) for every form with stats and a Korean name."""
    korean = {}
    for name, pokemon_id in reference.korean_names.items():
        korean.setdefault(pokemon_id, name)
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


def _moves(reference: Reference, ids) -> list[raid.Move]:
    return [m for m in (raid._move(reference, move_id) for move_id in ids) if m]


def _label(species: str, pokemon_id: int, form: str, temp: str | None = None, shadow: bool = False) -> str:
    form_name = display_name(pokemon_id, form)
    name = raid.temp_name(species, temp) if temp else (
        form_name if form_name and species in form_name else f"{species} ({form_name})" if form_name else species)
    return ("그림자 " if shadow else "") + name


def _hit(reference: Reference, move: raid.Move, attack: float, types: list[str], target: str, boost: dict | None) -> int:
    stab = reference.battle.get("sameTypeAttackBonusMultiplier", 1.2) if move.type in types else 1.0
    effective = SUPER_EFFECTIVE if move.type == target else 1.0
    mega = 1.0
    if boost:
        mega = boost["same_type"] if move.type in boost["types"] else boost["different_type"]
    return math.floor(0.5 * move.power * attack / BOSS_DEFENSE * stab * effective * mega) + 1


def _dps(reference, fast, charged, attack, types, target, boost) -> float:
    fast_hit = _hit(reference, fast, attack, types, target, boost)
    only_fast = fast_hit / fast.duration_ms * 1000
    if not fast.energy or not charged.energy:
        return only_fast
    uses = abs(charged.energy) / fast.energy
    cycle = (uses * fast_hit + _hit(reference, charged, attack, types, target, boost)) / (
        (uses * fast.duration_ms + charged.duration_ms) / 1000)
    return max(cycle, only_fast)


def raid_attackers(reference: Reference, megas: set | None = None) -> dict[str, list[dict]]:
    """megas: the released (pokemon id, temp) pairs; None lists every mega form in the game data."""
    cpm = reference.cpm[LEVEL]
    boosts = reference.temp_boosts or {}
    shadow_attack = reference.battle.get("shadowPokemonAttackBonusMultiplier", 1.2)
    shadow_defense = reference.battle.get("shadowPokemonDefenseBonusMultiplier", 0.8333333)
    found: dict[str, list[dict]] = {t: [] for t in TYPES}
    for pokemon_id, form, stats, species in _forms(reference):
        learnset = (reference.learnsets or {}).get(f"{pokemon_id}|{form}") or {}
        fasts = [(m, m.move_id in learnset.get("elite_fast", [])) for m in _moves(
            reference, learnset.get("fast", []) + learnset.get("elite_fast", []))]
        chargeds = [(m, m.move_id in learnset.get("elite_charged", [])) for m in _moves(
            reference, learnset.get("charged", []) + learnset.get("elite_charged", []))]
        if not fasts or not chargeds:
            continue
        types = raid._types(reference, pokemon_id, form)
        variants = [(None, False, stats, types, None)]
        if learnset.get("shadow"):
            variants.append((None, True, stats, types, None))
        if form == "Normal":
            for temp, temp_stats in ((reference.temp_stats or {}).get(pokemon_id) or {}).items():
                if megas is not None and (pokemon_id, temp) not in megas:
                    continue
                temp_types = raid._types(reference, pokemon_id, None, temp)
                boosted = (boosts.get("types") or {}).get(str(pokemon_id)) or temp_types
                variants.append((temp, False, temp_stats, temp_types,
                                 {"types": boosted, "same_type": boosts.get("same_type", 1.0),
                                  "different_type": boosts.get("different_type", 1.0)}))
        for temp, shadow, base, kinds, boost in variants:
            attack = (base.attack + IV) * cpm * (shadow_attack if shadow else 1.0)
            defense = (base.defense + IV) * cpm * (shadow_defense if shadow else 1.0)
            hp = math.floor((base.stamina + IV) * cpm)
            for target in TYPES:
                best = None
                for fast, fast_elite in fasts:
                    for charged, charged_elite in chargeds:
                        if target not in (fast.type, charged.type):
                            continue
                        dps = _dps(reference, fast, charged, attack, kinds, target, boost)
                        tdo = dps * hp / (BOSS_DPS_SCALE / defense)
                        er = (dps ** 3 * tdo) ** 0.25
                        if best is None or er > best["score"]:
                            best = {"score": er, "dps": dps, "tdo": tdo, "fast": fast, "charged": charged,
                                    "elite": [m.name for m, e in ((fast, fast_elite), (charged, charged_elite)) if e]}
                if best:
                    found[target].append({
                        "label": _label(species, pokemon_id, form, temp, shadow), "species": species, "dex": pokemon_id,
                        "form": None if form == "Normal" else form, "temp": temp, "shadow": shadow,
                        "types": [raid.TYPE_NAMES.get(t, t) for t in kinds],
                        "fast": best["fast"].name, "charged": best["charged"].name, "elite": best["elite"],
                        "score": round(best["score"], 1), "dps": round(best["dps"], 1), "tdo": round(best["tdo"])})
    return found


def known_dynamax(reference: Reference, extra: list[tuple[str, str | None, str]] = (),
                  released: dict | None = None) -> dict[tuple[int, str], set]:
    """{(pokemon_id, form): {"dynamax", "gigantamax"}} known to exist: the released lists
    (releases.released: {"dynamax": {(dex, form)}, "gigantamax": ...}, form "*" = every form) or, without
    them, G-Max moves in the game data; plus (species, form, state) seen in boxes or current Max Battle lists."""
    known: dict[tuple[int, str], set] = {}
    for state, kind in (("dynamax", "dynamax"), ("gigantamax", "gigantamax")):
        for dex, form in (released or {}).get(kind, ()):
            forms = [s.form or "Normal" for s in reference.stats.get(dex, [])] if form == "*" else [form]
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


def max_lists(reference: Reference, known: dict[tuple[int, str], set]) -> tuple[dict, dict]:
    cpm = reference.cpm[LEVEL]
    stab_rate = reference.battle.get("sameTypeAttackBonusMultiplier", 1.2)
    moves = reference.max_moves or {}
    attackers: dict[str, list[dict]] = {t: [] for t in TYPES}
    tanks: dict[str, list[dict]] = {t: [] for t in TYPES}
    for pokemon_id, form, stats, species in _forms(reference):
        states = known.get((pokemon_id, form))
        if not states:
            continue
        learnset = (reference.learnsets or {}).get(f"{pokemon_id}|{form}") or {}
        types = raid._types(reference, pokemon_id, form)
        attack = (stats.attack + IV) * cpm
        defense = (stats.defense + IV) * cpm
        hp = math.floor((stats.stamina + IV) * cpm)
        base = {"species": species, "dex": pokemon_id, "form": None if form == "Normal" else form, "temp": None,
                "shadow": False, "types": [raid.TYPE_NAMES.get(t, t) for t in types]}
        for state in sorted(states):
            gmax = state == "gigantamax"
            label = ("거다이맥스 " if gmax else "다이맥스 ") + _label(species, pokemon_id, form)
            options = []
            if gmax:
                move_id = (reference.species_max_moves or {}).get(f"{pokemon_id}|{form}") or \
                    (reference.species_max_moves or {}).get(f"{pokemon_id}|*")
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
                                             "elite": [], "score": round(hit)})
            for incoming in TYPES:
                effective = math.prod(reference.type_chart[incoming][t] for t in types)
                tanks[incoming].append({**base, "label": label, "state": state, "fast": None, "charged": None,
                                        "elite": [], "score": round(hp * defense / effective / 100, 1),
                                        "effective": round(effective, 3), "hp": hp, "defense": round(defense, 1)})
    return attackers, tanks


def compute(reference: Reference, known: dict[tuple[int, str], set], megas: set | None = None) -> dict:
    """All three lists, sorted and cut to LIMIT, cached per game data, known Dynamax set and released megas."""
    key = (reference.version, tuple(sorted((k, tuple(sorted(v))) for k, v in known.items())),
           None if megas is None else tuple(sorted(megas)))
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    attackers, tanks = max_lists(reference, known)
    lists = {"raid": raid_attackers(reference, megas), "max": attackers, "tank": tanks}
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

    def evolve(item, kind):
        if reference is None or family(item["species"]) is None:
            return []
        found = []
        for entry in entries:
            species = entry.get("species")
            if species == item["species"] or family(species) != family(item["species"]):
                continue
            if not reference.can_evolve(species, entry.get("form") or None):
                continue
            if kind == "raid" and bool(entry.get("shadow")) != item["shadow"]:
                continue
            if kind != "raid" and entry.get("max_state") != item.get("state"):
                continue
            found.append({"species": species, "code": entry.get("code"),
                          "level": (entry.get("level") or {}).get("value"), "iv": entry.get("iv")})
        found.sort(key=lambda f: (-_iv_sum(f), -(f["level"] or 0)))
        return found

    def owned(item, kind):
        found = []
        for entry in entries:
            if entry.get("species") != item["species"] or                     (entry.get("form") or "Normal").upper() != (item["form"] or "Normal").upper():
                continue
            if kind == "raid" and bool(entry.get("shadow")) != item["shadow"]:
                continue
            if kind != "raid" and entry.get("max_state") != item.get("state"):
                continue
            found.append({"code": entry.get("code"), "level": (entry.get("level") or {}).get("value"),
                          "iv": entry.get("iv")})
        return sorted(found, key=lambda f: (-(f["level"] or 0), -_iv_sum(f)))

    return {kind: {t: [{**item, "owned": owned(item, kind), "evolve": evolve(item, kind)} for item in items]
                   for t, items in by_type.items()}
            for kind, by_type in lists.items()}
