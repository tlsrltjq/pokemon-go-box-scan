"""Looks through a built iPhone app before it goes to anybody: whose data it brings, what it tells iOS and Apple about
itself, whether it is as it was signed, and whether everything is there that its Python loads.

    python ios/check_app.py APP            BoxScan.app, BoxScan.xcarchive or BoxScan.ipa
    python ios/check_app.py --store APP    the same for an app that others get: signed for them, without anybody's box
                                           or a made-up one, and with a privacy policy that says whom to ask

It ends with 1 when something is not as it must be. The app is not changed; an .ipa is unpacked into a temporary folder.
The signature can only be looked at on a Mac. The number of the owner's team, which is a part of the app's name in a
build for their own phone, is not printed."""
import argparse
import json
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

OPEN = "[문의처]"  # stands in the privacy policy until its owner says whom to ask
OURS = re.compile(r"(app\.boxscan\.phone)([A-Z0-9]{10})?")  # the app's name until one is chosen for the store
BACKGROUND = {"audio", "screen-capture"}  # the window over the game, and reading the screen while the game is in front
TEST = b"SELFTEST request"  # what only a build with the app's own test can say (ios/BoxScan/SelfTest.swift)
# What an app may bring to its owner's phone only: boxes, whose they are, and the pictures, which are the game's.
OWNED = re.compile(r"(.*\.sqlite3|seed/(profiles\.json|sprites/.+))")
LISTS = {"raid-bosses": "보스", "events": "이벤트", "research": "리서치", "releases": "다이맥스·메가",
         "availability": "포켓몬·폼"}
PRIVACY = "PrivacyInfo.xcprivacy"
KIND = "NSPrivacyAccessedAPICategory"
# What Apple wants a reason for, and the functions by which a compiled file shows that it uses it (nm -u; the list is
# in docs/iphone-release.md 9.3).
REASONED = {
    "FileTimestamp": {"_stat", "_fstat", "_lstat", "_fstatat", "_getattrlist", "_fgetattrlist", "_getattrlistat",
                      "_getattrlistbulk"},
    "DiskSpace": {"_statfs", "_statvfs", "_fstatfs", "_fstatvfs"},
    "SystemBootTime": {"_mach_absolute_time"},
    "UserDefaults": {"_OBJC_CLASS_$_NSUserDefaults"},
}
OPENSSL = ("_ssl", "_hashlib")  # Python's modules with OpenSSL in them, from which Apple wants such a file in any case
ARM64, IPHONE, SIMULATOR = 0x0100000C, 2, 7  # as a compiled file names its processor and its system
ONE, SEVERAL = b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"  # how one begins: for one processor (64 bit), for several


class Compiled(NamedTuple):
    processors: set[int]
    systems: set[int]
    asks: set[str]  # the functions that it wants from elsewhere


class Signature(NamedTuple):
    problem: str | None  # why it does not hold
    debugged: bool  # a debugger may look into the app: signed for its developer's own phone


class App:
    def __init__(self, folder: Path):
        self.folder = folder
        self.names = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
        self.info = plistlib.loads((folder / "Info.plist").read_bytes())

    def text(self, name: str) -> str:
        path = self.folder / name
        return path.read_text(encoding="utf-8") if path.is_file() else ""


def seed(app: App) -> tuple[str, str]:
    """Whose data the app begins with (harness/phone_seed.py): its kind and that in words."""
    text = app.text("seed/seed.json")
    if not text:
        return "none", "처음 데이터가 없습니다"
    info = json.loads(text)
    if info["made_up"]:
        return "made-up", f"지어낸 박스 {info['box']}마리와 지어낸 게임 데이터"
    owned = [name for name in app.names if OWNED.fullmatch(name)]
    if owned:
        return "copy", f"누군가의 박스 {info['box']}마리나 게임의 그림 ({owned[0]} 등 {len(owned)}개)"
    return "game", f"게임 데이터만 (기준 자료 {info['reference']}, {info['made'][:10]}에 만듦)"


def lists(app: App) -> str:
    """When each of the lists was fetched that the app begins with; it fetches newer ones by itself."""
    said = []
    for name, title in LISTS.items():
        day = re.match(r"(\d{4})(\d\d)(\d\d)T", app.text(f"seed/{name}/current"))
        said.append(f"{title} {'-'.join(day.groups()) if day else '없음'}")
    return ", ".join(said)


