"""Group time-ordered frame readings by individual and vote each field across the group's frames.

Split off fields.py on 2026-12-10 (review checklist 3-1 (다)): fields.py reads one frame, this module
puts frames together. Every value stays a candidate with its source frames.
"""
import difflib
from collections import Counter

from . import hangul
from .fields import MAX_FIXED


def vote(values: list) -> dict | None:
    if not values:
        return None
    (value, count), = Counter(values).most_common(1)
    return {"value": value, "votes": count, "observations": len(values)}


def group_frames(frames: list[dict]) -> list[dict]:
    """Split a time-ordered frame list where a confident value changes.

    A new group starts when a frame shows a CP, max HP, species or normal attack that conflicts
    with the group so far and the next frame with such a value conflicts too. A single unmatched
    reading (for example a cropped CP) stays in the group. Users must confirm the boundaries.

    The normal attack matters when the user swipes to the next Pokémon while scrolled down: its
    moves show first, before its CP is on screen, and must not join the previous Pokémon.
    """
    groups: list[list[dict]] = []
    for index, frame in enumerate(frames):
        current = groups[-1] if groups else None
        if current is None:
            groups.append([frame])
        elif _conflicts(current, frame) and _confirmed(current, frames[index + 1:]):
            groups.append([frame])
        else:
            current.append(frame)
    return [_summarize(group) for group in groups]


def _confirmed(group: list[dict], following: list[dict]) -> bool:
    """Whether the next frame with a value also conflicts with the group.

    A frame that shows only moves (the screen scrolled down) settles nothing when its normal attack
    neither conflicts with nor matches the group's: with one Pokémon every 5 seconds the group often
    has a single moves reading, too few to conflict. Such a frame is skipped and the next frame
    decides (2026-11-29 recordings: the new Pokémon's first detail frame and its moves joined the
    previous one, so their moves were missing or crossed over).
    """
    for frame in following:
        if any(_value(frame, key) is not None for key in ("cp", "max_hp", "species", "code")):
            return _conflicts(group, frame)
        fast = _value(frame, "fast")
        if fast is None:
            continue
        if _conflicts(group, frame):
            return True
        seen = vote([v for f in group if (v := _value(f, "fast")) is not None])
        if seen and seen["value"] == fast:
            return False
    return False


def _cropped_cp(a: int, b: int) -> bool:
    """One CP is the other with its last digit cut off (2787 read as 278): the sprite or a sparkle
    covered the end of the number for a while (2026-11-30 capture: 한카리아스 split into 9)."""
    short, long = sorted((str(a), str(b)), key=len)
    return len(long) == len(short) + 1 and long.startswith(short)


def _cp_vote(values: list[int]) -> dict | None:
    """The CP vote, leaving out readings that are another reading with its last digit cut off."""
    whole = [v for v in values if not any(_cropped_cp(v, other) and len(str(other)) > len(str(v)) for other in values)]
    return vote(whole or values)


def _same_move_name(a: str, b: str) -> bool:
    """One normal attack read twice: a letter or so misread ("아다리걸기" for 안다리걸기). The shadow
    근육몬's last frame joined the next 글레이시아 and made it shadow (2026-12-01 capture). Different
    moves still split Pokémon with the same CP and HP (several 근육몬 CP1133 in the same capture)."""
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def _conflicts(group: list[dict], frame: dict) -> bool:
    for key in ("cp", "max_hp", "fast"):
        value = _value(frame, key)
        seen = vote([v for f in group if (v := _value(f, key)) is not None])
        if value is not None and seen and seen["votes"] >= 2 and value != seen["value"]:
            if key == "cp" and _cropped_cp(value, seen["value"]):
                continue
            if key == "fast" and _same_move_name(value, seen["value"]):
                continue
            return True
    for key in ("species", "code"):  # a different management code is a different individual
        value = frame.get(key)
        seen = {f[key] for f in group if key in f}
        if value and seen and value not in seen:
            return True
    return False


def _value(frame: dict, key: str):
    if key == "max_hp":
        return frame.get("hp", {}).get("max")
    if key == "fast":
        return next((move["name"] for move in frame.get("moves", []) if move.get("role") == "fast"), None)
    return frame.get(key)


