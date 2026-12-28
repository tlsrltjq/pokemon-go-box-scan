"""Profiles: one user's several game accounts, each with its own box (docs/profiles.md).

A profile is a local label, not a login. The user adds profiles one by one; each keeps its box,
auto-save setting and backups in data/profiles/<id>/. Game data, the raid and event lists, Pokémon
images and the scan queue are shared; each scan records the profile it belongs to.

There is no built-in profile (2026-12-03: the 기본 profile, the data folder itself, was removed).
The data folder's own box is still what requests without /p/<id>/ use, and what the command line
uses while there is no profile (for_command_line); pages never show it. A box left there by an older
version is moved into a profile named 기본 when the
server starts (adopt_root).
"""
import json
import re
import shutil
import sqlite3
import secrets
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ..files import read_file, replace_file

DEFAULT = "default"
DEFAULT_NAME = "기본"
FILE = "profiles.json"
FOLDER = "profiles"
REMOVED = ".removed"
ID = re.compile(r"^(?:default|p-[0-9a-f]{6})$")
COLORS = ("#2f6fde", "#d0492f", "#1f9d6a", "#a855d4", "#d69a10", "#0e9fb3", "#c2417e", "#6b7280")
MAX_NAME = 20
MAX_PROFILES = 20


class ProfileError(ValueError):
    """A message for the user."""


def _path(root: Path) -> Path:
    return root / FILE


def _stored(root: Path) -> list[dict]:
    try:
        stored = json.loads(read_file(_path(root))).get("profiles", [])
    except (OSError, ValueError, AttributeError):
        stored = []
    return [p for p in stored if isinstance(p, dict)]


def _read(root: Path) -> list[dict]:
    """The profiles the user added, in order. An old 기본 entry (the data folder) is not one."""
    return [p for p in _stored(root) if ID.match(str(p.get("id", ""))) and p["id"] != DEFAULT]