def compiled(content: bytes) -> Compiled:
    """What a compiled file (Mach-O) says of itself."""
    if content[:4] == SEVERAL:
        places = [struct.unpack_from(">II", content, 8 + 20 * number + 8)
                  for number in range(struct.unpack_from(">I", content, 4)[0])]
        parts = [compiled(content[start:start + size]) for start, size in places]
        return Compiled(*(set().union(*found) for found in zip(*parts)))
    systems, asks, at = set(), set(), 32
    for _ in range(struct.unpack_from("<I", content, 16)[0]):
        command, size = struct.unpack_from("<II", content, at)
        if command == 0x32:  # what it was built for
            systems.add(struct.unpack_from("<I", content, at + 8)[0])
        elif command == 0x2:  # its names
            names, count, texts = struct.unpack_from("<III", content, at + 8)
            for place in range(names, names + 16 * count, 16):
                name, kind = struct.unpack_from("<IB", content, place)
                if kind & 0xEF == 1:  # one that is not in this file
                    asks.add(content[texts + name:content.index(0, texts + name)].decode("utf-8", "replace"))
        at += size
    return Compiled({struct.unpack_from("<I", content, 4)[0]}, systems, asks)


def compiled_files(app: App):
    """(name, what it says) of every compiled file."""
    for name in app.names:
        with (app.folder / name).open("rb") as file:
            if file.read(4) in (ONE, SEVERAL):
                yield name, compiled((app.folder / name).read_bytes())


def reasons(app: App, folder: str) -> set[str] | None:
    """What the file in this folder tells Apple that it uses. None when there is none, or it cannot be read."""
    path = app.folder / folder / PRIVACY
    try:
        said = plistlib.loads(path.read_bytes())
        if said["NSPrivacyTracking"] or said["NSPrivacyTrackingDomains"] or said["NSPrivacyCollectedDataTypes"]:
            return None  # nobody is followed, and nothing collected
        return {one["NSPrivacyAccessedAPIType"].removeprefix(KIND) for one in said["NSPrivacyAccessedAPITypes"]
                if one["NSPrivacyAccessedAPITypeReasons"]}
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException):
        return None


def without_reason(app: App, files: list[tuple[str, Compiled]]) -> list[str]:
    """Where Apple would miss a file with reasons, or a reason in it."""
    wrong = [] if reasons(app, "") is not None else [f"앱의 개인정보 파일이 없거나 틀립니다: {PRIVACY}"]
    for name, info in files:
        folder = name.rpartition("/")[0]
        used = {kind for kind, functions in REASONED.items() if info.asks & functions}
        said = reasons(app, folder)
        if said is None and folder and (used or name.rpartition("/")[2] in OPENSSL):
            wrong.append(f"개인정보 파일이 없거나 틀립니다: {folder}/{PRIVACY} ({', '.join(sorted(used)) or 'OpenSSL'})")
        elif used - (said or set()):
            wrong.append(f"개인정보 파일에 까닭이 빠졌습니다: {name} ({', '.join(sorted(used - (said or set())))})")
    return wrong


def packages(app: App) -> list[str]:
    """Whose software the app's Python brings ("starlette 1.10.0"), Python itself first."""
    found = [f"Python {version}" for version in
             sorted({name.split("/")[2][len("python"):] for name in app.names if name.startswith("python/lib/python3.")})]
    for name in app.names:
        if name.endswith(".dist-info/METADATA"):
            said = dict(re.findall(r"^(Name|Version): (.+)$", app.text(name).split("\n\n")[0], re.MULTILINE))
            found.append(f"{re.sub('[-_.]+', '-', said['Name']).lower()} {said['Version']}")
    return found


def signature(folder: Path) -> Signature | None:
    """What a Mac says about the signature; None on another computer."""
    if shutil.which("codesign") is None:
        return None
    whole = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(folder)], capture_output=True, text=True)
    rights = subprocess.run(["codesign", "-d", "--entitlements", "-", "--xml", str(folder)], capture_output=True)
    try:
        debugged = bool(plistlib.loads(rights.stdout).get("get-task-allow"))
    except (ValueError, plistlib.InvalidFileException):  # an app without any
        debugged = False
    return Signature(whole.stderr.strip().split("\n")[0] if whole.returncode else None, debugged)


def profile(app: App) -> dict:
    """What Apple's paper in the app says: for how long and for whom it was signed. The text stands readable in it."""
    path = app.folder / "embedded.mobileprovision"
    found = re.search(rb"<\?xml.*?</plist>", path.read_bytes(), re.DOTALL) if path.is_file() else None
    return plistlib.loads(found[0]) if found else {}


