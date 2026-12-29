"""Draws the web UI's small pixel pictures (boxscan/server/web/art/*.png) with the standard library only.

    python harness/draw_art.py [folder]

It also draws the phone apps' icons and copies the scan page's landscape for them (ios/BoxScan/Assets.xcassets,
android/app/src/main/res).

One landscape per section, in a day and a night palette, plus the raid eggs beside the tier names and the grass
of an empty list. Everything is drawn here from shapes; no game image is used. The landscapes repeat sideways
without a seam, and their top row is the plain sky colour that the page's heading goes on with (--sky).

The middle of a picture (x 320) is the middle of the window, so the heading's text lies over x 130-375 on a computer
(3 times the size) and 226-414 on a phone (2 times). Clouds, peaks and the sun stay right of that."""
from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

W, H = 640, 44
DAY = {
    "sky": "cde6ee", "haze": "dceff2", "cloud": "f3fafb", "cloud2": "e2f1f5",
    "far": "bbdbe4", "far2": "a9ced9", "snow": "f3fafb", "snow2": "d5e6ed",
    "back": "93c08a", "back2": "a9cf9b", "front": "5f9f66", "front2": "7bb673", "soil": "477f55",
    "tree": "3e7c5a", "tree2": "579a6c", "tree3": "2f6549", "trunk": "7b5b45",
    "sea": "62abc2", "sea2": "8dc8d6", "sand": "ecd9a6",
    "wall": "f4f1e6", "wall2": "d5d9d6", "roof": "d8452f", "roof2": "b5362a",
    "sun": "f6c945", "dark": "17566b", "path": "dcc795",
}
NIGHT = {
    "sky": "13242e", "haze": "182c37", "cloud": "213946", "cloud2": "1b313d",
    "far": "1b323e", "far2": "223d4a", "snow": "6f8b98", "snow2": "506b78",
    "back": "20443f", "back2": "28524a", "front": "1a3a35", "front2": "245048", "soil": "142d2a",
    "tree": "143029", "tree2": "1f463b", "tree3": "0f2520", "trunk": "33302c",
    "sea": "19404f", "sea2": "285a6a", "sand": "4a4a42",
    "wall": "a9b3b0", "wall2": "7f8c8b", "roof": "a83c2e", "roof2": "842f27",
    "sun": "f2dc92", "dark": "0c1c24", "path": "4d4c40",
}


def png(path: Path, rows: list[list[str | None]], palette: dict[str, str], clear: bool = True) -> None:
    names = sorted({c for row in rows for c in row if c})
    index = {None: 0, **{name: n + 1 for n, name in enumerate(names)}}
    colours = b"\0\0\0" + b"".join(bytes.fromhex(palette[n]) for n in names)
    raw = b"".join(b"\0" + bytes(index[c] for c in row) for row in rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    head = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 3, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"PLTE", colours)
                     + (chunk(b"tRNS", b"\0") if clear else b"")
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


class Scene:
    def __init__(self) -> None:
        self.rows: list[list[str | None]] = [["sky"] * W for _ in range(H)]

    def dot(self, x: int, y: int, colour: str) -> None:
        if 0 <= y < H:
            self.rows[y][x % W] = colour

    def stamp(self, x: int, bottom: int, art: str, key: dict[str, str]) -> None:
        lines = [line for line in art.strip("\n").split("\n")]
        for j, line in enumerate(lines):
            for i, c in enumerate(line):
                if c in key:
                    self.dot(x + i, bottom - len(lines) + 1 + j, key[c])

    def ridge(self, height, colour: str, top: str | None = None, thick: int = 1) -> list[int]:
        """Fills everything below height(x); the first rows get the top colour. Returns the top of each column."""
        tops = []
        for x in range(W):
            y0 = H - round(height(x))
            tops.append(y0)
            for y in range(y0, H):
                self.dot(x, y, top if top and y < y0 + thick else colour)
        return tops

    def cloud(self, x: int, y: int, size: int) -> None:
        """Three humps on a flat bottom."""
        humps = (0, 1), (1.3, 1.35), (2.8, .9)  # how far right and how big, by the size
        for cx, r in ((x + round(size * right), round(size * big)) for right, big in humps):
            for j in range(-r, 1):
                half = round(math.sqrt(max(0, r * r - j * j)) * 1.25)
                for i in range(-half, half + 1):
                    self.dot(cx + i, y + j, "cloud")
        for i in range(-round(size * 1.2), round(size * 3.9)):
            self.dot(x + i, y, "cloud2")

    def peak(self, x: int, height: int, slope: float, colour: str, shade: str, snow: int = 0) -> None:
        for i in range(-round(height / slope), round(height / slope) + 1):
            top = round(height - abs(i) * slope)
            for j in range(top):
                y = H - 1 - j
                lit = i + (j % 3 == 0) < 0 or i < (top - j) * .25 - 1
                capped = snow and height - j <= snow + (i * 7 % 3)
                self.dot(x + i, y, ("snow" if lit else "snow2") if capped else colour if lit else shade)


