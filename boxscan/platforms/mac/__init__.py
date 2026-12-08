"""Mac-only helpers: Apple Vision OCR and the Swift tools. They run only on the local Mac and make no
network calls. Each Swift helper is compiled once per source revision into .tooling/ and reused."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .. import REVIEW_SIDE, TOOL_DIR

FOLDER = Path(__file__).parent
VISION_SOURCE = FOLDER / "vision_ocr.swift"
CAPTURE_SOURCE = FOLDER / "window_capture.swift"


def swiftc() -> str | None:
    if sys.platform != "darwin":
        return None
    return shutil.which(os.environ.get("BOXSCAN_SWIFTC", "swiftc"))


def compile_swift(source: Path, name: str, tool_dir: Path = TOOL_DIR) -> Path:
    """Compile a Swift helper once per source revision (hash in the file name) and reuse it."""
    compiler = swiftc()
    if compiler is None:
        raise RuntimeError("이 기능의 Swift 도구는 Xcode 명령줄 도구가 설치된 Mac에서만 실행할 수 있습니다.")
    binary = tool_dir / f"{name}-{hashlib.sha256(source.read_bytes()).hexdigest()[:12]}"
    if binary.is_file():
        return binary
    tool_dir.mkdir(parents=True, exist_ok=True)
    partial = binary.with_suffix(".partial")
    subprocess.run(
        [compiler, "-O", str(source), "-o", str(partial)],
        check=True, capture_output=True, timeout=300,
    )
    partial.replace(binary)
    return binary


class AppleVision:
    """Apple Vision text recognition (.accurate, ko-KR and en-US, no language correction)."""

    name = "apple-vision-accurate-ko-en"
    label = "Apple Vision OCR"
    frame_side = REVIEW_SIDE  # 332x720: the size its reading was checked on (README 실제 영상 검증)

    def unavailable(self) -> str | None:
        if swiftc() is None:
            return "Apple Vision OCR은 Xcode 명령줄 도구(swiftc)가 설치된 Mac에서만 실행할 수 있습니다."
        return None

    def version(self) -> str:
        return f"{self.name}/{hashlib.sha256(VISION_SOURCE.read_bytes()).hexdigest()[:12]}"

    def prepare(self, tool_dir: Path = TOOL_DIR) -> Path:
        return compile_swift(VISION_SOURCE, "vision_ocr", tool_dir)

    def recognize(self, images: list[Path], tool: Path) -> dict[Path, dict]:
        completed = subprocess.run(
            [str(tool), *map(str, images)],
            check=True, capture_output=True, text=True, encoding="utf-8",
            timeout=60 + 5 * len(images),
        )
        return {Path(item["path"]): item for item in map(json.loads, completed.stdout.splitlines())}
