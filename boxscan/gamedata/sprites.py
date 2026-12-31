"""Pokémon images for the web pages, downloaded on request and kept on this computer.

The images are Pokémon Showdown's 5th-generation style pixel sprites (96 × 96, transparent, about
1 KB each). They cover regional and other forms (`typhlosion-hisui`, `thundurus-therian`), megas and
primals (`charizard-megax`, `groudon-primal`) and shiny variants. They are copyrighted game art: they
are fetched only when the user presses the button, stored under `data/sprites/` (local data, never
committed or redistributed) and served to the pages from there, so opening a page never contacts
another site. A public release could not ship or hot-link them.

One press brings every species and form that the game data knows, plain and shiny: about 2,700 images, 3 MB
(user request 2026-12-31). Until then it brought those of the box and the saved lists. But a phone app has the
images of the computer it was built on and fetches none, so a Pokémon caught later had no picture there.
The game data also knows hundreds of costumes that the source does not have. What it has is read from its own
page about each folder first, so that nobody asks for those one by one.

Files are stored by Pokédex number: `248.png`, `157-hisui.png`, `6-megax.s.png`. The Showdown name is
made from the game master's English species name and the form. What the source does not have is remembered
(`absent.json`) and looked for again a month later; meanwhile the plain image is served instead.
"""
import json
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..files import replace_file

SOURCE_NAME = "Pokémon Showdown sprites (gen5)"
SOURCE_HOME = "https://play.pokemonshowdown.com/sprites/"
BASE_URL = "https://play.pokemonshowdown.com/sprites/gen5/"
SHINY_URL = "https://play.pokemonshowdown.com/sprites/gen5-shiny/"
USER_AGENT = "image-fetcher/1.0"  # the same for everybody; it says nothing about who asks
MAX_IMAGE_BYTES = 256 * 1024
MAX_PAGE_BYTES = 4 * 1024 * 1024  # of the source's page about a folder, which had 0.45 MB on 2026-12-31
LINK = re.compile(r'href="(?:\./)?([a-z0-9-]+\.png)"')
MIN_LISTED = 1000  # a folder has about 1,700 images; a page with fewer links is not the list that is meant here
ABSENT = "absent.json"
ASK_AGAIN = timedelta(days=30)  # the source goes on adding images, also of Pokémon that have long been in the game
GIVE_UP = 12  # after so many failures in a row the source is not asked for the rest
NAME = re.compile(r"(\d{1,4})(?:-([a-z0-9]{1,20}))?(\.s)?\.png")
PNG = b"\x89PNG\r\n\x1a\n"

TEMP_SUFFIX = {"MEGA": "mega", "MEGA_X": "megax", "MEGA_Y": "megay", "PRIMAL": "primal"}
FORM_SUFFIX = {"alola": "alola", "alolan": "alola", "galarian": "galar", "galar": "galar", "hisuian": "hisui",
               "hisui": "hisui", "paldea": "paldea", "paldean": "paldea"}
# Forms that are the species' plain sprite in the source.
DEFAULT_FORMS = {"normal", "incarnate", "altered", "land", "ordinary", "aria", "standard", "average", "midday",
                 "baile", "shield", "solo", "red_striped", "plant", "west", "overcast", "disguised", "amped",
                 "full_belly",
                 "hero", "zero", "family_of_four", "curly", "two_segment", "green_plumage", "chest", "single_strike"}
# Forms that the source calls by another name than the game data: the stored name and the source's word. The folder
# pages of 2026-12-31 have them all.
SOURCE_FORMS = {"201-exclamationpoint": "exclamation", "201-questionmark": "question", "421-sunny": "sunshine",
                "422-eastsea": "east", "423-eastsea": "east", "555-galarianstandard": "galar",
                "555-galarianzen": "galarzen", "592-female": "f", "593-female": "f", "668-female": "f",
                "678-female": "f", "718-completetenpercent": "10", "718-tenpercent": "10",
                "801-originalcolor": "original", "876-female": "f", "888-crownedsword": "crowned",
                "889-crownedshield": "crowned", "898-icerider": "ice", "898-shadowrider": "shadow",
                "916-female": "f", "982-three": "threesegment"}
