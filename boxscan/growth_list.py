"""육성 목록 뽑기: whom to grow next, worked out by the app from the box alone (docs/growth-list.md).

The user presses one button. Out of everything that the box could become (growth_plans.py) the list takes, one after
the other, what adds the most damage at the raid bosses for its cost. It is the user's rule for growing
(docs/growth-analysis.md) done by the battle engine; no AI is asked.

1. The bosses count by the goal: the coming ones twice and the representative ones once, or the latter alone.
2. battle/scout.py estimates what every change would add to the present parties, more closely for the first ones.
3. The best one for its cost is calculated for real (raid.recommend), with it and without it, at every boss where it
   might matter, and enters the list only when that shows enough. The next one is looked for in the box that has it.

What can be paid now comes first (NOW), unless saving up for something else gives far more for the same; then what is
worth saving up for, on top of it (LATER). Each item is reported as soon as it stands, and the work can be stopped at
any time and taken up again there (`state`)."""
import copy
import hashlib
import json
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from datetime import datetime

from . import compare
from .battle import boss_recommend, raid, scout
from .battle.common import find_move, step
from .box import growth
from .growth_plans import ASSUMED, LEVELS, Plan, Price, Purse, Way, price_of, steps, target, ways_of

VERSION = 1  # of the way the list is made: a list of another version is not continued
GOALS = {"soon": "곧 열릴 보스", "lasting": "오래 쓸 주력"}
CAPS = tuple(int(level) for level in reversed(LEVELS))
KEEPS = (0, 50_000, 100_000, 200_000)
DEFAULTS = {"goal": "soon", "cap": 40, "keep": 0}
NOW, LATER = "now", "later"
MOST = {NOW: 10, LATER: 5}  # items in each group
LEAST_GAIN = 1.5  # what an item must add over all bosses, by weight, in % of a boss's HP
NOTICEABLE = 0.1  # the same at one boss: an estimate below it is not calculated
TRUST = 0.9  # how much of an estimate from fights alone is usually left when the party has fought
ALIKE = 0.1  # items whose gain for the cost differs by less are called alike, and which one comes first is no matter
WAITING = 0.5  # what costs stardust or candy now must give this much of what saving up would give for the same
NEAR_WEIGHT, FAR_WEIGHT = 2, 1
# What of a box entry changes nothing here. A lucky one needs half the stardust.
NOT_USED = {*boss_recommend.UNUSED_FIELDS, "cp", "max_hp", "nickname", "form_name", "shiny", "max_state",
            "max_moves"} - {"lucky"}
LOOK_SECONDS = 0.1  # how often it is looked whether the user has stopped it while processes calculate


class NotEnough(ValueError):
    """There is nothing to make a list of. The message is for the user."""


def check_settings(raw: dict) -> dict:
    """The settings with the defaults for what is left out; a ValueError for the user when one is not on offer."""
    settings = {key: raw.get(key, default) for key, default in DEFAULTS.items()}
    for key, offered in (("goal", tuple(GOALS)), ("cap", CAPS), ("keep", KEEPS)):
        if isinstance(settings[key], bool) or settings[key] not in offered:
            raise ValueError("설정을 다시 골라 주세요.")
    return settings


def bosses_for(data_dir, data, goal: str, now: datetime | None = None) -> tuple[dict[tuple, int], dict, list[str]]:
    """The bosses of a goal with their weights, the dates of those that the calendar has, and the raids of the calendar
    whose boss is not known."""
    dates, unknown, near = {}, [], {}
    if goal == "soon":
        dates, unknown = compare.calendar_bosses(data_dir, data, now=now)
        near = dict.fromkeys([*compare.current_bosses(data_dir, data), *dates], NEAR_WEIGHT)
    found = {**near, **{boss: FAR_WEIGHT for boss in compare.BOSSES if boss not in near}}
    return {boss: weight for boss, weight in found.items() if _known(data, boss)}, dates, unknown


def _known(data, boss: tuple) -> bool:
    try:
        return bool(scout.Ground(data, boss).foe)
    except raid.RaidError:
        return False


# --- what is kept of a list, as JSON

def new_state() -> dict:
    """An empty list. `parties` are the engine's answers for the box as it is, by boss; each item has those that it
    changes. `checks` are the plans that were calculated, so that nothing is calculated again after a stop."""
    return {"items": [], "group": NOW, "done": False, "left_out": [], "parties": {}, "checks": []}