def waves(*parts):
    """A hill line from whole numbers of waves over the width, so both ends meet: (waves, height, shift)…"""
    return lambda x: sum(a * math.sin(2 * math.pi * (n * x / W + s)) for n, a, s in parts[1:]) + parts[0]


PINE = """
...o...
..oo...
..ott..
.oott..
..ott..
.ootts.
ooottts
.ootts.
oootttss
...k...
"""
SMALL_PINE = """
..o..
.oo..
.ots.
oots.
.otss
oottss
..k..
"""
SPROUT = """
.o.
oot
.k.
"""
ROUND = """
...ooo...
.ooooott.
.oootttt.
ooottttts
oottttsts
.ottttss.
..ttsss..
....k....
....k....
"""
TREE = {"o": "tree2", "t": "tree", "s": "tree3", "k": "trunk"}
TOWER = """
......r......
......r......
.....rrR.....
....rrrRR....
...rrrrRRR...
....wwwWW....
....wdwWW....
....wwwWW....
...bbbbbbb...
....wwwWW....
....wdwWW....
....wwwWW....
....wwwWW....
...bbbbbbb...
....wwwWW....
....wdwWW....
....wdwWW....
"""
BUILD = {"r": "roof", "R": "roof2", "w": "wall", "W": "wall2", "d": "dark", "b": "sun"}
HOUSE = """
...rrrrrrr...
..rrrrrrrRR..
.rrrrrrrRRRR.
rrrrrrrrRRRRR
.wwwwwwwWWWW.
.wbbwwdwWbbW.
.wbbwwdwWbbW.
.wwwwwdwWWWW.
"""
LIGHTHOUSE = """
..R..
.bbb.
.rrR.
..w..
.wwW.
.rrR.
.wwW.
.wwW.
wwwWW
"""
SAIL = """
...w...
...ww..
..Www..
.WWwww.
...d...
rrrrrrr
.rrrrr.
"""
FLAG = """
.rrr.
.rrrr
.rrr.
.k...
.k...
.k...
.k...
"""
SIGN = """
wwwww
wdddw
wwwww
..k..
..k..
"""
BUILD.update(k="trunk")


def grass(scene: Scene, start: int, end: int, base: int = H - 1) -> None:
    """Tall grass: rows of three-dot tufts, the back row darker."""
    for row, colour in ((2, "tree2"), (0, "tree")):
        for x in range(start + row, end, 5):
            for i, tall in enumerate((2, 4, 3, 1)):
                for j in range(tall):
                    scene.dot(x + i, base - row - j, colour if i != 1 or j < 3 else "front2")


