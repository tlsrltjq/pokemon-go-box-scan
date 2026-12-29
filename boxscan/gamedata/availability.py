"""Which species, forms and Shadow forms are out in Pokémon GO, for the type rankings.

The game data also holds Pokémon and forms that are not in the game yet (코라이돈, 가라르 불비달마
달마모드, 버드렉스 백마 탄 모습), so a ranking made from it lists Pokémon nobody can use. PvPoke, the
community PvP tool (code and data under the MIT license), keeps a game master with one entry per form,
Shadow and Mega form and a `released` flag for each. It is downloaded with the raid boss list
(battle/sources.py); nothing about the box is sent.

PvPoke names a form by its own id (`kyurem_white`, `giratina_altered`, `tauros_paldea_aqua`), the game
data by a form code ("White", "Normal", "Paldea_Aqua"). `Checker` matches the two by dex and the form's
words; a form PvPoke does not have counts as not released.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import download, snapshots

SOURCE_NAME = "PvPoke"
CREDIT = "PvPoke gamemaster (MIT)"
URL = "https://raw.githubusercontent.com/pvpoke/pvpoke/master/src/data/gamemaster.json"
PAGE_URL = "https://github.com/pvpoke/pvpoke/blob/master/src/data/gamemaster.json"
KEEP_VERSIONS = 5
MINIMUM = 1000  # fewer entries means the file changed shape
FILE = "forms.json"
RAW = "gamemaster.json"
TEMPS = {"mega_x": "MEGA_X", "mega_y": "MEGA_Y", "mega": "MEGA", "primal": "PRIMAL"}
# Words that differ between the two namings: PvPoke "alolan", "paldean" for the game data's Alola, Paldea;
# 아머드 뮤츠 is form "A" in the game data; 지가르데 10%폼 is "Complete_Ten_Percent" there (its stats are
# the 10% form's), PvPoke `zygarde_10`.
ALIASES = {"alolan": "alola", "paldean": "paldea", "galar": "galarian", "hisui": "hisuian"}
FORM_ALIASES = {"a": "armored", "completetenpercent": "10", "tenpercent": "10"}
REGIONS = ("alola", "galarian", "hisuian", "paldea")


class AvailabilityError(ValueError):
    pass


def _key(text: str | None) -> str:
    """A form's words joined without separators, PvPoke's and the game data's spelling made the same."""
    words = [ALIASES.get(w, w) for w in re.split(r"[^a-z0-9]+", (text or "").lower()) if w]
    key = "".join(words)
    return FORM_ALIASES.get(key, key)


def parse(raw: bytes) -> list[dict]:
    """[{"dex", "id", "form", "temp", "shadow", "released"}], form as _key of the words after the
    species part of the id ("" for the plain species)."""
    try:
        data = json.loads(raw)
        by_dex: dict[int, list[dict]] = {}
        for item in data["pokemon"]:
            by_dex.setdefault(int(item["dex"]), []).append(item)
        for items in by_dex.values():
            for item in items:
                str(item["speciesId"])
    except (KeyError, TypeError, ValueError, UnicodeDecodeError) as error:
        raise AvailabilityError(f"PvPoke 게임 데이터 형식이 예상과 다릅니다: {error!r}") from None
    rows = []
    for dex, items in sorted(by_dex.items()):
        ids = [str(item["speciesId"]) for item in items]
        plain = [i for i in ids if not i.endswith("_shadow") and "_mega" not in i and not i.endswith("_primal")]
        common = []
        for words in zip(*[i.split("_") for i in (plain or ids)]):
            if len(set(words)) != 1:
                break
            common.append(words[0])
        species = "_".join(common)
        for item, species_id in zip(items, ids):
            rest = species_id[len(species):].strip("_") if species and species_id.startswith(species) else species_id
            shadow = rest == "shadow" or rest.endswith("_shadow")
            rest = re.sub(r"_?shadow$", "", rest)
            temp = None
            for word, kind in TEMPS.items():
                if rest == word or rest.endswith("_" + word):
                    temp, rest = kind, rest[: -len(word)].strip("_")
                    break
            rows.append({"dex": dex, "id": species_id, "form": _key(rest), "temp": temp, "shadow": shadow,
                         "released": bool(item.get("released"))})
    if len(rows) < MINIMUM:
        raise AvailabilityError(f"PvPoke 게임 데이터에서 읽은 항목이 {len(rows)}개뿐입니다. 파일 형식이 바뀐 것 같습니다.")
    return rows