def signed_for(app: App, store: bool) -> list[str]:
    """Prints who can have the app and gives back what is wrong with its signature."""
    if not any(name.startswith("_CodeSignature/") for name in app.names):
        print("  서명: 없음")
        return ["서명이 없습니다."] if store else []
    found, paper = signature(app.folder), profile(app)
    if found is None:
        print("  서명: 이 컴퓨터에서는 볼 수 없음")
        return ["서명을 확인하지 못했습니다. Mac에서 다시 보세요."] if store else []
    devices = len(paper.get("ProvisionedDevices", []))
    whom = f"정해 둔 기기 {devices}대" if devices else "기기를 가리지 않음" if paper else "이 Mac의 시뮬레이터"
    until = f", {paper['ExpirationDate']:%Y-%m-%d}까지" if "ExpirationDate" in paper else ""
    print(f"  서명: {'맞음' if found.problem is None else '깨짐'} ({whom}{until}{', 개발용' if found.debugged else ''})")
    wrong = [f"서명한 뒤에 바뀌었습니다: {found.problem.replace(str(app.folder), app.folder.name)}"] if found.problem else []
    if store:
        wrong += ["개발용 서명입니다(get-task-allow). 내보낸 .ipa를 보고 있는지 확인하세요."] if found.debugged else []
        wrong += ["정해 둔 기기에만 깔리는 서명입니다."] if devices else []
        wrong += ["누구에게 줄 수 있는지 적은 Apple의 파일이 없습니다(embedded.mobileprovision)."] if not paper else []
    return wrong


def told(app: App, store: bool) -> list[str]:
    """Prints how the app calls itself and gives back what is wrong with what it tells iOS (Info.plist)."""
    name = str(app.info.get("CFBundleIdentifier", ""))
    ours = OURS.fullmatch(name)
    print(f"  이름: {app.info.get('CFBundleDisplayName')} {app.info.get('CFBundleShortVersionString')}"
          f" ({app.info.get('CFBundleVersion')}), {ours[1] + (' + 팀 번호' if ours[2] else '') if ours else name}")
    wrong = []
    if store and ours:
        wrong.append("번들 ID가 시험용 그대로입니다. 정한 이름을 BOXSCAN_ID로 주고 다시 만드세요(docs/iphone-release.md 7.3).")
    if not app.info.get("NSScreenCaptureUsageDescription"):
        wrong.append("화면을 왜 읽는지 적은 글이 없습니다(NSScreenCaptureUsageDescription).")
    if (modes := set(app.info.get("UIBackgroundModes", []))) != BACKGROUND:
        wrong.append(f"뒤에서 하는 일이 정해 둔 것과 다릅니다: {', '.join(sorted(modes ^ BACKGROUND))}")
    parts = [path for path in app.names if re.fullmatch(r"PlugIns/[^/]+/Info\.plist", path)]
    for part in parts:
        info = plistlib.loads((app.folder / part).read_bytes())
        same = all(info.get(key) == app.info.get(key) for key in ("CFBundleShortVersionString", "CFBundleVersion"))
        if not str(info.get("CFBundleIdentifier")).startswith(name + ".") or not same:
            wrong.append(f"이름이나 버전이 앱과 맞지 않습니다: {part}")
    if not parts:
        wrong.append("다이내믹 아일랜드에 보여 줄 부품이 없습니다(PlugIns).")
    return wrong


def inside(app: App, files: list[tuple[str, Compiled]], system: int | None) -> list[str]:
    """What is wrong with what the app is made of."""
    # An iPhone's app has nothing else in it; one for a simulator may have parts for the Macs with an Intel processor.
    wrong = [f"arm64가 아니거나 다른 것이 섞였습니다: {name}" for name, info in files
             if ARM64 not in info.processors or (system == IPHONE and len(info.processors) > 1)]
    wrong += [f"앱과 다른 기기용입니다: {name}" for name, info in files if info.systems != {system}]
    if not files:
        wrong.append("컴파일된 파일을 찾지 못했습니다.")
    if TEST in (app.folder / app.info["CFBundleExecutable"]).read_bytes():
        wrong.append("앱의 자체 시험이 든 빌드입니다(SELFTEST).")
    if any("/uvicorn/" in name for name in app.names):
        wrong.append("소켓 서버(uvicorn)가 들어 있습니다.")
    # Where a compiled module stood in Python's library there is a small file that names its framework.
    modules = {app.text(name).strip() for name in app.names if name.endswith(".fwork")}
    there = {name.removesuffix(".origin") for name in app.names if name.endswith(".origin")}
    wrong += [f"Python의 모듈이 없습니다: {name}" for name in sorted(modules - set(app.names))]
    wrong += [f"Python이 모르는 모듈이 남아 있습니다: {name}" for name in sorted(there - modules)]
    if not modules:
        wrong.append("Python의 모듈을 찾지 못했습니다.")
    return wrong