# Game master species names whose Showdown id is spelled differently.
SPECIES_IDS = {"nidoranfemale": "nidoranf", "nidoranmale": "nidoranm"}


def root(data_dir: Path) -> Path:
    return data_dir / "sprites"


def suffix(form: str | None = None, temp: str | None = None) -> str | None:
    """The form part of the name: mega, megax, primal, alola, galar, hisui, therian; None for the plain form."""
    if temp:
        return TEMP_SUFFIX.get(temp)
    key = (form or "").lower()
    if not key or key in DEFAULT_FORMS:
        return None
    return FORM_SUFFIX.get(key) or (re.sub(r"[^a-z0-9]", "", key)[:20] or None)


def file_name(dex: int, form_suffix: str | None = None, shiny: bool = False) -> str:
    return f"{dex}" + (f"-{form_suffix}" if form_suffix else "") + (".s" if shiny else "") + ".png"


def find(data_dir: Path, dex: int, form_suffix: str | None = None, shiny: bool = False) -> Path | None:
    """The best stored image: the form and shiny asked for, then without shiny, then the plain one."""
    folder = root(data_dir)
    for name in dict.fromkeys([file_name(dex, form_suffix, shiny), file_name(dex, form_suffix),
                               file_name(dex, None, shiny), file_name(dex)]):
        path = folder / name
        if path.is_file():
            return path
    return None


def showdown_id(reference, dex: int) -> str | None:
    forms = (reference.stats or {}).get(dex) if reference is not None else None
    if not forms:
        return None
    key = re.sub(r"[^a-z0-9]", "", forms[0].name.lower())
    return SPECIES_IDS.get(key, key) or None


def url(reference, name: str) -> str | None:
    match = NAME.fullmatch(name)
    species = showdown_id(reference, int(match[1])) if match else None
    if species is None:
        return None
    form = SOURCE_FORMS.get(f"{match[1]}-{match[2]}", match[2])
    return (SHINY_URL if match[3] else BASE_URL) + species + (f"-{form}" if form else "") + ".png"


def known(reference) -> list[str]:
    """The image files of everything the game data knows: each species, its forms, megas and primals, and then all of
    them shiny."""
    kinds = {dex: [None, *(suffix(stats.form) for stats in forms),
                   *(suffix(None, temp) for temp in (reference.temp_stats or {}).get(dex, {}))]
             for dex, forms in (reference.stats or {}).items()}
    for table in (reference.type_forms, reference.move_forms, reference.types):
        for key in table or {}:
            dex, form = key.split("|", 1)
            if int(dex) in kinds:
                kinds[int(dex)].append(suffix(form))
    names = [(dex, kind) for dex, some in kinds.items() for kind in dict.fromkeys(some)]
    return [file_name(dex, kind, shiny) for shiny in (False, True) for dex, kind in names]


def wanted(reference, listed: list[dict] | None = None) -> list[str]:
    """The image files the pages can show: all that the game data knows, and the forms that only a saved list names,
    such as a mega that is in raids before the game data has it. Without game data none can be named."""
    if reference is None:
        return []
    names = known(reference)
    for boss in listed or []:
        dex = boss.get("dex") or boss.get("pokemon_id")
        if dex:
            names.append(file_name(dex, suffix(boss.get("form"), boss.get("temp"))))
    return [name for name in dict.fromkeys(names) if url(reference, name)]


