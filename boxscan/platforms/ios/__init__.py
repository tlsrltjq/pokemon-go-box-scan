"""iPhone-only helper: opens a picture with the iPhone's own functions (ImageIO and CoreGraphics), because an app has
no FFmpeg. It reads a file of this phone and makes no network calls. A Mac has the same functions, so the tests run
it there next to FFmpeg."""
import ctypes
import os
from collections.abc import Callable
from ctypes import c_bool, c_char_p, c_double, c_int32, c_long, c_size_t, c_uint32, c_void_p
from functools import cache
from pathlib import Path

NO_ALPHA_LAST = 5  # kCGImageAlphaNoneSkipLast: red, green, blue and a byte that says nothing
SMOOTH = 3  # kCGInterpolationHigh


class _Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("width", c_double), ("height", c_double)]


@cache
def _functions() -> dict[str, Callable]:
    """The system's functions by name, with what they take and give: ctypes itself takes every value for a C int."""
    found = {}
    for library, functions in {
        "CoreFoundation": {
            "CFURLCreateFromFileSystemRepresentation": (c_void_p, c_void_p, c_char_p, c_long, c_bool),
            "CFRelease": (None, c_void_p),
        },
        "ImageIO": {
            "CGImageSourceCreateWithURL": (c_void_p, c_void_p, c_void_p),
            "CGImageSourceCreateImageAtIndex": (c_void_p, c_void_p, c_size_t, c_void_p),
        },
        "CoreGraphics": {
            "CGImageGetWidth": (c_size_t, c_void_p),
            "CGImageGetHeight": (c_size_t, c_void_p),
            "CGColorSpaceCreateDeviceRGB": (c_void_p,),
            "CGBitmapContextCreate": (c_void_p, c_void_p, c_size_t, c_size_t, c_size_t, c_size_t, c_void_p, c_uint32),
            "CGContextSetInterpolationQuality": (None, c_void_p, c_int32),
            "CGContextDrawImage": (None, c_void_p, _Rect, c_void_p),
        },
    }.items():
        loaded = ctypes.CDLL(f"/System/Library/Frameworks/{library}.framework/{library}")
        for name, (gives, *takes) in functions.items():
            found[name] = getattr(loaded, name)
            found[name].restype, found[name].argtypes = gives, takes
    return found


def open_picture(path: Path, width: int, columns: int) -> tuple[int, int, bytes]:
    """The picture scaled to `width` with an even height, as FFmpeg's scale=WIDTH:-2 does it, and of that the left
    `columns`: how wide and how high they are, and their pixels as red, green, blue. ValueError when it is no
    picture."""
    call, name = _functions(), os.fsencode(path)
    held = []  # what the system made for this, to be given back

    def keep(made):
        if not made:
            raise ValueError(f"그림을 열 수 없습니다: {path.name}")
        held.append(made)
        return made

    try:
        url = keep(call["CFURLCreateFromFileSystemRepresentation"](None, name, len(name), False))
        source = keep(call["CGImageSourceCreateWithURL"](url, None))
        image = keep(call["CGImageSourceCreateImageAtIndex"](source, 0, None))
        height = 2 * round(call["CGImageGetHeight"](image) * width / call["CGImageGetWidth"](image) / 2)
        pixels = ctypes.create_string_buffer(columns * height * 4)
        canvas = keep(call["CGBitmapContextCreate"](pixels, columns, height, 8, columns * 4,
                                                    keep(call["CGColorSpaceCreateDeviceRGB"]()), NO_ALPHA_LAST))
        call["CGContextSetInterpolationQuality"](canvas, SMOOTH)
        call["CGContextDrawImage"](canvas, _Rect(0, 0, width, height), image)  # the rest falls beside the canvas
    finally:
        for made in reversed(held):
            call["CFRelease"](made)
    rgb = bytearray(columns * height * 3)
    for colour in range(3):
        rgb[colour::3] = pixels.raw[colour::4]
    return columns, height, bytes(rgb)
