"""OCR on this computer, through the engine for its operating system (boxscan/platforms).

Nothing leaves the computer: every engine runs locally and makes no network calls.
"""
from pathlib import Path

from .platforms import TOOL_DIR, OcrEngine, ocr_engine


def engine() -> OcrEngine:
    return ocr_engine()


def unavailable() -> str | None:
    """Why OCR cannot run here, or None when it can."""
    return engine().unavailable()


def recognizer_version() -> str:
    return engine().version()


def build_tool(tool_dir: Path = TOOL_DIR) -> object:
    """Get the engine ready once; pass the result to recognize()."""
    return engine().prepare(tool_dir)


def recognize(images: list[Path], tool: object | None = None) -> dict[Path, dict]:
    """Return OCR lines keyed by image path, top to bottom."""
    if not images:
        return {}
    current = engine()
    return current.recognize(images, tool if tool is not None else current.prepare())
