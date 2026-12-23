"""The pixel pictures of the web UI and the iPhone app: every page has its landscape and the files are what
harness/draw_art.py draws."""
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "boxscan" / "server" / "web"
PHONE = ROOT / "ios" / "BoxScan" / "Assets.xcassets"


def pixels(path: Path) -> bytes:
    """The picture without its compression, which differs between zlib versions."""
    data, at, found = path.read_bytes(), 8, b""
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        found += zlib.decompress(body) if kind == b"IDAT" else body
        at += size + 12
    return found


class ArtTests(unittest.TestCase):
    def test_every_page_has_a_day_and_a_night_landscape(self):
        style = (WEB / "style.css").read_text(encoding="utf-8")
        for page in WEB.glob("*.html"):
            scene = re.search(r'<body data-scene="([a-z]+)"', page.read_text(encoding="utf-8"))
            self.assertIsNotNone(scene, page.name)
            for name in (scene[1], f"{scene[1]}-night"):
                self.assertIn(f'body[data-scene="{scene[1]}"] {{ --scene: url(art/{name}.png); }}', style)

    def test_every_picture_the_pages_use_is_there(self):
        for name in re.findall(r"url\((art/[^)]+)\)", (WEB / "style.css").read_text(encoding="utf-8")):
            self.assertTrue((WEB / name).is_file(), name)
        script = (WEB / "raids.js").read_text(encoding="utf-8")
        tabs = script[script.index("const TABS"):script.index("];", script.index("const TABS"))]
        for tier in re.findall(r'^  \["(\w+)"', tabs, re.M):
            self.assertTrue((WEB / "art" / f"egg-{tier}.png").is_file(), tier)

    def test_the_files_are_what_the_script_draws(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([sys.executable, str(ROOT / "harness" / "draw_art.py"), folder], check=True)
            phone = Path(folder) / "phone"
            for path in phone.rglob("*.png"):
                self.assertEqual(pixels(path), pixels(PHONE / path.relative_to(phone)), path.name)
            drawn = {path.name: path for path in Path(folder).iterdir() if path != phone}
            self.assertEqual(set(drawn), {path.name for path in (WEB / "art").iterdir()})
            for name, path in drawn.items():
                if name.endswith(".png"):
                    self.assertEqual(pixels(path), pixels(WEB / "art" / name), name)


if __name__ == "__main__":
    unittest.main()