def _summarize(group: list[dict]) -> dict:
    return {
        "frames": [frame["frame"] for frame in group],
        "start_seconds": group[0]["seconds"],
        "end_seconds": group[-1]["seconds"] + group[-1].get("duration", 1),
        "cp": _cp_vote([f["cp"] for f in group if "cp" in f]),
        "cp_candidates": [value for value, _ in Counter(
            c for f in group for c in f.get("cp_candidates", [f["cp"]] if "cp" in f else [])).most_common()],
        "max_hp": vote([f["hp"]["max"] for f in group if "hp" in f]),
        "species": vote([f["species"] for f in group if "species" in f]),
        "lucky": _lucky(group),
        "purify_button": _seen(group, "purify_button"),
        "moves": _moves(group),
        "max_state": _max_state(group),
        "max_moves": _max_moves(group),
        "background": _seen(group, "background"),
        "mega_timer": _seen(group, "mega_timer"),
        "mega_button": _seen(group, "mega_button"),
        "mega_level": _mega_level(group),
        "code": vote([f["code"] for f in group if "code" in f]),
        "resources": _resources(group),
        "power_up": _power_up(group),
        "types": vote(["/".join(f["types"]) for f in group if f.get("types")]),
        "nickname": vote([f["nickname"] for f in group if "nickname" in f]),
    }


XL_HIDDEN_MIN_FRAMES = 2
# Two readings of one candy label are at least this alike in 자모 (테라기온/토중몬 is 0.47).
SAME_LABEL = 0.5


def _power_up(group: list[dict]) -> dict | None:
    """The most often read power-up stardust and candy across the group's frames."""
    dust = vote([f["power_up"]["stardust"] for f in group if f.get("power_up")])
    if dust is None:
        return None
    candy = vote([f["power_up"]["candy"] for f in group
                  if f.get("power_up") and f["power_up"].get("candy") is not None])
    return {"stardust": dust["value"], "candy": candy["value"] if candy else None,
            "votes": dust["votes"], "observations": dust["observations"]}


def _resources(group: list[dict]) -> dict | None:
    """The most often read candy, XL, energy and stardust across the group's frames.

    While the game slides to the next Pokémon a frame can still show the previous one's row: 토중몬 took
    테라키온's XL 7 because its own 5 was never read (2026-12-22). So counts come only from frames whose
    candy label resembles the voted one, and XL and energy only from frames agreeing on the candy count."""
    read = [f["resources"] for f in group if f.get("resources")]
    found = {}

    def pick(rows: list[dict], *keys: str) -> None:
        for key in keys:
            values = [row[key] for row in rows if key in row]
            if values:
                found[key] = vote(values)["value"]

    pick(read, "family", "stardust")
    own = [row for row in read if not row.get("family")
           or hangul.similarity(row["family"], found["family"]) >= SAME_LABEL]
    pick(own, "candy")
    pick([row for row in own if row.get("candy") in (None, found.get("candy"))], "xl", "energy", "energy_kind")
    # The game hides the 사탕XL count when it is 0. When the candy row was read on several frames and
    # XL never was, record 0 so a saved count from before is not kept; one frame is too little to say.
    # A 사탕XL label without a readable number means the count is there, only unread (2026-12-22).
    candy_frames = sum(1 for f in group if "candy" in f.get("resources", {}))
    unread = any(f.get("resources", {}).get("xl_unread") for f in group)
    if "xl" not in found and not unread and candy_frames >= XL_HIDDEN_MIN_FRAMES:
        found["xl"], found["xl_hidden"] = 0, True
    return found or None


def _mega_level(group: list[dict]) -> dict | None:
    """The mega level the icons show. "unsure" when a frame's icon was too close to full to tell, or
    frames disagree (one may still show the previous Pokémon)."""
    read = [f["mega_icons"] for f in group if f.get("mega_icons")]
    if not read:
        return None
    levels = {icons["level"] for icons in read if icons["level"] is not None}
    found = vote([icons["level"] for icons in read if icons["level"] is not None]) or {
        "value": None, "votes": 0, "observations": len(read)}
    if len(levels) != 1:
        found["unsure"] = True
    return found


