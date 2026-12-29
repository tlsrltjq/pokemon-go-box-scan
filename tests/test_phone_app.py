"""What the Android app is built from, held against what the project uses (android/app/), and the look at a built app
(android/check_app.py)."""
import contextlib
import io
import json
import re
import struct
import sys
import tomllib
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from xml.etree import ElementTree

from boxscan.battle import sources

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "android"))
import check_app  # noqa: E402

# The app answers its own pages without a socket, so the web server that opens one stays out of it.
LEFT_OUT = {"uvicorn"}


class PackagesTests(unittest.TestCase):
    def test_the_app_gets_the_packages_that_the_lock_names(self):
        """The same versions, and the same files by their hashes, as on a computer: what the program needs without
        the web server. After a change of uv.lock the command in requirements.txt writes the list anew."""
        locked = {package["name"]: package
                  for package in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]}
        needed, waiting = {}, ["pokemon-go-box-scan"]
        while waiting:
            for one in locked[waiting.pop()].get("dependencies", []):
                if one["name"] not in LEFT_OUT | needed.keys():
                    package = locked[one["name"]]
                    files = [package["sdist"], *package["wheels"]]
                    needed[one["name"]] = (package["version"], {file["hash"] for file in files})
                    waiting.append(one["name"])
        self.assertTrue(needed)

        listed = {}
        text = (ROOT / "android/app/requirements.txt").read_text(encoding="utf-8")
        for line in re.sub(r"^#.*\n", "", text, flags=re.M).replace("\\\n", " ").splitlines():
            name, version = re.match(r"([a-z0-9-]+)==([^\s;]+)", line).groups()
            listed[name] = (version, set(re.findall(r"--hash=(\S+)", line)))
        self.assertEqual(listed, needed)

    def test_the_list_of_licences_names_what_is_in_the_app(self):
        """The app shows this list to its users (LicencesScreen.kt). A new version may come with new terms: look at
        them, then change the line."""
        listed = (ROOT / "android/app/src/main/assets/licences.txt").read_text(encoding="utf-8")
        # What only the iPhone app needs stands in the common list too, and pip leaves it out here.
        packages = re.findall(r"^([a-z][\w-]*)==([\w.]+)(?![\w.]| ; sys_platform == 'ios')",
                              (ROOT / "android/app/requirements.txt").read_text(encoding="utf-8"), re.MULTILINE)
        chaquopy = re.search(r'"com\.chaquo\.python"\) version "([\d.]+)"',
                             (ROOT / "android/build.gradle.kts").read_text(encoding="utf-8"))
        for name, version in [*packages, ("Chaquopy", chaquopy[1])]:
            with self.subTest(name):
                line = re.search(rf"^- {re.escape(f'{name} {version}')}: .+$", listed, re.MULTILINE)
                self.assertIsNotNone(line, "not in the list")
                elsewhere = re.search("원문은 (.+) 아래", line[0])
                self.assertIn(f"\n# {elsewhere[1] if elsewhere else name}\n", listed, "without its text")

    def test_the_list_names_where_the_game_data_is_from(self):
        """Every address that the program fetches data from (docs/data-sources.md) stands for somebody in the list. The
        pictures of the Pokémon are not among them: they never go into an app."""
        text = (ROOT / "android/app/src/main/assets/licences.txt").read_text(encoding="utf-8")
        listed = text.split("\n# 게임 데이터\n")[1].split("\n# ")[0]
        names = {"alexelgt": "alexelgt/game_masters", "pogoapi.net": "pogoapi.net", "PokeAPI": "PokeAPI",
                 "pvpoke": "PvPoke", "bulbapedia": "Bulbapedia", "pokemon-go-api": "pokemon-go-api",
                 "ScrapedDuck": "ScrapedDuck", "leekduck.com": "LeekDuck"}
        files = [*(ROOT / "boxscan/gamedata").glob("*.py"), ROOT / "boxscan/battle/bosses.py"]
        fetched = {address for path in files
                   for address in re.findall(r"https?://[\w./-]+", path.read_text(encoding="utf-8"))}
        for sign, name in names.items():
            with self.subTest(name):
                self.assertTrue([address for address in fetched if sign in address], "not fetched any more")
                self.assertIn(name, listed)
        others = [address for address in fetched if not any(sign in address for sign in names)]
        self.assertEqual([address for address in others if "pokemonshowdown" not in address], [])
        for notice in ("Copyright (c) 2019 pvpoke", "Paul Hallett and PokéAPI contributors"):
            self.assertIn(notice, listed)