def anew(state: dict, entries: list[dict]) -> dict:
    """An empty list in place of this one. Whom the user left out stays out until taken back."""
    here = {entry["id"]: entry for entry in entries if not entry.get("deleted")}
    notes = {note["id"]: note for note in state["left_out"] if note["id"] in here}
    return {**new_state(), "left_out": [{**note, "label": growth._label(here[who]), "group": NOW, "at": 0, "rest": None}
                                        for who, note in notes.items()]}


def without(state: dict, who: str, at: int) -> dict:
    """The list without the item at this place, which is for `who`: what comes before stays, and the rest is to be
    looked for again. The note of it keeps that rest, and how far an earlier item takes the same Pokémon (`upto`): so
    far it may still go, in this list and in later ones."""
    if not 0 <= at < len(state["items"]) or state["items"][at]["plan"]["who"] != who:
        raise KeyError(who)
    upto = next((item["plan"] for item in reversed(state["items"][:at]) if item["plan"]["who"] == who), None)
    note = {"id": who, **{key: state["items"][at][key] for key in ("label", "group", "steps")}, "at": at, "upto": upto}
    cut = _cut(state, note)
    checked = len(cut["checks"])
    note["rest"] = {"items": state["items"][at:], "group": state["group"], "done": state["done"],
                    "checked": checked, "checks": state["checks"][checked:]}
    return {**cut, "left_out": [*state["left_out"], note]}


def with_again(state: dict, who: str) -> dict:
    """And back. The one that was left out last gives the very list that there was before; for an earlier one what
    comes after its place is looked for again."""
    notes = state["left_out"]
    n = max((n for n, note in enumerate(notes) if note["id"] == who), default=None)  # the same one may be there twice
    if n is None:
        raise KeyError(who)
    others, rest = [*notes[:n], *notes[n + 1:]], notes[n]["rest"]
    if n == len(others) and rest is not None:
        return {**state, "left_out": others, "group": rest["group"], "done": rest["done"],
                "items": state["items"][:notes[n]["at"]] + rest["items"],
                "checks": state["checks"][:rest["checked"]] + rest["checks"]}
    first = min(notes[n:], key=_place)  # everything since then has cut the list too
    others = [{**note, "rest": None, **{key: min(note, first, key=_place)[key] for key in ("at", "group")}}
              for note in others]
    return {**_cut(state, first), "left_out": others}


def _place(note: dict) -> tuple[int, bool]:
    return note["at"], note["group"] != NOW


def _cut(state: dict, note: dict) -> dict:
    """The list up to the place of a note. The checks are in the order of the places that they were made for."""
    return {**state, "items": state["items"][:note["at"]], "group": note["group"], "done": False,
            "checks": [check for check in state["checks"] if check["at"] <= note["at"]]}


def prints(data, entries: list[dict], record: dict, bosses: dict[tuple, int], settings: dict) -> dict[str, str]:
    """Changes with everything that a list depends on, by what it is: only when all are the same can it go on."""
    resources = {"items": {name: (record["items"].get(name) or {}).get("value") for name in ASSUMED},
                 "candies": {family: row["candy"] for family, row in record["candies"].items()
                             if row["candy"] is not None}}
    box = [{key: value for key, value in entry.items() if value is not None and key not in NOT_USED}
           for entry in entries]
    parts = {"box": box, "resources": resources, "settings": settings,
             "bosses": sorted((_name(boss), weight) for boss, weight in bosses.items()),
             "program": [VERSION, raid.ENGINE_VERSION, data.version, bool(data.evolutions)]}
    return {part: hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]
            for part, value in parts.items()}


def _name(boss: tuple) -> str:
    return "|".join(str(part) for part in boss)


def reached(data, entries: list[dict], items: list[dict], since: str) -> list[str]:
    """How far the box has got with each item of a list that was made at `since`: "done" once the Pokémon is what the
    item wants, "missing" when it is no longer in the box, else "open"."""
    plans = [item["plan"] for item in items]
    goals = [{"steps": [{"pokemon_id": plan["who"], "species": plan["species"], "level": plan["level"],
                         "fast": plan["fast"], "charged": plan["charged"]}]} for plan in plans]
    states = [goal["state"] for goal in growth.check({"goals": goals, "updated_at": since}, entries, data)["goals"]]
    # Another item may take the same one further, with other attacks: who has got there has done the first one too.
    further = set()
    for n, plan in reversed(list(enumerate(plans))):
        if states[n] == "done":
            further.add(plan["who"])
        elif plan["who"] in further:
            states[n] = "done"
    return states


