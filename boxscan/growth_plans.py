"""What a Pokémon of the box could become, and what that takes (육성 목록 뽑기, docs/growth-list.md 3).

A plan is one Pokémon at one level with one set of attacks, as itself or as a last stage of its evolution. Left out is
what the first version does not count: candy XL, elite TMs, attacks that only events give, a first mega evolution, and
unlocking a second charged attack."""
from dataclasses import dataclass

from . import compare
from .battle import raid
from .battle.common import find_move
from .box import growth
from .gamedata.species import evolved_kinds

LEVELS = (30.0, 35.0, 40.0)
# What is counted with as long as the box has no number for it (the user's table, 2026-12-29).
ASSUMED = {"stardust": 100_000, "rare_candy": 10, "fast_tm": 10, "charged_tm": 10}
ASSUMED_CANDY = 20  # of each kind
SMALLEST_COST = compare.TM_DUST  # nothing counts as free: candy that is there will be missing elsewhere
RESOURCES = {"stardust": "별의모래", "rare_candy": "이상한 사탕", "fast_tm": "노말 기술머신", "charged_tm": "스페셜 기술머신"}
EVOLUTION_ITEMS = {
    "ITEM_SUN_STONE": "태양의돌", "ITEM_KINGS_ROCK": "왕의징표석", "ITEM_METAL_COAT": "금속코트",
    "ITEM_DRAGON_SCALE": "용의비늘", "ITEM_UP_GRADE": "업그레이드", "ITEM_GEN4_EVOLUTION_STONE": "신오의돌",
    "ITEM_GEN5_EVOLUTION_STONE": "하나의돌"}
EVOLUTION_TIMES = {"day": "낮에", "night": "밤에", "dusk": "해 질 무렵에", "full_moon": "보름달이 뜬 밤에"}


@dataclass(frozen=True)
class Plan:
    """One Pokémon as it would be."""
    who: str  # the box entry's id
    species: str
    form: str
    level: float
    fast: str
    charged: tuple[str, ...]


@dataclass
class Price:
    """What a plan costs from where the Pokémon stands. TMs are averages: one gives a random other attack."""
    stardust: int
    candy: int
    family: str
    lacking: int  # of the candy, beyond what the box has
    fast_tm: float
    charged_tm: float
    asked: list[dict]  # what else its evolutions take (Reference.evolutions)

    @property
    def total(self) -> int:
        """All of it in stardust, as docs/growth-analysis.md counts candy and TMs."""
        tms = round((self.fast_tm + self.charged_tm) * compare.TM_DUST)
        return max(SMALLEST_COST, self.stardust + self.lacking * compare.CANDY_DUST + tms)

    @property
    def unsure(self) -> bool:
        """Whether an evolution takes something of which the app does not know if it is there: an item, a walk, a lure,
        a task. A time of the day or a gender costs nothing."""
        return any(set(row) - {"when", "gender"} for row in self.asked)


