"""Operating-system modules. Only OCR, screen capture and, in the phone apps, opening a picture depend on what the
program runs on; reading the screens, the box and the recommendations do not (docs/windows-scan.md).

Every OCR engine returns, for each image path, the same shape as the Apple Vision helper:
{"path", "width", "height", "lines": [{"text", "confidence", "box": [x, y, w, h]}], "error"?}
with boxes in pixels of the image it was given, top-left origin, lines top to bottom.
`confidence` may be null; the reading rules do not use it.
"""
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

TOOL_DIR = Path(__file__).resolve().parents[2] / ".tooling"
# Long side of the review frames (frame-NNN.jpg) when an engine asks for nothing else: 332x720 for a
# portrait recording, the size the IV and reading rules were first tuned on.
REVIEW_SIDE = 720


def scale_filter(side: int) -> str:
    """FFmpeg scale filter for review frames: the long side `side` px, but a recording smaller than
    that is not enlarged past REVIEW_SIDE (no bigger frames than the video gives)."""
    box = f"'min({side},max({REVIEW_SIDE},max(iw,ih)))'"
    return f"scale=w={box}:h={box}:force_original_aspect_ratio=decrease:force_divisible_by=2"


class OcrEngine(Protocol):
    name: str  # also the start of version(), recorded in analysis.json
    label: str  # shown to the user
    frame_side: int  # long side (px) of the review frames this engine reads best

    def unavailable(self) -> str | None:
        """Why this engine cannot run on this computer, or None when it can."""

    def version(self) -> str: ...

    def prepare(self, tool_dir: Path = TOOL_DIR) -> object:
        """Get the engine ready once (compile a helper, ...). The result goes to recognize()."""

    def recognize(self, images: list[Path], prepared: object) -> dict[Path, dict]: ...


class Unavailable:
    """Stands in when no OCR engine exists for this computer, so callers can say why."""

    label = "OCR"
    frame_side = REVIEW_SIDE

    def __init__(self, name: str, reason: str):
        self.name, self.reason = name, reason

    def unavailable(self) -> str:
        return self.reason

    def version(self) -> str:
        return self.name

    def prepare(self, tool_dir: Path = TOOL_DIR) -> object:
        raise RuntimeError(self.reason)

    def recognize(self, images: list[Path], prepared: object) -> dict[Path, dict]:
        raise RuntimeError(self.reason)


def _apple_vision() -> OcrEngine:
    from .mac import AppleVision
    return AppleVision()


def _windows_media_ocr() -> OcrEngine:
    from .windows import WindowsMediaOcr
    return WindowsMediaOcr()


ENGINES = {"apple-vision": _apple_vision, "windows-media-ocr": _windows_media_ocr}


def default_engine_name(platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform == "darwin":
        return "apple-vision"
    if platform == "win32":
        return "windows-media-ocr"
    return "none"


def picture_opener(platform: str | None = None) -> Callable[[Path, int, int], tuple[int, int, bytes]] | None:
    """What opens a picture where there is no FFmpeg (ios.open_picture says how it is asked), or None on a computer."""
    # Android's Python called itself "linux" until 3.13; only it has this function.
    platform = platform or ("android" if hasattr(sys, "getandroidapilevel") else sys.platform)
    if platform == "ios":
        from .ios import open_picture
    elif platform == "android":
        from .android import open_picture
    else:
        return None
    return open_picture


def ocr_engine(name: str | None = None) -> OcrEngine:
    """The engine named by BOXSCAN_OCR, or this computer's default."""
    name = name or os.environ.get("BOXSCAN_OCR") or default_engine_name()
    if name in ENGINES:
        return ENGINES[name]()
    if name == "none":
        return Unavailable(name, "이 운영체제에서 쓸 수 있는 OCR 모듈이 없습니다. Mac이나 Windows에서 판독하세요.")
    return Unavailable(name, f"알 수 없는 OCR 엔진입니다: {name} (BOXSCAN_OCR 확인)")
