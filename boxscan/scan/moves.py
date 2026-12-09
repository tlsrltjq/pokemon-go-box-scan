"""Match OCR move names to the species' learnset and mark special moves with `*`.

A move gets `*` when the species can only learn it with a 대단한 기술머신 (Elite TM, the game
master's "elite" lists), when it is the shadow-only or purified-only move, or when it is a known
move that is not in the species' current learnset at all. The game data does not say whether a
대단한 기술머신-only move came from a Community Day, an event or an older learnset, so all of
them share one marker. User-facing words follow the Korean Pokémon GO client.
"""
import difflib

from . import hangul
from ..gamedata.reference import Reference

MIN_SIMILARITY = 0.7
REASONS = {
    "elite_fast": "대단한 기술머신 노말어택으로만 배울 수 있는 기술 (커뮤니티 데이·이벤트·예전 기술)",
    "elite_charged": "대단한 기술머신 스페셜어택으로만 배울 수 있는 기술 (커뮤니티 데이·이벤트·예전 기술)",
    "shadow": "그림자 포켓몬 전용 기술",
    "purified": "정화된 포켓몬 전용 기술",
    "not_in_learnset": "이 포켓몬이 지금 배울 수 있는 기술 목록에 없는 기술 (예전에만 배울 수 있던 기술일 수 있음)",
    "form_change": "모습을 바꿔야 쓸 수 있는 기술 (원래 모습으로 돌아가면 다른 기술로 바뀜)",
    "other_slot": "이 포켓몬에게는 다른 칸(노말어택·스페셜어택)의 기술: 칸을 잘못 읽었을 수 있음",
    "mega_required": "메가진화 조건 기술: 배우지 않았어도 기술 화면에 잠긴 채 보여서 스캔 결과에서는 뺍니다. "
                     "실제로 배웠다면 직접 넣으세요.",
}


def _with_particle(name: str) -> str:
    """제크로무와 / 솔가레오와 / …과: pick 와 or 과 by the final consonant."""
    last = name[-1]
    if last.isdigit():  # read as 영 일 이 삼 사 오 육 칠 팔 구
        has_final = last in "013678"
    else:
        has_final = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 != 0
    return f"{name}{'과' if has_final else '와'}"


def _form_change_reason(reference: Reference, pokemon_id: int | None, move_id: str) -> str | None:
    for change in (reference.form_changes or {}).get(pokemon_id, []):
        if move_id in change.get("replacement_moves", []):
            if change["type"] == "FUSE" and change.get("component"):
                return f"{_with_particle(change['component'])} 합체해야 쓸 수 있는 기술 (분리하면 다른 기술로 바뀜)"
            return REASONS["form_change"]
    return None


def annotate(moves: dict, reference: Reference | None, species: str | None,
             form: str | None = None) -> dict:
    """Add the matched move, `*` marker and reason to each voted move in place."""
    items = ([moves["fast"]] if moves.get("fast") else []) + list(moves.get("charged", []))
    if reference is None or not reference.move_names:
        moves["dictionary"] = "unavailable"
        return moves
    learnset = _learnset(reference, species, form)
    moves["dictionary"] = "species" if learnset else "all"
    for item in items:
        slot = "fast" if item is moves.get("fast") else "charged"
        item.update(_match(item, reference, learnset, species, slot))
    if moves.get("mega_plus"):
        moves["mega_plus"].update(_mega_plus(moves["mega_plus"], reference, species))
    return moves


MEGA_PLUS_REASON = "메가진화 중에만 쓰는 추가 스페셜어택 (메가 레벨에 따라 위력이 오름)"


def _mega_plus(item: dict, reference: Reference, species: str | None) -> dict:
    """Match a "+" move to the species' mega move data; keep the screen name when data is missing."""
    pokemon_id = reference.korean_names.get(species.strip()) if species else None
    options = (reference.mega_moves or {}).get(pokemon_id, {})
    text = item["value"].rstrip("+")
    for kind, data in options.items():
        if data.get("name") and data["name"].rstrip("+") == text:
            return {"name": data["name"], "move_id": data["move_id"], "temp_evolution": kind,
                    "reference_power": data["power"], "match": "exact", "reason": MEGA_PLUS_REASON,
                    "mega_level": mega_level_from_boost(reference, item.get("power"), item.get("boost"))}
    return {"name": f"{text}+", "move_id": None, "match": "none",
            "reason": MEGA_PLUS_REASON + " · 기준 데이터(게임 마스터)에 아직 없는 기술"}


def mega_level_from_boost(reference: Reference, power: int | None, boost: int | None) -> int | None:
    """The mega level that explains "140+14" on the moves screen: the "+" is the mega level's power
    bonus (game master tempEvoSpecialAttackBoosts, one multiplier per level). Only a level that alone
    matches the bonus is returned; levels sharing a multiplier cannot be told apart."""
    levels = (reference.temp_boosts or {}).get("special_move") or []
    if not power or not boost:
        return None
    found = [level for level, multiplier in enumerate(levels)
             if level >= 1 and abs(power * (multiplier - 1) - boost) < 1]
    return found[0] if len(found) == 1 else None