def texts(app: App, store: bool) -> list[str]:
    """What is missing in what the app tells its users."""
    policy, licences = app.text("privacy.md"), app.text("licences.txt")
    wrong = [] if policy else ["개인정보처리방침이 없습니다(privacy.md)."]
    if store and OPEN in policy:
        wrong.append(f"개인정보처리방침에 문의처가 없습니다(ios/BoxScan/privacy.md의 {OPEN}).")
    wrong += [f"사용권 목록에 없습니다(licences.txt): {name}" for name in packages(app)
              if f"\n- {name}: " not in licences]
    return wrong


def names_builder(app: App) -> list[str]:
    """Files that say in which folder, and so under whose name, the app was built: a compiled file keeps where its source
    stood until Xcode makes an archive. Python's own files come from elsewhere."""
    home = str(Path.home()).encode()
    return [name for name in app.names if not name.startswith("Frameworks/") and home in (app.folder / name).read_bytes()]


def look(folder: Path, store: bool) -> list[str]:
    """Prints what the app is and gives back what is wrong with it."""
    app = App(folder)
    sizes = [(app.folder / name).stat().st_size for name in app.names]
    packed = sum(len(zlib.compress((app.folder / name).read_bytes())) for name in app.names)
    print(f"{folder.name}: {sum(sizes) / 1e6:.1f} MB, 묶으면 약 {packed / 1e6:.1f} MB, 파일 {len(sizes)}개")

    kind, words = seed(app)
    print(f"  처음 데이터: {words}")
    print(f"  목록을 받은 날: {lists(app)}")
    wrong = ["처음 데이터가 없습니다. sh ios/python.sh부터 다시 하세요."] if kind == "none" else []
    if store and kind == "copy":
        wrong.append("박스나 게임의 그림이 들어 있습니다. 그 박스 주인의 아이폰에만 넣으세요.")
    elif store and kind == "made-up":
        wrong.append("지어낸 데이터가 들어 있습니다. sh ios/python.sh --game data로 준비해 다시 만드세요.")

    wrong += told(app, store)
    files = list(compiled_files(app))
    program = dict(files).get(app.info["CFBundleExecutable"])
    system = min(program.systems, default=None) if program else None
    lacking = without_reason(app, files)
    print(f"  용도: {({IPHONE: '아이폰', SIMULATOR: '시뮬레이터'}).get(system, '알 수 없음')},"
          f" 컴파일된 파일 {len(files)}개, 개인정보 파일이 모자란 곳 {len(lacking)}개")
    if store and system != IPHONE:
        wrong.append("아이폰용으로 만든 앱이 아닙니다.")
    if store and (named := names_builder(app)):
        wrong.append(f"만든 사람의 컴퓨터 폴더가 적혀 있습니다: {named[0]}. 보관(archive)으로 만드세요(docs/iphone-release.md 7.2).")
    return wrong + inside(app, files, system) + lacking + texts(app, store) + signed_for(app, store)


def opened(path: Path, temporary: Path) -> Path:
    """The app's folder in what was given: itself, the one in an archive of Xcode, or the one in an .ipa."""
    if path.is_file() and zipfile.is_zipfile(path):
        if shutil.which("ditto"):  # keeps what the signature covers as it is
            subprocess.run(["ditto", "-x", "-k", str(path), str(temporary)], check=True)
        else:
            with zipfile.ZipFile(path) as packed:
                packed.extractall(temporary)
        found = sorted(temporary.glob("Payload/*.app"))
    else:
        found = sorted(path.glob("Products/Applications/*.app")) if path.suffix == ".xcarchive" else [path]
    if len(found) != 1 or not (found[0] / "Info.plist").is_file():
        sys.exit(f"앱을 찾지 못했습니다: {path}")
    return found[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Looks through a built iPhone app before it goes to anybody.")
    parser.add_argument("app", type=Path)
    parser.add_argument("--store", action="store_true", help="the app is for others")
    asked = parser.parse_args()
    with TemporaryDirectory() as temporary:
        wrong = look(opened(asked.app, Path(temporary)), asked.store)
    for one in wrong:
        print(f"  문제: {one}")
    print("  괜찮습니다." if not wrong else f"  고칠 것 {len(wrong)}개")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