def _seen(group: list[dict], key: str) -> dict:
    """A screen label: True once seen; otherwise unknown (absence is not proof)."""
    votes = sum(1 for frame in group if frame.get(key))
    return {"value": True if votes else None, "votes": votes}


def _max_state(group: list[dict]) -> dict:
    """다이맥스 / 거다이맥스 from the screen label, or from the 맥스기술 panel, which the game shows only
    for those: crowned 자시안·자마젠타 and 무한다이노 look like their usual selves and the label is easy
    to miss (2026-12-03). A G-Max move (거다이…) makes it 거다이맥스."""
    states = [frame["max_state"] for frame in group if frame.get("max_state")]
    moves = _max_moves(group)
    gmax_move = any((move["name"] or "").startswith("거다이") for move in moves)
    value = "gigantamax" if "gigantamax" in states or gmax_move else "dynamax" if states or moves else None
    found = {"value": value, "votes": len(states)}
    if value and not states:
        found["from_max_moves"] = True
    return found


def _max_slot(move: dict) -> int:
    """The column of a move read before columns were kept: 다이월 and 다이리커버리 by their (garbled) name."""
    if move.get("slot") in (1, 2, 3):
        return move["slot"]
    name = move.get("name") or ""
    if name.startswith("다이리") or name.startswith("다이커"):
        return 3
    if len(name) == 3 and name.startswith("다이") and name[2] in "월윌웍웜왈월" and name != "다이웜":
        return 2
    return 1


def _max_moves(group: list[dict]) -> list[dict]:
    """Merge 맥스기술 across frames by column. Columns 2 and 3 have fixed names; the attack's name is
    the one read most often (a longer reading wins a tie, as names are often cut short). A level read
    in any frame wins; otherwise LOCKED read in any frame counts, since a frame that missed the small
    LOCKED label says nothing."""
    columns: dict[int, dict] = {}
    for frame in group:
        for move in frame.get("max_moves", []):
            column = _max_slot(move)
            entry = columns.setdefault(column, {"names": Counter(), "levels": Counter(), "locked": False})
            entry["names"][MAX_FIXED.get(column, move.get("name"))] += 1
            if move.get("level") is not None:
                entry["levels"][move["level"]] += 1
            entry["locked"] = entry["locked"] or bool(move.get("locked"))
    moves = []
    for column in sorted(columns):
        entry = columns[column]
        names = [(count, len(name or ""), name) for name, count in entry["names"].items() if name]
        if not names:
            continue
        level = entry["levels"].most_common(1)[0][0] if entry["levels"] else None
        moves.append({"name": max(names)[2], "level": level, "locked": level is None and entry["locked"]})
    return moves


def _lucky(group: list[dict]) -> dict:
    """True when the label is seen; False only when enough detail frames lack it."""
    detail = sum(1 for frame in group if frame.get("screen") == "DETAIL" or frame.get("lucky"))
    votes = sum(1 for frame in group if frame.get("lucky"))
    if votes >= 2 or (votes == 1 and detail <= 2):
        value = True
    elif votes == 0 and detail >= 3:
        value = False
    else:
        value = None
    return {"value": value, "votes": votes, "observations": detail}


def _charged_counts(group: list[dict], key: str, fast_name: str | None) -> tuple[list, set]:
    """Charged names by the number of frames that read them, and those read with another one."""
    counts = Counter()
    together = set()  # charged names seen in the same frame as another charged name
    for frame in group:
        names = {row["name"] for row in frame.get(key, [])
                 if row["role"] == "charged" or row["role"] == "unknown" and row["name"] != fast_name}
        names.discard(fast_name)
        counts.update(names)
        if len(names) == 2:
            together.update(names)
    return counts.most_common(), together


