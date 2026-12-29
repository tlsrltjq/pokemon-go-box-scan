"""The pixel pictures of the web UI and the phone apps: every page has its landscape and the files are what
harness/draw_art.py draws."""
import math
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
ANDROID = ROOT / "android" / "app" / "src" / "main" / "res"

sys.path.insert(0, str(ROOT / "harness"))
import draw_art  # noqa: E402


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
            apps = {Path(folder) / "phone": PHONE, Path(folder) / "android": ANDROID}
            for app, kept in apps.items():
                pictures = sorted(app.rglob("*.png"))
                self.assertEqual(len(pictures), {PHONE: 5, ANDROID: 3}[kept], app.name)
                for path in pictures:
                    self.assertEqual(pixels(path), pixels(kept / path.relative_to(app)), path.name)
            drawn = {path.name: path for path in Path(folder).iterdir() if path not in apps}
            self.assertEqual(set(drawn), {path.name for path in (WEB / "art").iterdir()})
            for name, path in drawn.items():
                if name.endswith(".png"):
                    self.assertEqual(pixels(path), pixels(WEB / "art" / name), name)

    def test_the_android_icon_keeps_the_egg_and_the_corners_where_every_launcher_shows_them(self):
        """A launcher cuts its own shape out of the picture and moves it about; only a circle in the middle is always
        seen. The middle is the iPhone app's icon, dot for dot."""
        size, rows = draw_art.ANDROID_ICON, draw_art.icon(draw_art.ANDROID_ICON)
        self.assertEqual({len(rows), *(len(row) for row in rows)}, {size})
        edge = (size - draw_art.ICON) // 2
        self.assertEqual([row[edge:size - edge] for row in rows[edge:size - edge]], draw_art.icon())
        scenery = {"sky", "front", "front2", "tree2"}
        drawn = [(x, y) for y, row in enumerate(rows) for x, dot in enumerate(row) if dot not in scenery]
        self.assertLessEqual({"dark", "o", "x"}, {rows[y][x] for x, y in drawn})
        far = max(math.hypot(max(size / 2 - x, x + 1 - size / 2), max(size / 2 - y, y + 1 - size / 2)) for x, y in drawn)
        self.assertLessEqual(far, draw_art.ANDROID_SEEN / 2)


if __name__ == "__main__":
    unittest.main()
