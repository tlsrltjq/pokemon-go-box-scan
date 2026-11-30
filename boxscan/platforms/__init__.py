"""Operating-system modules. Only OCR and screen capture depend on the computer the app runs on;
reading the screens, the box and the recommendations do not (docs/windows-scan.md).

Every OCR engine returns, for each image path, the same shape as the Apple Vision helper:
{"path", "width", "height", "lines": [{"text", "confidence", "box": [x, y, w, h]}], "error"?}
with boxes in pixels of the image it was given, top-left origin, lines top to bottom.
`confidence` may be null; the reading rules do not use it.
"""
import os
import sys
from pathlib import Path
from typing import Protocol

TOOL_DIR = Path(__file__).resolve().parents[2] / ".tooling"


class OcrEngine(Protocol):
    name: str  # also the start of version(), recorded in analysis.json
    label: str  # shown to the user

    def unavailable(self) -> str | None:
        """Why this engine cannot run on this computer, or None when it can."""

    def version(self) -> str: ...

    def prepare(self, tool_dir: Path = TOOL_DIR) -> object:
        """Get the engine ready once (compile a helper, ...). The result goes to recognize()."""

    def recognize(self, images: list[Path], prepared: object) -> dict[Path, dict]: ...


class Unavailable:
    """Stands in when no OCR engine exists for this computer, so callers can say why."""

    label = "OCR"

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


ENGINES = {"apple-vision": _apple_vision}


def default_engine_name(platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform == "darwin":
        return "apple-vision"
    if platform == "win32":
        return "windows-media-ocr"
    return "none"


def ocr_engine(name: str | None = None) -> OcrEngine:
    """The engine named by BOXSCAN_OCR, or this computer's default."""
    name = name or os.environ.get("BOXSCAN_OCR") or default_engine_name()
    if name in ENGINES:
        return ENGINES[name]()
    if name == "windows-media-ocr":
        return Unavailable(name, "Windows용 OCR 모듈은 아직 준비 중입니다(docs/windows-scan.md). "
                                 "지금은 Mac에서 판독하세요.")
    if name == "none":
        return Unavailable(name, "이 운영체제에서 쓸 수 있는 OCR 모듈이 없습니다. Mac에서 판독하세요.")
    return Unavailable(name, f"알 수 없는 OCR 엔진입니다: {name} (BOXSCAN_OCR 확인)")
