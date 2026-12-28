"""Read the mega level from the row of round icons on the detail screen (2026-12-22).

Left of "메가진화로 포켓몬의 사탕, CP 증가" the game shows one icon per mega level (three or four). A
reached level is pink, the rest are grey, and the next level's icon fills with pink from the left as
the Pokémon is mega evolved again. The level is the number of completely filled icons, so an icon that
is nearly full must not be counted.

The geometry was measured on one iPhone's recordings (884 px wide, review frames 720 px): icons 39 px
across, 50 px apart, the row centred at x = 172. A row that does not match is left unread.
"""
import io
import subprocess
from pathlib import Path

from .. import platforms
from .ivbars import Frame, read_ppm_stream

WIDTH = 720  # frames are scaled to this width before measuring
CROP = 300  # the icons are in the left part of the frame
PITCH, RADIUS, ROW_CENTRE = 50, 19.5, 172
ROW_TOLERANCE = 8  # a row off its place is sliding to another Pokémon
EDGE_ROWS = range(-5, 6)  # rows around the middle, where the circle's edge is almost vertical
# How many px the right side of a pink icon falls short of the others in the row. Full icons measured
# under 0.5; the two that were nearly full 2.0 (720 px frames) and 1.7 (332 px frames).
FULL, PARTIAL = 1.0, 1.6
MAX_FRAMES = 6  # per stretch of frames in a row that show the icons


def _is_pink(p) -> bool:
    return p[0] > 150 and p[0] - p[1] > 70


def _is_icon(p) -> bool:
    """Pink, grey or a blend of the two; the pale background is lighter."""
    return min(p) <= 222


def _centres(frame: Frame, row: int) -> list[float]:
    """Centres of the icons on the row: runs of coloured columns as wide as an icon, one pitch apart."""
    rows = range(row - 14, row + 15, 2)
    coloured = [sum(1 for y in rows if _is_icon(frame.pixel(x, y))) >= 3 for x in range(frame.width)] + [False]
    runs, start = [], None
    for x, on in enumerate(coloured):
        if on and start is None:
            start = x
        elif not on and start is not None:
            if 30 <= x - start <= 43:
                runs.append((start + x - 1) / 2)
            start = None
    chain: list[float] = []
    for centre in runs:
        if chain and abs(centre - chain[-1] - PITCH) > 4:
            if len(chain) >= 3:
                break
            chain = []
        chain.append(centre)
    return chain


def _shortfall(frame: Frame, row: int, centre: float) -> tuple[bool, float]:
    """Whether the icon is pink from its left edge, and how much shorter its right half is (px)."""
    middle = round(centre)
    total = 0.0
    pinks = 0
    for y in (row + d for d in EDGE_ROWS):
        base = frame.pixel(middle - 15, y)
        ground = [(a + b) / 2 for a, b in zip(frame.pixel(middle - 25, y), frame.pixel(middle + 25, y))]
        step = [b - g for b, g in zip(base, ground)]
        size = sum(s * s for s in step) or 1

        def cover(x: int) -> float:
            """0 on the background, 1 on the icon's own colour, between them on a blurred edge."""
            part = sum((p - g) * s for p, g, s in zip(frame.pixel(x, y), ground, step)) / size
            return min(1.0, max(0.0, part))

        total += sum(cover(middle - d) - cover(middle + d) for d in range(14, 25))
        pinks += _is_pink(base)
    return pinks * 2 > len(EDGE_ROWS), total / len(EDGE_ROWS)


def read_row(frame: Frame, row: int) -> dict | None:
    """{"level", "icons"} for the icon row at height `row` of a frame WIDTH px wide (its left CROP px are
    enough). The level is None with "unsure" when an icon is too close to full to tell. None when there
    is no such row."""
    if row < 20 or row + 20 >= frame.height:
        return None
    centres = _centres(frame, row)
    if len(centres) not in (3, 4) or abs(sum(centres) / len(centres) - ROW_CENTRE) > ROW_TOLERANCE:
        return None
    # An unfilled right side makes the run of columns look shorter, so place every icon by the pitch
    # from the first: that one is full from level 1 on, and all grey before.
    icons = [_shortfall(frame, row, centres[0] + PITCH * i) for i in range(len(centres))]
    pink = sum(1 for is_pink, _ in icons if is_pink)
    if any(is_pink for is_pink, _ in icons[pink:]):  # the pink ones come first
        return None
    found = {"level": pink, "icons": len(icons)}
    if pink:
        # Only the last pink icon can be part full. The first, always full, tells how far the measured
        # centres are off; at pink == 1 a grey one does.
        reference = icons[0][1] if pink > 1 else icons[1][1]
        short = icons[pink - 1][1] - reference
        found["short"] = round(short, 1)
        if pink > 1 and short >= PARTIAL:
            found["level"] = pink - 1
        elif pink > 1 and short > FULL:
            found |= {"level": None, "unsure": True}
    return found


def _open(ffmpeg: str, path: Path) -> Frame | None:
    """The left CROP px of a review frame that is WIDTH px wide."""
    if (open_picture := platforms.picture_opener()) is not None:  # in the iPhone app, which has no FFmpeg
        return Frame(*open_picture(path, WIDTH, CROP))
    raw = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file", "-i", str(path),
         "-vf", f"scale={WIDTH}:-2,crop={CROP}:ih:0:0", "-frames:v", "1", "-f", "image2pipe", "-c:v", "ppm", "-"],
        check=True, capture_output=True, timeout=30).stdout
    return next(read_ppm_stream(io.BytesIO(raw)), None)


def read_image(ffmpeg: str, path: Path, row_share: float) -> dict | None:
    """Read one review frame; `row_share` is the row's height on screen divided by the screen width."""
    frame = _open(ffmpeg, path)
    return read_row(frame, round(row_share * WIDTH)) if frame else None


def attach(ffmpeg: str, frames: list[dict], images: dict[int, Path]) -> None:
    """Add `mega_icons` to the frames whose text shows the row. A frame that cannot be read is left out:
    the mega level is a bonus, never a reason to fail the scan."""
    streak, last = 0, None
    for frame in frames:
        number, share = frame.get("frame"), frame.get("mega_row")
        if share is None or "mega_icons" in frame or number not in images:
            continue
        streak = streak + 1 if last is not None and number == last + 1 else 1
        last = number
        if streak > MAX_FRAMES:
            continue
        try:
            found = read_image(ffmpeg, images[number], share)
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
        if found:
            frame["mega_icons"] = found
