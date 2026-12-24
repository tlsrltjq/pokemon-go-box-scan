"""Chooses the iPhone simulator that ios/simulator-test.sh runs the app in.

    python ios/simulator.py OUT.env

Writes the simulator's id, name and iOS version to OUT.env as shell variables. It takes the plainest iPhone that
exists on the newest installed iOS (iPhone 17 before iPhone 17 Pro Max); when that iOS has no iPhone yet, it makes
one. Exits with 1 when this Mac has no iOS simulator at all."""
import json
import re
import subprocess
import sys
from pathlib import Path


def simctl(*words: str) -> str:
    done = subprocess.run(["xcrun", "simctl", *words], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"xcrun simctl {' '.join(words)} failed ({done.returncode}): {done.stderr.strip()[-400:]}")
    return done.stdout


def version(runtime: dict) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", str(runtime.get("version", "0"))))


def plainness(name: str) -> tuple:
    """The plain model of a year first, newer years first."""
    plain = re.fullmatch(r"iPhone (\d+)", name)
    return (0, -int(plain.group(1))) if plain else (1, 0)


def main(out: str) -> None:
    listed = json.loads(simctl("list", "-j"))

    def iphones(runtime: dict) -> list:
        return [device for device in listed.get("devices", {}).get(runtime["identifier"], [])
                if device.get("isAvailable") and device.get("name", "").startswith("iPhone")]

    # The newest iOS; of two builds of it, the one with more iPhones (the other is made for one new model).
    runtimes = sorted((runtime for runtime in listed.get("runtimes", [])
                       if runtime.get("isAvailable") and runtime.get("name", "").startswith("iOS ")),
                      key=lambda runtime: (version(runtime), len(iphones(runtime))), reverse=True)
    if not runtimes:
        sys.exit("this Mac has no iOS simulator: install one in Xcode (Settings > Components)")
    runtime = runtimes[0]
    phones = iphones(runtime)
    if phones:
        phone = sorted(phones, key=lambda device: plainness(device["name"]))[0]
        udid, name = phone["udid"], phone["name"]
    else:
        kinds = [kind for kind in runtime.get("supportedDeviceTypes", []) if kind.get("productFamily") == "iPhone"]
        if not kinds:
            sys.exit(f'{runtime["name"]} lists no iPhone to make')
        kind = sorted(kinds, key=lambda kind: plainness(kind["name"]))[0]
        name = kind["name"]
        udid = simctl("create", name, kind["identifier"], runtime["identifier"]).strip()
    Path(out).write_text(f'SIM_UDID="{udid}"\nSIM_NAME="{name}"\nSIM_IOS="{runtime["version"]}"\n'
                         f'SIM_BUILD="{runtime.get("buildversion", "")}"\n', encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
