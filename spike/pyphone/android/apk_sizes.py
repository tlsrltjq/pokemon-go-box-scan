"""Says where the bytes of a built Android app are: Python's libraries and files, the copy of the repository, the rest.

    python apk_sizes.py APP.apk [THE_SAME_APP_WITHOUT_PYTHON.apk]

Three numbers for every file:
  in the app   its bytes inside the app's file. Libraries and Chaquopy's .imy files are kept there as they are
               (a phone uses them without unpacking the app); the .imy files are themselves packed archives.
  unpacked     its bytes as a file.
  packed       its bytes when packed with zlib's best level: close to what a store sends to a phone.
A real phone needs the arm64-v8a files; the x86_64 ones are for the emulator.
"""
import io
import struct
import sys
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

ABIS = ("arm64-v8a", "x86_64")
PHONE = "arm64-v8a"
PYTHON = "assets/chaquopy/"
PAGE = 16384  # newer phones keep memory in pages of 16 KB; a compiled file made for 4 KB pages does not load there


def files(path: str) -> list[tuple]:
    """(name, bytes in the app, bytes unpacked, bytes packed, kept as it is) of every file in the app."""
    found = []
    with zipfile.ZipFile(path) as apk:
        for item in apk.infolist():
            if not item.is_dir():
                data = apk.read(item)
                found.append((item.filename, item.compress_size, item.file_size, len(zlib.compress(data, 9)),
                              item.compress_type == zipfile.ZIP_STORED))
    return found


def group(name: str) -> str:
    for abi in ABIS:
        if name.startswith(f"lib/{abi}/"):
            return f"lib/{abi}"
    if name.startswith(PYTHON):
        for abi in ABIS:
            if abi in name:
                return f"{PYTHON}* for {abi}"
        return f"{PYTHON}* for every phone"
    return "assets/repo.zip" if name == "assets/repo.zip" else "everything else"


def line(name: str, inside: int, unpacked: int, packed: int, note: str = "") -> None:
    print(f"{name[:62]:62} {inside:>12,} {unpacked:>12,} {packed:>12,}  {note}".rstrip())


def inside_archive(path: str, name: str, most: int) -> None:
    """What one of Chaquopy's archives holds, by its top folders: which package costs what."""
    with zipfile.ZipFile(path) as apk, zipfile.ZipFile(io.BytesIO(apk.read(name))) as inner:
        tops = defaultdict(lambda: [0, 0, 0])
        for item in inner.infolist():
            if not item.is_dir():
                top = tops[item.filename.split("/")[0]]
                top[0] += 1
                top[1] += item.compress_size
                top[2] += item.file_size
    ordered = sorted(tops.items(), key=lambda pair: -pair[1][1])
    print(f"   inside {name}: {sum(top[0] for top in tops.values())} files in {len(tops)} top entries")
    for top, (count, packed, unpacked) in ordered[:most]:
        print(f"      {top[:40]:40} {count:>5} files {packed:>11,} packed {unpacked:>11,} unpacked")
    if len(ordered) > most:
        rest = ordered[most:]
        print(f"      {'(the other ' + str(len(rest)) + ')':40} {sum(top[0] for _, top in rest):>5} files "
              f"{sum(top[1] for _, top in rest):>11,} packed {sum(top[2] for _, top in rest):>11,} unpacked")


def show(path: str) -> dict:
    found = files(path)
    groups = defaultdict(lambda: [0, 0, 0, 0])
    for name, inside, unpacked, packed, _kept in found:
        total = groups[group(name)]
        total[0] += 1
        total[1] += inside
        total[2] += unpacked
        total[3] += packed
    print(f"== {path}: {Path(path).stat().st_size:,} bytes, {len(found)} files")
    print(f"{'file':62} {'in the app':>12} {'unpacked':>12} {'packed':>12}")
    for name, inside, unpacked, packed, kept in sorted(found, key=lambda row: (group(row[0]), row[0])):
        if group(name) != "everything else" or unpacked >= 20_000:
            line(name, inside, unpacked, packed, "kept as it is" if kept else "")
    small = [row for row in found if group(row[0]) == "everything else" and row[2] < 20_000]
    if small:
        line(f"({len(small)} other files under 20,000 bytes each)", sum(row[1] for row in small),
             sum(row[2] for row in small), sum(row[3] for row in small))
    print("-- sums")
    for name in sorted(groups):
        count, inside, unpacked, packed = groups[name]
        line(f"{name} ({count} files)", inside, unpacked, packed)
    line("all files", *(sum(total[i] for total in groups.values()) for i in (1, 2, 3)))
    for name, *_ in sorted(found):
        if name.startswith(PYTHON) and name.endswith(".imy") and not any(abi in name for abi in ABIS):
            inside_archive(path, name, 12 if "stdlib" in name else 40)
    return groups