def _moves(group: list[dict]) -> dict:
    """Vote the fast move and up to two charged moves over the group's move rows.

    Rows read without a power (parse_moves name_only) are listed apart under "name_only", by votes,
    for a slot the rows with a power left empty; analysis takes from them only a name the species
    can learn exactly (apply_reference)."""
    rows = [row for frame in group for row in frame.get("moves", [])]
    fast = vote([row["name"] for row in rows if row["role"] == "fast"])
    fast_name = fast["value"] if fast else None
    frames_with_moves = sum(1 for frame in group if frame.get("moves"))
    ranked, together = _charged_counts(group, "moves", fast_name)
    top = ranked[0][1] if ranked else 0
    # The second charged move sits lower and is often scrolled out, so it may be read only once.
    # Keep it when it was frequent enough or appeared on screen together with the first.
    charged = [
        {"value": name, "votes": count, "observations": frames_with_moves}
        for name, count in ranked if count * 2 >= top or name in together
    ][:2]
    name_only = {}
    if not fast or not charged:
        names = [row for frame in group for row in frame.get("move_names", [])]
        seen = sum(1 for frame in group if frame.get("moves") or frame.get("move_names"))
        if not fast:
            name_only["fast"] = [{"value": name, "votes": count, "observations": seen} for name, count
                                 in Counter(row["name"] for row in names if row["role"] == "fast").most_common()]
        if not charged:
            ranked_names, together_names = _charged_counts(group, "move_names", fast_name)
            name_only["charged"] = [{"value": name, "votes": count, "observations": seen,
                                     "together": name in together_names} for name, count in ranked_names]
        name_only = {slot: options for slot, options in name_only.items() if options}

    def power(name):
        found = [row for row in rows if row["name"] == name]
        # The lowest row of the detail screen runs under the round menu button at the bottom right,
        # which hides the first digits of the power: 오버히트 160 read as "0" in three frames and as
        # 160 on the moves screen once (2026-12-08, 레시라무). A power that is only the last digits of
        # another reading of the same move counts for that longer reading.
        counts = Counter(row["power"] for row in found if row["power"] is not None)

        def whole(value):
            longer = [other for other in counts if other != value and str(other).endswith(str(value))]
            return max(longer, key=lambda other: (counts[other], other)) if value is not None and longer else value

        return vote([(whole(row["power"]), row["boost"], row["boost_kind"]) for row in found])["value"]

    mega_plus = vote([row["name"] for row in rows if row["role"] == "mega_plus"])
    for item in ([fast] if fast else []) + charged + ([mega_plus] if mega_plus else []):
        item["power"], item["boost"], item["boost_kind"] = power(item["value"])
    return {"fast": fast, "charged": charged, "mega_plus": mega_plus, "source": "ocr",
            **({"name_only": name_only} if name_only else {})}


def needs_moves(individual: dict) -> bool:
    moves = individual.get("moves") or {}
    return not moves.get("fast") or not moves.get("charged")


def fill_moves(individual: dict, group: list[dict], extra: list[dict]) -> list[str]:
    """Fill a missing normal attack or charged attacks from frames read densely from the video over
    the individual's own stretch (the moves screen is often on for about a second, between two of the
    one-per-second frames). Only empty slots are filled. A dense frame that shows another Pokémon
    (a conflicting CP, max HP, management code, species or a confidently different normal attack) is
    dropped. Returns the filled slots; the individual records what was read."""
    kept = [frame for frame in extra if not _conflicts(group, frame)]
    with_moves = [frame for frame in kept if frame.get("moves") or frame.get("move_names")]
    filled = []
    if with_moves:
        found = _moves(group + with_moves)
        moves = individual.setdefault("moves", {})
        if found.get("name_only"):  # the one-second and the dense frames together
            moves["name_only"] = found["name_only"]
        if not moves.get("fast") and found["fast"]:
            moves["fast"] = {**found["fast"], "source": "dense"}
            filled.append("fast")
        if len(moves.get("charged") or []) < len(found["charged"]):
            moves["charged"] = [{**move, "source": "dense"} for move in found["charged"]]
            filled.append("charged")
        if not moves.get("mega_plus") and found["mega_plus"]:
            moves["mega_plus"] = {**found["mega_plus"], "source": "dense"}
            filled.append("mega_plus")
    individual["moves_recovery"] = {"frames": len(extra), "dropped": len(extra) - len(kept),
                                    "with_moves": len(with_moves), "filled": filled}
    return filled
