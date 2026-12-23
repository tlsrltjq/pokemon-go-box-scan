"""Puts what the probe measured inside the app next to the same probe run by the Mac's own Python in the same job.

python compare.py table "NAME" MAC_LOG [MAC_LOG ...] --app APP_LOG [APP_LOG ...]
python compare.py starts "NAME" APP_LOG [APP_LOG ...]      how long each start of the app took, one line each
With several logs on a side, a cell is the median of the runs, and the lowest and highest are next to it.
"app / Mac" divides the medians, "of the lowest" the lowest of each side (the runs that were disturbed least).
A missing or unfinished log is left out, not an error: the table shows what there is.
"""
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from read_log import read  # noqa: E402

ROWS = ["bench loop", "bench raid, median of a run's 3", "bench raid, best of a run's 3", "compiling the sources",
        "first import", "memory peak after the imports, MB", "memory peak after the raid recommendations, MB"]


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
            found["bench raid, median of a run's 3"] = statistics.median(item["seconds"])
            found["bench raid, best of a run's 3"] = min(item["seconds"])
            found["party"] = tuple(item.get("party") or [])
        elif kind == "compile":
            found["compiling the sources"] = item["seconds"]
        elif kind == "imports":
            found["first import"] = item["seconds"]
        elif kind == "memory" and "peak_mb" in item:
            found[f'memory peak {item["when"]}, MB'] = item["peak_mb"]
    return found


def cell(values: list) -> str:
    if not values:
        return "-"
    middle = f"{statistics.median(values):.3f}"
    return middle if len(values) == 1 else f"{middle} ({min(values):g} - {max(values):g})"


def table(name: str, mac_logs: list, app_logs: list) -> None:
    mac = [found for found in map(measures, mac_logs) if found]
    app = [found for found in map(measures, app_logs) if found]
    print(f"== {name}: the app in the simulator next to the Mac's own Python (same Mac, same job)")
    for label, runs in (("Python in the app", app), ("Python of the Mac", mac)):
        about = sorted({f'{found.get("python")}, built {found.get("built")}' for found in runs})
        print(f"   {label}: {'; '.join(about) or '-'}   ({len(runs)} run{'s' if len(runs) != 1 else ''})")
    print(f'   {"seconds unless it says MB":<48}{"the Mac":>26}{"the app":>26}{"app / Mac":>11}{"of the lowest":>15}')
    for row in ROWS:
        ours = [found[row] for found in mac if isinstance(found.get(row), (int, float))]
        theirs = [found[row] for found in app if isinstance(found.get(row), (int, float))]
        ratio = f"{statistics.median(theirs) / statistics.median(ours):.2f}" if ours and theirs else "-"
        lowest = f"{min(theirs) / min(ours):.2f}" if ours and theirs and min(ours) > 0 else "-"
        print(f"   {row:<48}{cell(ours):>26}{cell(theirs):>26}{ratio:>11}{lowest:>15}")
    parties = {found["party"] for found in mac + app if found.get("party")}
    print("   bench raid party: " + ("none" if not parties else "the same in every run " + str(list(parties.pop()))
                                    if len(parties) == 1 else f"DIFFERENT {sorted(parties)}"))


def starts(name: str, paths: list) -> None:
    print(f"== {name}: starts of the app")
    for number, path in enumerate(paths, 1):
        found = {}
        for item in items_of(path):
            if item.get("kind") != "host" or item.get("what") == "python start":
                found[item["kind"]] = item
        host = found.get("host") or {}
        print(f"   start {number}: python start {host.get('seconds', '-')} s "
              f"(main to initialize {host.get('main_to_initialize', '-')}, initialize {host.get('initialize', '-')}; "
              f"before main {host.get('process_to_main', '-')}); "
              f"compiling {found.get('compile', {}).get('seconds', '-')} s; "
              f"first import {found.get('imports', {}).get('seconds', '-')} s; "
              f"whole run {found.get('done', {}).get('seconds', '-')} s"
              + ("" if "done" in found else "   (did not reach its end)"))


if __name__ == "__main__":
    if sys.argv[1] == "starts":
        starts(sys.argv[2], sys.argv[3:])
    else:
        split = sys.argv.index("--app")
        table(sys.argv[2], sys.argv[3:split], sys.argv[split + 1:])