# --- making it

def play(data, entries: list[dict], boss: tuple) -> dict:
    """The party that the engine finds, by the user's rules, and what it does (compare._value)."""
    report = compare.report(data, entries, boss)
    if not report["result"]:
        return {"value": 0.0, "dodge": True, "party": []}
    return {"value": compare._value(report), "dodge": report["dodge"],
            "party": [{"id": member["id"], "mega": (member["mega"] or {}).get("kind")} for member in report["party"]]}


@dataclass
class Board:
    """What is known at one boss: the party of the box as it stands by now, and how everybody does alone."""
    boss: tuple
    weight: int
    ground: scout.Ground
    units: dict[tuple, scout.Unit | None] = field(default_factory=dict)
    floors: dict = field(default_factory=dict)
    front: set[str] = field(default_factory=set)  # whom raid.recommend is given
    near: set[tuple] = field(default_factory=set)  # the ways that come into question here
    now: dict | None = None  # play()'s answer
    crew: scout.Crew | None = None
    turn: int = 0  # how many items have changed the party: what was calculated against an earlier one is out of date

    @property
    def seated(self) -> set[str]:
        return {member["id"] for member in self.now["party"]}

    def unit(self, data, way: Way, level: float, kind: str | None, fast: str, charged: str,
             always: bool = False) -> scout.Unit | None:
        """How it does alone with these attacks ("+": the mega's additional one); None when that is far from a seat."""
        key = (way.key, level, kind, fast, charged)
        if self.units.get(key) is None and (always or key not in self.units):
            body = way.bodies[level][kind]
            moves = find_move(data, fast), _charged(data, body, charged)
            pace, floor = self.ground.pace(body, *moves), self.floors[kind is not None]
            near = always or pace >= floor[0] or pace * scout.tough(body) >= floor[1]
            self.units[key] = self.ground.alone(body, *moves) if near else None
        return self.units[key]

    def units_of(self, data, way: Way, level: float, fast: str, charged: Iterable[str],
                 always: bool = False) -> list[scout.Unit]:
        """The same as itself and as each of its megas, with the best of its charged attacks."""
        found = []
        for kind, body in way.bodies[level].items():
            options = [unit for move in [*charged, *(["+"] if _plus(body) else [])]
                       if (unit := self.unit(data, way, level, kind, fast, move, always)) is not None]
            if options:
                found.append(max(options, key=lambda unit: unit.rank))
        return found


def _plus(body: raid.Fighter):
    """The additional attack of a mega, which the engine puts last."""
    return body.charged[-1] if (body.info["mega"] or {}).get("plus_move") else None


def _charged(data, body: raid.Fighter, move_id: str):
    return _plus(body) if move_id == "+" else find_move(data, move_id)


GUESSED, FOUGHT, SHOWN = range(3)  # how much is known of an offer


@dataclass
class Offer:
    """A plan that may enter the list: what it would add at each boss, as far as that is known. What comes from a fight
    or from the engine has the Board.turn that it belongs to."""
    plan: Plan
    price: Price
    guessed: dict[tuple, float]  # by boss: what it adds there by estimate
    fought: dict[tuple, tuple[int, float]] = field(default_factory=dict)  # what it adds when the parties fight
    # What the engine makes of it: what can be done without it, and play() with it (None: the present party stays).
    shown: dict[tuple, tuple[int, float, dict | None]] = field(default_factory=dict)

    @property
    def role(self) -> tuple:
        """What it would be, whoever it is."""
        plan = self.plan
        return plan.species, plan.form, plan.level, plan.fast, frozenset(plan.charged)


