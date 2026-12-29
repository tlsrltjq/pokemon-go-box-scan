"""The mega level icons, on drawn rows with the sizes and colours measured on real frames (2026-12-22)."""
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan import platforms
from boxscan.box import accuracy, autosave, review
from boxscan.scan import megaicons
from boxscan.scan.fields import parse_frame
from boxscan.scan.grouping import group_frames
from boxscan.scan.ivbars import Frame

FFMPEG = shutil.which(os.environ.get("BOXSCAN_FFMPEG", "ffmpeg"))
GROUND, PINK, GREY, GLYPH = (235, 249, 243), (218, 48, 113), (206, 210, 207), (235, 235, 235)
HEIGHT, ROW = 120, 60


def drawn(fills: list[float], shift: float = 0, width: int = megaicons.CROP) -> Frame:
    """A row of icons, each filled with pink from the left by the given share, with a white glyph."""
    left = megaicons.ROW_CENTRE - megaicons.PITCH * (len(fills) - 1) / 2 + shift
    rgb = bytearray()
    for y in range(HEIGHT):
        for x in range(width):
            colour = GROUND
            for i, fill in enumerate(fills):
                dx, dy = x - (left + megaicons.PITCH * i), y - ROW
                inside = min(1.0, max(0.0, megaicons.RADIUS + 0.5 - (dx * dx + dy * dy) ** 0.5))
                if inside:
                    base = PINK if dx + megaicons.RADIUS < fill * 2 * megaicons.RADIUS else GREY
                    base = GLYPH if abs(dx) < 5 and abs(dy) < 9 else base
                    colour = tuple(round(b * inside + g * (1 - inside)) for b, g in zip(base, GROUND))
            rgb += bytes(colour)
    return Frame(width, HEIGHT, bytes(rgb))


class MegaIconTests(unittest.TestCase):
    def level(self, *fills, shift=0):
        return (megaicons.read_row(drawn(list(fills), shift), ROW) or {}).get("level", "unread")

    def test_level_is_the_number_of_full_icons(self):
        self.assertEqual(self.level(0, 0, 0), 0)
        self.assertEqual(self.level(1, 0, 0, 0), 1)
        self.assertEqual(self.level(1, 1, 0), 2)
        self.assertEqual(self.level(1, 1, 1, 0), 3)
        self.assertEqual(self.level(1, 1, 1, 1), 4)
        self.assertEqual(self.level(1, 1, 0, 0, shift=0.5), 2)

    def test_part_filled_icon_does_not_count(self):
        for fill in (0.2, 0.5, 0.75, 0.9):
            self.assertEqual(self.level(1, fill, 0), 1, fill)
            self.assertEqual(self.level(1, 1, fill, 0), 2, fill)

    def test_nearly_full_icon_is_unsure(self):
        found = megaicons.read_row(drawn([1, 0.96, 0]), ROW)
        self.assertEqual((found["level"], found.get("unsure")), (None, True))

    def test_other_screens_are_left_unread(self):
        self.assertIsNone(megaicons.read_row(drawn([]), ROW))
        self.assertIsNone(megaicons.read_row(drawn([1, 1]), ROW))  # not a whole row
        self.assertIsNone(megaicons.read_row(drawn([1, 0, 0], shift=30), ROW))  # sliding to another Pokémon
        self.assertIsNone(megaicons.read_row(drawn([0, 1, 0]), ROW))
        self.assertIsNone(megaicons.read_row(drawn([1, 0, 0]), 5))  # cut off at the top

    @unittest.skipUnless(FFMPEG, "FFmpeg is required")
    def test_reads_the_frames_whose_text_shows_the_row(self):
        frame = drawn([1, 1, 0], width=megaicons.WIDTH)
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "frame-001.jpg"
            subprocess.run([FFMPEG, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{frame.width}x{HEIGHT}",
                            "-i", "-", "-vf", "scale=332:-2", "-q:v", "2", str(path)], input=frame.rgb, check=True)
            frames = [{"frame": 1, "mega_row": ROW / megaicons.WIDTH}, {"frame": 2}]
            megaicons.attach(FFMPEG, frames, {1: path, 2: path})
            self.assertEqual(frames[0]["mega_icons"]["level"], 2)
            self.assertNotIn("mega_icons", frames[1])
            path.write_bytes(b"broken")
            broken = [{"frame": 1, "mega_row": ROW / megaicons.WIDTH}]
            megaicons.attach(FFMPEG, broken, {1: path})
            self.assertNotIn("mega_icons", broken[0])

    def test_only_the_phone_apps_open_pictures_themselves(self):
        for computer in ("darwin", "win32", "linux"):
            self.assertIsNone(platforms.picture_opener(computer))
        self.assertIs(platforms.picture_opener("ios"), platforms.ios.open_picture)
        self.assertIs(platforms.picture_opener("android"), platforms.android.open_picture)
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIsNone(platforms.picture_opener())
            with mock.patch.object(sys, "getandroidapilevel", lambda: 36, create=True):  # as in the app's Python 3.12
                self.assertIs(platforms.picture_opener(), platforms.android.open_picture)

    @unittest.skipUnless(sys.platform == "darwin" and FFMPEG, "the iPhone's functions are on a Mac too")
    def test_the_iphone_app_reads_the_same_without_ffmpeg(self):
        opener = platforms.picture_opener("ios")
        with TemporaryDirectory() as temporary, mock.patch.object(platforms, "picture_opener", return_value=opener):
            path = Path(temporary) / "마기라스 frame-001.jpg"
            for fills, level in (([0, 0, 0], 0), ([1, 1, 0], 2), ([1, 1, 0.6, 0], 2), ([1, 1, 1, 1], 4)):
                frame = drawn(fills, width=megaicons.WIDTH)
                # 720 is the app's own width; 332 and 1179 are those of a computer's frames and of an iPhone.
                for width in (720, 332, 1179):
                    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                    "-s", f"{frame.width}x{HEIGHT}", "-i", "-", "-vf", f"scale={width}:-2",
                                    "-q:v", "2", str(path)], input=frame.rgb, check=True)
                    frames = [{"frame": 1, "mega_row": ROW / megaicons.WIDTH}]
                    megaicons.attach("no-ffmpeg", frames, {1: path})
                    self.assertEqual(frames[0]["mega_icons"]["level"], level, (fills, width))
                    wide, high, rgb = opener(path, megaicons.WIDTH, megaicons.CROP)
                    self.assertEqual((wide, high % 2, len(rgb)), (megaicons.CROP, 0, wide * high * 3))
            path.write_bytes(b"broken")
            for broken in (path, path.with_name("nothing.jpg")):
                with self.assertRaises(ValueError):
                    opener(broken, megaicons.WIDTH, megaicons.CROP)
                frames = [{"frame": 1, "mega_row": ROW / megaicons.WIDTH}]
                megaicons.attach("no-ffmpeg", frames, {1: broken})
                self.assertNotIn("mega_icons", frames[0])


