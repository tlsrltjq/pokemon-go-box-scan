"""Battle parts shared by raids and Max Battles: move and type lookups, the damage formula, dodge
settings, the ranking of solo runs and the names shown for types and weather. Moved out of raid.py on
2026-12-10 (review checklist 3-1 (나)) so max_battle no longer reaches into the raid module for them;
raid.py imports them back, so `raid.TYPE_NAMES` and the like still work."""
import math
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass

from ..gamedata.reference import Reference

# Game master battleSettings values, used when the saved reference predates reading them.
DODGE_REDUCTION_DEFAULT = 0.75
DODGE_MS_DEFAULT = 500
DODGE_MODES = ("auto", "dodge", "tank")  # how a recommendation treats dodging (raids and Max Battles)
WEATHER_NAMES = {"": "날씨 보너스 없음", "CLEAR": "맑음", "RAINY": "비", "PARTLY_CLOUDY": "구름 조금",
                 "OVERCAST": "흐림", "WINDY": "바람", "SNOW": "눈", "FOG": "안개"}
TYPE_NAMES = {"NORMAL": "노말", "FIGHTING": "격투", "FLYING": "비행", "POISON": "독", "GROUND": "땅",
              "ROCK": "바위", "BUG": "벌레", "GHOST": "고스트", "STEEL": "강철", "FIRE": "불꽃", "WATER": "물",
              "GRASS": "풀", "ELECTRIC": "전기", "PSYCHIC": "에스퍼", "ICE": "얼음", "DRAGON": "드래곤",
              "DARK": "악", "FAIRY": "페어리"}


class RaidError(ValueError):
    """The request cannot be calculated. The message is shown to the user."""


class GivenUp(RaidError):
    """Nobody waits for the calculation any more."""


@dataclass
class Wait:
    """Somebody who waits for a calculation: whether that is still so, and how far the calculation is."""
    given_up: bool = False
    done: int = 0
    of: int = 0  # 0 as long as the number of parts is not known
    pause: Callable[[], None] | None = None  # called between two steps: lets others go first (prewarm.py)


# Set for the requests of a phone app (server/phone.py) and for what is calculated ahead there (prewarm.py), where one
# processor does all of it and a calculation can be stopped. On a computer it goes on to its end.
waiting: ContextVar[Wait | None] = ContextVar("waiting", default=None)


def step(done: int = 0, of: int = 0) -> None:
    """Between two steps of a calculation: it ends here when it was given up. With `of` it says how far it is."""
    wait = waiting.get()
    if wait is None:
        return
    if wait.pause is not None:
        wait.pause()
    if wait.given_up:
        raise GivenUp("계산을 멈췄습니다.")
    if of:
        wait.done, wait.of = done, of


@dataclass
class Move:
    move_id: str
    name: str
    type: str
    power: float
    energy: int
    duration_ms: int
    damage_ms: int
    bonus: float = 1.0  # mega "+" moves get a multiplier by mega level


def find_move(reference: Reference, move_id: str | None) -> Move | None:
    stats = (reference.move_stats or {}).get(move_id or "")
    if not stats or not stats.get("duration_ms"):
        return None
    return Move(move_id, reference.move_names.get(move_id, move_id), stats["type"], stats["power"],
                stats["energy"], stats["duration_ms"], stats["damage_start_ms"])


def types_of(reference: Reference, pokemon_id: int, form: str | None, temp: str | None = None) -> list[str]:
    types = reference.types or {}
    return (types.get(f"{pokemon_id}|{temp}") if temp else None) or types.get(f"{pokemon_id}|{form or 'Normal'}") \
        or types.get(f"{pokemon_id}|Normal") or []


def damage(reference: Reference, move: Move, attack: float, defense: float, attacker_types: list[str],
           defender_types: list[str], weather_types: list[str], bonus: float = 1.0) -> int:
    stab = reference.battle["sameTypeAttackBonusMultiplier"] if move.type in attacker_types else 1.0
    boost = 1.2 if move.type in weather_types else 1.0
    effective = math.prod(reference.type_chart[move.type][t] for t in defender_types)
    return math.floor(0.5 * move.power * attack / defense * stab * boost * effective * bonus) + 1


def dodge_settings(reference: Reference) -> tuple[float, int, bool]:
    """(share of a dodged hit's damage that still lands, dodge time in ms, read from the game data)."""
    settings = reference.battle or {}
    known = "dodgeDamageReductionPercent" in settings and "dodgeDurationMs" in settings
    reduction = float(settings.get("dodgeDamageReductionPercent", DODGE_REDUCTION_DEFAULT))
    return 1.0 - reduction, int(settings.get("dodgeDurationMs", DODGE_MS_DEFAULT)), known


def rank(outcomes: list[tuple[bool, float, float]]) -> tuple:
    """Solo raid ranking over boss moveset scenarios, larger is better. Each outcome is
    (boss defeated, my damage, end ms): more scenarios cleared first, then more damage where the boss
    survives, then the faster clears."""
    ends = [end for defeated, _, end in outcomes if defeated]
    return len(ends), round(sum([dealt for defeated, dealt, _ in outcomes if not defeated])), -sum(ends)
