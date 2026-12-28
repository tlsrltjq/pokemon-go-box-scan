"""The made-up screens that keep the phone apps' reading rules in step with Python's.

    python harness/phone_cases.py

The iPhone app (ios/ScanCore, Swift) and the Android app (android/core, Kotlin) each have a copy of the rules that
decide which screens of a Pokémon were read (scan/fields.py, grouping.py, ivbars.py, live.py). phone/cases.json holds
screens, scans and bar images, each with Python's answer; both apps' tests give the same input to their copy and
compare. This command writes Python's answers anew after a rule changed; tests/test_phone.py says when that is due.
Add a case by adding its input.

Everything in the file is made up or already in this repository's tests, never a real screen."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "phone" / "cases.json"
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from boxscan.scan import analysis, grouping, hangul, ivbars, live  # noqa: E402
from boxscan.scan.fields import parse_frame  # noqa: E402


# The species of the made-up Pokémon. The computer puts a name right that was misread by a letter, with the list of all
# species (analysis.correct_species_names). The phone has no such list and takes two names that are alike for one.
SPECIES = ("하나몬", "두나몬", "두노몬", "둘몬", "물몬")


class EveryMove:
    """Stands for the moves a species can learn. A move whose name was read without its power counts on the computer
    when the species can learn it. The phone has no such list, so in its checklist every name counts."""

    def __contains__(self, name) -> bool:
        return True


def lines(rows: list) -> list[dict]:
    """[text, x, y, width, height] rows as OCR lines."""
    return [{"text": text, "confidence": 1.0, "box": box} for text, *box in rows]


def summary(found: dict) -> dict:
    """The part of a parsed frame that the phone reads too."""
    return {key: value for key, value in {
        "cp": found.get("cp"), "max_hp": (found.get("hp") or {}).get("max"), "species": found.get("species"),
        "nickname": found.get("nickname"), "code": found.get("code"), "max_state": found.get("max_state"),
        "moves": [[move["name"], move["role"]] for move in found.get("moves", [])],
        "move_names": [[move["name"], move["role"]] for move in found.get("move_names", [])],
        "max_moves": [move["name"] for move in found.get("max_moves", [])]}.items() if value}


def frame(short: dict) -> dict:
    """The other way round: a parsed frame from its short form."""
    found = {key: short[key] for key in ("cp", "species", "nickname", "code", "max_state") if key in short}
    if "max_hp" in short:
        found["hp"] = {"current": short["max_hp"], "max": short["max_hp"]}
    for key, power in (("moves", 1), ("move_names", None)):
        if key in short:
            found[key] = [{"name": name, "role": role, "power": power, "boost": None, "boost_kind": None}
                          for name, role in short[key]]
    if "max_moves" in short:
        found["max_moves"] = [{"slot": n, "name": name, "level": 1, "locked": False}
                              for n, name in enumerate(short["max_moves"], 1)]
    return {"frame": short["frame"], "seconds": short["frame"] - 1, "duration": 1, **found}


def image(rows: list) -> ivbars.Frame:
    """[how many rows, [how many pixels, "rrggbb"], ...] as a frame REFERENCE_WIDTH wide."""
    rgb = b"".join(count * b"".join(n * bytes.fromhex(colour) for n, colour in runs) for count, *runs in rows)
    return ivbars.Frame(ivbars.REFERENCE_WIDTH, len(rgb) // 3 // ivbars.REFERENCE_WIDTH, rgb)


def windows(readings: list, fps: float) -> list[dict]:
    bars = [(tick, [{"iv": iv, "distance": 0.0} for iv in values]) for tick, values in readings]
    return ivbars.group_windows(bars, fps)


def answer(kind: str, case: dict):
    """Python's answer to a case."""
    if kind == "screens":
        return summary(parse_frame(lines(case["lines"]), case["width"]))
    if kind == "bars":
        bars = ivbars.read_bars(image(case["rows"]))
        return bars and [[bar["iv"], bar["fill_end"]] for bar in bars]
    if kind == "readings":
        return [[w["start_seconds"], w["end_seconds"], w["iv"] and list(w["iv"].values())]
                for w in windows(case["readings"], case["fps"])]
    if kind == "alike":
        return round(grouping.difflib.SequenceMatcher(None, *case["names"]).ratio(), 6)
    if kind == "letters":
        return round(hangul.similarity(*case["names"]), 6)
    if kind == "scans":
        frames = [frame(short) for short in case["frames"]]
        for one in frames:
            if "species" in one:
                one["species"] = hangul.closest(one["species"], SPECIES) or one["species"]
        found = [{"start_seconds": start, "end_seconds": end, "stable_seconds": 1.0, "evidence_seconds": None,
                  "iv": iv and dict(zip(ivbars.STATS, iv))} for start, end, iv in case["appraisals"]]
        with mock.patch.object(analysis.move_dictionary, "learnable_names", return_value=EveryMove()):
            individuals = analysis.assemble("", frames, found, None, "")["individuals"]
        checks = [live._checklist(individual, number) for number, individual in enumerate(individuals, 1)]
        return {"groups": [group["frames"][0] for group in grouping.group_frames(frames)],
                "pokemon": [{**{key: value for key, value in check.items() if value is not None and key != "number"},
                             "has": dict(sorted(check["has"].items()))} for check in checks]}
    raise ValueError(kind)


def read() -> dict[str, list[dict]]:
    return json.loads(CASES.read_text(encoding="utf-8"))


def write(cases: dict[str, list[dict]]) -> None:
    """One case a line, so that a changed answer shows as one changed line."""
    parts = []
    for kind, items in cases.items():
        rows = ",\n".join("  " + json.dumps({**case, "answer": answer(kind, case)}, ensure_ascii=False,
                                            separators=(", ", ": ")) for case in items)
        parts.append(f' "{kind}": [\n{rows}\n ]')
    CASES.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write(read())
    print(f"{CASES.relative_to(ROOT)}: " + ", ".join(f"{kind} {len(items)}" for kind, items in read().items()))