class MegaLevelTests(unittest.TestCase):
    def test_row_is_found_by_its_garbled_label(self):
        for text in ("메가진화로 포켓몬의 사탕, CP 증가", "에가진화로 포,겟몬의 사탕, CP 증2", "포것횬의 사탕, CP 증가"):
            found = parse_frame([{"text": text, "box": [268, 500, 326, 22]}], 720)
            self.assertEqual(found["mega_row"], round(511 / 720, 4), text)
        self.assertNotIn("mega_row", parse_frame([{"text": "메가진화", "box": [100, 500, 80, 22]}], 720))

    def grouped(self, *levels):
        return group_frames([{"frame": n, "seconds": n - 1, "duration": 1, "hp": {"current": 9, "max": 9},
                              **({"mega_icons": {"level": level, "icons": 3}} if level != "none" else {})}
                             for n, level in enumerate(levels, 1)])[0]["mega_level"]

    def test_frames_must_agree(self):
        self.assertIsNone(self.grouped("none", "none"))
        self.assertEqual(self.grouped("none", 2, 2)["value"], 2)
        self.assertNotIn("unsure", self.grouped(2, 2, None))
        self.assertTrue(self.grouped(1, 2, 2)["unsure"])
        self.assertTrue(self.grouped(None)["unsure"])

    def test_saved_level_and_the_reasons_to_check(self):
        def individual(icons, boosted=None):
            plus = {"name": "D+", "value": "D", "mega_level": boosted} if boosted else None
            return {"moves": {"charged": [], "mega_plus": plus}, "mega_level": icons}

        def reasons(candidate):
            return [reason for reason in accuracy.gate(candidate) if "메가 레벨" in reason]

        self.assertEqual(autosave.raw_values(individual({"value": 2}))["mega_level"], 2)
        self.assertIsNone(autosave.raw_values(individual({"value": 0}))["mega_level"])
        self.assertIsNone(autosave.raw_values(individual({"value": 2, "unsure": True}))["mega_level"])
        self.assertEqual(autosave.raw_values(individual(None, 3))["mega_level"], 3)
        self.assertEqual(reasons(individual({"value": 2}, 2)), [])
        self.assertEqual(len(reasons(individual({"value": 2}, 3))), 1)
        self.assertEqual(len(reasons(individual({"value": None, "unsure": True}))), 1)
        self.assertEqual(len(review.warnings({"mega_level": 2}, {"mega_level": 1})), 1)
        self.assertEqual(review.warnings({"mega_level": 1}, {"mega_level": 2}), [])
        self.assertEqual(review.warnings({"mega_level": 2}, {"mega_level": None}), [])


if __name__ == "__main__":
    unittest.main()