def trees(scene: Scene, tops: list[int], places, art: str) -> None:
    width = max(len(line) for line in art.strip("\n").split("\n"))
    for x in places:
        scene.stamp(x, tops[(x + width // 2) % W], art, TREE)


def sky(night: bool, clouds) -> Scene:
    scene = Scene()
    if night:
        for n in range(46):  # stars, always at the same places
            scene.dot((n * n * 73 + n * 197) % W, 1 + (n * n * 13 + n * 7) % 24, "snow" if n % 4 else "sun")
    for y in range(H - 25, H):  # the sky gets lighter near the ground, in three rows of checks
        for x in range(W):
            if y >= H - 22 or (x + 2 * (y % 2)) % 4 < (1 if y == H - 25 else 2):
                scene.dot(x, y, "haze")
    for x, y, size in clouds:
        scene.cloud(x, y, size)
    return scene


def scan(night: bool) -> Scene:
    scene = sky(night, [(40, 13, 4), (432, 12, 5), (566, 16, 4)])
    scene.ridge(waves(15, (3, 3, .1), (7, 1.4, .4)), "far")
    tops = scene.ridge(waves(10, (2, 2.4, .55), (5, 1.2, .2)), "back", "back2")
    trees(scene, tops, (24, 36, 92, 386, 398, 470, 520, 531, 606), SMALL_PINE)
    front = scene.ridge(waves(5, (2, 1.2, .2), (9, .5, .1)), "front", "front2")
    trees(scene, front, (150, 232, 243, 346), SMALL_PINE)
    for x in (196, 452):
        scene.stamp(x, front[x], SIGN, BUILD)
    for start, end in ((60, 128), (262, 332), (424, 446), (548, 600)):
        grass(scene, start, end)
    return scene


def box(night: bool) -> Scene:
    scene = sky(night, [(20, 19, 4), (412, 20, 4), (566, 19, 3)])
    scene.ridge(waves(17, (4, 2.6, .3), (9, 1.2, .1)), "far")
    tops = scene.ridge(waves(10, (3, 1.8, .15), (8, .8, .5)), "back", "back2")
    trees(scene, tops, (8, 19, 48, 206, 288, 330, 344, 420, 432, 530, 590, 625), ROUND)
    front = scene.ridge(waves(5, (2, 1, .7), (7, .5, .3)), "front", "front2")
    for x in (302, 560):
        scene.stamp(x, front[x + 6] + 1, HOUSE, BUILD)
    for x in range(176, 214):  # a fence
        if x % 6 == 0 or x % 6 == 1:
            for j in range(4):
                scene.dot(x, front[x] - j + 1, "wall")
        else:
            scene.dot(x, front[x] - 1, "wall2")
    grass(scene, 356, 412)
    grass(scene, 456, 500)
    grass(scene, 80, 116)
    return scene


def battle(night: bool) -> Scene:
    scene = sky(night, [(40, 18, 3), (388, 19, 4), (560, 18, 4)])
    peaks = ((60, 23, .62), (150, 15, .5), (232, 20, .6), (276, 15, .5), (362, 25, .66), (446, 30, .72), (500, 19, .6),
             (590, 24, .64))
    for x, height, slope in peaks:
        scene.peak(x, height, slope, "far", "far2", 6 if height > 20 else 0)
    tops = scene.ridge(waves(9, (3, 2, .45), (7, 1, .1)), "back", "back2")
    trees(scene, tops, (16, 27, 106, 204, 330, 341, 402, 414, 476, 552, 560, 628), PINE)
    front = scene.ridge(waves(5, (2, 1.1, .5), (5, .6, .2)), "front", "front2")
    for x in (300, 600):
        scene.stamp(x, front[x + 6] + 1, TOWER, BUILD)
        for i in range(-3, 16):
            scene.dot(x + i, front[x + 6] + 2, "path")
    return scene


def events(night: bool) -> Scene:
    scene = sky(night, [(30, 14, 4), (430, 12, 5), (560, 15, 4)])
    sun = 396  # going down (the moon at night), half behind the water
    for j in range(-8, 9):
        half = round(math.sqrt(max(0, 8.4 ** 2 - j * j)))
        for i in range(-half, half + 1):
            scene.dot(sun + i, H - 11 + j, "sun")
    for x, height in ((110, 15), (138, 12), (462, 18), (500, 14)):
        scene.peak(x, height, .42, "far2", "far2")
    for y in range(H - 10, H):
        for x in range(W):
            glint = (x * 7 + y * 53) % 41 < (9 if y % 3 == 0 else 0)
            scene.dot(x, y, "sea2" if glint or y == H - 10 else "sea")
    for n, y in enumerate(range(H - 9, H - 1, 2)):
        for i in range(-6 + n, 7 - n):
            scene.dot(sun + i + n % 2, y, "sun")
    for x in (60, 306, 486):
        scene.stamp(x, H - 6, SAIL, BUILD)
    for x0, width in ((168, 62), (520, 54)):  # islands
        for i in range(width):
            tall = round(5 * math.sin(math.pi * i / width) ** .6)
            for j in range(tall):
                scene.dot(x0 + i, H - 1 - j, "sand" if j < 2 else "front2" if j == tall - 1 else "front")
        scene.stamp(x0 + width // 2 - 12, H - 5, LIGHTHOUSE, BUILD)
        scene.stamp(x0 + width // 2 + 4, H - 5, ROUND, TREE)
    return scene


def growth(night: bool) -> Scene:
    scene = sky(night, [(60, 12, 4), (412, 11, 4), (536, 14, 4)])
    scene.ridge(waves(13, (4, 2.4, .2), (9, 1, .6)), "far")
    for x, height, slope in ((20, 27, .6), (200, 15, .4), (446, 32, .62), (500, 22, .55), (600, 20, .5)):
        scene.peak(x, height, slope, "far", "far2", 8 if height > 25 else 0)
    for x, height in ((446, 32), (20, 27)):
        scene.stamp(x - 1, H - height, FLAG, BUILD)
    tops = scene.ridge(waves(8, (3, 1.8, .6), (8, .8, .2)), "back", "back2")
    trees(scene, tops, (74, 392, 482, 560, 572), ROUND)
    front = scene.ridge(waves(4.6, (2, 1, .1), (7, .6, .4)), "front", "front2")
    for start in (120, 356, 516):  # a tree growing up, left to right
        for x, art in ((start, SPROUT), (start + 8, SMALL_PINE), (start + 18, PINE)):
            scene.stamp(x, front[x + 3], art, TREE)
    for start, end in ((166, 344), (400, 500)):  # berry rows
        for x in range(start, end, 11):
            for i, j in ((i, j) for j, row in enumerate(("####", "####", ".##.")) for i, c in enumerate(row) if c == "#"):
                scene.dot(x + i, front[x] - j + 1, "tree2" if j else "tree")
            scene.dot(x + (x // 11) % 3, front[x], "roof" if x // 11 % 2 else "sun")
    return scene


EGG = """
.....ooooo.....
...ooahhaaoo...
..oahhaaaaabo..
.oahhaaaaaabbo.
.oahaaxxaaabbo.
oahaaxxxxaaabbo
oaaaaxxxxaaabbo
oaaaaaxxaaaabbo
oyyaaaaaaaayybo
oyyyaaaaaayyybo
oayaaaaaaaaybbo
oaaaaxxaaaaabbo
.oaaaxxaaaabbo.
.obaaaaaaaabbo.
..obbaaaabbbo..
...oobbbbboo...
.....ooooo.....
"""
EGGS = {  # outline, shell, light, shade, spots, second spots
    "top": ("123a4a", "2f7690", "6fb4c8", "215a70", "f6c945", "9fd3df"),
    "3": ("7a5310", "f3c64c", "fbe6a0", "d9a22f", "fff6d8", "e0862f"),
    "1": ("7d3a4b", "ee9fae", "fbd3da", "d47d90", "fff1f3", "c8566f"),
    "shadow": ("22182e", "574370", "8a74a6", "3d2d52", "c08be0", "2b1f3a"),
}
TUFT = """
......................2.................
...........2.........22....2............
....2.....22...2.....21...22......2.....
...22..2..21..22..2.211..221..2..22..2..
.2.21.22.2111.21.22.2111.211.22.221.22..
.22111211211112112112111211121121112112.
"""


GROUND = (5, 8, 10, 11, 11, 10, 8, 5)  # half the width of each row


ICON = 64  # dots across the picture of an app's icon
ANDROID_ICON, ANDROID_SEEN = 108, 66  # across the picture that Android wants, and the circle of it that is always seen


def icon(size: int = ICON) -> list[list[str]]:
    """An app's icon in dots: the egg in the grass between the corners of a viewfinder. The iPhone app's is these 64
    dots. Android's launcher cuts its own shape (a circle, a rounded square) out of a larger picture, so there the
    same 64 dots get more sky and ground around them; the egg and the corners stay inside what is always seen."""
    edge = (size - ICON) // 2  # where the 64 dots begin
    rows = [["sky"] * size for _ in range(size)]
    for x in range(size):
        top = edge + 48 - round(1.5 * math.sin(math.pi * (x - edge) / ICON))
        for y in range(top, size):
            rows[y][x] = "front2" if y < top + 2 else "front"
    for j, line in enumerate(EGG.strip("\n").split("\n")):
        for i, c in enumerate(line):
            for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)) if c != "." else ():
                rows[edge + 16 + 2 * j + y][edge + 17 + 2 * i + x] = c
    for x in range(edge + 14, edge + 50, 5):  # grass before the egg
        for i, tall in enumerate((2, 4, 3, 1)):
            for j in range(tall):
                rows[edge + 50 - j][x + i] = "tree2"
    for along in range(12):
        for thick in range(3):
            for x, y in ((edge + 9 + along, edge + 9 + thick), (edge + 9 + thick, edge + 9 + along)):
                for a, b in ((x, y), (size - 1 - x, y), (x, size - 1 - y), (size - 1 - x, size - 1 - y)):
                    rows[b][a] = "dark"
    return rows


DAY_ICON = {**DAY, **dict(zip("oahbxy", EGGS["top"]))}
# The iPhone shows two more, as the user has set its home screen: one by night, where the viewfinder has to be light,
# and one in greys, which iOS colours by itself.
NIGHT_ICON = {**DAY_ICON, "sky": NIGHT["sky"], "front": NIGHT["front2"], "front2": "346a5a", "tree2": "3f7d68",
              "dark": "86c6d6", "o": "0a161c"}
GREY_ICON = {**DAY_ICON, "sky": "141414", "front": "3c3c3c", "front2": "565656", "tree2": "6a6a6a", "dark": "f2f2f2",
             "o": "000000", "a": "9a9a9a", "h": "d6d6d6", "b": "747474", "x": "ffffff", "y": "e0e0e0"}


def enlarged(rows: list[list[str]], scale: int) -> list[list[str]]:
    return [[dot for dot in row for _ in range(scale)] for row in rows for _ in range(scale)]


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "boxscan" / "server" / "web" / "art"
    phone = folder / "phone" if len(sys.argv) > 1 else root / "ios" / "BoxScan" / "Assets.xcassets"
    android = folder / "android" if len(sys.argv) > 1 else root / "android" / "app" / "src" / "main" / "res"
    drawable, drawable_night = android / "drawable-nodpi", android / "drawable-night-nodpi"
    for needed in (folder, phone / "AppIcon.appiconset", phone / "Landscape.imageset", drawable, drawable_night):
        needed.mkdir(parents=True, exist_ok=True)
    for draw in (scan, box, battle, events, growth):
        for night, palette in ((False, DAY), (True, NIGHT)):
            png(folder / f"{draw.__name__}{'-night' if night else ''}.png", draw(night).rows, palette)
    for name, place in (("scan.png", drawable), ("scan-night.png", drawable_night)):
        (phone / "Landscape.imageset" / name).write_bytes((folder / name).read_bytes())
        (place / "landscape.png").write_bytes((folder / name).read_bytes())
    for name, colours in (("icon", DAY_ICON), ("icon-night", NIGHT_ICON), ("icon-grey", GREY_ICON)):
        png(phone / "AppIcon.appiconset" / f"{name}.png", enlarged(icon(), 16), colours, clear=False)  # 1024 wide
    png(drawable / "icon.png", enlarged(icon(ANDROID_ICON), 4), DAY_ICON, clear=False)  # 432 wide
    for name, colours in EGGS.items():
        key = dict(zip("oahbxy", colours))
        rows = [[c if c in key else None for c in line] for line in EGG.strip("\n").split("\n")]
        png(folder / f"egg-{name}.png", rows, key)
    rows = [[{"1": "tree", "2": "tree2"}.get(c) for c in line] for line in TUFT.strip("\n").split("\n")]
    png(folder / "grass.png", rows, DAY)
    # The ground under a Pokémon is a mask: the page fills it with the Pokémon's type colour.
    path = "".join(f"M{12 - half} {y}h{half * 2}v1h-{half * 2}z" for y, half in enumerate(GROUND))
    (folder / "ground.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 8" preserveAspectRatio="none" shape-rendering="crispEdges">'
        f'<path d="{path}"/></svg>\n', encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