def _absent(data_dir: Path) -> dict[str, str]:
    """The images that the source did not have, and when each was last looked for."""
    try:
        return dict(json.loads((root(data_dir) / ABSENT).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return {}


def missing(data_dir: Path, names: list[str]) -> list[str]:
    """The images to be looked for: not stored, and not looked for in vain within the last month."""
    folder = root(data_dir)
    stored = {path.name for path in folder.iterdir()} if folder.is_dir() else set()
    since = (datetime.now(timezone.utc) - ASK_AGAIN).isoformat(timespec="seconds")
    absent = {name for name, looked in _absent(data_dir).items() if looked > since}
    return [name for name in names if name not in stored and name not in absent]


def _get(address: str, most: int) -> bytes | None:
    """What is at the address, or None when the source has no such file."""
    request = urllib.request.Request(address, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read(most + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    if len(data) > most:
        raise ValueError("파일이 너무 큽니다.")
    return data


def _fetch(address: str) -> bytes | None:
    """The image, or None when the source has no such file."""
    data = _get(address, MAX_IMAGE_BYTES)
    if data is not None and not data.startswith(PNG):
        raise ValueError("이미지 형식이 아닙니다.")
    return data


def _listing() -> set[str] | None:
    """The addresses of all the images that the source has. None when its pages do not say: then every image is asked
    for by itself. Raises OSError when the source cannot be reached."""
    found = set()
    for folder in (BASE_URL, SHINY_URL):
        try:
            page = _get(folder, MAX_PAGE_BYTES) or b""
        except (urllib.error.HTTPError, ValueError):
            return None
        links = LINK.findall(page.decode("utf-8", errors="replace"))
        if len(links) < MIN_LISTED:
            return None
        found.update(folder + link for link in links)
    return found


def download(data_dir: Path, names: list[str], reference, fetch=None, listing=None, workers: int = 6) -> dict:
    """Fetch the missing images that the source has, and remember those it does not have."""
    fetch = fetch or _fetch
    folder = root(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    todo = [(name, address) for name in missing(data_dir, names) if (address := url(reference, name))]
    result = {"asked": len(todo), "saved": 0, "not_found": 0, "failed": 0, "errors": []}
    try:
        there = (listing or _listing)() if todo else None
    except OSError as error:  # no connection: asking for each image would only take long
        return {**result, "failed": len(todo), "errors": [str(error)]}
    failures = 0  # in a row

    def one(item):
        nonlocal failures
        name, address = item
        if there is not None and address not in there:
            return name, None, None
        if failures >= GIVE_UP:
            return name, None, "출처가 답하지 않아 그만두었습니다."
        try:
            data = fetch(address)
        except (OSError, ValueError) as error:
            failures += 1
            return name, None, str(error)
        failures = 0
        return name, data, None

    absent, now = _absent(data_dir), datetime.now(timezone.utc).isoformat(timespec="seconds")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for name, data, error in pool.map(one, todo):
            if error:
                result["failed"] += 1
                if len(result["errors"]) < 5:
                    result["errors"].append(f"{name}: {error}")
            elif data is None:
                absent[name] = now
                result["not_found"] += 1
            else:
                partial = folder / f"{name}.partial"
                partial.write_bytes(data)
                partial.replace(folder / name)
                absent.pop(name, None)
                result["saved"] += 1
    partial = folder / f"{ABSENT}.partial"
    partial.write_text(json.dumps(absent, indent=0), encoding="utf-8")
    replace_file(partial, folder / ABSENT)
    for mark in folder.glob("*.png.none"):  # how it was remembered until 2026-12-31, without the time and for good
        mark.unlink(missing_ok=True)
    (folder / "manifest.json").write_text(json.dumps({
        "source": SOURCE_NAME, "source_home": SOURCE_HOME, "base_url": BASE_URL,
        "updated_at": now,
        "files": len([p for p in folder.glob("*.png") if NAME.fullmatch(p.name)])}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return result


def status(data_dir: Path, names: list[str]) -> dict:
    """`missing`: images nobody has looked for yet. `again`: those the source did not have a month ago or earlier."""
    folder, absent, left = root(data_dir), _absent(data_dir), missing(data_dir, names)
    stored = [p for p in folder.glob("*.png") if NAME.fullmatch(p.name)] if folder.is_dir() else []
    again = sum(name in absent for name in left)
    return {"stored": len(stored), "bytes": sum(p.stat().st_size for p in stored),
            "missing": len(left) - again, "again": again,
            "wanted": len(names), "source": SOURCE_NAME, "source_home": SOURCE_HOME}