def learnable_names(reference: Reference | None, species: str | None, form: str | None, slot: str) -> set[str]:
    """Korean names of the moves the species can know in a slot ("fast" or "charged"), elite, shadow
    and purified ones included; empty when the species or the data is unknown."""
    if reference is None or not reference.move_names:
        return set()
    learnset = _learnset(reference, species, form)
    keys = ("fast", "elite_fast") if slot == "fast" else ("charged", "elite_charged", "shadow", "purified")
    return {reference.move_names[m] for key in keys for m in learnset.get(key, []) if m in reference.move_names}


def _learnset(reference: Reference, species: str | None, form: str | None) -> dict[str, list[str]]:
    pokemon_id = reference.korean_names.get(species.strip()) if species else None
    if pokemon_id is None or not reference.learnsets:
        return {}
    return (reference.learnsets.get(f"{pokemon_id}|{form or 'Normal'}")
            or reference.learnsets.get(f"{pokemon_id}|Normal") or {})


FAST_KEYS = ("fast", "elite_fast")
CHARGED_KEYS = ("charged", "elite_charged", "shadow", "purified", "mega_required")


def _match(item: dict, reference: Reference, learnset: dict[str, list[str]], species: str | None,
           slot: str = "charged") -> dict:
    text = item["value"]
    by_korean: dict[str, list[str]] = {}
    for move_id, korean in reference.move_names.items():
        by_korean.setdefault(korean, []).append(move_id)
    candidates = {move for moves in learnset.values() for move in moves}
    # The slot's own moves last, so a name both slots share resolves to this slot's move.
    own_keys = FAST_KEYS if slot == "fast" else CHARGED_KEYS
    ordered = sorted(candidates, key=lambda m: any(m in learnset.get(key, []) for key in own_keys))
    pool = {reference.move_names[m]: m for m in ordered if m in reference.move_names}

    # An exact name always wins over a correction, even outside the learnset: OCR that reads a
    # real move name letter for letter is more likely right than a similar-looking guess.
    move_id, how = None, "none"
    if text in pool:
        move_id, how = pool[text], "exact"
    elif text in by_korean:
        # Known move outside this learnset (or no species): prefer the variant whose power matches.
        options = by_korean[text]
        move_id = next((m for m in options if reference.move_power.get(m) == item.get("power")),
                       options[0])
        how = "exact"
    elif pool and (close := difflib.get_close_matches(text, list(pool), n=1, cutoff=MIN_SIMILARITY)):
        move_id, how = pool[close[0]], "corrected"
    elif pool and (close := hangul.closest(text, pool)):
        # A letter off inside a syllable (병상청병 for 병상첨병, 하이드로개는 for 하이드로캐논, 2026-12-03
        # Windows OCR): too far apart syllable by syllable, close letter by letter.
        move_id, how = pool[close], "corrected"
    if move_id is None:
        return {"move_id": None, "match": "none", "marker": "", "reason": "기술 사전에서 찾지 못했습니다."}

    kind = None
    pokemon_id = reference.korean_names.get(species.strip()) if species else None
    change_reason = _form_change_reason(reference, pokemon_id, move_id) if pokemon_id else None
    if change_reason:
        kind = "form_change"
    elif learnset:
        own, other = (FAST_KEYS, CHARGED_KEYS) if slot == "fast" else (CHARGED_KEYS, FAST_KEYS)
        regular = learnset.get("fast", []) + learnset.get("charged", [])
        special = regular + learnset.get("elite_fast", []) + learnset.get("elite_charged", [])
        if (any(move_id in learnset.get(key, []) for key in other)
                and not any(move_id in learnset.get(key, []) for key in own)):
            # 2026-12-08: 레시라무's normal attack 불꽃엄니 read in the charged slot (row roles from
            # positions on 720x1560 frames at 1.5x) passed the auto-save rule.
            kind = "other_slot"
        elif move_id in learnset.get("mega_required", []) and move_id not in special:
            kind = "mega_required"
        elif move_id in learnset.get("shadow", []):
            kind = "shadow"
        elif move_id in learnset.get("purified", []):
            kind = "purified"
        elif move_id in learnset.get("elite_fast", []) and move_id not in regular:
            kind = "elite_fast"
        elif move_id in learnset.get("elite_charged", []) and move_id not in regular:
            kind = "elite_charged"
        elif move_id not in candidates:
            kind = "not_in_learnset"
    result = {
        "move_id": move_id,
        "name": reference.move_names[move_id],
        "match": how,
        "marker": "*" if kind else "",
        "marker_kind": kind,
        "reason": change_reason or REASONS.get(kind),
        "reference_power": reference.move_power.get(move_id),
    }
    if how == "corrected":
        result["ocr_text"] = text
    return result
