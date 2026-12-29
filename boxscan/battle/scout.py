"""What somebody would add to the party against one boss, by estimate (육성 목록 뽑기, docs/growth-list.md).

raid.recommend finds the best party of a box in about a second. Asking it about every Pokémon at every level with
every move it can learn would take hours, so the list asks here first, in four steps of growing cost:

- pace and staying power by calculation, in microseconds: who comes near the best of the box at all (front, floors);
- a fight alone against each moveset of the boss, about a millisecond for all of them (alone);
- the party with them in somebody's place, put together from those fights the way the engine's own search does
  (raid._estimate): what the party would gain (Crew.best);
- a fight of that one party from beginning to end, about ten milliseconds (fought). The step before takes everybody
  to meet a fresh boss; one that faints at the first charged attack does worse as the third of a party.

All of it only decides what is worth a real calculation. The list takes what raid.recommend then confirms."""
import copy
import math
from dataclasses import dataclass

from ..gamedata.reference import Reference
from . import raid
from .common import Move, step

REJOIN_S = 10  # the user's rule (docs/growth-analysis.md 1): when all have fainted the same six come back
FRONT = 30  # by each measure: whom the engine gets to see. It combines the best 12 by each (raid._shortlist)
FRONT_MEGAS = 10  # of which it combines 4
BENCH, BENCH_MEGAS = 4, 2  # by each measure: who may take the seat of a member that a change has made weaker
NEAR, NEAR_MEGA = 0.97, 0.93  # of the sixth best of the box, and of its best mega: who falls short gets no seat

Runs = list[tuple[int, int]]  # for each moveset of the boss: my damage until I faint, and how long that takes (ms)


@dataclass
class Unit:
    """One Pokémon with the attacks it would use, and how it does alone."""
    fighter: raid.Fighter  # with one charged attack
    runs: Runs

    def __post_init__(self):
        self.who, self.mega = self.fighter.key, bool(self.fighter.info["mega"])
        self.pace = sum(dealt / alive for dealt, alive in self.runs) / len(self.runs)  # damage per second
        self.rank = sum(dealt for dealt, _ in self.runs), -sum(alive for _, alive in self.runs)  # of its attacks


class Ground:
    """One boss, fought alone in one way: its charged attacks dodged or taken."""

    def __init__(self, data: Reference, boss: tuple, dodge: bool = True):
        species, tier, form, temp, shadow = boss
        self.data, self.dodge = data, dodge
        self.foe = raid.boss(data, species, tier, form, temp)
        if shadow:
            self.foe["shadow"] = raid._shadow_settings({}, tier, temp)
        self.scenarios = raid._scenarios(self.foe, None, None)
        self.limit_s = raid.RULESET["tiers"][tier]["time_limit"]
        self._rates: dict[tuple, float] = {}
        self._worn: dict[tuple, float] = {}

    def _rate(self, fighter: raid.Fighter, move: Move) -> float:
        """What one use of the move deals for each point of attack."""
        mega = fighter.info.get("mega")
        key = (move.move_id, move.bonus, tuple(fighter.types), bool(mega) and tuple(mega["boost_types"]))
        if key not in self._rates:
            own = self.data.battle["sameTypeAttackBonusMultiplier"] if move.type in fighter.types else 1.0
            effective = math.prod(self.data.type_chart[move.type][t] for t in self.foe["types"])
            self._rates[key] = 0.5 * move.power / self.foe["defense"] * own * effective * raid.mega_bonus(fighter, move)
        return self._rates[key]

    def pace(self, fighter: raid.Fighter, fast: Move, charged: Move) -> float:
        """Damage per second of these two attacks by calculation, as if nothing hit back (raid._theoretical_dps)."""
        uses = math.ceil(-charged.energy / max(fast.energy, 1))
        dealt = (uses * (math.floor(self._rate(fighter, fast) * fighter.attack) + 1)
                 + math.floor(self._rate(fighter, charged) * fighter.attack) + 1)
        return dealt * 1000 / (uses * fast.duration_ms + charged.duration_ms)

    def staying(self, fighter: raid.Fighter) -> float:
        """How long it lasts, compared with others: what it can take against what the boss's moves do to its types."""
        key = tuple(fighter.types)
        if key not in self._worn:
            chart, own = self.data.type_chart, self.data.battle["sameTypeAttackBonusMultiplier"]
            self._worn[key] = sum(
                move.power / (move.duration_ms + 2000) * (own if move.type in self.foe["types"] else 1.0)
                * math.prod(chart[move.type][t] for t in key) for pair in self.scenarios for move in pair)
        return fighter.defense * fighter.hp / max(self._worn[key], 1e-9)

    def alone(self, fighter: raid.Fighter, fast: Move, charged: Move) -> Unit:
        """It fights alone, against every moveset of the boss."""
        step()
        one = copy.copy(fighter)
        one.fast, one.charged = fast, [charged]
        runs = [raid.simulate(self.data, [(one, 0)], self.foe, a, b, self.limit_s, "", dodge=self.dodge)
                for a, b in self.scenarios]
        return Unit(one, [(run["damage"], max(run["members"][0]["time_ms"], 1)) for run in runs])

    def worth(self, team: list[Unit]) -> float:
        """What the party does, estimated: the damage within the time limit in % of the boss's HP, and more than 100
        when it is beaten early (compare._value counts the same way)."""
        limit, hp, target = int(self.limit_s * 1000), self.foe["hp"], self.foe["hp"]
        swap, back = self.data.battle["swapDurationMs"], REJOIN_S * 1000
        shadow, calm = self.foe.get("shadow"), 1.0
        if shadow:  # nobody enrages it alone. A party does: from there on its defense takes most of the damage
            calm = 1 - shadow["enrage_at"]
            target = hp * (calm + (1 - calm) * shadow["defense"])
        team = sorted(team, key=lambda unit: -unit.pace)  # the order of raid._best_parties
        total = 0.0
        for runs in zip(*[unit.runs for unit in team]):
            beaten, dealt, end = raid._estimate(runs, limit, swap, back, target)
            share = dealt / hp
            total += limit / max(end, 1000) if beaten else share if share <= calm else \
                calm + (share - calm) / shadow["defense"]
        return total / len(self.scenarios) * 100

    def fought(self, team: list[Unit]) -> float:
        """The same, with the party fighting from the beginning to the time limit."""
        step()
        party = [(unit.fighter, 0) for unit in sorted(team, key=lambda unit: -unit.pace)]
        total = 0.0
        for a, b in self.scenarios:
            run = raid.simulate(self.data, party, self.foe, a, b, self.limit_s, "", REJOIN_S, dodge=self.dodge)
            total += self.limit_s / max(run["end_ms"] / 1000, 1) if run["defeated"] else run["damage"] / self.foe["hp"]
        return total / len(self.scenarios) * 100


