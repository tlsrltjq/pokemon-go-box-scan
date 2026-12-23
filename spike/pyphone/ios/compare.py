"""Puts what the probe measured inside the app next to the same probe run by the Mac's own Python in the same job.

python compare.py times "NAME" NATIVE_BEFORE.txt APP.txt [NATIVE_AFTER.txt]
python compare.py starts "NAME" START_1.txt [START_2.txt ...]      the short starts of the app, one line each
A missing or unfinished log gives empty cells, not an error: the table shows what there is.
"""
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from read_log import read  # noqa: E402

ROWS = ["bench loop", "bench raid, median of 3", "bench raid, best of 3", "compiling the sources", "first import",
        "tests, turn 1", "tests, turn 2", "whole probe", "memory peak after the imports, MB",
        "memory peak after the raid recommendations, MB", "memory peak at the end, MB"]
WHOLE_RUN = {"tests, turn 1", "tests, turn 2", "whole probe", "memory peak at the end, MB"}  # not in the short run


def items_of(path: str) -> list:
    file = Path(path)
    return read(file.read_text(encoding="utf-8", errors="replace")) if file.is_file() else []


def measures(path: str) -> dict:
    found = {}
    for item in items_of(path):
        kind = item.get("kind")
        if kind == "info":
            found["python"], found["built"] = item.get("python"), item.get("built")
        elif kind == "bench" and item.get("name") == "loop" and "seconds" in item:
            found["bench loop"] = item["seconds"]
        elif kind == "bench" and item.get("name") == "raid" and isinstance(item.get("seconds"), list):
            found["bench raid, median of 3"] = statistics.median(item["seconds"])
            found["bench raid, best of 3"] = min(item["seconds"])
            found["party"] = item.get("party")
        elif kind == "compile":
            found["compiling the sources"] = item["seconds"]
        elif kind == "imports":
            found["first import"] = item["seconds"]
        elif kind == "tests":
            found[f'tests, turn {item.get("turn", 1)}'] = item["seconds"]
        elif kind == "memory" and "peak_mb" in item:
            found[f'memory peak {item["when"]}, MB'] = item["peak_mb"]
        elif kind == "done":
            found["whole probe"] = item["seconds"]
    return found


def times(name: str, before: str, app: str, after: str = "") -> None:
    native, inside, later = measures(before), measures(app), measures(after) if after else {}
    cell = lambda value: f"{value:>12.3f}" if isinstance(value, (int, float)) else f'{"-":>12}'  # noqa: E731
    print(f"== {name}: the app in the simulator next to the Mac's own Python (same Mac, same job)")
    print(f'   Python in the app {inside.get("python")}, built {inside.get("built")}')
    print(f'   Python of the Mac {native.get("python")}, built {native.get("built")}')
    print(f'   {"seconds unless it says MB":<48}{"Mac before":>12}{"app":>12}{"Mac after":>12}{"app / Mac":>12}')
    for row in ROWS:
        again = None if row in WHOLE_RUN else later.get(row)
        own = [value for value in (native.get(row), again) if isinstance(value, (int, float))]
        base = sum(own) / len(own) if own else None
        ratio = inside[row] / base if base and isinstance(inside.get(row), (int, float)) else None
        print(f"   {row:<48}{cell(native.get(row))}{cell(inside.get(row))}{cell(again)}"
              + (f"{ratio:>12.2f}" if ratio is not None else f'{"-":>12}'))
    print("   app / Mac: the app's value over the mean of the Mac's values before and after (the short run after "
          "has no tests)")
    parties = {label: found.get("party") for label, found in (("Mac before", native), ("app", inside),
                                                            ("Mac after", later)) if found.get("party")}
    same = len({tuple(party) for party in parties.values()}) == 1
    print(f'   bench raid party: {"the same everywhere" if same and parties else "DIFFERENT"} {parties}')


def starts(name: str, paths: list) -> None:
    print(f"== {name}: starts of the app (tests, benchmarks and abilities left out)")
    for number, path in enumerate(paths, 1):
        found = {item["kind"]: item for item in items_of(path)}
        host = found.get("host") or {}
        print(f"   start {number}: python start {host.get('seconds', '-')} s "
              f"(process to main {host.get('process_to_main', '-')}, main to initialize "
              f"{host.get('main_to_initialize', '-')}, initialize {host.get('initialize', '-')}); "
              f"compiling {found.get('compile', {}).get('seconds', '-')} s; "
              f"first import {found.get('imports', {}).get('seconds', '-')} s; "
              f"whole probe {found.get('done', {}).get('seconds', '-')} s"
              + ("" if "done" in found else "   (did not reach its end)"))


if __name__ == "__main__":
    if sys.argv[1] == "starts":
        starts(sys.argv[2], sys.argv[3:])
    else:
        times(sys.argv[2], *sys.argv[3:6])
