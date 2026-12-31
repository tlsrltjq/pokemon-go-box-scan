"""The data folder that a phone app starts its trial with (docs/phone-apps.md 8.7): what the app's Python needs to
show a screen and to calculate a recommendation, and nothing else. The app carries it and copies it into its own
data folder.

    python harness/phone_seed.py made-up OUT        a made-up box and made-up game data (tests, GitHub); with
                                                    --bosses 12 also so many made-up raids for today, with --box 0
                                                    nobody's box, as `game` does
    python harness/phone_seed.py copy DATA OUT      this computer's boxes and game data, for the owner's own phone
    python harness/phone_seed.py game DATA OUT      this computer's game data and nobody's box, for a release

All write OUT/seed.json: when it was made, whether it is made up, and the boss whose recommendation the trial
times. A copy holds the owner's box. It goes into the owner's own build of the app and nowhere else: never into
the repository, a test or anything that GitHub builds. Game data alone holds nothing of a person's, but it was
collected by others (boxscan/gamedata): whether an app may bring it to the public is the owner's decision
(docs/market-research.md 6)."""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from boxscan.battle import bosses  # noqa: E402
from boxscan.box import profiles  # noqa: E402
from boxscan.box.box import DATABASE, BoxStore  # noqa: E402
from boxscan.gamedata import level, reference, sprites  # noqa: E402
from boxscan.gamedata.reference import BaseStats, Reference  # noqa: E402

STAMP = "seed.json"
MADE_UP = "0" * 12  # the made-up game data's version. One is 12 hex digits, or no backup takes it (box/backup.py)
TIER = "5"
BOSS = "그란돈"  # the boss of the times in docs/phone-apps.md 8, when the game data has it
# The saved lists that the screens read. Each folder has a `current` file that names the snapshot in use.
LISTS = ("raid-bosses", "events", "releases", "availability", "research")
TYPES = ["NORMAL", "FIGHTING", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL",
         "FIRE", "WATER", "GRASS", "ELECTRIC", "PSYCHIC", "ICE", "DRAGON", "DARK", "FAIRY"]


def _made_up_data(species: int, box: int, seed: int) -> tuple[Reference, list[dict], str]:
    """Game data and box entries in the shape the raid engine reads, from a fixed seed. No game data: the species
    are 가상몬1…, the moves 기술0…, and every number comes from the seed. The last species is the boss."""
    rng = random.Random(seed)
    chart = {a: {d: rng.choice((0.625, 1.0, 1.0, 1.0, 1.6)) for d in TYPES} for a in TYPES}
    moves, names, fast_of, charged_of = {}, {}, {}, {}
    for kind in TYPES:
        fast_of[kind], charged_of[kind] = [], []
        for n in range(2):
            move = f"{kind}_{n}_FAST"
            length = rng.choice((500, 1000, 1500))
            moves[move] = {"type": kind, "power": float(length // 100 + rng.randrange(4)),
                           "energy": length // 100 + rng.randrange(3), "duration_ms": length,
                           "damage_start_ms": length - 250}
            fast_of[kind].append(move)
        for n, cost in enumerate((-33, -50, -100)):
            move = f"{kind}_{n}_CHARGED"
            length = rng.choice((2000, 2500, 3000, 3500))
            moves[move] = {"type": kind, "power": float(-cost + 20 + rng.randrange(40)), "energy": cost,
                           "duration_ms": length, "damage_start_ms": length - 600}
            charged_of[kind].append(move)
    for number, move in enumerate(moves):
        names[move] = f"기술{number}"
    stats, learnsets, types, korean = {}, {}, {}, {}
    for number in range(1, species + 2):
        own = rng.sample(TYPES, rng.choice((1, 2)))
        stats[number] = [BaseStats(number, f"Made{number}", "Normal", rng.randrange(120, 300),
                                   rng.randrange(100, 250), rng.randrange(120, 300))]
        types[f"{number}|Normal"] = own
        other = rng.choice(TYPES)
        learnsets[f"{number}|Normal"] = {
            "fast": [rng.choice(fast_of[own[0]]), rng.choice(fast_of[other])],
            "charged": [rng.choice(charged_of[own[0]]), rng.choice(charged_of[own[-1]]),
                        rng.choice(charged_of[other])]}
        korean[f"가상몬{number}"] = number
    cpm = {1 + i / 2: round(0.1 + 0.0137 * i, 6) for i in range(0, 99)}
    battle = {"sameTypeAttackBonusMultiplier": 1.2, "maximumEnergy": 100, "energyDeltaPerHealthLost": 0.5,
              "swapDurationMs": 1000, "enemyAttackInterval": 1.5, "bossEnergyRegenerationPerHealthLost": 0.5}
    data = Reference(MADE_UP, "2026-12-23T00:00:00+00:00", stats, cpm, korean, move_names=names,
                     move_power={k: v["power"] for k, v in moves.items()}, learnsets=learnsets, types=types,
                     move_stats=moves, type_chart=chart, weather={"CLEAR": ["FIRE", "GRASS"], "RAINY": ["WATER"]},
                     battle=battle)
    entries = []
    for _ in range(box):
        kind = rng.randrange(1, species + 1)
        learnset = learnsets[f"{kind}|Normal"]
        charged = rng.sample(sorted(set(learnset["charged"])), 1)
        iv = {"attack": rng.randrange(16), "defense": rng.randrange(16), "stamina": rng.randrange(16)}
        reached, fast, (base,) = rng.randrange(40, 101) / 2, rng.choice(learnset["fast"]), stats[kind]
        entries.append({
            "species": f"가상몬{kind}", "iv": iv,
            "cp": level.cp(base, iv, cpm[reached]), "max_hp": level.hp(base, iv, cpm[reached]),
            "level": {"value": reached, "status": level.RESOLVED},
            "moves": {"fast": {"name": names[fast], "move_id": fast},
                      "charged": [{"name": names[move], "move_id": move} for move in charged]}})
    return data, entries, f"가상몬{species + 1}"


def _fresh(out: Path) -> None:
    """An empty folder to write into. A seed made before is replaced; any other folder with files is left alone."""
    if out.exists() and any(out.iterdir()):
        if not (out / STAMP).is_file():
            raise ValueError(f"{out}: 비어 있지 않고 전에 만든 시험 데이터도 아닙니다. 다른 폴더를 주세요.")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)


