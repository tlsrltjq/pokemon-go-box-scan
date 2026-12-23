"""Reads the probe's lines out of any log (a phone's log, a job's log, plain output) and prints what they say.

python spike/pyphone/read_log.py LOG [NAME]     exit 1 when the probe did not reach its end.
"""
import json
import re
import sys
from pathlib import Path

LINE = re.compile(r"PYPROBE (\{.*\})")


def read(text: str) -> list[dict]:
    found = []
    for line in text.splitlines():
        match = LINE.search(line)
        if match:
            try:
                found.append(json.loads(match.group(1)))
            except ValueError:
                print("cut line:", line[-160:])
    return found


def show(items: list[dict], name: str) -> bool:
    by = lambda kind: [item for item in items if item["kind"] == kind]  # noqa: E731
    print(f"== {name}")
    for item in by("info"):
        print("  ", {k: v for k, v in item.items() if k != "kind"})
    missing = [f'{item["module"]} ({item.get("error", "")[:70]})' for item in by("has") if not item["ok"]]
    print("   modules not there:", missing or "none")
    for item in by("host"):  # what the app around the Python says about itself
        print("   app:", {k: v for k, v in item.items() if k != "kind"})
    for item in by("compile"):
        print(f'   compiling the sources: {item["files"]} files, {item["kilobytes"]} KB in {item["seconds"]} s')
    for item in by("imports"):
        print(f'   first import: {item["modules"]} modules in {item["seconds"]} s, {item["failed"]} failed')
    for item in by("import"):
        print(f'      {item["module"]}: {item.get("error", "")[:110]}')
    for item in by("tests"):
        print(f'   tests: {item.get("ran", 0)} ran, {item.get("passed", 0)} passed, {item.get("failed", 0)} failed, '
              f'{item.get("skipped", 0)} skipped, {item["seconds"]} s; files {item["files"]}, '
              f'not importable {len(item["blocked"])}')
    for item in by("module"):
        if item.get("blocked"):
            print(f'      not importable {item["module"]}: {item["blocked"][:110]}')
    for item in by("failed"):
        print(f'      {item["what"]} {item["test"]} at {item["where"]}: {item["last"][:120]}')
    for item in by("broken"):
        print(f'      run broke in {item["module"]}: {item["error"]}')
    started = {item["module"] for item in by("start")} - {item["module"] for item in by("module")}
    if started:
        print("   started and never finished:", sorted(started))
    for item in by("bench"):
        print("   bench:", {k: v for k, v in item.items() if k != "kind"})
    for item in by("can"):
        print(f'   can {item["what"]}: {"yes" if item["ok"] else "no"} {item.get("error") or ""}'.rstrip())
    for item in by("memory"):
        print("   memory", {k: v for k, v in item.items() if k != "kind"})
    done = by("done")
    print("   reached the end:", f'yes, {done[0]["seconds"]} s' if done else "NO")
    return bool(done)


if __name__ == "__main__":
    log = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
    sys.exit(0 if show(read(log), sys.argv[2] if len(sys.argv) > 2 else sys.argv[1]) else 1)
