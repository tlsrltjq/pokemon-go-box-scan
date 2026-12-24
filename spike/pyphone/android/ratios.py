"""Puts the probe's times inside the app next to its times on the machine that runs the emulator.

    python ratios.py NAME=LOG NAME=LOG ...     the first log is the one that the others are measured against

GitHub's machines differ a lot from one job to the next, so a time from the emulator says something only next to
a time of the same Python version taken on the same machine.
"""
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from read_log import read  # noqa: E402

ROWS = ["compiling the sources", "first import", "bench loop", "bench raid (middle of 3)", "bench raid (best of 3)"]
# bridge.py calibrate(): work done by compiled code inside Python, and by the interpreter itself.
CALIBRATION = {"long_numbers": "compiled: long numbers", "sorting": "compiled: sorting", "loop": "interpreter: loop"}


def times(path: str) -> dict:
    """The first of each time in the log: a log may hold more than one start of the app."""
    found = {}
    if not Path(path).is_file():  # a step before did not get that far
        return found
    for item in read(Path(path).read_text(encoding="utf-8", errors="replace")):
        kind, seconds = item.get("kind"), item.get("seconds")
        if kind == "compile":
            found.setdefault(ROWS[0], seconds)
        elif kind == "imports":
            found.setdefault(ROWS[1], seconds)
        elif kind == "bench" and item.get("name") == "loop":
            found.setdefault(ROWS[2], seconds)
        elif kind == "bench" and item.get("name") == "raid" and isinstance(seconds, list) and seconds:
            found.setdefault(ROWS[3], statistics.median(seconds))
            found.setdefault(ROWS[4], min(seconds))
            found.setdefault("party", item.get("party"))
        elif kind == "info":
            found.setdefault("python", item.get("python"))
        elif kind == "host" and item.get("what") == "calibration":
            found.setdefault("python", item.get("python"))
            for key, row in CALIBRATION.items():
                found.setdefault(row, item.get(key))
    return found


def main() -> None:
    logs = [(name, times(path)) for name, path in (pair.split("=", 1) for pair in sys.argv[1:])]
    base = logs[0][1]
    print("== seconds, and how many times the first column's")
    print(f"{'':26}" + "".join(f"{name[:24]:>26}" for name, _ in logs))
    print(f"{'Python':26}" + "".join(f"{str(found.get('python')):>26}" for _, found in logs))
    for row in ROWS + list(CALIBRATION.values()):
        cells = []
        for _name, found in logs:
            value = found.get(row)
            if value is None:
                cells.append(f"{'-':>26}")
            elif base.get(row):
                cells.append(f"{value:>17.3f} ({value / base[row]:5.2f}x)")
            else:
                cells.append(f"{value:>26.3f}")
        print(f"{row:26}" + "".join(cells))
    parties = {str(found.get("party")) for _, found in logs if found.get("party")}
    print("the party of the raid benchmark:", "the same in all" if len(parties) == 1 else f"DIFFERENT: {parties}")


if __name__ == "__main__":
    main()