@dataclass
class Crew:
    """The present party at a boss, and who could step in."""
    ground: Ground
    team: list[Unit]
    bench: list[Unit]  # present ones that are not in the team, one unit each, the best first
    size: int  # how many a party has: six, or fewer when the box has fewer

    def __post_init__(self):
        self.value = self.ground.worth(self.team) if self.team else 0.0

    def best(self, who: str, units: list[Unit]) -> tuple[float, list[Unit]]:
        """The best party by estimate when one Pokémon is these `units` from now on (as itself, as its mega): in its
        own seat when it has one, else in anybody's. The bench takes the seat when it does better there."""
        others = [unit for unit in self.team if unit.who != who]
        bench = [unit for unit in self.bench if unit.who != who]
        found = [self._filled(others, bench)]  # without it: the present party when it has no seat
        for unit in units:
            rest = [other for other in others if not (unit.mega and other.mega)]
            if len(rest) < self.size:
                found.append(self._filled([*rest, unit], bench))
            else:
                found += [self._valued([*rest[:seat], *rest[seat + 1:], unit]) for seat in range(len(rest))]
        return max(found, key=lambda party: party[0])

    def _valued(self, team: list[Unit]) -> tuple[float, list[Unit]]:
        return (self.ground.worth(team) if team else 0.0), team

    def _filled(self, team: list[Unit], bench: list[Unit]) -> tuple[float, list[Unit]]:
        """The empty seats go to those of the bench who do best there, one after the other."""
        while len(team) < self.size:
            fit = [unit for unit in bench if all(unit.who != other.who for other in team)
                   and not (unit.mega and any(other.mega for other in team))]
            if not fit:
                break
            team = max(([*team, unit] for unit in fit), key=self.ground.worth)
        return self._valued(team)


def moves_of(fighter: raid.Fighter) -> list[tuple[Move, Move]]:
    return [(fighter.fast, charged) for charged in fighter.charged]


def front(ground: Ground, fighters: list[raid.Fighter]) -> set[str]:
    """Those among whom the best party is: the first ones by pace and by the damage until they faint, as calculated,
    a wide margin beyond those that the engine combines."""
    best = {}
    for fighter in fighters:
        pace = max(ground.pace(fighter, fast, charged) for fast, charged in moves_of(fighter))
        best[fighter.key, bool(fighter.info["mega"])] = (pace, pace * ground.staying(fighter))
    chosen = set()
    for mega, many in ((False, FRONT), (True, FRONT_MEGAS)):
        kind = [key for key in best if key[1] == mega]
        for measure in (0, 1):
            chosen.update(who for who, _ in sorted(kind, key=lambda key: -best[key][measure])[:many])
    return chosen


def tough(fighter: raid.Fighter) -> float:
    """What pace is multiplied with for the second measure of the floors: bulk counts, much less than attack."""
    return (fighter.defense * fighter.hp) ** 0.25


def floors(ground: Ground, fighters: list[raid.Fighter]) -> dict[bool, tuple[float, float]]:
    """What somebody must reach at this boss, by pace or by pace and bulk, to come into question: near the sixth of
    the box as it is, and as a mega near the best one."""
    marks = {False: [], True: []}
    for fighter in fighters:
        pace = max(ground.pace(fighter, fast, charged) for fast, charged in moves_of(fighter))
        marks[bool(fighter.info["mega"])].append((pace, pace * tough(fighter)))
    out = {}
    for mega, place, share in ((False, raid.PARTY_SIZE, NEAR), (True, 1, NEAR_MEGA)):
        out[mega] = tuple(sorted((mark[measure] for mark in marks[mega]), reverse=True)[place - 1] * share
                          if len(marks[mega]) >= place else 0.0 for measure in (0, 1))
    return out
