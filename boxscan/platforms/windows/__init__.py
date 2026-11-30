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
# Review frames are 332x720. On a synthetic frame (2026-11-30) 1x split short Korean words
# ("역린" → "역 린"), 2x misread "망나뇽" as "망나능", 3x read every line right. To be checked on real
# frames (docs/windows-scan.md step 3). Boxes are returned in the frame's own pixels either way.
SCALE = 3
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

    def unavailable(self) -> str | None:
        executable = powershell()
        if executable is None:
            return "Windows OCR은 Windows PowerShell이 있는 Windows에서만 실행할 수 있습니다."
        return _language_check(executable)

    def version(self) -> str:
        digest = hashlib.sha256(SCRIPT.read_bytes() + f"{LANGUAGE}/{SCALE}".encode()).hexdigest()[:12]
        return f"{self.name}/{digest}"

    def prepare(self, tool_dir: Path = TOOL_DIR) -> str:
        if reason := self.unavailable():
            raise RuntimeError(reason)
        return powershell()

    def recognize(self, images: list[Path], executable: str) -> dict[Path, dict]:
        completed = subprocess.run(
            _command(executable, LANGUAGE, str(SCALE), *map(str, images)),
            check=True, capture_output=True, text=True, encoding="utf-8",
            timeout=60 + 5 * len(images),
        )
        results = {}
        for line in completed.stdout.splitlines():
            if line.strip():
                item = json.loads(line)
                results[Path(item["path"])] = _like_vision(item)
        return results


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
