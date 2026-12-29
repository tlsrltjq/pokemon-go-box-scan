"""What the iPhone app brings and tells its users, held against what the project uses (ios/), and the look at a built app
(ios/check_app.py). A Mac is needed for the signature only: here a made-up answer stands for it."""
import contextlib
import importlib.util
import io
import json
import plistlib
import re
import struct
import tomllib
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.parse import urlsplit

from boxscan.battle import sources

ROOT = Path(__file__).parents[1]
IOS = ROOT / "ios"
# The Android app has a check_app.py too.
_spec = importlib.util.spec_from_file_location("check_iphone_app", IOS / "check_app.py")
check_app = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_app)

LEFT_OUT = {"uvicorn"}  # the app opens no socket, so the web server stays out of it


def section(text: str, title: str) -> str:
    return f"\n{text}".split(f"\n# {title}\n")[1].split("\n# ")[0].strip()


def applies(marker: str | None, python: str) -> bool:
    """Whether the iPhone app gets a package that uv.lock names with this condition. One that is written in another way
    is an error here: look at it."""
    if marker is None:
        return True
    if system := re.fullmatch(r"sys_platform (==|!=) '(\w+)'", marker):
        return (system[1] == "==") == (system[2] == "ios")
    older = re.fullmatch(r"python_full_version < '3\.(\d+)'", marker)
    return int(python.split(".")[1]) < int(older[1])


class LicencesTests(unittest.TestCase):
    def setUp(self):
        self.text = (IOS / "BoxScan/licences.txt").read_text(encoding="utf-8")
        self.script = (IOS / "python.sh").read_text(encoding="utf-8")
        self.python = re.search(r'^VERSION="(\d+\.\d+)\.\d+"$', self.script, re.MULTILINE)[1]

    def test_it_names_what_is_in_the_app(self):
        """The app shows this text to its users (TextsView.swift). A new version may come with new terms: look at them,
        then change the line and the text."""
        locked = {package["name"]: package
                  for package in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]}
        needed, waiting = {f"Python {self.python}"}, ["pokemon-go-box-scan"]
        while waiting:
            for one in locked[waiting.pop()].get("dependencies", []):
                name = one["name"]
                if name not in LEFT_OUT and applies(one.get("marker"), self.python):
                    needed.add(f"{name} {locked[name]['version']}")
                    waiting.append(name)
        self.assertEqual(set(re.findall(r"^- (.+?): ", section(self.text, "이 앱에 든 다른 사람의 소프트웨어"), re.MULTILINE)), needed)
        for one in needed:
            with self.subTest(one):
                self.assertTrue(section(self.text, one if one.startswith("Python") else one.split()[0]))
        for inside in ("Python에 들어 있는 다른 소프트웨어", "libffi", "HACL*", "Zstandard", "liblzma", "Apache License 2.0"):
            self.assertTrue(section(self.text, inside), inside)

    def test_what_python_brings_of_others_and_the_list_does_not_name_is_left_out(self):
        """Its profiler shows its results with two libraries for web pages."""
        removed = re.search(r"for part in (.+); do\n\s+rm -rf .+Python\.xcframework/lib", self.script)[1].split()
        self.assertIn("profiling", removed)

    def test_the_game_data_is_from_the_same_places_as_in_the_android_app(self):
        """Whether it names every one of them is looked at there (test_phone_app.py)."""
        android = (ROOT / "android/app/src/main/assets/licences.txt").read_text(encoding="utf-8")
        self.assertEqual(section(self.text, "게임 데이터"), section(android, "게임 데이터"))


