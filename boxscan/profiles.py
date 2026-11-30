"""Profiles: one user's several game accounts, each with its own box (docs/profiles.md).

A profile is a local label, not a login. The data folder itself is the 기본 profile, so a box made
before profiles existed stays where it is. Every other profile keeps its box, auto-save setting and
backups in data/profiles/<id>/. Game data, the raid and event lists, Pokémon images and the scan
queue are shared; each scan records the profile it belongs to.
"""
import json
import re
import secrets
from datetime import datetime
from pathlib import Path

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


def _read(root: Path) -> list[dict]:
    try:
        stored = json.loads(_path(root).read_text(encoding="utf-8")).get("profiles", [])
    except (OSError, ValueError, AttributeError):
        stored = []
    profiles = [p for p in stored if isinstance(p, dict) and ID.match(str(p.get("id", ""))) and p["id"] != DEFAULT]
    default = next((p for p in stored if isinstance(p, dict) and p.get("id") == DEFAULT), {})
    return [{"id": DEFAULT, "name": default.get("name") or DEFAULT_NAME, "color": default.get("color") or COLORS[0]},
            *profiles]


def _write(root: Path, profiles: list[dict]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    partial = _path(root).with_suffix(".partial")
    partial.write_text(json.dumps({"profiles": profiles}, ensure_ascii=False, indent=2), encoding="utf-8")
    partial.replace(_path(root))


def listing(root: Path) -> list[dict]:
    return _read(root)


def get(root: Path, profile_id: str) -> dict | None:
    return next((p for p in _read(root) if p["id"] == profile_id), None)


def folder(root: Path, profile_id: str) -> Path:
    """Where the profile's box lives. The data folder itself for 기본."""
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
               "color": color if color in COLORS else COLORS[len(profiles) % len(COLORS)]}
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
    back by hand; returns where it went. 기본 cannot be removed."""
    if profile_id == DEFAULT:
        raise ProfileError("기본 프로필은 지울 수 없습니다.")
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
    """The profile a scan belongs to. Scans made before profiles belong to 기본."""
    return (job or {}).get("profile") or DEFAULT
