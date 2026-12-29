"""Scan files from the phone apps (.boxscan, docs/phone-apps.md).

The iPhone app (ios/) and the Android app (android/) read the game's screen on the phone: the text of each second whose
screen changed and the IV bars ten times a second, the same sampling as the live capture on a Mac. The file holds those
readings and the screens they were read from, so nothing is recognized again here and a computer without an OCR engine
can use it too. From then on it is an ordinary scan: the same rules group it into Pokémon and the user approves each
one. Both apps write the same file; its `recognizer` names the engine that read the text on the phone.

It is a zip without compression that holds manifest.json, ocr.jsonl, bars.jsonl and frame-NNN.jpg. They become files
of the scan's folder, the manifest as phone.json. The file comes from outside, so it is refused as soon as anything in
it is not what the apps write, and only the known values are kept."""
import json
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path

from . import ivbars

SUFFIX = ".boxscan"
FORMAT = "boxscan-phone/1"
MANIFEST, TEXT, BARS = "phone.json", "ocr.jsonl", "bars.jsonl"  # in the scan's folder
PARTS = {"manifest.json": MANIFEST, TEXT: TEXT, BARS: BARS}
FRAME = re.compile(r"frame-([0-9]{3})\.jpg")
FPS = 10  # bar readings a second
MAX_SECONDS = 600
MAX_FRAMES = MAX_SECONDS  # one picture a second
MAX_BYTES = 300 * 1024 ** 2
MAX_PART_BYTES = 30 * 1024 ** 2
MAX_LINES = 400  # of text on one screen
BROKEN = "스캔 파일이 깨졌거나 휴대폰 앱이 만든 파일이 아닙니다. 휴대폰 앱에서 다시 보내 주세요."
NEWER = "이 컴퓨터의 박스 스캔이 모르는 버전의 스캔 파일입니다. 박스 스캔을 업데이트한 뒤 다시 올려 주세요."
UNWRITTEN = "스캔을 풀어 저장하지 못했습니다. 저장 공간이 모자라지 않은지 확인한 뒤 다시 열어 주세요."
EMPTY = "스캔 파일에 읽은 화면이 없습니다. 휴대폰 앱에서 게임 화면이 읽히는지 확인하고 다시 스캔해 주세요."


class ScanFileError(Exception):
    """The file cannot be used; the message is shown to the user."""


def packed(folder: Path) -> bool:
    """Whether the upload is a scan file and not a video."""
    try:
        with (folder / "source").open("rb") as file:
            return file.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def unpacked(folder: Path) -> bool:
    return (folder / MANIFEST).is_file()


def unpack(folder: Path) -> dict:
    """Turn the uploaded file into the scan's frames and readings, and return its manifest. Leaves nothing of a file
    that is refused."""
    source = folder / "source"
    written: list[Path] = []

    def write(name: str, data: bytes) -> None:
        written.append(folder / name)
        try:
            written[-1].write_bytes(data)
        except OSError as error:  # nothing is wrong with the file: its owner must not throw it away
            raise ScanFileError(UNWRITTEN) from error

    try:
        if source.stat().st_size > MAX_BYTES:
            raise ScanFileError(BROKEN)
        with zipfile.ZipFile(source) as archive:
            frames = _entries(archive, source.stat().st_size)
            manifest = _manifest(archive.read("manifest.json"))
            if not frames:
                raise ScanFileError(EMPTY)
            text = [_screen(item, frames) for item in _lines(archive.read(TEXT))]
            bars = [_bars(item) for item in _lines(archive.read(BARS))]
            _need(len({item["frame"] for item in text}) == len(text))
            _need(all(a["tick"] < b["tick"] for a, b in zip(bars, bars[1:])))
            for name in frames.values():
                data = archive.read(name)
                _need(data.startswith(b"\xff\xd8\xff"))
                write(name, data)
        write(TEXT, _dump(text))
        write(BARS, _dump(bars))
        write(MANIFEST, _dump([manifest]))
    except (ScanFileError, ArithmeticError, KeyError, NotImplementedError, OSError, RecursionError, RuntimeError,
            TypeError, ValueError, zipfile.BadZipFile) as error:
        for path in written:
            path.unlink(missing_ok=True)
        raise error if isinstance(error, ScanFileError) else ScanFileError(BROKEN) from error
    source.unlink()
    return manifest


