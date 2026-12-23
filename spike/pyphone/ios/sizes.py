"""What a built app folder (Name.app) weighs, part by part: as files, and deflated the way an IPA holds them.

python sizes.py PATH/Name.app "LABEL" [OUT.zip]
Prints a table for people and one line `PYSIZE {json}` with the same numbers. OUT.zip gets Payload/Name.app/...,
which is the layout of an IPA. "zipped" counts each file deflated (level 6) plus its two zip headers.
"""
import json
import os
import stat
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path

RUNTIME = ["python framework", "standard library", "binary modules of the standard library"]
PARTS = [*RUNTIME, "packages", "binary modules of packages", "app code", "app shell", "code signature files"]
# What an app does not use of the standard library: its own tests, tools for a desktop, and the tests' modules.
SPARE_FOLDERS = {"test", "idlelib", "ensurepip", "tkinter", "turtledemo", "lib2to3", "pydoc_data"}
SPARE_MODULES = ("_test", "xx", "_xx")


def deflated(data: bytes) -> int:
    packer = zlib.compressobj(6, zlib.DEFLATED, -15)
    return len(packer.compress(data)) + len(packer.flush())


def origins(app: Path) -> dict:
    """Where each binary module's framework came from: {framework folder: first folder of the module's place}."""
    found = {}
    for origin in (app / "Frameworks").glob("*.framework/*.origin"):
        found[origin.parent.name] = origin.read_text(encoding="utf-8").strip().split("/")[0]
    return found


def part_of(pieces: list, came_from: dict) -> str:
    if "_CodeSignature" in pieces:
        return "code signature files"
    if pieces[0] == "Frameworks" and len(pieces) > 1:
        if pieces[1] == "Python.framework":
            return "python framework"
        if came_from.get(pieces[1]) == "python":
            return "binary modules of the standard library"
        return "binary modules of packages"
    return {"python": "standard library", "app_packages": "packages", "app": "app code"}.get(pieces[0], "app shell")


def spare(part: str, pieces: list) -> bool:
    if part == "standard library":
        return len(pieces) > 3 and pieces[3] in SPARE_FOLDERS
    return part == "binary modules of the standard library" and pieces[1].startswith(SPARE_MODULES)


def measure(app: Path, out: Path | None) -> dict:
    came_from = origins(app)
    files, raw, disk, packed = Counter(), Counter(), Counter(), Counter()
    unused = [0, 0, 0, 0]
    groups = {"standard library": Counter(), "binary modules of the standard library": Counter(),
              "packages": Counter(), "binary modules of packages": Counter(), "app code": Counter()}
    links = 0
    archive = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) if out else None
    for folder, _folders, names in os.walk(app):
        for name in sorted(names):
            path = Path(folder) / name
            pieces = list(path.relative_to(app).parts)
            inside = f"Payload/{app.name}/{'/'.join(pieces)}"
            about = path.lstat()
            if stat.S_ISLNK(about.st_mode):
                links += 1
                data = os.readlink(path).encode("utf-8")
                if archive:
                    entry = zipfile.ZipInfo(inside)
                    entry.external_attr = (stat.S_IFLNK | 0o755) << 16
                    archive.writestr(entry, data)
            else:
                data = path.read_bytes()
                if archive:
                    archive.write(path, inside)
            part = part_of(pieces, came_from)
            sizes = (1, len(data), about.st_blocks * 512 if hasattr(about, "st_blocks") else len(data),
                     deflated(data) + 76 + 2 * len(inside.encode("utf-8")))
            for table, size in zip((files, raw, disk, packed), sizes):
                table[part] += size
            if spare(part, pieces):
                unused = [have + size for have, size in zip(unused, sizes)]
            if part in groups:  # the folder that says which library or module it is
                depth = {"standard library": 3, "packages": 1, "app code": 1}.get(part, 1)
                groups[part]["/".join(pieces[depth:depth + 1]) or pieces[-1]] += len(data)
    if archive:
        archive.close()
    return {"files": files, "raw": raw, "disk": disk, "packed": packed, "groups": groups, "links": links,
            "zip_file": out.stat().st_size if out else None, "modules": len(came_from), "unused": unused}


def show(app: Path, label: str, found: dict) -> None:
    files, raw, disk, packed = found["files"], found["raw"], found["disk"], found["packed"]
    mb = lambda count: f"{count / 1_000_000:9.2f}"  # noqa: E731

    def line(name: str, numbers: list) -> list:
        print(f"   {name:<46}{numbers[0]:>7}{mb(numbers[1])}{mb(numbers[2])}{mb(numbers[3])}")
        return numbers

    def row(name: str, parts: list) -> list:
        return line(name, [sum(table[part] for part in parts) for table in (files, raw, disk, packed)])

    print(f"== size of {app.name}: {label}")
    print(f"   {'part (megabytes of 1,000,000 bytes)':<46}{'files':>7}{'bytes':>9}{'on disk':>9}{'zipped':>9}")
    for part in PARTS:
        row(part, [part])
    total = row("the whole app", PARTS)
    adds = row("what Python adds (the first three)", RUNTIME)
    with_packages = row("... with the packages and their modules", [*RUNTIME, "packages", "binary modules of packages"])
    unused = line("of that, the library's own tests and tools", found["unused"])
    lean = line("what Python adds without those", [have - less for have, less in zip(adds, unused)])
    print(f"   frameworks of binary modules: {found['modules']}; links: {found['links']}; "
          f"zip file of Payload/{app.name}: {found['zip_file']} bytes")
    seal = app / "_CodeSignature" / "CodeResources"
    if seal.is_file():
        print(f"   the app's list of its own files (_CodeSignature/CodeResources): {seal.stat().st_size} bytes")
    for part, sizes in found["groups"].items():
        top = ", ".join(f"{name} {size / 1_000_000:.2f}" for name, size in sizes.most_common(12))
        if top:
            print(f"   largest in {part}: {top}")
    print("PYSIZE " + json.dumps({
        "label": label, "parts": {part: [files[part], raw[part], disk[part], packed[part]] for part in PARTS},
        "whole": total, "python_adds": adds, "with_packages": with_packages, "tests_and_tools": unused,
        "python_adds_without_them": lean, "zip_file": found["zip_file"],
        "module_frameworks": found["modules"]}, separators=(",", ":")))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    show(folder, sys.argv[2], measure(folder, Path(sys.argv[3]) if len(sys.argv) > 3 else None))
