"""The raid engine against DialgaDex (docs/raid-validation.md).

Game data below is copied from the game master (base stats, moves, type chart entries the cases use).
The DialgaDex numbers were computed on 2026-12-07 with its own page functions (GetDPS with real
damage, GetSpecificY for the boss's moveset, level 40, IV 15/15/15, raid tier 5). DialgaDex is a
closed-form estimate and the engine a simulation, so only stats are expected to match exactly; the
engine's damage per second is held within a band of DialgaDex's.
"""
import unittest

from boxscan.battle import raid
from boxscan.gamedata.reference import BaseStats, Reference

STATS = {  # Korean name: (dex, attack, defense, stamina, types)
    "마기라스": (248, 251, 207, 225, ["ROCK", "DARK"]),
    "뮤츠": (150, 300, 182, 214, ["PSYCHIC"]),
    "가이오가": (382, 270, 228, 205, ["WATER"]),
    "그란돈": (383, 270, 228, 205, ["GROUND"]),
    "맘모꾸리": (473, 247, 146, 242, ["ICE", "GROUND"]),
    "레쿠쟈": (384, 284, 170, 213, ["DRAGON", "FLYING"]),
    "다크라이": (491, 285, 198, 172, ["DARK"]),
    "괴력몬": (68, 234, 159, 207, ["FIGHTING"]),
}
MOVES = {
    "BITE_FAST": ("DARK", 6, 4, 500, 300),
    "BRUTAL_SWING": ("DARK", 65, -33, 2000, 1300),
    "PSYCHO_CUT_FAST": ("PSYCHIC", 4, 7, 500, 270),
    "PSYCHIC": ("PSYCHIC", 95, -50, 3000, 1500),
    "WATERFALL_FAST": ("WATER", 13, 7, 1000, 750),
    "ORIGIN_PULSE": ("WATER", 120, -100, 1500, 1200),
    "MUD_SHOT_FAST": ("GROUND", 4, 6, 500, 250),
    "EARTHQUAKE": ("GROUND", 140, -100, 3500, 2600),
    "POWDER_SNOW_FAST": ("ICE", 6, 15, 1000, 850),
    "AVALANCHE": ("ICE", 85, -50, 2500, 1500),
    "DRAGON_TAIL_FAST": ("DRAGON", 14, 8, 1000, 750),
    "OUTRAGE": ("DRAGON", 110, -50, 4000, 2600),
    "SNARL_FAST": ("DARK", 11, 13, 1000, 750),
    "SHADOW_BALL": ("GHOST", 100, -50, 3000, 2400),
    "CONFUSION_FAST": ("PSYCHIC", 19, 14, 1500, 500),
    "FOCUS_BLAST": ("FIGHTING", 140, -100, 3500, 3000),
    "COUNTER_FAST": ("FIGHTING", 13, 9, 1000, 800),
    "DYNAMIC_PUNCH": ("FIGHTING", 85, -50, 2500, 1000),
}
EFFECTIVE = {  # attack type: {defender type: multiplier}, entries other than 1.0
    "DARK": {"DARK": 0.625, "FIGHTING": 0.625, "PSYCHIC": 1.6},
    "DRAGON": {"DRAGON": 1.6},
    "FIGHTING": {"DARK": 1.6, "FLYING": 0.625, "ICE": 1.6, "PSYCHIC": 0.625, "ROCK": 1.6},
    "GHOST": {"DARK": 0.625, "PSYCHIC": 1.6},
    "GROUND": {"FLYING": 0.390625, "ROCK": 1.6},
    "ICE": {"DRAGON": 1.6, "FLYING": 1.6, "GROUND": 1.6, "ICE": 0.625, "WATER": 0.625},
    "PSYCHIC": {"DARK": 0.390625, "FIGHTING": 1.6, "PSYCHIC": 0.625},
    "WATER": {"DRAGON": 0.625, "GROUND": 1.6, "ROCK": 1.6, "WATER": 0.625},
}
BATTLE = {"sameTypeAttackBonusMultiplier": 1.2, "maximumEnergy": 100, "energyDeltaPerHealthLost": 0.5,
          "swapDurationMs": 1000, "enemyAttackInterval": 1.5, "bossEnergyRegenerationPerHealthLost": 0.5,
          "dodgeDurationMs": 500, "dodgeDamageReductionPercent": 0.75}

