"""The saved copies of a list from outside, the same way for each of them (bosses, events, releases, availability,
research). A list has a folder; in it is a folder per version, named after the time it came at (UTC) and its source,
with the files as they came, what was read out of them, and a manifest.json with the addresses, the hashes and the
time. `current` names the version in use. A version is never changed afterwards, so whoever reads one reads a whole one.

A version is made only when what was read out of a download differs from the one in use (each module's update): since
2026-12-29 the lists are looked at by themselves, several times a day (battle/sources.py), and most looks find nothing
new. 15 of the 19 boss lists fetched by hand before that were the same as the one before."""
import json
import shutil
from datetime import datetime
from pathlib import Path

from ..files import read_file, replace_file

MANIFEST = "manifest.json"


def pointed(root: Path) -> str | None:
    """The name of the version in use; None before the first download."""
    try:
        return read_file(root / "current").strip() or None
    except FileNotFoundError:
        return None


def save(root: Path, source: str, now: datetime, files: dict[str, bytes], about: dict, keep: int) -> dict:
    """Saves a download as the version in use and returns its manifest. The newest `keep` versions stay."""
    version = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{source}"
    folder = root / version
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    manifest = {"version": version, "source": source, "fetched_at": now.isoformat(timespec="seconds"), **about}
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    partial = root / "current.partial"
    partial.write_text(version, encoding="utf-8")
    replace_file(partial, root / "current")
    kept = sorted((p for p in root.iterdir() if p.is_dir() and (p / MANIFEST).is_file()),
                  key=lambda p: p.name, reverse=True)
    for old in kept[keep:]:
        if old.name != version:
            shutil.rmtree(old, ignore_errors=True)
    return manifest


def text(value) -> bytes:
    """What was read out of a download, as the file that is saved of it."""
    return json.dumps(value, ensure_ascii=False, indent=1).encode("utf-8")