class Purse:
    """What the user has, and what is left of it after the plans that were paid."""

    def __init__(self, record: dict, keep: int = 0):
        """`record` as BoxStore.candies() gives it. What it does not know is assumed, and named in `assumed`."""
        noted = {key: (record["items"].get(key) or {}).get("value") for key in ASSUMED}
        self.assumed = {key for key, value in noted.items() if value is None}
        self.left = {key: ASSUMED[key] if value is None else value for key, value in noted.items()}
        self.left["stardust"] -= keep  # below 0 while there is less than that: so much more has to be saved up
        self.candies = {family: row["candy"] for family, row in record["candies"].items() if row["candy"] is not None}
        self.noted = set(self.candies)

    def candy(self, family: str) -> int:
        return self.candies.get(family, ASSUMED_CANDY)

    def missing(self, price: Price, rare: bool = True) -> dict:
        """What the price takes beyond what is left. Rare candy stands in for candy only where that is enough to pay at
        once; who has to save up anyway is told of the candy itself (`rare` False)."""
        short = {"stardust": price.stardust - self.left["stardust"] if price.stardust else 0,
                 "candy": price.lacking - (self.left["rare_candy"] if rare else 0),
                 "fast_tm": price.fast_tm - self.left["fast_tm"],
                 "charged_tm": price.charged_tm - self.left["charged_tm"]}
        return {key: round(value, 1) for key, value in short.items() if value > 0}

    def pay(self, price: Price, rare: bool = True) -> None:
        """Takes the price out, as far as it is there: what is missing will have been saved up by then."""
        for key, amount in (("stardust", price.stardust), ("rare_candy", price.lacking if rare else 0),
                            ("fast_tm", price.fast_tm), ("charged_tm", price.charged_tm)):
            if amount:
                self.left[key] = max(0, round(self.left[key] - amount, 1))
        self.candies[price.family] = max(0, self.candy(price.family) - price.candy)

    def bill(self, price: Price, rare: bool = True) -> list[dict]:
        """Each thing that the price takes, for the page: how many, how many are missing, and whether what the user has
        of it was assumed."""
        missing, rows = self.missing(price, rare), []
        if price.stardust:
            rows.append({"what": RESOURCES["stardust"], "need": price.stardust, "missing": missing.get("stardust", 0),
                         "assumed": "stardust" in self.assumed})
        if price.candy:
            rows.append({"what": f"{price.family} 사탕", "family": price.family, "need": price.candy,
                         "missing": missing.get("candy", 0), "assumed": price.family not in self.noted,
                         "rare": price.lacking if rare and "candy" not in missing else 0})
        for key, amount in (("fast_tm", price.fast_tm), ("charged_tm", price.charged_tm)):
            if amount:
                rows.append({"what": RESOURCES[key], "need": amount, "missing": missing.get(key, 0), "about": True,
                             "assumed": key in self.assumed})
        return rows


@dataclass
class Way:
    """What one Pokémon could be fighting as: itself, or a last stage of its evolution."""
    entry: dict
    species: str
    form: str
    candy: int  # for evolving
    asked: list[dict]  # and what else that takes
    fasts: list[str]
    chargeds: list[str]
    bodies: dict[float, dict[str | None, raid.Fighter]]  # level -> mega form (None: as itself) -> the fighter

    @property
    def key(self) -> tuple[str, str, str]:
        return self.entry["id"], self.species, self.form

    @property
    def evolves(self) -> bool:
        return self.species != self.entry["species"]

    @property
    def level(self) -> float:
        """The level it has now."""
        return compare._level(self.entry)

    def own(self) -> tuple[str | None, tuple[str, ...]]:
        """The attacks it has without a TM: none that is known after evolving. One that the game data does not know
        (misread, mistyped, or new) is left out, as the engine does."""
        if self.evolves:
            return None, ()
        fast, charged = growth._move_ids(self.entry)
        return fast, tuple(move for move in charged if move in self.chargeds)


def target(data, entry: dict, plan: Plan) -> dict:
    """The box entry as the plan makes it."""
    out = {**entry, "level": {"value": plan.level},
           "moves": {"fast": _move(data, plan.fast), "charged": [_move(data, move) for move in plan.charged]}}
    if plan.species != entry["species"]:
        out.update(species=plan.species, form=plan.form, form_name=None)
    if plan.species != entry["species"] or plan.level != compare._level(entry):
        out.pop("max_hp", None)  # it belongs to the old level and species
    return out


def _move(data, move_id: str) -> dict:
    return {"move_id": move_id, "name": (data.move_names or {}).get(move_id, move_id)}


def last_stages(data, entry: dict) -> list[tuple[str, str, int, list[dict]]]:
    """Every last stage that it can reach: species, form, the candy for all steps and what else they take."""
    names = {}
    for name, number in data.korean_names.items():
        names.setdefault(number, name)
    found, todo = [], [(data.korean_names.get(entry["species"].strip()), compare._form(entry), 0, [])]
    while todo:
        number, form, candy, asked = todo.pop()
        rows = (data.evolutions or {}).get(f"{number}|{form}") or []
        if not rows and candy + len(asked) and number in names:
            found.append((names[number], form, candy, asked))
        for row in rows:
            more = {key: value for key, value in row.items() if key not in ("to", "form", "candy")}
            todo.append((row["to"], row["form"], candy + row["candy"], [*asked, more] if more else asked))
    return found