def _stamp(out: Path, made_up: bool, boss: str, box: int, version: str) -> dict:
    info = {"made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "made_up": made_up, "boss": boss,
            "tier": TIER, "box": box, "reference": version}
    (out / STAMP).write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return info


def made_up(out: Path, species: int = 150, box: int = 300, seed: int = 20261223, raids: int = 0) -> dict:
    """A data folder with one profile (시험), its made-up box and made-up game data, and so many raids for today. A box
    of 0: no profile either."""
    _fresh(out)
    data, entries, boss = _made_up_data(species, box, seed)
    folder = reference.root(out) / data.version
    folder.mkdir(parents=True)
    (folder / reference.DERIVED).write_text(json.dumps(reference.to_json(data), ensure_ascii=False),
                                            encoding="utf-8")
    (reference.root(out) / "current").write_text(data.version, encoding="utf-8")
    if entries:
        store = BoxStore(profiles.folder(out, profiles.create(out, "시험")["id"]))
        for values in entries:
            store.add(values, note="made up")
    if raids:
        _made_up_raids(out, species, raids)
    return _stamp(out, True, boss, len(entries), data.version)


def _made_up_raids(out: Path, species: int, count: int) -> None:
    """Today's list as its source writes it (battle/bosses.py), with made-up species in the three common tiers."""
    tiers = {level: [{"id": f"MADE{number}", "names": {"Korean": f"가상몬{number}"}}
                     for number in range(species - place, max(species - count, 0), -3)]
             for place, level in enumerate(("lvl5", "lvl3", "lvl1"))}
    lists = {"raidboss.json": tiers, "maxbattles.json": {}}
    bosses.update(out, fetch=lambda url: json.dumps({"currentList": lists[url.rsplit("/", 1)[1]]}).encode())


def _snapshot(source: Path) -> str | None:
    """The folder that `current` names, when it is a plain name of a folder that is there."""
    try:
        name = (source / "current").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    plain = name and name not in (".", "..") and not any(mark in name for mark in "/\\:")
    return name if plain and (source / name).is_dir() else None


def _version(data_dir: Path) -> str:
    version = reference.current_version(data_dir)
    if version is None:
        raise ValueError(f"{data_dir}: 기준 데이터가 없습니다. `python -m boxscan reference update`로 먼저 받으세요.")
    return version