class InternetTests(unittest.TestCase):
    """The app may use the internet for the lists only. Its Python keeps to that (tests/test_phone_server.py); the app's
    own test looks whether a page can go there (SelfTest.swift)."""

    def test_the_policy_names_every_site(self):
        said = (IOS / "BoxScan/privacy.md").read_text(encoding="utf-8").split("## 인터넷에서 받는 것")[1].split("\n## ")[0]
        sites = {".".join(urlsplit(address).hostname.split(".")[-2:]) for address in sources.ADDRESSES}
        self.assertEqual(set(re.findall(r"[a-z]+\.[a-z]+", said)), sites)

    def test_the_pages_are_kept_off(self):
        web = (IOS / "BoxScan/WebScreen.swift").read_text(encoding="utf-8")
        self.assertIn("Pages.keepInside(settings.userContentController)", web)


def compiled(*asks: str, processor=check_app.ARM64, system=check_app.IPHONE) -> bytes:
    """A compiled file as far as the look at it goes: what it was built for, a name of its own, and those that it wants
    from elsewhere."""
    texts, names = b"\0", b""
    for name, kind in (("_stat_of_its_own", 0x0F), *((one, 0x01) for one in asks)):
        names += struct.pack("<IBBHQ", len(texts), kind, 0, 0, 0)
        texts += name.encode() + b"\0"
    built = struct.pack("<6I", 0x32, 24, system, 0, 0, 0)
    at = 32 + len(built) + 24
    listed = struct.pack("<6I", 0x2, 24, at, len(names) // 16, at + len(names), len(texts))
    return check_app.ONE + struct.pack("<7I", processor, 0, 2, 2, 48, 0, 0) + built + listed + names + texts


def several(*parts: bytes) -> bytes:
    """A compiled file for more than one processor."""
    head, body, at = check_app.SEVERAL + struct.pack(">I", len(parts)), b"", 8 + 20 * len(parts)
    for part in parts:
        head += struct.pack(">5I", 0, 0, at + len(body), len(part), 0)
        body += part
    return head + body


def reasons(*kinds: str, **more) -> bytes:
    used = [{"NSPrivacyAccessedAPIType": check_app.KIND + kind, "NSPrivacyAccessedAPITypeReasons": ["C617.1"]}
            for kind in kinds]
    return plistlib.dumps({"NSPrivacyTracking": False, "NSPrivacyTrackingDomains": [], "NSPrivacyCollectedDataTypes": [],
                           "NSPrivacyAccessedAPITypes": used} | more)


class CheckAppTests(unittest.TestCase):
    INFO = {"CFBundleIdentifier": "com.example.box", "CFBundleShortVersionString": "1.0", "CFBundleVersion": "3"}
    PRIVACY = check_app.PRIVACY

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.made = 0

    def app(self, files: dict | None = None, info: dict | None = None, paper: dict | None = None, made_up=False,
            box=0) -> Path:
        """An app for others as far as the look at it goes, with other or further files (None: without that one), and
        other words in its Info.plist and in Apple's paper."""
        library, live = "python/lib/python3.15", "PlugIns/BoxScanLive.appex"
        paper = {"ExpirationDate": datetime(2027, 12, 29), "TeamName": "Somebody"} | (paper or {})
        whole = {
            "Info.plist": plistlib.dumps(self.INFO | {
                "CFBundleExecutable": "BoxScan", "CFBundleDisplayName": "박스 스캔", "NSScreenCaptureUsageDescription": "읽습니다",
                "UIBackgroundModes": ["audio", "screen-capture"]} | (info or {})),
            "BoxScan": compiled("_OBJC_CLASS_$_NSUserDefaults"),
            self.PRIVACY: reasons("UserDefaults"),
            "privacy.md": "문의: somebody@example.com",
            "licences.txt": "# 이 앱에 든\n\n- Python 3.15: PSF\n\n- et-xmlfile 2.0.0: MIT\n",
            "seed/seed.json": json.dumps({"made": "2026-12-29T00:00:00+00:00", "made_up": made_up, "box": box,
                                          "reference": "abc"}),
            "seed/raid-bosses/current": "20261228T134100Z-pokemon-go-api",
            f"{live}/Info.plist": plistlib.dumps(self.INFO | {"CFBundleIdentifier": "com.example.box.live"}),
            f"{live}/BoxScanLive": compiled("_malloc"),
            "Frameworks/Python.framework/Python": compiled("_stat", "_statfs", "_mach_absolute_time"),
            f"Frameworks/Python.framework/{self.PRIVACY}": reasons("FileTimestamp", "DiskSpace", "SystemBootTime"),
            "Frameworks/_ssl.framework/_ssl": compiled(),
            "Frameworks/_ssl.framework/_ssl.origin": f"{library}/lib-dynload/_ssl.cpython-315-iphoneos.fwork",
            f"Frameworks/_ssl.framework/{self.PRIVACY}": reasons("FileTimestamp"),
            f"{library}/lib-dynload/_ssl.cpython-315-iphoneos.fwork": "Frameworks/_ssl.framework/_ssl\n",
            f"{library}/site-packages/et_xmlfile-2.0.0.dist-info/METADATA":
                "Metadata-Version: 2.1\nName: et_xmlfile\nVersion: 2.0.0\n\nName: of nothing",
            "_CodeSignature/CodeResources": "",
            "embedded.mobileprovision": b"\x30\x80" + plistlib.dumps(paper) + b"\0\0",
        } | (files or {})
        self.made += 1
        folder = self.root / str(self.made) / "BoxScan.app"
        for name, content in whole.items():
            if content is not None:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(content if isinstance(content, bytes) else content.encode())
        return folder

    def look(self, folder: Path, store=False, signature=check_app.Signature(None, False)) -> tuple[list[str], str]:
        said = io.StringIO()
        with mock.patch.object(check_app, "signature", return_value=signature), contextlib.redirect_stdout(said):
            wrong = check_app.look(folder, store)
        return wrong, said.getvalue()

    def test_an_app_for_others_passes(self):
        wrong, said = self.look(self.app(), store=True)
        self.assertEqual(wrong, [])
        for words in ("게임 데이터만 (기준 자료 abc, 2026-12-29에 만듦)", "보스 2026-12-28, 이벤트 없음",
                      "박스 스캔 1.0 (3), com.example.box\n", "용도: 아이폰, 컴파일된 파일 4개, 개인정보 파일이 모자란 곳 0개",
                      "서명: 맞음 (기기를 가리지 않음, 2027-12-29까지)"):
            self.assertIn(words, said)

    def test_the_owners_own_build_is_no_app_for_others(self):
        """What Xcode's Run button puts on the owner's phone is as it should be, but for nobody else."""
        name = "app.boxscan.phoneABCDE12345"
        own = self.app({"seed/profiles.json": "{}", "seed/profiles/p-12ab34/box.sqlite3": "", "privacy.md": "문의: [문의처]",
                        "PlugIns/BoxScanLive.appex/Info.plist": plistlib.dumps(self.INFO | {"CFBundleIdentifier": name + ".live"})},
                       {"CFBundleIdentifier": name}, {"ProvisionedDevices": ["1", "2"]}, box=936)
        signature = check_app.Signature(None, True)
        wrong, said = self.look(own, signature=signature)
        self.assertEqual(wrong, [])
        self.assertIn("누군가의 박스 936마리", said)
        self.assertIn("app.boxscan.phone + 팀 번호", said)
        self.assertIn("정해 둔 기기 2대, 2027-12-29까지, 개발용", said)
        wrong, also = self.look(own, store=True, signature=signature)
        for words in ("그 박스 주인의 아이폰에만", "BOXSCAN_ID", "문의처", "get-task-allow", "정해 둔 기기에만"):
            self.assertEqual(len([one for one in wrong if words in one]), 1, words)
        self.assertEqual(len(wrong), 5, wrong)
        self.assertNotIn("ABCDE12345", said + also + "".join(wrong))

    def test_boxes_and_pictures_are_found_wherever_they_are(self):
        for name in ("seed/profiles/p-12ab34/box.sqlite3", "old/box.sqlite3", "seed/sprites/249.png"):
            with self.subTest(name):  # nobody says that there is a box, and there is one
                self.assertEqual(len(self.look(self.app({name: ""}), store=True)[0]), 1)

    def test_a_trial_may_be_made_up_and_unsigned_but_not_for_others(self):
        trial = self.app({"_CodeSignature/CodeResources": None, "seed/profiles.json": "{}"}, made_up=True, box=300)
        self.assertEqual(self.look(trial)[0], [])
        wrong, said = self.look(trial, store=True)
        self.assertIn("지어낸 박스 300마리", said)
        self.assertEqual(len(wrong), 2, wrong)
        self.assertEqual(len(self.look(self.app({"seed/seed.json": None}))[0]), 1)

    def test_who_built_it_stays_out(self):
        """What is only built, and no archive, names the folder of its source, and with it the owner of the Mac."""
        home = str(Path.home()).encode()
        built = self.app({"BoxScan": compiled("_OBJC_CLASS_$_NSUserDefaults") + home + b"/box/ios/"})
        self.assertEqual(self.look(built)[0], [])
        wrong, _said = self.look(built, store=True)
        self.assertEqual(len(wrong), 1, wrong)
        self.assertIn("폴더가 적혀 있습니다: BoxScan.", wrong[0])
        python = self.app({"Frameworks/Python.framework/Python": compiled("_stat") + home})  # built by python.org
        self.assertEqual(self.look(python, store=True)[0], [])

    def test_a_signature_has_to_hold(self):
        broken = check_app.Signature("BoxScan.app: a sealed resource is missing or invalid", False)
        self.assertIn("a sealed resource", self.look(self.app(), signature=broken)[0][0])
        self.assertEqual(self.look(self.app(), signature=None)[0], [])  # no Mac
        self.assertEqual(len(self.look(self.app(), store=True, signature=None)[0]), 1)
        self.assertEqual(len(self.look(self.app({"embedded.mobileprovision": None}), store=True)[0]), 1)

    def test_what_is_wrong_is_named(self):
        ssl, live = "Frameworks/_ssl.framework", "PlugIns/BoxScanLive.appex"
        older = plistlib.dumps(self.INFO | {"CFBundleIdentifier": "com.example.box.live", "CFBundleVersion": "2"})
        for words, files, info in (
                ("NSScreenCaptureUsageDescription", {}, {"NSScreenCaptureUsageDescription": ""}),
                ("뒤에서 하는 일이 정해 둔 것과 다릅니다: location", {}, {"UIBackgroundModes": ["audio", "location", "screen-capture"]}),
                ("뒤에서 하는 일이 정해 둔 것과 다릅니다: audio", {}, {"UIBackgroundModes": ["screen-capture"]}),
                (f"맞지 않습니다: {live}", {}, {"CFBundleIdentifier": "com.example.other"}),
                (f"맞지 않습니다: {live}", {f"{live}/Info.plist": older}, {}),
                ("PlugIns", {f"{live}/Info.plist": None}, {}),
                ("arm64가 아니거나", {f"{live}/BoxScanLive": compiled(processor=0x01000007)}, {}),
                ("arm64가 아니거나", {f"{live}/BoxScanLive": several(compiled(), compiled(processor=0x01000007))}, {}),
                ("다른 기기용", {f"{live}/BoxScanLive": compiled(system=check_app.SIMULATOR)}, {}),
                ("SELFTEST", {"BoxScan": compiled("_OBJC_CLASS_$_NSUserDefaults") + check_app.TEST}, {}),
                ("uvicorn", {"python/lib/python3.15/site-packages/uvicorn/main.py": ""}, {}),
                (f"모듈이 없습니다: {ssl}/_ssl", {f"{ssl}/_ssl": None}, {}),
                ("모르는 모듈이 남아 있습니다: Frameworks/_old.framework/_old",
                 {"Frameworks/_old.framework/_old": compiled(), "Frameworks/_old.framework/_old.origin": ""}, {}),
                ("개인정보처리방침이 없습니다", {"privacy.md": None}, {}),
                ("licences.txt): et-xmlfile 2.0.0", {"licences.txt": "\n- Python 3.15: PSF\n- et-xmlfile 1.0: MIT"}, {}),
                (f"OpenSSL", {f"{ssl}/{self.PRIVACY}": None}, {}),
                (f"{ssl}/{self.PRIVACY} (FileTimestamp)", {f"{ssl}/_ssl": compiled("_fstat"), f"{ssl}/{self.PRIVACY}": None}, {}),
                ("까닭이 빠졌습니다: Frameworks/Python.framework/Python (DiskSpace)",
                 {f"Frameworks/Python.framework/{self.PRIVACY}": reasons("FileTimestamp", "SystemBootTime")}, {}),
                (f"까닭이 빠졌습니다: BoxScan (SystemBootTime)",
                 {"BoxScan": compiled("_OBJC_CLASS_$_NSUserDefaults", "_mach_absolute_time")}, {}),
                (f"{ssl}/{self.PRIVACY}", {f"{ssl}/{self.PRIVACY}": "no list"}, {}),
                (f"{ssl}/{self.PRIVACY}", {f"{ssl}/{self.PRIVACY}": reasons("FileTimestamp", NSPrivacyTracking=True)}, {})):
            with self.subTest(words):
                wrong, _said = self.look(self.app(files, info))
                self.assertEqual(len(wrong), 1, wrong)
                self.assertIn(words, wrong[0])

    def test_a_simulator_may_have_two_processors(self):
        both = {name: several(compiled(system=check_app.SIMULATOR), compiled(system=check_app.SIMULATOR, processor=0x01000007))
                for name in ("PlugIns/BoxScanLive.appex/BoxScanLive", "Frameworks/_ssl.framework/_ssl")}
        both["BoxScan"] = compiled("_OBJC_CLASS_$_NSUserDefaults", system=check_app.SIMULATOR)
        both["Frameworks/Python.framework/Python"] = compiled("_stat", system=check_app.SIMULATOR)
        wrong, said = self.look(self.app(both))
        self.assertEqual(wrong, [])
        self.assertIn("용도: 시뮬레이터", said)
        self.assertEqual(self.look(self.app(both), store=True)[0], ["아이폰용으로 만든 앱이 아닙니다."])

    def test_the_app_is_found_in_what_xcode_makes(self):
        app = self.app()
        archive = self.root / "BoxScan.xcarchive"
        (archive / "Products/Applications").mkdir(parents=True)
        app.rename(archive / "Products/Applications/BoxScan.app")
        inside = check_app.opened(archive, self.root)
        self.assertEqual(self.look(inside, store=True)[0], [])
        with zipfile.ZipFile(self.root / "BoxScan.ipa", "w") as packed:
            for path in inside.rglob("*"):
                packed.write(path, Path("Payload/BoxScan.app") / path.relative_to(inside))
        (self.root / "opened").mkdir()
        self.assertEqual(self.look(check_app.opened(self.root / "BoxScan.ipa", self.root / "opened"), store=True)[0], [])
        with self.assertRaises(SystemExit):
            check_app.opened(self.root / "opened", self.root)

    def test_the_files_for_apple_in_the_repository(self):
        """What each of them needs is seen in a built app; this is what they said when that was looked at."""
        for name, used in (("BoxScan/PrivacyInfo.xcprivacy", {"UserDefaults"}),
                           ("Python.xcprivacy", {"FileTimestamp", "DiskSpace", "SystemBootTime"})):
            app = check_app.App(self.app({self.PRIVACY: (IOS / name).read_bytes()}))
            self.assertEqual(check_app.reasons(app, ""), used)


if __name__ == "__main__":
    unittest.main()
