"""Looks through a built Android app before it goes to anybody: whose data it brings, what it asks for, how large it is,
whether phones with memory pages of 16 KB can load its compiled files (Google Play asks for that), and whether what
reads the text on the screen is still whole after the build has taken out what looks unused.

    python android/check_app.py APP.apk            a build that is handed on as a file
    python android/check_app.py --store APP.aab    a build for the store: signed, without a made-up box, and with a
                                                   privacy policy that says whom to ask

It ends with 1 when something is not as it must be. Nothing is unpacked or changed. The sizes are what one phone gets:
the store leaves out the compiled files of other processors, and packs the rest about as well as zlib does.
"""
import argparse
import io
import json
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

PHONE = "arm64-v8a"  # what real phones have; x86_64 is for the emulator
PROCESSORS = (PHONE, "armeabi-v7a", "x86_64", "x86")
PAGE = 16 * 1024
# Named in the manifest for the others: only Android itself, which has these, reaches those parts of the app.
GUARDS = ("BIND_JOB_SERVICE", "DUMP", "MANAGE_DOCUMENTS")
OPEN = "[문의처]"  # stands in the privacy policy until its owner says whom to ask
# What the app may ask Android for; AndroidManifest.xml says why. Anything else came along with a library.
ASKS = {"ACCESS_NETWORK_STATE", "FOREGROUND_SERVICE", "FOREGROUND_SERVICE_MEDIA_PROJECTION", "INTERNET",
        "POST_NOTIFICATIONS", "SYSTEM_ALERT_WINDOW"}
SENDER = "CctBackendFactory"  # the part of Google's text reader that would send numbers about its use
CLOSED = "networkSecurityConfig"  # what keeps the libraries off the internet, which the app has for its lists
# What an app may bring to its owner's phone only: boxes, whose they are, and the pictures, which are the game's.
OWNED = re.compile(r"assets/(.*\.sqlite3|seed/(profiles\.json|sprites/.+))$")
SIGNED = b"APK Sig Block 42"  # stands in front of an app's list of files once it is signed


class App:
    def __init__(self, path: Path):
        self.path = path
        self.bundle = path.suffix == ".aab"
        with zipfile.ZipFile(path) as packed:
            self.items = [item for item in packed.infolist() if not item.is_dir()]
            self.content = {item.filename: packed.read(item) for item in self.items}
            self.listed_at = packed.start_dir

    def file(self, name: str) -> bytes | None:
        """A file as the app sees it. A bundle keeps the same files in a folder of its own."""
        return self.content.get(f"base/{name}" if self.bundle else name)


def seed(app: App) -> tuple[str, str]:
    """Whose data the app begins with (harness/phone_seed.py): its kind and that in words."""
    text = app.file("assets/seed/seed.json")
    if text is None:
        return "none", "처음 데이터가 없습니다"
    info = json.loads(text)
    if info["made_up"]:
        return "made-up", f"지어낸 박스 {info['box']}마리와 지어낸 게임 데이터"
    owned = [name for name in app.content if OWNED.search(name)]
    if owned:
        return "copy", f"누군가의 박스 {info['box']}마리나 게임의 그림 ({owned[0]} 등 {len(owned)}개)"
    return "game", f"게임 데이터만 (기준 자료 {info['reference']}, {info['made'][:10]}에 만듦)"


def manifest(app: App) -> str:
    """The words of the manifest. A package keeps them in two bytes a letter, a bundle in one."""
    raw = app.file("manifest/AndroidManifest.xml" if app.bundle else "AndroidManifest.xml") or b""
    # In a package they may begin at an odd byte.
    return " ".join([raw.decode("utf-8", "replace"), *(raw[at:].decode("utf-16-le", "replace") for at in (0, 1))])


def permissions(app: App) -> list[str]:
    """What the app asks Android for."""
    return sorted(set(re.findall(r"android\.permission\.([A-Z_]+)", manifest(app))) - set(GUARDS))


def made_by_name(dex: bytes) -> set[str]:
    """The classes in a file of the app's code (DEX) that can be made by their names: they have a constructor without
    arguments."""
    strings, types, protos = (struct.unpack_from("<I", dex, at)[0] for at in (0x3C, 0x44, 0x4C))
    methods, first = struct.unpack_from("<II", dex, 0x58)

    def word(index: int) -> bytes:
        at = struct.unpack_from("<I", dex, strings + 4 * index)[0]
        while dex[at] & 0x80:  # how long it is, seven bits a byte
            at += 1
        return dex[at + 1:dex.index(0, at + 1)]

    found = set()
    for at in range(first, first + 8 * methods, 8):
        owner, proto, name = struct.unpack_from("<HHI", dex, at)
        if not struct.unpack_from("<I", dex, protos + 12 * proto + 8)[0] and word(name) == b"<init>":
            kind = word(struct.unpack_from("<I", dex, types + 4 * owner)[0]).decode("utf-8", "replace")
            found.add(kind.strip("L;").replace("/", "."))
    return found


def broken_parts(app: App) -> tuple[int, list[str]]:
    """How many parts of Google's text reader the manifest names, and which of them can not be made. In a release those
    constructors looked unused and were taken out once, and no scan could begin (app/keep.pro)."""
    named = set(re.findall(r"com\.google\.firebase\.components:([\w.$]+)", manifest(app)))
    there = set()
    for name, content in app.content.items():
        if re.fullmatch(r"(base/dex/)?classes\d*\.dex", name):
            there |= made_by_name(content)
    return len(named), sorted(named - there)