class Maker:
    """Makes one list, or goes on with one: `state` is new_state() or what was kept of it. The entries, the resources
    and the bosses must be the same then (`prints`)."""

    def __init__(self, data, entries: list[dict], record: dict, bosses: dict[tuple, int], settings: dict, state: dict,
                 tell: Callable[[str, int, int, str], None] = lambda stage, done, of, who: None,
                 keep: Callable[[], None] = lambda: None, parallel: int = 0, known: dict | None = None):
        """`record` as BoxStore.candies() gives it. tell(stage, done, of, who) hears how far it is, keep() that the
        state has something new. With `parallel` that many calculations run at once in the processes of the server
        (boss_recommend.compute); 0 calculates here. `known` keeps the fights alone, for another list of this box."""
        self.data, self.settings, self.state = data, settings, state
        self.tell, self.keep, self.parallel = tell, keep, parallel
        self.known = {} if known is None else known
        self.box = {entry["id"]: entry for entry in entries if not entry.get("deleted")}
        self.purse = Purse(record, settings["keep"])
        self.ways = {}
        for who, entry in self.box.items():
            step()
            if ways := ways_of(data, entry, settings["cap"]):
                self.ways[who] = ways
        if not self.ways:
            raise NotEnough("계산할 수 있는 포켓몬이 없습니다. IV, 레벨, 기술이 모두 있는 포켓몬이 있어야 합니다.")
        if not bosses:
            raise NotEnough("계산할 보스가 없습니다. 기준 데이터와 보스 목록을 새로 받아 주세요.")
        if not data.upgrades:
            raise NotEnough("기준 데이터에 강화 비용이 없어 계산할 수 없습니다. 기준 데이터를 새로 받아 주세요.")
        self.boards = {boss: self._board(boss, weight) for boss, weight in bosses.items()}
        self.pairs: dict[tuple, dict[tuple[str, str], None]] = {}  # way -> (fast, charged) that are best somewhere
        self.offers: dict[Plan, Offer] = {}
        self.trust: dict[tuple, float] = {}  # Offer.role -> what was left at the engine of what the fights promised

    def _board(self, boss: tuple, weight: int, dodge: bool = True) -> Board:
        return Board(boss, weight, scout.Ground(self.data, boss, dodge), self.known.setdefault((boss, dodge), {}))

    # --- the work, from the first look to the last item

    def make(self) -> dict:
        for item in self.state["items"]:  # taken up again: the box as the items so far leave it
            self._grow(_plan(item["plan"]), Price(**item["price"]), item["group"])
        for done, board in enumerate(self.boards.values()):
            self.tell("look", done, len(self.boards), "")
            step()
            self._survey(board)
        self._fill_boards()
        for done, board in enumerate(self.boards.values()):
            self.tell("estimate", done, len(self.boards), "")
            self._estimate(board, self.ways)
        self._recall()
        for group in (NOW, LATER):
            while self.state["group"] == group:
                self.tell("choose", 0, 0, "")
                if sum(item["group"] == group for item in self.state["items"]) >= MOST[group] \
                        or (offer := self._next(group)) is None:
                    self.state["group"] = LATER if group == NOW else None
                else:
                    self._take(offer, group)
        self.state["done"] = True
        self.keep()
        return self.state

    def _fighters(self) -> list[raid.Fighter]:
        """Everybody as they are."""
        found = []
        for ways in self.ways.values():
            step()
            fast, charged = ways[0].own()
            for kind, body in ways[0].bodies[ways[0].level].items():
                fighter = copy.copy(body)
                fighter.fast = find_move(self.data, fast)
                fighter.charged = [move for name in [*charged, *(["+"] if _plus(body) else [])]
                                   if (move := _charged(self.data, body, name))]
                found.append(fighter)
        return found

    def _survey(self, board: Board) -> None:
        """Who comes into question at a boss, by calculation alone, and with which attacks."""
        ground, fighters = board.ground, self._fighters()
        board.front, board.floors = scout.front(ground, fighters), scout.floors(ground, fighters)
        moves = {}
        for way in (way for ways in self.ways.values() for way in ways):
            step()
            own_fast, own_charged = way.own()
            for kind, body in way.bodies[max(way.bodies)].items():
                best, floor = {}, board.floors[kind is not None]
                for fast in way.fasts:
                    for charged in [*way.chargeds, *(["+"] if _plus(body) else [])]:
                        for name in (fast, charged):
                            if name not in moves:
                                moves[name] = find_move(self.data, name)
                        pace = ground.pace(body, moves[fast], _plus(body) if charged == "+" else moves[charged])
                        cost = fast == own_fast, charged == "+" or charged in own_charged  # what takes no TM
                        if pace > best.get(cost, (0.0,))[0]:
                            best[cost] = pace, fast, charged
                for pace, fast, charged in best.values():
                    if pace >= floor[0] or pace * scout.tough(body) >= floor[1]:
                        board.near.add(way.key)
                        self.pairs.setdefault(way.key, {})[fast, charged] = None

    def _fill_boards(self) -> None:
        """The engine's party at every boss for the box with the items so far, or what the state has of them."""
        first, items = self.state["parties"], self.state["items"]
        todo = [board for board in self.boards.values()
                if all(_name(board.boss) not in found for found in [first, *(item["parties"] for item in items)])]
        self.tell("parties", 0, len(todo), "")
        for done, (board, now) in enumerate(self._played([(board, {}) for board in todo]), 1):
            first[_name(board.boss)] = now
            self.tell("parties", done, len(todo), "")
        if todo:
            self.keep()
        for board in self.boards.values():
            name = _name(board.boss)
            history = [item["parties"][name] for item in items if name in item["parties"]]
            board.turn = len(history)
            self._settle(board, history[-1] if history else first[name])

    def _played(self, jobs: list[tuple[Board, dict]]) -> Iterable[tuple[Board, dict]]:
        """play() for each (board, entries in place of those in the box), as they are finished."""
        def box(board, changed):
            return [changed.get(who, entry) for who, entry in self.box.items() if who in board.front or who in changed]

        if not self.parallel:
            for board, changed in jobs:
                yield board, play(self.data, box(board, changed), board.boss)
            return
        pool = ThreadPoolExecutor(self.parallel, thread_name_prefix="boxscan-growth")
        try:
            running = {pool.submit(boss_recommend.compute, play, self.data, box(*job), job[0].boss): job[0]
                       for job in jobs}
            while running:
                finished, _ = wait(running, timeout=LOOK_SECONDS, return_when=FIRST_COMPLETED)
                step()
                for future in finished:
                    yield running.pop(future), future.result()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _settle(self, board: Board, now: dict) -> None:
        """This is the party there from now on: the estimates start from it."""
        if board.ground.dodge != now["dodge"]:
            other = self._board(board.boss, board.weight, now["dodge"])
            board.ground, board.units = other.ground, other.units
        board.now = now
        seated = {(member["id"], bool(member["mega"])) for member in now["party"]}
        pace, stay = {}, {}
        for fighter in self._fighters():
            key = fighter.key, bool(fighter.info["mega"])
            if fighter.key in board.front and key not in seated:
                pace[key] = max(board.ground.pace(fighter, *moves) for moves in scout.moves_of(fighter))
                stay[key] = pace[key] * board.ground.staying(fighter)
        bench = {}
        for mega, many in ((False, scout.BENCH), (True, scout.BENCH_MEGAS)):
            for measure in (pace, stay):
                first = sorted((key for key in measure if key[1] == mega), key=measure.get, reverse=True)
                bench.update(dict.fromkeys(first[:many]))
        board.crew = scout.Crew(board.ground, self._team(board, now["party"]),
                                [self._unit(board, *key) for key in bench], min(raid.PARTY_SIZE, len(self.ways)))

    def _team(self, board: Board, party: list[dict]) -> list[scout.Unit]:
        return [self._unit(board, member["id"], bool(member["mega"])) for member in party]

    def _unit(self, board: Board, who: str, mega: bool) -> scout.Unit:
        """One of the box as it stands."""
        way = self.ways[who][0]
        units = board.units_of(self.data, way, way.level, *way.own(), always=True)
        return max((unit for unit in units if unit.mega == mega), key=lambda unit: unit.rank)

    def _way(self, plan: Plan) -> Way:
        return next(way for way in self.ways[plan.who] if (way.species, way.form) == (plan.species, plan.form))

    def _grow(self, plan: Plan, price: Price, group: str) -> None:
        self.box[plan.who] = target(self.data, self.box[plan.who], plan)
        self.ways[plan.who] = ways_of(self.data, self.box[plan.who], self.settings["cap"])
        self.purse.pay(price, rare=group == NOW)

    # --- what a change would add

    def _estimate(self, board: Board, whom: Iterable[str]) -> None:
        """What every plan for these Pokémon would add at the boss, into the offers. A plan that adds nothing at the
        highest level adds nothing at a lower one either, so that one is asked first."""
        seated, limits = board.seated, {note["id"]: note["upto"] for note in self.state["left_out"]}
        for who in whom:
            step()
            limit = _plan(limits[who]) if limits.get(who) else None
            for way in self.ways[who] if limit or who not in limits else []:
                if way.key not in board.near and who not in seated:
                    continue
                for fast, charged in self._attacks(way):
                    as_it_is = (fast, charged) == way.own()
                    for level in sorted(way.bodies, reverse=True):
                        if as_it_is and level == way.level or limit and not _within(limit, way, level, fast, charged):
                            continue
                        units = board.units_of(self.data, way, level, fast, charged, always=who in seated)
                        value, team = board.crew.best(who, units)
                        gain = value - board.crew.value
                        if gain >= NOTICEABLE:
                            gain = value - max(board.crew.value, board.ground.worth(self._before(board, who, team)))
                        if gain < NOTICEABLE and (who not in seated or as_it_is):
                            break  # one with a seat may lose by other attacks: that is noted
                        self._offer(way, Plan(who, way.species, way.form, level, fast, charged), board, gain)

    def _before(self, board: Board, who: str, team: list[scout.Unit]) -> list[scout.Unit]:
        """The same party without the change. The engine combines the first few by each measure and may miss one that
        is there already: what could be done before is no gain."""
        return [self._unit(board, who, unit.mega) if unit.who == who else unit for unit in team]

    def _attacks(self, way: Way) -> list[tuple[str, tuple[str, ...]]]:
        """The sets of attacks worth asking about. A charged TM changes one of two attacks: either may stay."""
        own_fast, own = way.own()
        found = {}
        for fast, charged in self.pairs.get(way.key, {}):
            if charged == "+" or charged in own:
                sets = [own]
            elif len(own) > 1:
                sets = [tuple(charged if kept == lost else kept for kept in own) for lost in own]
            else:
                sets = [(charged,)]
            found.update(dict.fromkeys((fast, chosen) for chosen in sets if chosen))
        if own:
            found[own_fast, own] = None  # only stronger
        return list(found)

    def _offer(self, way: Way, plan: Plan, board: Board, gain: float) -> None:
        offer = self.offers.get(plan)
        if offer is None:
            price = price_of(self.data, way, plan, self.purse)
            if price is None:
                return
            offer = self.offers[plan] = Offer(plan, price, {})
        offer.guessed[board.boss] = gain

    def _gains(self, offer: Offer) -> tuple[dict[tuple, float], int]:
        """What it adds at each boss, by the best that is known and up to date, and how much is known everywhere."""
        gains, known, trust = {}, SHOWN, self.trust.get(offer.role, 1.0)
        for boss, guess in offer.guessed.items():
            board = self.boards[boss]
            if offer.shown.get(boss, (None,))[0] == board.turn:
                _, before, after = offer.shown[boss]
                gains[boss] = 0.0 if after is None else after["value"] - before
                continue
            if offer.fought.get(boss, (None,))[0] == board.turn:
                gain, known = offer.fought[boss][1], min(known, FOUGHT)
            else:
                gain, known = guess * (TRUST if guess > 0 else 1), GUESSED
            gains[boss] = gain * (trust if gain > 0 else 1)
        return gains, known

    def _worth(self, offer: Offer) -> float:
        return sum(self.boards[boss].weight * gain for boss, gain in self._gains(offer)[0].items())

    def _score(self, offer: Offer) -> float:
        return self._worth(offer) / offer.price.total

    # --- choosing

    def _next(self, group: str) -> Offer | None:
        """The offer with the most damage for its cost, as calculated; None when nothing is left. The one on top is
        looked at more closely, which may take it down again, until a calculated one is there or as good as there."""
        while True:
            step()
            offers = [offer for offer in self.offers.values() if self._worth(offer) >= LEAST_GAIN]
            if group == NOW:
                payable = [offer for offer in offers if self._payable(offer.price)]
                saving = self._top([offer for offer in offers if not self._payable(offer.price)])
                least = self._score(saving) * WAITING if saving else 0.0
                offers = [offer for offer in payable if self._score(offer) >= least
                          or not (offer.price.stardust or offer.price.lacking)]
            top = self._top(offers)
            if top is None:
                return None
            enough = self._score(top) * (1 - ALIKE)
            known = [offer for offer in offers if self._gains(offer)[1] == SHOWN and self._score(offer) >= enough]
            if known:
                return max(known, key=self._score)
            best = self._best_twin(top, offers)
            if self._gains(best)[1] == SHOWN:
                return best
            self._confirm(best)

    def _payable(self, price: Price) -> bool:
        return not price.unsure and not self.purse.missing(price)

    def _top(self, offers: list[Offer]) -> Offer | None:
        """The first one by damage for its cost, after its parties have fought. So have those of whoever could be the
        first if nothing of the estimate were lost: a fight takes little, and two that are close would else be in the
        wrong order."""
        def hopeful(offer):
            return self._score(offer) / (TRUST if self._gains(offer)[1] == GUESSED else 1), -offer.price.total

        while offers:
            top = max(offers, key=hopeful)
            if self._gains(top)[1] > GUESSED:
                return top
            self._fight(top)
            offers = [offer for offer in offers if self._worth(offer) >= LEAST_GAIN]
        return None

    def _fight(self, offer: Offer) -> None:
        """Lets the party that the estimate has in mind fight, with the change and without it."""
        plan = offer.plan
        for boss in offer.guessed:
            board = self.boards[boss]
            if board.turn in (offer.fought.get(boss, (None,))[0], offer.shown.get(boss, (None,))[0]):
                continue
            units = board.units_of(self.data, self._way(plan), plan.level, plan.fast, plan.charged, always=True)
            team = board.crew.best(plan.who, units)[1]
            value, before = board.ground.fought(team), board.now["value"]
            if value > before:
                before = max(before, board.ground.fought(self._before(board, plan.who, team)))
            gain = value - before
            offer.fought[boss] = board.turn, max(gain, 0.0) if self._harmless(plan, board) else gain

    def _harmless(self, plan: Plan, board: Board) -> bool:
        """Whether the present party is still there with this change: growing somebody else takes nothing away, and
        neither does growing a member that keeps its attacks."""
        way = self.ways[plan.who][0]  # as itself
        fast, charged = way.own()
        same = (plan.species, plan.fast, set(plan.charged)) == (way.species, fast, set(charged))
        return same or plan.who not in board.seated

    def _best_twin(self, picked: Offer, others: list[Offer]) -> Offer:
        """Another of the same species that would do as well for less, or better for the same (compare.judge): the
        check of docs/growth-analysis.md 3-7, before anybody is picked."""
        def row(offer):
            return {"gain": self._worth(offer), "cost": {"total": offer.price.total, "tms": {"elite": [], "event": []}},
                    "entry": self.box[offer.plan.who]}

        for offer in others:
            if offer is not picked and offer.role == picked.role:
                if self._gains(offer)[1] == GUESSED:
                    self._fight(offer)
                if compare.judge(row(offer), row(picked)) == compare.BETTER:
                    picked = offer
        return picked

    def _confirm(self, offer: Offer) -> None:
        """Calculates the parties with it, at every boss where the estimate expects a change. For other attacks that
        is also wherever it has a seat: it may do worse there."""
        who, before = offer.plan.who, self._gains(offer)[0]
        built = target(self.data, self.box[who], offer.plan)
        todo = [board for board in map(self.boards.get, offer.guessed)
                if offer.shown.get(board.boss, (None,))[0] != board.turn]
        label = growth._label(self.box[who])
        self.tell("confirm", 0, len(todo), label)
        for done, (board, found) in enumerate(self._played([(board, {who: built}) for board in todo]), 1):
            offer.shown[board.boss] = board.turn, *self._compared(offer.plan, board, found)
            self.tell("confirm", done, len(todo), label)
        after, trust = self._gains(offer)[0], self.trust.get(offer.role, 1.0)
        promised, found = (sum(board.weight * gains[board.boss] for board in todo) for gains in (before, after))
        self.trust[offer.role] = min(1.0, max(0.0, trust * found / promised)) if promised > 0 else trust
        self.state["checks"].append({
            "at": len(self.state["items"]), "plan": asdict(offer.plan), "trust": self.trust[offer.role],
            "shown": {_name(boss): list(shown) for boss, shown in offer.shown.items()}})
        self.keep()

    def _compared(self, plan: Plan, board: Board, found: dict) -> tuple[float, dict | None]:
        """What the change is good for at one boss: what could be done without it, and the party with it (None when the
        present one stays). Only what the party could not have done anyway is a gain."""
        now, harmless = board.now["value"], self._harmless(plan, board)
        if all(member["id"] != plan.who for member in found["party"]):  # it has no part in this
            return now, None if harmless or found["value"] >= now else found
        if harmless and found["value"] < now:
            return now, None
        if found["dodge"] != board.ground.dodge:
            floors, board = board.floors, self._board(board.boss, board.weight, found["dodge"])
            board.floors = floors
        # self.ways has it without the change.
        before = max(now, board.ground.fought(self._team(board, found["party"])))
        return min(before, found["value"]) if harmless else before, found

    def _recall(self) -> None:
        """What the state knows of the offers from before the stop."""
        bosses = {_name(boss): boss for boss in self.boards}
        for check in self.state["checks"]:
            offer = self.offers.get(_plan(check["plan"]))
            if offer is not None:
                offer.shown.update({bosses[name]: tuple(shown) for name, shown in check["shown"].items()})
                self.trust[offer.role] = check["trust"]

    def _take(self, offer: Offer, group: str) -> None:
        """The offer enters the list, and the box and the purse are what it leaves."""
        who, parties = offer.plan.who, {boss: offer.shown[boss][2] for boss in offer.guessed}
        parties = {boss: party for boss, party in parties.items() if party is not None}
        self.state["items"].append({**self._item(offer, group),
                                    "parties": {_name(boss): party for boss, party in parties.items()}})
        self.tell("item", len(self.state["items"]), 0, "")
        self.keep()
        self._grow(offer.plan, offer.price, group)
        for plan in [plan for plan in self.offers if plan.who == who]:
            del self.offers[plan]
        for boss, board in self.boards.items():
            board.front.add(who)
            if boss in parties:
                board.turn += 1
                self._settle(board, parties[boss])
                for other in self.offers.values():
                    other.guessed.pop(boss, None)
            self._estimate(board, self.ways if boss in parties else [who])
        for plan, other in list(self.offers.items()):  # the purse has changed
            step()
            price = price_of(self.data, self._way(plan), plan, self.purse)
            if price is None or not other.guessed:
                del self.offers[plan]
            else:
                other.price = price

    # --- what the user sees of an item

    def _item(self, offer: Offer, group: str) -> dict:
        plan, price, entry = offer.plan, offer.price, self.box[offer.plan.who]
        places = []
        for boss in offer.guessed:
            _, before, after = offer.shown[boss]
            board = self.boards[boss]
            if after is not None and abs(after["value"] - before) >= NOTICEABLE / 2:
                places.append({"name": compare.boss_name(boss), "weight": board.weight,
                               "before": round(before, 1), "after": round(after["value"], 1),
                               "joins": plan.who not in board.seated})
        places.sort(key=lambda place: -place["weight"] * (place["after"] - place["before"]))
        worth = self._worth(offer)
        score = worth / price.total
        above = next((item for item in reversed(self.state["items"]) if item["group"] == group), None)
        return {
            "group": group, "plan": {**asdict(plan), "charged": list(plan.charged)}, "price": asdict(price),
            "label": growth._label(entry), "total": price.total, "gain": round(worth, 1), "score": score,
            "look": {**{key: entry.get(key) for key in ("dex", "form", "shiny")}, "name": entry["species"],
                     "types": (self.data.types or {}).get(f"{entry.get('dex')}|{compare._form(entry)}", [])},
            "steps": steps(self.data, entry, plan, price.asked), "bill": self.purse.bill(price, rare=group == NOW),
            "alike": above is not None and abs(above["score"] - score) <= ALIKE * above["score"],
            "places": places, "reason": reason(places)}