def ways_of(data, entry: dict, cap: float) -> list[Way]:
    """Everything that it could be up to the level cap, itself first. Empty when it cannot fight as it is."""
    if None in compare._iv(entry) or raid.attacker(data, entry)[0] is None:
        return []
    fast, charged = growth._move_ids(entry)
    locked = compare.FRUSTRATION in charged  # a TM changes it during Team GO Rocket events only
    now, ways = compare._level(entry), []
    for species, form, candy, asked in [(entry["species"], compare._form(entry), 0, []), *last_stages(data, entry)]:
        evolves, number = species != entry["species"], data.korean_names.get(species.strip())
        learn = (data.learnsets or {}).get(f"{number}|{form}") or {}
        fasts = [*([] if evolves else [fast]), *(learn.get("fast") or [])]
        chargeds = [*([] if evolves else charged), *([] if locked else learn.get("charged") or [])]
        fasts, chargeds = ([move for move in dict.fromkeys(moves) if find_move(data, move)]
                           for moves in (fasts, chargeds))
        if not fasts or not chargeds:
            continue
        way = Way(entry, species, form, candy, asked, fasts, chargeds, {})
        kinds = [] if evolves else evolved_kinds(entry, list((data.temp_stats or {}).get(number, {})))
        for level in [now, *(level for level in LEVELS if now < level <= cap)]:
            built = target(data, entry, Plan(entry["id"], species, form, level, fasts[0], (chargeds[0],)))
            bodies = {kind: raid.attacker(data, built, kind)[0] for kind in [None, *kinds]}
            if bodies[None] is not None:
                way.bodies[level] = {kind: body for kind, body in bodies.items() if body is not None}
        if way.bodies:
            ways.append(way)
    return ways


def price_of(data, way: Way, plan: Plan, purse: Purse) -> Price | None:
    """None when it takes what the list leaves out: candy XL, elite TMs, an attack of an event."""
    built = target(data, way.entry, plan)
    power, tms = compare.power_up_cost(data, way.entry, plan.level), compare.tm_cost(data, way.entry, built)
    if power["xl"] or tms["elite"] or tms["unknown"] or tms["event"]:
        return None
    family, candy = data.candy_name(way.entry["species"]), power["candy"] + way.candy
    return Price(power["stardust"], candy, family, max(0, candy - purse.candy(family)), tms["fast"], tms["charged"],
                 way.asked)


def steps(data, entry: dict, plan: Plan, asked: list[dict]) -> list[str]:
    """What there is to do in the game, in its order."""
    name = lambda move: (data.move_names or {}).get(move, move)
    fast, charged = growth._move_ids(entry)
    evolves, out = plan.species != entry["species"], []
    if evolves:
        out.append(f"{plan.species}{_to(plan.species)} 진화" + "".join(f", {text}" for text in _conditions(asked)))
    if plan.level != compare._level(entry):
        out.append(f"레벨 {compare._level(entry):g} → {plan.level:g}")
    if evolves:
        out.append(f"진화한 뒤 노말 기술 {name(plan.fast)}, 스페셜 기술 {' · '.join(map(name, plan.charged))}")
        return out
    if plan.fast != fast:
        out.append(f"노말 기술 {name(fast)} → {name(plan.fast)}")
    gone = [move for move in charged if move not in plan.charged and find_move(data, move)]
    for old, new in zip(gone, [move for move in plan.charged if move not in charged]):
        out.append(f"스페셜 기술 {name(old)} → {name(new)}")
    return out


def _conditions(asked: list[dict]) -> list[str]:
    out = []
    for row in asked:
        if row.get("item"):
            out.append(f"{EVOLUTION_ITEMS.get(row['item'], '진화 아이템')} {row.get('count', 1)}개 필요")
        if row.get("lure"):
            out.append("특별한 루어모듈이 켜진 포켓스톱 근처에서")
        if row.get("km"):
            out.append(f"파트너로 {row['km']:g} km 걸은 뒤에")
        elif row.get("quest"):
            out.append("진화 과제를 마친 뒤에")
        if row.get("when"):
            out.append(EVOLUTION_TIMES[row["when"]])
        if row.get("gender"):
            out.append({"MALE": "수컷만 가능", "FEMALE": "암컷만 가능"}.get(row["gender"], "성별 조건 있음"))
        if row.get("upside_down"):
            out.append("휴대폰을 거꾸로 들고")
    return out


def _to(word: str) -> str:
    """으로 or 로, after a Korean word."""
    last = ord(word[-1]) - 0xAC00
    return "으로" if 0 <= last < 11172 and last % 28 not in (0, 8) else "로"