# attacker, its moves, boss, the boss's moves; DialgaDex attack / defense of the attacker and the boss,
# damage per second (rounded damage) and total damage before fainting.
CASES = [
    ("마기라스", "BITE_FAST", "BRUTAL_SWING", "뮤츠", "PSYCHO_CUT_FAST", "PSYCHIC",
     (210.2198, 175.4466, 248.8500, 155.6300), 26.019, 1240.6),
    ("가이오가", "WATERFALL_FAST", "ORIGIN_PULSE", "그란돈", "MUD_SHOT_FAST", "EARTHQUAKE",
     (225.2355, 192.0429, 225.1500, 191.9700), 20.908, 318.5),
    ("맘모꾸리", "POWDER_SNOW_FAST", "AVALANCHE", "레쿠쟈", "DRAGON_TAIL_FAST", "OUTRAGE",
     (207.0586, 127.2383, 236.2100, 146.1500), 40.665, 567.1),
    ("다크라이", "SNARL_FAST", "SHADOW_BALL", "뮤츠", "CONFUSION_FAST", "FOCUS_BLAST",
     (237.0900, 168.3339, 248.8500, 155.6300), 23.913, 225.1),
    ("괴력몬", "COUNTER_FAST", "DYNAMIC_PUNCH", "다크라이", "SNARL_FAST", "SHADOW_BALL",
     (196.7847, 137.5122, 237.0000, 168.2700), 22.975, 388.0),
]
DPS_BAND = 0.06  # 2026-12-07: the engine was within -4.1 % .. +5.0 %


def reference() -> Reference:
    types = sorted({t for *_, ts in STATS.values() for t in ts} | {m[0] for m in MOVES.values()})
    chart = {a: {d: EFFECTIVE.get(a, {}).get(d, 1.0) for d in types} for a in types}
    stats = {dex: [BaseStats(dex, name, "Normal", a, d, s)] for name, (dex, a, d, s, _) in STATS.items()}
    move_stats = {m: {"type": t, "power": float(p), "energy": e, "duration_ms": dur, "damage_start_ms": start}
                  for m, (t, p, e, dur, start) in MOVES.items()}
    every = {"fast": [m for m in MOVES if m.endswith("_FAST")], "charged": [m for m in MOVES if not m.endswith("_FAST")]}
    return Reference("dialgadex-check", "", stats, {40.0: 0.7903}, {n: v[0] for n, v in STATS.items()},
                     move_names={m: m for m in MOVES}, move_power={m: float(v[1]) for m, v in MOVES.items()},
                     learnsets={f"{v[0]}|Normal": every for v in STATS.values()},
                     types={f"{v[0]}|Normal": v[4] for v in STATS.values()}, move_stats=move_stats,
                     type_chart=chart, weather={}, battle=BATTLE)


def fighter(data: Reference, name: str, fast: str, charged: str, key: str = "") -> raid.Fighter:
    entry = {"id": name + key, "species": name, "iv": {"attack": 15, "defense": 15, "stamina": 15},
             "level": {"value": 40.0}, "moves": {"fast": {"move_id": fast}, "charged": [{"move_id": charged}]}}
    result, reason = raid.attacker(data, entry)
    assert result is not None, reason
    return result


class DialgaDexComparisonTests(unittest.TestCase):
    def test_attacker_and_boss_stats_match(self):
        data = reference()
        for name, fast, charged, boss_name, _, _, expected, _, _ in CASES:
            with self.subTest(name=name, boss=boss_name):
                me, foe = fighter(data, name, fast, charged), raid.boss(data, boss_name, "5")
                for got, want in zip((me.attack, me.defense, foe["attack"], foe["defense"]), expected):
                    self.assertAlmostEqual(got, want, places=3)
                self.assertEqual(foe["hp"], 15000)

    def test_damage_per_second_once_the_boss_has_energy_is_near_dialgadex(self):
        # Six copies in a row: from the second on, each meets the boss with the energy it has built up,
        # which is closer to DialgaDex's steady state than a lone first Pokémon facing a boss at 0 energy.
        data = reference()
        for name, fast, charged, boss_name, boss_fast, boss_charged, _, dps, _ in CASES:
            with self.subTest(name=name, boss=boss_name):
                foe = raid.boss(data, boss_name, "5")
                foe["hp"] = 10 ** 7  # nobody defeats it; only the rates matter
                fast_move = next(m for m in foe["fast"] if m.move_id == boss_fast)
                charged_move = next(m for m in foe["charged"] if m.move_id == boss_charged)
                party = [(fighter(data, name, fast, charged, str(i)), 0) for i in range(6)]
                run = raid.simulate(data, party, foe, fast_move, charged_move, 3000)
                later = run["members"][1:]
                engine_dps = sum(m["damage"] for m in later) / sum(m["time_ms"] for m in later) * 1000
                self.assertLess(abs(engine_dps / dps - 1), DPS_BAND, f"엔진 {engine_dps:.2f}, DialgaDex {dps}")


if __name__ == "__main__":
    unittest.main()