def manifest_of(folder: Path) -> dict:
    """What unpack() returned, read again: for a scan whose reading was cut short after its file was unpacked."""
    return json.loads((folder / MANIFEST).read_text(encoding="utf-8"))


def load(folder: Path) -> dict | None:
    """What the phone read, for the analysis: `recognizer`, `text` (the OCR result of each frame's number) and
    `windows` (appraisals); None for any other scan."""
    if not unpacked(folder):
        return None
    manifest = manifest_of(folder)
    readings = [(item["tick"], [{"iv": iv, "distance": distance} for iv, distance in zip(item["iv"], item["distance"])])
                for item in _lines((folder / BARS).read_bytes())]
    return {"recognizer": manifest["recognizer"],
            "text": {item["frame"]: item for item in _lines((folder / TEXT).read_bytes())},
            "windows": ivbars.group_windows(readings, FPS)}


def _need(condition: bool) -> None:
    if not condition:
        raise ScanFileError(BROKEN)


def _entries(archive: zipfile.ZipFile, size: int) -> dict[int, str]:
    """Checks the names and sizes; returns the pictures by their number."""
    entries = archive.infolist()
    names = {entry.filename for entry in entries}
    _need(len(names) == len(entries) and set(PARTS) <= names)
    frames = {}
    for entry in entries:
        # Stored parts cannot grow when they are read, and together they fit into the file.
        _need(entry.compress_type == zipfile.ZIP_STORED and entry.file_size == entry.compress_size)
        if entry.filename in PARTS:
            _need(entry.file_size <= MAX_PART_BYTES)
            continue
        match = FRAME.fullmatch(entry.filename)
        _need(match is not None and 1 <= int(match[1]) <= MAX_FRAMES)
        frames[int(match[1])] = entry.filename
    _need(sum(entry.file_size for entry in entries) <= size)
    return dict(sorted(frames.items()))


def _lines(data: bytes) -> Iterator[dict]:
    return (json.loads(line) for line in data.decode("utf-8").splitlines() if line)


def _dump(items: list[dict]) -> bytes:
    return "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items).encode("utf-8")


def _manifest(data: bytes) -> dict:
    found = json.loads(data.decode("utf-8"))
    if isinstance(found, dict) and str(found.get("format")).startswith("boxscan-phone/") and found["format"] != FORMAT:
        raise ScanFileError(NEWER)
    _need(found["format"] == FORMAT and found["ticks_per_second"] == FPS)
    _need(re.fullmatch(r"[\w./+-]{1,60}", found["recognizer"], re.ASCII) is not None)
    kept = {key: found.get(key) for key in ("format", "app", "system", "recognizer", "created", "seconds")}
    # The app's measurements are kept for finding out how a scan went; nothing here depends on them.
    measured = found.get("measured")
    return {**kept, "ticks_per_second": FPS, "all_shiny": found.get("all_shiny") is True,
            "measured": measured if isinstance(measured, dict) else {}}


def _whole(value, low: int, high: int) -> int:
    _need(type(value) is int and low <= value <= high)
    return value


def _number(value, low: float, high: float) -> float:
    _need(type(value) in (int, float) and low <= value <= high)
    return value


def _screen(item: dict, frames: dict[int, str]) -> dict:
    """One line of ocr.jsonl: the text of a picture, as the OCR engines return it."""
    width, height = _whole(item["width"], 1, 4000), _whole(item["height"], 1, 9000)
    lines = item["lines"]
    _need(item["frame"] in frames and isinstance(lines, list) and len(lines) <= MAX_LINES)
    kept = []
    for line in lines:
        box = line["box"]
        _need(isinstance(line["text"], str) and len(line["text"]) <= 500 and isinstance(box, list) and len(box) == 4)
        kept.append({"text": line["text"], "confidence": _number(line["confidence"], 0, 1),
                     "box": [_whole(value, -10_000, 10_000) for value in box]})
    return {"frame": _whole(item["frame"], 1, MAX_FRAMES), "width": width, "height": height, "lines": kept}


def _bars(item: dict) -> dict:
    """One line of bars.jsonl: the three bars at a tenth of a second."""
    iv, distance = item["iv"], item["distance"]
    _need(isinstance(iv, list) and isinstance(distance, list) and len(iv) == len(distance) == len(ivbars.STATS))
    return {"tick": _whole(item["tick"], 0, MAX_SECONDS * FPS - 1), "iv": [_whole(value, 0, 15) for value in iv],
            "distance": [_number(value, 0, 1000) for value in distance]}
