"""A saved Pokémon evolved in the game since: find its box entry for a candidate of the evolved species.

The game keeps a custom nickname on evolution, so the evolved 신뇽 still says "미뇽01", and the
management number only counts after the species read on screen (fields.nickname_code): the candidate
looked like a new Pokémon and the 미뇽 entry stayed behind. Evolution never changes the IV and the
whole family shares one candy, so the entry is found by
1. the nickname: another species of the same family followed by its number (미뇽01 -> 미뇽 01), or
2. the IV: the only entry of another species in the family with the same IV and no higher level.
Updating that entry changes its species and keeps its history; its old number stays reserved, and
the evolved species gives it a number only when the rule needs one (box.BoxStore._place, spec 6.3).
"""
import re

from ..gamedata import reference

ICON = re.compile(r"^[^가-힣A-Za-z0-9]*R?(?=[가-힣])")  # an icon read as "R" or a symbol
NAME_AND_NUMBER = re.compile(r"(.+?)\s*(\d{2,3})")


def family(data: reference.Reference | None, species: str | None) -> int | None:
    pokemon_id = (data.korean_names.get(species) if data and species else None)
    return (data.families or {}).get(pokemon_id, pokemon_id) if pokemon_id else None


def same_family(data: reference.Reference | None, a: str | None, b: str | None) -> bool:
    return bool(a and b and a != b) and family(data, a) is not None and family(data, a) == family(data, b)


def nickname_origin(nickname: str | None, species: str | None, data: reference.Reference | None
                    ) -> tuple[str, str] | None:
    """("미뇽", "01") for the nickname 미뇽01 on a 신뇽: another species of the family and its number."""
    match = NAME_AND_NUMBER.fullmatch(ICON.sub("", (nickname or "").strip()))
    if not match or int(match[2]) == 0 or not same_family(data, match[1], species):
        return None
    return match[1], f"{int(match[2]):02d}"


def _level(value) -> float | None:
    if isinstance(value, dict):
        levels = value.get("levels") or ([value["value"]] if value.get("value") is not None else [])
        return min(levels) if levels else None
    return value if isinstance(value, (int, float)) else None


def find(individual: dict, iv: dict | None, box, data: reference.Reference | None,
         entries: list[dict] | None = None) -> dict | None:
    """The box entry this candidate evolved from, with how it was found ("nickname" or "iv")."""
    species = (individual.get("species") or {}).get("value")
    if not species or data is None:
        return None
    origin = nickname_origin((individual.get("nickname") or {}).get("value"), species, data)
    if origin:
        entry = box.by_code(*origin)
        if entry is not None and not entry["deleted"]:
            return {**_summary(entry), "by": "nickname"}
    if not iv:
        return None
    entries = box.list() if entries is None else entries
    if any(entry.get("species") == species and entry.get("iv") == iv for entry in entries):
        return None  # already saved as the evolved species
    level = _level(individual.get("level"))
    found = [entry for entry in entries
             if entry.get("iv") == iv and same_family(data, entry.get("species"), species)
             and not (level is not None and (_level(entry.get("level")) or 0) > level)]
    return {**_summary(found[0]), "by": "iv"} if len(found) == 1 else None


def _summary(entry: dict) -> dict:
    return {"pokemon_id": entry["id"], "species": entry.get("species"), "code": entry.get("code"),
            "cp": entry.get("cp"), "revision": entry["revision"]}