def copies(path: str) -> None:
    """What Chaquopy writes into the app's own folder on a phone, next to the app's file. Which files those are was
    seen on the emulator (emulator-run.sh lists them): at the first start whole copies of three files and of the
    first compiled modules, later each compiled module of Python's own library when it is first imported."""
    whole = [f"{PYTHON}{name}" for name in ("bootstrap.imy", "stdlib-common.imy", "cacert.pem")]
    with zipfile.ZipFile(path) as apk:
        sizes = {item.filename: item.file_size for item in apk.infolist()}
        first = sum(size for name, size in sizes.items()
                    if name in whole or name.startswith(f"{PYTHON}bootstrap-native/{PHONE}/"))
        later, library = 0, f"{PYTHON}stdlib-{PHONE}.imy"
        if library in sizes:
            with zipfile.ZipFile(io.BytesIO(apk.read(library))) as inner:
                later = sum(item.file_size for item in inner.infolist())
    print(f"   copied out of the app's file at the first start: {first:,} bytes ({first / 1e6:.1f} MB); then up to"
          f" {later:,} bytes ({later / 1e6:.1f} MB) of compiled modules, each when it is first imported")


def alignment(data: bytes) -> int | None:
    """The smallest alignment of the parts of a compiled file (ELF, 64 bit) that are loaded into memory."""
    if data[:4] != b"\x7fELF" or data[4] != 2:
        return None
    (start,), (size, count) = struct.unpack_from("<Q", data, 32), struct.unpack_from("<HH", data, 54)
    found = [struct.unpack_from("<Q", data, start + index * size + 48)[0] for index in range(count)
             if struct.unpack_from("<I", data, start + index * size)[0] == 1]
    return min(found) if found else None


def strippable(data: bytes) -> tuple[int, int]:
    """Bytes of symbol tables and debugging information in a compiled file (ELF, 64 bit), and the same bytes packed:
    what the build leaves out when it can strip the libraries, and packs as it is when it cannot (no matching NDK
    on the build machine)."""
    if data[:4] != b"\x7fELF" or data[4] != 2:
        return 0, 0
    (start,), (size, count, names) = struct.unpack_from("<Q", data, 40), struct.unpack_from("<HHH", data, 58)
    if not start or names >= count:
        return 0, 0

    def section(index: int) -> tuple:
        name, kind, _flags, _address, offset, length = struct.unpack_from("<IIQQQQ", data, start + index * size)
        return name, kind, offset, length

    table = section(names)[2]
    total = packed = 0
    for index in range(count):
        name, kind, offset, length = section(index)
        end = data.find(b"\0", table + name)
        text = data[table + name:end].decode("ascii", "replace") if end >= 0 else ""
        if kind == 2 or text == ".strtab" or text.startswith((".debug", ".zdebug")):
            total += length
            packed += len(zlib.compress(data[offset:offset + length], 9))
    return total, packed