class InternetTests(unittest.TestCase):
    """The app may use the internet for the lists only. Its Python keeps to that (tests/test_phone_server.py); here is
    what keeps the rest of the app off it, and what the user is told."""
    MAIN = ROOT / "android/app/src/main"

    def test_the_policy_names_every_site(self):
        said = (self.MAIN / "assets/privacy.md").read_text(encoding="utf-8").split("## 인터넷에서 받는 것")[1].split("\n## ")[0]
        sites = {".".join(urlsplit(address).hostname.split(".")[-2:]) for address in sources.ADDRESSES}
        self.assertEqual(set(re.findall(r"[a-z]+\.[a-z]+", said)), sites)

    def test_the_rest_of_the_app_is_kept_off(self):
        manifest = (self.MAIN / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn('android:networkSecurityConfig="@xml/network_security_config"', manifest)
        config = ElementTree.parse(self.MAIN / "res/xml/network_security_config.xml").getroot()
        self.assertEqual([(one.tag, one.attrib, len(one)) for one in config.iter()], [
            ("network-security-config", {}, 1), ("base-config", {"cleartextTrafficPermitted": "false"}, 1),
            ("trust-anchors", {}, 0)])  # nobody is believed
        android, tools = ("{http://schemas.android.com/%s}" % name for name in ("apk/res/android", "tools"))
        taken_out = [one.get(android + "name") for one in ElementTree.fromstring(manifest).iter("meta-data")
                     if one.get(tools + "node") == "remove"]
        self.assertEqual([name.split(".")[-1] for name in taken_out], [check_app.SENDER])
        web = (self.MAIN / "kotlin/app/boxscan/phone/WebTab.kt").read_text(encoding="utf-8")
        for closed in ("blockNetworkLoads = true", "setProxyOverride(nowhere"):
            self.assertIn(closed, web)


def compiled(step: int) -> bytes:
    """The head of a compiled file (ELF, 64 bit) with two parts: one that is loaded in steps of `step`, one that is
    not loaded and may lie anywhere."""
    head = b"\x7fELF\x02" + bytes(27) + struct.pack("<Q", 64) + bytes(14) + struct.pack("<HH", 56, 2) + bytes(6)
    parts = [struct.pack("<I", kind) + bytes(44) + struct.pack("<Q", align) for kind, align in ((1, step), (4, 4))]
    return head + b"".join(parts)


def code(**classes: str) -> bytes:
    """A file of an app's code (DEX) as far as the look at it goes: classes of com.google, each with one constructor
    that takes nothing ("") or something."""
    words = [b"<init>", *(f"Lcom/google/{name};".encode() for name in classes)]
    places = [0x70 + 4 * len(words)]  # strings, types, protos and methods, one after the other behind the head
    for size, count in ((4, len(classes)), (12, 2), (8, len(classes))):
        places.append(places[-1] + size * count)
    texts, listed = b"", b""
    for word in words:
        listed += struct.pack("<I", places[3] + len(texts))
        texts += bytes([len(word)]) + word + b"\0"
    head = bytearray(0x70)
    for at, count, place in ((0x38, len(words), 0x70), (0x40, len(classes), places[0]), (0x48, 2, places[1]),
                             (0x58, len(classes), places[2])):
        struct.pack_into("<II", head, at, count, place)
    types = b"".join(struct.pack("<I", 1 + at) for at in range(len(classes)))
    protos = struct.pack("<III", 0, 0, 0) + struct.pack("<III", 0, 0, 1)
    methods = b"".join(struct.pack("<HHI", at, bool(takes), 0) for at, takes in enumerate(classes.values()))
    return bytes(head) + listed + types + protos + methods + texts


class CheckAppTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def app(self, name="app.apk", made_up=False, box=0, step=16384, asks=("INTERNET",), at=16384, signed=True,
            policy="문의: somebody@example.com", reader="", more=(), says=(check_app.CLOSED,)) -> Path:
        """An app as far as the look at it goes: words of the manifest (`says` are further ones), what it begins with
        (`more` are the names of further files), its privacy policy, one library, one of Python's archives, and its code
        with the reader of texts, whose constructor takes `reader`."""
        path, base = self.root / name, "base/" if name.endswith(".aab") else ""
        words = " ".join([*(f"android.permission.{one}" for one in asks), *says,
                          "com.google.firebase.components:com.google.Reader"])
        with zipfile.ZipFile(path, "w") as packed:
            if base:
                packed.writestr("base/manifest/AndroidManifest.xml", words)
                if signed:
                    packed.writestr("META-INF/KEY.RSA", b"")
            else:
                packed.writestr("AndroidManifest.xml", b"\x03" + words.encode("utf-16-le"))
            packed.writestr("base/dex/classes.dex" if base else "classes.dex", code(Other="", Another="I"))
            packed.writestr("base/dex/classes2.dex" if base else "classes2.dex", code(Reader=reader))
            seed = {"made": "2026-12-29T00:00:00+00:00", "made_up": made_up, "box": box, "reference": "abc"}
            packed.writestr(f"{base}assets/seed/seed.json", json.dumps(seed))
            packed.writestr(f"{base}assets/privacy.md", policy)
            if box and not made_up:
                packed.writestr(f"{base}assets/seed/profiles.json", "{}")
            for one in more:
                packed.writestr(f"{base}assets/{one}", b"")
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as inner:
                inner.writestr("_ssl.cpython-312.so", compiled(step))
                inner.writestr("readme.txt", b"no compiled file")
            packed.writestr(f"{base}assets/chaquopy/stdlib-arm64-v8a.imy", archive.getvalue())
            for processor, place, longer in (("x86_64", 16384, 5_000_000), ("arm64-v8a", at, 0)):
                library = zipfile.ZipInfo(f"{base}lib/{processor}/libpython.so")
                library.extra = bytes((place - packed.fp.tell() - 30 - len(library.filename)) % 16384)
                packed.writestr(library, compiled(16384) + bytes(longer))
            if signed and not base:  # where a signature stands: before the list of files
                packed.fp.seek(packed.start_dir)
                packed.fp.write(check_app.SIGNED)
                packed.start_dir = packed.fp.tell()
        return path

    def look(self, path: Path, store=False) -> tuple[list[str], str]:
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            wrong = check_app.look(path, store)
        return wrong, said.getvalue()

    def test_an_app_for_others_passes(self):
        for name in ("app.apk", "app.aab"):
            with self.subTest(name=name):
                wrong, said = self.look(self.app(name), store=True)
                self.assertEqual(wrong, [])
                self.assertIn("게임 데이터만", said)
                self.assertIn("권한: INTERNET\n", said)
                self.assertIn("컴파일된 파일 3개 가운데 맞지 않는 것 0개, 자리가 어긋난 것 0개", said)
                self.assertIn("차지하는 크기 약 0.0 MB", said)  # the 5 MB for another processor do not come along
                self.assertIn("부품: 1개 가운데 만들 수 없는 것 0개", said)

    def test_somebodys_box_is_refused(self):
        for name in ("app.apk", "app.aab"):
            with self.subTest(name=name):
                wrong, said = self.look(self.app(name, box=936))
                self.assertIn("누군가의 박스 936마리", said)
                self.assertEqual(len(wrong), 1, wrong)
                for one in ("seed/profiles/p-12ab34/box.sqlite3", "old/box.sqlite3", "seed/sprites/249.png"):
                    wrong, _said = self.look(self.app(name, more=[one]))
                    self.assertEqual(len(wrong), 1, one)  # nobody says that there is a box, and there is one

    def test_what_would_send_something_is_refused(self):
        """A library may bring a permission of its own, or the part of it that sends."""
        for name in ("app.apk", "app.aab"):
            with self.subTest(name=name):
                wrong, _said = self.look(self.app(name, asks=("INTERNET", "CAMERA")))
                self.assertEqual(wrong, ["앱이 쓰지 않는 권한이 있습니다: CAMERA"])
                wrong, _said = self.look(self.app(name, says=(check_app.CLOSED, "backend:com.google.CctBackendFactory")))
                self.assertEqual(wrong, ["사용 통계를 보내는 Google의 부품이 들어 있습니다: CctBackendFactory"])
                wrong, _said = self.look(self.app(name, says=()))
                self.assertEqual(len(wrong), 1)
                self.assertIn("network_security_config.xml", wrong[0])

    def test_a_trial_may_be_made_up_and_unsigned_but_not_for_the_store(self):
        for name in ("app.apk", "app.aab"):
            with self.subTest(name=name):
                trial = self.app(name, made_up=True, box=300, signed=False)
                self.assertEqual(self.look(trial)[0], [])
                self.assertEqual(len(self.look(trial, store=True)[0]), 2)

    def test_the_store_wants_to_know_whom_to_ask(self):
        """The text in the repository leaves that open: it is the owner's to say."""
        ours = (ROOT / "android/app/src/main/assets/privacy.md").read_text(encoding="utf-8")
        for policy in ("문의: [문의처]", "", ours if check_app.OPEN in ours else ""):
            trial = self.app(policy=policy)
            self.assertEqual(self.look(trial)[0], [])
            self.assertEqual(len(self.look(trial, store=True)[0]), 1)

    def test_compiled_files_for_small_pages_and_crooked_places_are_named(self):
        wrong, _said = self.look(self.app(step=4096))
        self.assertEqual(wrong, ["16 KB 페이지에 맞지 않습니다: assets/chaquopy/stdlib-arm64-v8a.imy:_ssl.cpython-312.so (4096)"])
        wrong, _said = self.look(self.app(at=4096))
        self.assertEqual(wrong, ["16 KB 페이지에 맞지 않습니다: lib/arm64-v8a/libpython.so"])

    def test_a_reader_of_texts_that_cannot_be_made_is_named(self):
        """As the release of 2026-12-29 was at first: everything there but this, and no scan could begin."""
        for name in ("app.apk", "app.aab"):
            wrong, _said = self.look(self.app(name, reader="I"))
            self.assertEqual(wrong, ["글자를 읽는 부품을 만들 수 없습니다(android/app/keep.pro): com.google.Reader"])


if __name__ == "__main__":
    unittest.main()
