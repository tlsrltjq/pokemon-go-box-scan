"""Chooses the iPhone simulator that the app runs in, and writes its id, name and iOS version to a file.

python simulator.py OUT.env     exit 2 when this Mac has no iOS simulator runtime at all, 1 on any other problem.
It takes an iPhone that exists on the newest installed iOS; when that iOS has no iPhone yet, it makes one.
"""
import json
import re
import subprocess
import sys
from pathlib import Path


def simctl(*words: str) -> str:
    done = subprocess.run(["xcrun", "simctl", *words], capture_output=True, text=True)
    if done.returncode:
        print(f"xcrun simctl {' '.join(words)} failed ({done.returncode}): {done.stderr.strip()[-400:]}")
        sys.exit(1)
    return done.stdout


def version(runtime: dict) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", str(runtime.get("version", "0"))))


def plainness(name: str) -> tuple:
    """The plain model of a year first (iPhone 17 before iPhone 17 Pro Max), newer years first."""
    plain = re.fullmatch(r"iPhone (\d+)", name)
    return (0, -int(plain.group(1))) if plain else (1, 0)


def main(out: str) -> int:
    listed = json.loads(simctl("list", "-j"))

    def iphones(runtime: dict) -> list:
        return [d for d in listed.get("devices", {}).get(runtime["identifier"], [])
                if d.get("isAvailable") and d.get("name", "").startswith("iPhone")]

    # The newest iOS; of two builds of it, the one with more iPhones (the other is made for one new model).
    runtimes = sorted((r for r in listed.get("runtimes", [])
                       if r.get("isAvailable") and r.get("name", "").startswith("iOS ")),
                      key=lambda r: (version(r), len(iphones(r))), reverse=True)
    print("iOS simulator runtimes:",
          [f'{r["name"]} ({r.get("buildversion", "?")}, {len(iphones(r))} iPhones)' for r in runtimes] or "none")
    if not runtimes:
        return 2
    runtime = runtimes[0]
    phones = iphones(runtime)
    print(f'iPhones on {runtime["name"]}:', [d["name"] for d in phones] or "none")
    if phones:
        phone = sorted(phones, key=lambda d: plainness(d["name"]))[0]
        udid, name = phone["udid"], phone["name"]
    else:
        kinds = [k for k in runtime.get("supportedDeviceTypes", []) if k.get("productFamily") == "iPhone"]
        if not kinds:
            print("this runtime lists no iPhone to make")
            return 1
        kind = sorted(kinds, key=lambda k: plainness(k["name"]))[0]
        name = kind["name"]
        udid = simctl("create", name, kind["identifier"], runtime["identifier"]).strip()
        print(f"made a new simulator: {name}")
    Path(out).write_text(f'SIM_UDID="{udid}"\nSIM_NAME="{name}"\nSIM_IOS="{runtime["version"]}"\n'
                         f'SIM_BUILD="{runtime.get("buildversion", "")}"\n', encoding="utf-8")
    print(f'chosen: {name}, iOS {runtime["version"]} ({runtime.get("buildversion", "?")})')
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