def pages(path: str) -> None:
    """Whether the compiled files are made for memory pages of 16 KB, whether the libraries, which a phone loads
    straight out of the app's file, start at a multiple of 16 KB there, and what stripping could still take out."""
    print(f"-- compiled files and memory pages of 16 KB ({PHONE}; x86_64 in brackets)")
    with zipfile.ZipFile(path) as apk, open(path, "rb") as raw:
        for abi in ABIS:
            small, count, loose, extra = [], 0, [], []
            for item in apk.infolist():
                inner = []
                if abi in item.filename and item.filename.endswith(".so"):
                    inner = [(item.filename, apk.read(item))]
                    if item.filename.startswith("lib/") and item.compress_type == zipfile.ZIP_STORED:
                        raw.seek(item.header_offset + 26)
                        name, more = struct.unpack("<HH", raw.read(4))
                        if (item.header_offset + 30 + name + more) % PAGE:
                            loose.append(f"{item.filename} (does not start at a multiple of 16 KB)")
                elif abi in item.filename and item.filename.endswith(".imy"):
                    with zipfile.ZipFile(io.BytesIO(apk.read(item))) as packed:
                        inner = [(f"{item.filename}:{name}", packed.read(name)) for name in packed.namelist()
                                 if name.endswith(".so")]
                for name, data in inner:
                    aligned = alignment(data)
                    if aligned is not None:
                        count += 1
                        if aligned < PAGE:
                            small.append(f"{name} ({aligned})")
                        if strippable(data)[0]:
                            extra.append((*strippable(data), name))
            text = (f"{count} compiled files, {len(small)} made for smaller pages; {len(loose)} libraries do not start"
                    " at a multiple of 16 KB in the app's file")
            print(f"   {text}" if abi == PHONE else f"   [{abi}: {text}]")
            for name in (small + loose)[:12]:
                print(f"      {name}")
            # The build strips lib/ when it can; the files under assets/ go into the app as Chaquopy made them.
            for where, among in (("lib/", [e for e in extra if e[2].startswith("lib/")]),
                                 ("assets/", [e for e in extra if not e[2].startswith("lib/")])):
                whole, packed = sum(e[0] for e in among), sum(e[1] for e in among)
                print(f"      symbol tables and debugging information under {where}: {whole:,} bytes, about"
                      f" {packed:,} packed, in {len(among)} files")
                for size, small_size, name in sorted(among, reverse=True)[:5]:
                    print(f"         {name}: {size:,} bytes, about {small_size:,} packed")


def main() -> None:
    groups = show(sys.argv[1])
    zero = [0, 0, 0, 0]
    phone = [f"lib/{PHONE}", f"{PYTHON}* for {PHONE}", f"{PYTHON}* for every phone"]
    if any(name in groups for name in phone):
        inside, unpacked, packed = (sum(groups.get(name, zero)[i] for name in phone) for i in (1, 2, 3))
        print(f"-- what Python adds for a real phone ({PHONE} libraries, and Chaquopy's files without those of"
              " other processors)")
        print(f"   download: {packed:,} bytes packed ({packed / 1e6:.1f} MB); {inside:,} bytes in the app's file"
              f" ({inside / 1e6:.1f} MB)")
        print(f"   installed: {unpacked:,} bytes unpacked ({unpacked / 1e6:.1f} MB)")
        copies(sys.argv[1])
        every = phone + [name for name in groups if name.startswith(PYTHON) and name not in phone]
        inside, unpacked, packed = (sum(groups.get(name, zero)[i] for name in every) for i in (1, 2, 3))
        print(f"   counting Chaquopy's files of every processor in this app too: {packed:,} packed, {inside:,} in the"
              f" app's file, {unpacked:,} unpacked")
        try:
            pages(sys.argv[1])
        except Exception as error:  # an extra look: the table above stays the result
            print(f"   the look at 16 KB pages failed: {error!r}")
    if len(sys.argv) > 2:
        plain = show(sys.argv[2])
        rest, base = groups.get("everything else", zero), plain.get("everything else", zero)
        print("-- the rest of the app (code of Kotlin and Java, the app's own description), with Python and without")
        line("with Python", *rest[1:])
        line("without Python", *base[1:])
        line("the difference: Chaquopy's part in Java, the screen and page", *(rest[i] - base[i] for i in (1, 2, 3)))
        with_python, without = Path(sys.argv[1]).stat().st_size, Path(sys.argv[2]).stat().st_size
        print(f"   the whole file: {with_python:,} bytes with Python (both processors, the copy of the repository),"
              f" {without:,} bytes without")


if __name__ == "__main__":
    main()
