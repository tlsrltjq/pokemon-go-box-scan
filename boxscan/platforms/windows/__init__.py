"""Windows-only helpers: the OCR built into Windows (Windows.Media.Ocr), called through Windows
PowerShell. It runs on this computer and makes no network calls.

windows_ocr.ps1 stays ASCII: Windows PowerShell 5.1 reads a script without a byte order mark in the
system code page (cp949 on Korean Windows). Its output is UTF-8.
"""
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .. import TOOL_DIR

SCRIPT = Path(__file__).with_name("windows_ocr.ps1")
LANGUAGE = "ko"  # the Korean model also reads the Latin letters and digits (CP, HP, 140)
# Review frames 720 px wide (720x1560 from a 884x1916 recording), enlarged twice for OCR. On two real
# recordings (2026-12-08, 25 Pokémon checked against the saved box, docs/windows-scan.md step 3)
# this read one more max HP and one more 다이맥스 than 332x720 at 3x with nothing newly wrong and
# about the same time; 720x1560 at 1.5x misread 3 CPs and put normal attacks in the charged slot.
# Narrow frames (a small recording, scans made before) keep 3x: on a synthetic 332x720 frame
# (2026-11-30) 1x split "역린" and 2x misread "망나뇽"; 3x read every line right.
# Boxes are returned in the frame's own pixels either way.
FRAME_SIDE = 1560
SCALE = 2
NARROW_WIDTH = 400  # frames this wide or narrower are read at NARROW_SCALE
NARROW_SCALE = 3
NOT_INSTALLED = 3  # the helper's exit code when the language is missing


def powershell() -> str | None:
    if sys.platform != "win32":
        return None
    return shutil.which(os.environ.get("BOXSCAN_POWERSHELL", "powershell"))


def _command(executable: str, *arguments: str) -> list[str]:
    # -ExecutionPolicy Bypass applies to this one process only; it lets the bundled script run
    # without changing the computer's policy.
    return [executable, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
            *arguments]


@functools.lru_cache(maxsize=1)
def _language_check(executable: str) -> str | None:
    """None when Windows OCR can read LANGUAGE here, otherwise why not."""
    try:
        completed = subprocess.run(_command(executable, LANGUAGE, "1"), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        return f"Windows PowerShell로 OCR을 실행하지 못했습니다: {error}"
    if completed.returncode == NOT_INSTALLED:
        return ("Windows에 한국어 OCR이 없습니다. 설정 > 시간 및 언어 > 언어 및 지역에서 한국어의 "
                "'광학 문자 인식'을 설치하세요.")
    if completed.returncode != 0:
        return f"Windows OCR을 시작하지 못했습니다: {completed.stderr.strip()[-300:]}"
    return None


class WindowsMediaOcr:
    """Windows.Media.Ocr with the Korean language, frames enlarged SCALE times."""

    name = "windows-media-ocr-ko"
    label = "Windows OCR"
    frame_side = FRAME_SIDE

    def unavailable(self) -> str | None:
        executable = powershell()
        if executable is None:
            return "Windows OCR은 Windows PowerShell이 있는 Windows에서만 실행할 수 있습니다."
        return _language_check(executable)

    def version(self) -> str:
        settings = f"{LANGUAGE}/{SCALE}/{FRAME_SIDE}/{NARROW_WIDTH}:{NARROW_SCALE}"
        digest = hashlib.sha256(SCRIPT.read_bytes() + settings.encode()).hexdigest()[:12]
        return f"{self.name}/{digest}"

    def prepare(self, tool_dir: Path = TOOL_DIR) -> str:
        if reason := self.unavailable():
            raise RuntimeError(reason)
        return powershell()

    def recognize(self, images: list[Path], executable: str) -> dict[Path, dict]:
        by_scale: dict[int, list[Path]] = {}
        for image in images:
            by_scale.setdefault(scale_for(_jpeg_width(image)), []).append(image)
        results = {}
        for scale, group in by_scale.items():
            completed = subprocess.run(
                _command(executable, LANGUAGE, str(scale), *map(str, group)),
                check=True, capture_output=True, text=True, encoding="utf-8",
                timeout=60 + 5 * len(group),
            )
            for line in completed.stdout.splitlines():
                if line.strip():
                    item = json.loads(line)
                    results[Path(item["path"])] = _like_vision(item)
        return results


def scale_for(width: int | None) -> int:
    """How many times a frame is enlarged for OCR: narrow ones (or of unknown width) more."""
    return NARROW_SCALE if width is None or width <= NARROW_WIDTH else SCALE


def _jpeg_width(path: Path) -> int | None:
    """The width in a JPEG's start-of-frame header, or None (not a JPEG, unreadable)."""
    try:
        data = path.read_bytes()[:256 * 1024]
    except OSError:
        return None
    if not data.startswith(bytes([0xFF, 0xD8])):
        return None
    index = 2
    while index + 9 <= len(data) and data[index] == 0xFF:
        marker = data[index + 1]
        length = int.from_bytes(data[index + 2:index + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[index + 7:index + 9], "big")
        index += 2 + length
    return None


def _like_vision(item: dict) -> dict:
    """Lines top to bottom, then left to right, as the Apple Vision helper reports them. Windows OCR
    groups by reading flow, so a move's power can come after the next move's name otherwise.
    The word boxes the helper also sends are dropped: the reading rules use lines."""
    lines = [{"text": line["text"], "confidence": line.get("confidence"), "box": line["box"]}
             for line in item.get("lines", [])]
    return {**item, "lines": [line for row in _rows(lines) for line in sorted(row, key=lambda l: l["box"][0])]}


def _rows(lines: list[dict]) -> list[list[dict]]:
    """Group lines whose vertical centres are within half a line height: a move's name and its power
    sit on one row even when their tops differ by a pixel or two."""
    rows: list[list[dict]] = []
    for line in sorted(lines, key=lambda l: l["box"][1] + l["box"][3] / 2):
        x, y, w, h = line["box"]
        if rows:
            last = rows[-1][0]["box"]
            if abs((y + h / 2) - (last[1] + last[3] / 2)) <= min(h, last[3]) / 2:
                rows[-1].append(line)
                continue
        rows.append([line])
    return rows