def _within(limit: Plan, way: Way, level: float, fast: str, charged: tuple[str, ...]) -> bool:
    """Whether a change leads to `limit` and not past it: everything is as it is now or as it would be there."""
    own_fast, own_charged = way.own()
    return (level <= limit.level and (not way.evolves or (way.species, way.form) == (limit.species, limit.form))
            and fast in (own_fast, limit.fast) and set(charged) in (set(own_charged), set(limit.charged)))


def _plan(raw: dict) -> Plan:
    return Plan(**{**raw, "charged": tuple(raw["charged"])})


def reason(places: list[dict]) -> str:
    """Why, in one sentence out of the numbers."""
    better = [place for place in places if place["after"] > place["before"]]
    worse = [place for place in places if place["after"] < place["before"]]
    joins, stays = sum(place["joins"] for place in better), sum(not place["joins"] for place in better)
    parts = [f"보스 {stays}종에서 이미 드는 파티가 더 세지고" if stays else "",
             f"보스 {joins}종에서 새로 파티에 들어가고" if joins else ""]
    text = ", ".join(part for part in parts if part)
    first = better[0]
    text = f"{text}, 가장 크게는 {first['name']}에서 {first['before']:g} → {first['after']:g}%가 됩니다."
    if worse:
        text += f" 대신 {worse[-1]['name']}{' 등' if len(worse) > 1 else ''}에서는 조금 약해집니다."
    return text