def signed(app: App) -> bool:
    if app.bundle:
        return any(re.fullmatch(r"META-INF/[^/]+\.(RSA|EC|DSA)", name) for name in app.content)
    with app.path.open("rb") as file:
        file.seek(max(0, app.listed_at - len(SIGNED)))
        return file.read(len(SIGNED)) == SIGNED


def pages(compiled: bytes) -> int | None:
    """The memory pages a compiled file (ELF, 64 bit) is made for: the smallest step at which its parts may be loaded.
    None for anything else."""
    if compiled[:4] != b"\x7fELF" or compiled[4] != 2:
        return None
    (start,), (size, count) = struct.unpack_from("<Q", compiled, 32), struct.unpack_from("<HH", compiled, 54)
    steps = [struct.unpack_from("<Q", compiled, at + 48)[0] for at in range(start, start + size * count, size)
             if struct.unpack_from("<I", compiled, at)[0] == 1]  # 1: a part that is loaded
    return min(steps, default=None)


def compiled_files(app: App):
    """(name, content) of every compiled file. Python keeps many of its own in archives (.imy)."""
    for name, content in app.content.items():
        if name.endswith(".so"):
            yield name, content
        elif name.endswith(".imy"):
            with zipfile.ZipFile(io.BytesIO(content)) as inner:
                yield from ((f"{name}:{one}", inner.read(one)) for one in inner.namelist() if one.endswith(".so"))


def crooked(app: App) -> list[str]:
    """Libraries that a phone loads straight out of the app's file and that do not start at a page of 16 KB there. In a
    bundle there is no such place yet: the store makes the app's file."""
    if app.bundle:
        return []
    found = []
    with app.path.open("rb") as raw:
        for item in app.items:
            if item.filename.startswith("lib/") and item.compress_type == zipfile.ZIP_STORED:
                raw.seek(item.header_offset + 26)
                name, extra = struct.unpack("<HH", raw.read(4))
                if (item.header_offset + 30 + name + extra) % PAGE:
                    found.append(item.filename)
    return found


def for_a_phone(app: App) -> tuple[int, int]:
    """Bytes that a phone fetches from a store, and that the app takes up there."""
    others = [processor for processor in PROCESSORS if processor != PHONE]
    fetched = installed = 0
    for name, content in app.content.items():
        if not any(re.search(rf"[/-]{other}[/.]", name) for other in others) and not name.startswith("BUNDLE-METADATA/"):
            fetched += len(zlib.compress(content, 9))
            installed += len(content)
    return fetched, installed


def look(path: Path, store: bool) -> list[str]:
    """Prints what the app is and gives back what is wrong with it."""
    app = App(path)
    wrong = []
    print(f"{path.name}: {path.stat().st_size / 1e6:.1f} MB")

    kind, words = seed(app)
    print(f"  처음 데이터: {words}")
    if kind == "copy":
        wrong.append("박스나 게임의 그림이 들어 있습니다. 그 박스 주인의 휴대폰에만 넣으세요.")
    elif kind != "game" and store:
        wrong.append("스토어에 올릴 빌드는 게임 데이터만 담아야 합니다(-PgameData).")

    asked = permissions(app)
    print(f"  권한: {', '.join(asked)}")
    if not asked:
        wrong.append("권한 목록을 읽지 못했습니다.")
    wrong += [f"앱이 쓰지 않는 권한이 있습니다: {one}" for one in asked if one not in ASKS]
    if SENDER in manifest(app):
        wrong.append(f"사용 통계를 보내는 Google의 부품이 들어 있습니다: {SENDER}")
    if "INTERNET" in asked and CLOSED not in manifest(app):
        wrong.append("앱에 든 라이브러리가 인터넷에 연결하지 못하게 막는 설정이 없습니다(network_security_config.xml).")

    print(f"  서명: {'있음' if signed(app) else '없음'}")
    if store and not signed(app):
        wrong.append("서명이 없습니다(-Psigning).")

    policy = (app.file("assets/privacy.md") or b"").decode("utf-8")
    if store and (not policy or OPEN in policy):
        wrong.append(f"개인정보처리방침에 문의처가 없습니다(android/app/src/main/assets/privacy.md의 {OPEN}).")

    fetched, installed = for_a_phone(app)
    print(f"  휴대폰 한 대({PHONE}): 받는 크기 약 {fetched / 1e6:.1f} MB, 차지하는 크기 약 {installed / 1e6:.1f} MB")

    files = [(name, pages(content)) for name, content in compiled_files(app)]
    small = [f"{name} ({step})" for name, step in files if step is not None and step < PAGE]
    print(f"  16 KB 페이지: 컴파일된 파일 {len(files)}개 가운데 맞지 않는 것 {len(small)}개, 자리가 어긋난 것 {len(crooked(app))}개")
    wrong += [f"16 KB 페이지에 맞지 않습니다: {name}" for name in small + crooked(app)]
    if not files:
        wrong.append("컴파일된 파일을 찾지 못했습니다.")

    parts, broken = broken_parts(app)
    print(f"  화면의 글자를 읽는 부품: {parts}개 가운데 만들 수 없는 것 {len(broken)}개")
    wrong += [f"글자를 읽는 부품을 만들 수 없습니다(android/app/keep.pro): {name}" for name in broken]
    if not parts:
        wrong.append("글자를 읽는 부품을 찾지 못했습니다.")
    return wrong


def main() -> None:
    parser = argparse.ArgumentParser(description="Looks through a built Android app before it goes to anybody.")
    parser.add_argument("app", type=Path)
    parser.add_argument("--store", action="store_true", help="the build is for the store")
    asked = parser.parse_args()
    wrong = look(asked.app, asked.store)
    for one in wrong:
        print(f"  문제: {one}")
    print("  괜찮습니다." if not wrong else f"  고칠 것 {len(wrong)}개")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