def root(data_dir: Path) -> Path:
    return data_dir / "availability"


def update(data_dir: Path, fetch=None, now: datetime | None = None, keep: int = KEEP_VERSIONS) -> dict:
    """Download PvPoke's game master, read its released flags and save them as a new version when they differ from the
    version in use (the file changes more often than they do). A failed download or a file that reads too few entries
    keeps the previous version (nothing is saved)."""
    fetch = fetch or download.Downloads(data_dir / download.FOLDER)
    now = now or datetime.now(timezone.utc)
    raw = fetch(URL)
    rows = parse(raw)
    try:
        before = current(data_dir)
    except (OSError, ValueError, KeyError):
        before = None
    if before and before["rows"] == rows:
        return before["manifest"]
    files = {RAW: raw, FILE: json.dumps(rows, ensure_ascii=False).encode("utf-8")}
    return snapshots.save(root(data_dir), SOURCE_NAME, now, files, {
        "credit": CREDIT,
        "files": {RAW: {"url": PAGE_URL, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}},
        "counts": {"forms": len(rows), "released": sum(1 for r in rows if r["released"])}}, keep)


def current(data_dir: Path) -> dict | None:
    """{"manifest", "rows"} of the saved version, or None."""
    version = snapshots.pointed(root(data_dir))
    if version is None:
        return None
    folder = root(data_dir) / version
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return {"manifest": manifest, "rows": json.loads((folder / FILE).read_text(encoding="utf-8"))}


class Checker:
    """released(dex, form, temp, shadow) for the game data's forms, from PvPoke's rows.

    The game data keeps one "Normal" form per species and names the default form only when the species
    has several (기라티나 Normal = 어나더폼, PvPoke `giratina_altered`). So "Normal" is the plain PvPoke
    entry when there is one, else any released entry that no other game data form of the species takes."""

    def __init__(self, rows: list[dict], forms: dict[int, list[str]], version: str = ""):
        self.version = version
        self.plain: dict[int, dict[str, bool]] = {}
        self.shadow: dict[int, dict[str, bool]] = {}
        self.temp: dict[tuple[int, str], bool] = {}
        for row in rows:
            if row["temp"]:
                self.temp[(row["dex"], row["temp"])] = (self.temp.get((row["dex"], row["temp"]), False)
                                                         or row["released"])
                continue
            target = self.shadow if row["shadow"] else self.plain
            found = target.setdefault(row["dex"], {})
            found[row["form"]] = found.get(row["form"], False) or row["released"]
        self.forms = forms

    def _form(self, dex: int, form: str | None, table: dict[str, bool]) -> bool:
        if not table:
            return False
        if not form or form == "Normal":
            if "" in table:
                return table[""]
            taken = {self._match(dex, other, table) for other in self.forms.get(dex, []) if other != "Normal"}
            return any(released for key, released in table.items() if key not in taken)
        key = self._match(dex, form, table)
        return table.get(key, False) if key is not None else False

    @staticmethod
    def _match(dex: int, form: str, table: dict[str, bool]) -> str | None:
        key = _key(form)
        if key in table:
            return key
        for region in REGIONS:  # 팔데아 켄타로스: game data Paldea_Aqua, PvPoke tauros_aqua
            if key.startswith(region) and key[len(region):] in table:
                return key[len(region):]
        return None

    def released(self, dex: int, form: str | None = None, temp: str | None = None, shadow: bool = False) -> bool:
        if temp:
            return self.temp.get((dex, temp), False)
        table = (self.shadow if shadow else self.plain).get(dex) or {}
        return self._form(dex, form, table)


def checker(listing: dict | None, reference) -> Checker | None:
    """A Checker for the saved rows and this game data's forms; None without a saved version."""
    if not listing:
        return None
    forms: dict[int, list[str]] = {}
    for pokemon_id, stats in (reference.stats or {}).items():
        forms[pokemon_id] = [s.form for s in stats]
    for key in list(reference.type_forms or {}) + list(reference.move_forms or {}):
        pokemon_id, form = key.split("|", 1)
        forms.setdefault(int(pokemon_id), []).append(form)
    return Checker(listing["rows"], forms, listing["manifest"]["version"])