def _write(root: Path, profiles: list[dict]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    partial = _path(root).with_suffix(".partial")
    partial.write_text(json.dumps({"profiles": profiles}, ensure_ascii=False, indent=2), encoding="utf-8")
    replace_file(partial, _path(root))  # every request of a profile's page reads the list


def listing(root: Path) -> list[dict]:
    return _read(root)


def get(root: Path, profile_id: str) -> dict | None:
    return next((p for p in _read(root) if p["id"] == profile_id), None)


def for_command_line(root: Path, value: str | None) -> dict | None:
    """The profile a command-line box command (backup, export, accuracy) works on: the one named by
    `value` (its name or ID), or the only one when the user has added just one. None means the data
    folder's own box, used only while there is no profile (a fresh or restored-into data folder).
    Several profiles and no `value` is a question for the user, not a guess."""
    profiles = _read(root)
    if value is not None:
        chosen = next((p for p in profiles if value in (p["id"], p["name"])), None)
        if chosen is None:
            raise ProfileError(f"'{value}' 프로필이 없습니다. {_choices(profiles)}")
        return chosen
    if len(profiles) > 1:
        raise ProfileError(f"프로필이 여러 개입니다. --profile로 고르세요. {_choices(profiles)}")
    return profiles[0] if profiles else None


def _choices(profiles: list[dict]) -> str:
    if not profiles:
        return "아직 만든 프로필이 없습니다."
    return "있는 프로필: " + ", ".join(f"{p['name']}({p['id']})" for p in profiles)


def first(root: Path) -> str | None:
    """The profile a page without /p/<id>/ opens, or None when the user has not added one yet."""
    profiles = _read(root)
    return profiles[0]["id"] if profiles else None


def folder(root: Path, profile_id: str) -> Path:
    """Where the profile's box lives. DEFAULT (no profile: the command line, requests without
    /p/<id>/) is the data folder itself."""
    if profile_id == DEFAULT:
        return root
    if not ID.match(profile_id):
        raise ProfileError("알 수 없는 프로필입니다.")
    path = root / FOLDER / profile_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _name(value) -> str:
    name = value.strip() if isinstance(value, str) else ""
    if not name or len(name) > MAX_NAME or any(ord(char) < 32 for char in name):
        raise ProfileError(f"프로필 이름은 1~{MAX_NAME}자로 정하세요.")
    return name


def _free_color(profiles: list[dict]) -> str:
    """One that no profile has yet: the colour tells two boxes apart. After the eighth they repeat."""
    taken = {profile.get("color") for profile in profiles}
    return next((color for color in COLORS if color not in taken), COLORS[len(profiles) % len(COLORS)])


def create(root: Path, name, color: str | None = None) -> dict:
    profiles = _read(root)
    name = _name(name)
    if any(p["name"] == name for p in profiles):
        raise ProfileError("같은 이름의 프로필이 있습니다.")
    if len(profiles) >= MAX_PROFILES:
        raise ProfileError(f"프로필은 {MAX_PROFILES}개까지 만들 수 있습니다.")
    used = {p["id"] for p in profiles}
    profile_id = next(i for i in (f"p-{secrets.token_hex(3)}" for _ in range(100)) if i not in used)
    profile = {"id": profile_id, "name": name,
               "color": color if color in COLORS else _free_color(profiles)}
    _write(root, [*profiles, profile])
    folder(root, profile_id)
    return profile


def update(root: Path, profile_id: str, name=None, color=None) -> dict:
    profiles = _read(root)
    profile = next((p for p in profiles if p["id"] == profile_id), None)
    if profile is None:
        raise ProfileError("알 수 없는 프로필입니다.")
    if name is not None:
        name = _name(name)
        if any(p["name"] == name and p["id"] != profile_id for p in profiles):
            raise ProfileError("같은 이름의 프로필이 있습니다.")
        profile["name"] = name
    if color is not None:
        if color not in COLORS:
            raise ProfileError("고를 수 있는 색이 아닙니다.")
        profile["color"] = color
    _write(root, profiles)
    return profile


def remove(root: Path, profile_id: str) -> str:
    """Take a profile off the list. Its folder is moved aside, not deleted, so it can be brought
    back by hand; returns where it went."""
    profiles = _read(root)
    if not any(p["id"] == profile_id for p in profiles):
        raise ProfileError("알 수 없는 프로필입니다.")
    source = root / FOLDER / profile_id
    target = root / FOLDER / REMOVED / f"{profile_id}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    if source.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        source.replace(target)
    _write(root, [p for p in profiles if p["id"] != profile_id])
    return str(target)


def of_job(job: dict | None) -> str:
    """The profile a scan belongs to. Scans made without one (before profiles, or from the command
    line) belong to the data folder's own box (DEFAULT)."""
    return (job or {}).get("profile") or DEFAULT


ROOT_FILES = ("box.sqlite3", "box.sqlite3-wal", "box.sqlite3-shm", "settings.json", "backups")


def _root_has_box(root: Path) -> bool:
    """True when the data folder's own box holds Pokémon or backups (an older version's 기본 box)."""
    backups = root / "backups"
    if backups.is_dir() and any(backups.iterdir()):
        return True
    database = root / "box.sqlite3"
    if not database.is_file():
        return False
    try:
        with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as db:
            return db.execute("SELECT COUNT(*) FROM pokemon").fetchone()[0] > 0
    except sqlite3.Error:
        return True  # unreadable: keep it in a profile rather than leave it hidden


def adopt_root(root: Path) -> dict | None:
    """Move a box left in the data folder by an older version (its 기본 profile) into a new profile
    named like it, so nothing the user saved disappears with 기본. The scans made for it go along.
    An empty box stays (unseen). Returns the new profile, or None when there was nothing to move."""
    if not _root_has_box(root):
        return None
    old = next((p for p in _stored(root) if p.get("id") == DEFAULT), {})
    taken = {p["name"] for p in _read(root)}
    name = next(n for n in (old.get("name") or DEFAULT_NAME, f"{DEFAULT_NAME} 박스",
                            *(f"{DEFAULT_NAME} {i}" for i in range(2, 99)))
                if n not in taken)
    profile = create(root, name, old.get("color"))
    target = folder(root, profile["id"])
    for item in ROOT_FILES:
        if (root / item).exists():
            shutil.move(str(root / item), str(target / item))
    scans = root / "scans.sqlite3"
    if scans.is_file():
        with closing(sqlite3.connect(scans)) as db, db:
            if "profile" in {row[1] for row in db.execute("PRAGMA table_info(scans)")}:
                db.execute("UPDATE scans SET profile = ? WHERE profile IS NULL", (profile["id"],))
    return profile