def copy(data_dir: Path, out: Path) -> dict:
    """The owner's data as a phone needs it: every profile's box, the game data (_game_data), the Max Battle tiers
    that the owner has set, and the Pokémon pictures. Scans, frames, backups and saved recommendations stay on the
    computer."""
    data_dir = data_dir.resolve()
    version = _version(data_dir)
    listed = [p for p in profiles.listing(data_dir)
              if (data_dir / profiles.FOLDER / p["id"] / DATABASE).is_file()]
    if not listed:
        raise ValueError(f"{data_dir}: 박스가 있는 프로필이 없습니다.")
    _fresh(out)
    (out / profiles.FILE).write_text(json.dumps({"profiles": listed}, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    counts = []
    for profile in listed:
        source = data_dir / profiles.FOLDER / profile["id"] / DATABASE
        target = out / profiles.FOLDER / profile["id"] / DATABASE
        target.parent.mkdir(parents=True)
        # SQLite's own copy: whole even while the computer's program has the box open.
        with closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as old, \
                closing(sqlite3.connect(target)) as new:
            old.backup(new)
            # As the box lists them: an entry that was removed stays in the file for the history, not in the box.
            counts.append(new.execute("SELECT count(*) FROM pokemon WHERE deleted_at IS NULL").fetchone()[0])
    _game_data(data_dir, out, version)
    tiers = Path("raid-bosses", "max-tiers.json")  # what the owner saw in the game and set by hand
    if (data_dir / tiers).is_file() and (out / tiers).parent.is_dir():
        shutil.copy2(data_dir / tiers, out / tiers)
    if (data_dir / "sprites").is_dir():
        shutil.copytree(data_dir / "sprites", out / "sprites")
    return _stamp(out, False, _boss(out), counts[0], version)


def game(data_dir: Path, out: Path) -> dict:
    """The game data (_game_data) without a profile, a box or pictures: the app begins with an empty box of its own.
    The pictures are of the game's Pokémon and somebody else's, so an app for others does without them."""
    data_dir = data_dir.resolve()
    version = _version(data_dir)
    _fresh(out)
    _game_data(data_dir, out, version)
    return _stamp(out, False, _boss(out), 0, version)


def pictures_left(data_dir: Path) -> int:
    """How many Pokémon pictures nobody has looked for on this computer yet. The app fetches none by itself."""
    return sprites.status(data_dir, sprites.known(reference.load(data_dir)))["missing"]


def _game_data(data_dir: Path, out: Path, version: str) -> None:
    """The game data that the program reads (not the downloaded originals, 20 MB), and the saved boss lists and
    calendars."""
    folder = reference.root(out) / version
    folder.mkdir(parents=True)
    for name in (reference.DERIVED, "manifest.json"):
        if (reference.root(data_dir) / version / name).is_file():
            shutil.copy2(reference.root(data_dir) / version / name, folder / name)
    if reference.outdated(json.loads((folder / reference.DERIVED).read_text(encoding="utf-8"))):
        # The computer's program has not been started since the update. The app cannot mend it: it has no originals.
        reference.rebuild(data_dir, folder)
    (reference.root(out) / "current").write_text(version, encoding="utf-8")
    for name in LISTS:
        if (snapshot := _snapshot(data_dir / name)) is not None:
            shutil.copytree(data_dir / name / snapshot, out / name / snapshot)
            (out / name / "current").write_text(snapshot, encoding="utf-8")


def _boss(out: Path) -> str:
    """The boss that the trial times: BOSS, or the first one that the game data knows."""
    data = reference.load(out)
    return BOSS if data.forms(BOSS) else sorted(name for name, number in data.korean_names.items()
                                               if number in data.stats)[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="The data folder a phone app starts its trial with.")
    kinds = parser.add_subparsers(dest="kind", required=True)
    made = kinds.add_parser("made-up", help="a made-up box and made-up game data")
    made.add_argument("out", type=Path)
    made.add_argument("--species", type=int, default=150)
    made.add_argument("--box", type=int, default=300)
    made.add_argument("--bosses", type=int, default=0)
    for kind, holds in (("copy", "this computer's boxes and game data"), ("game", "this computer's game data, no box")):
        copied = kinds.add_parser(kind, help=holds)
        copied.add_argument("data", type=Path)
        copied.add_argument("out", type=Path)
    asked = parser.parse_args()
    try:
        info = (made_up(asked.out, asked.species, asked.box, raids=asked.bosses) if asked.kind == "made-up"
                else {"copy": copy, "game": game}[asked.kind](asked.data, asked.out))
    except ValueError as error:
        sys.exit(str(error))
    size = sum(path.stat().st_size for path in asked.out.rglob("*") if path.is_file())
    print(f"{asked.out}: {'made-up' if info['made_up'] else 'copied'} seed, box {info['box']}, "
          f"reference {info['reference']}, {size / 1e6:.1f} MB")
    if asked.kind == "copy" and (left := pictures_left(asked.data)):
        # To the error output: it writes a letter that the console does not know as \x…, where the other one stops.
        print(f"{left} pictures are not in it: press 포켓몬 이미지 받기 on the computer's page of the box, "
              "and then make this again", file=sys.stderr)


if __name__ == "__main__":
    main()
