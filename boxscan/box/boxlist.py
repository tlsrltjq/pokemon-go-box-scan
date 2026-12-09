"""The game's box list (a grid of 3 tiles per row: CP above, name below) read from a scan's frames.

The user searches the box in the game (이로치, 그림자, 반짝반짝 …) and films the list while scrolling.
Every tile is matched to a box entry so one flag can be set on all of them at once (2026-12-01 user
request: shiny is not readable on the detail screen, and opening every shiny Pokémon is slow).

Matching, from the most to the least certain:
1. the name is a species and a management number (가이오가03): that entry;
2. the name is a species: the only entry of that species with that CP;
3. any other name (a custom nickname): the only entry with that nickname and CP.
A tile whose CP differs from the box (powered up since), two candidates, or no entry is listed for
the user instead of guessed.
"""
import difflib
import re

# The small "CP" beside the sparkles of a shiny tile is often misread (P2372, 또2300, 5P604, $p66>):
# a short prefix that is not a digit, or a digit followed by P, still marks a CP. A number with no
# prefix at all (5579 for CP579) is left out: the same tile is read cleanly in another frame.
CP_TEXT = re.compile(r"^(?:[^\d가-힣()]{1,2}|[가-힣]|\d[pP])[pP]?(\d{2,5})[^\d가-힣()]?$")
SEARCH_COUNT = re.compile(r"^\D?\((\d{1,4})\)$")  # the result count under the 포켓몬 tab: Q(94)
NAME_EDGES = re.compile(r"^[^가-힣A-Za-z0-9]+|[^가-힣A-Za-z0-9]+$")
NAME_AND_NUMBER = re.compile(r"(.+?)\s*(\d{2,3})")
COLUMNS = 3
MIN_TILES = 3  # a detail screen has one CP; the list shows a grid
MIN_CP_HEIGHT = 0.035  # share of the width: a CP half hidden under the search bar reads short and wrong
NEARBY_FRAMES = 10  # a misread tile and its clean reading are a few frames apart in the same column
NAME_BELOW = 0.32  # how far below its CP (share of the frame width) a tile's name may sit
FLAGS = {"shiny": "이로치", "lucky": "반짝반짝", "shadow": "그림자", "background": "배경"}


def tiles(lines: list[dict], width: int | None) -> list[dict]:
    """The tiles of one frame: a CP line with the name line right below it in the same column.
    Tiles cut off at the top or bottom of the screen (no CP or no name) are left out."""
    width = width or max((line["box"][0] + line["box"][2] for line in lines), default=0)
    if not width:
        return []
    column = width / COLUMNS
    cps, others = [], []
    for line in lines:
        text = line["text"].strip()
        match = CP_TEXT.match(text.replace(" ", ""))
        (cps if match else others).append((line, int(match[1]) if match else None))
    found = []
    for line, cp in cps:
        x, y, w, h = line["box"]
        if h < MIN_CP_HEIGHT * width:  # the top row cut by the header: 186 reads 100, 1493 reads 70
            continue
        centre = x + w / 2
        # The A-Z scroll index on the right edge reads as one-letter lines: a name has two letters or more.
        below = [(other, other["box"][1] - y) for other, _ in others
                 if len(NAME_EDGES.sub("", other["text"].strip())) >= 2
                 and 0 < other["box"][1] - y <= NAME_BELOW * width
                 and abs(other["box"][0] + other["box"][2] / 2 - centre) <= column / 2]
        if not below:
            continue
        name_line = min(below, key=lambda item: item[1])[0]
        name = NAME_EDGES.sub("", name_line["text"].strip())
        if name:
            found.append({"cp": cp, "name": name, "column": int(centre // column)})
    return found if len(found) >= MIN_TILES else []


def read_frames(frames: list[dict]) -> list[dict]:
    """Every tile seen in the box list frames of a scan, once each, in the order first seen."""
    seen, result = set(), []
    for frame in frames:
        lines = frame.get("ocr") or []
        # Saved frames are 720 px wide (332 px in the earliest recordings); analysis.json keeps no width.
        right = max((line["box"][0] + line["box"][2] for line in lines), default=0)
        width = frame.get("width") or (720 if right > 340 else 332)
        for tile in tiles(lines, width):
            key = (tile["name"], tile["cp"])
            if key not in seen:
                seen.add(key)
                result.append({**tile, "frame": frame["frame"]})
    return result


def search_count(frames: list[dict]) -> int | None:
    """How many Pokémon the game's search found, from the header of the list (Q(94))."""
    counts = [int(m[1]) for frame in frames for line in frame.get("ocr") or []
              if (m := SEARCH_COUNT.match(line["text"].replace(" ", "")))]
    return max(set(counts), key=counts.count) if counts else None


def _species(name: str, names: set[str]) -> str | None:
    if name in names:
        return name
    close = difflib.get_close_matches(name, names, n=1, cutoff=0.8)
    return close[0] if close else None


def match(tile_list: list[dict], entries: list[dict], species_names: set[str]) -> list[dict]:
    """Each tile with the box entry it is (`status: match`) or why none was picked."""
    species_names = set(species_names) | {e["species"] for e in entries if e.get("species")}
    results = []
    for tile in tile_list:
        name, cp = tile["name"], tile["cp"]
        found, status, species, note, exact = None, None, None, None, False
        numbered = NAME_AND_NUMBER.fullmatch(name)
        if numbered and (species := _species(numbered[1], species_names)):
            code = f"{int(numbered[2]):02d}"
            same = [e for e in entries if e.get("species") == species and e.get("code") == code]
            if same:
                found = same[0]
                exact = numbered[1] == species and numbered[2] == code
                if found.get("cp") != cp:
                    note = f"박스 CP {found.get('cp')}"
        if found is None and status is None:
            species = species or _species(name, species_names)
            if species:
                pool = [e for e in entries if e.get("species") == species]
            else:
                pool = [e for e in entries if (e.get("nickname") or "").strip() == name]
            same_cp = [e for e in pool if e.get("cp") == cp]
            if len(same_cp) == 1:
                found = same_cp[0]
                exact = name in (found.get("species"), (found.get("nickname") or "").strip())
            elif len(same_cp) > 1:
                status = "ambiguous"
                note = "같은 종·CP가 " + ", ".join(e.get("code") or "번호 없음" for e in same_cp)
            elif pool:
                status = "cp_mismatch"
                note = "박스 CP " + ", ".join(str(e.get("cp")) for e in pool[:6])
            else:
                status = "not_in_box"
        result = {**tile, "species": (found or {}).get("species") or species, "status": status or "match",
                  "note": note}
        if found is not None:
            result["exact"] = exact and found.get("cp") == cp
            result.update({"pokemon_id": found["id"], "code": found.get("code"), "box_cp": found.get("cp"),
                           "flags": {flag: bool(found.get(flag)) for flag in FLAGS}})
        results.append(result)
    # One entry picked by several tiles: the same tile read twice with a letter or a CP digit wrong
    # (딱구리/딱그리, 포푸니/포푸). When exactly one reading has the right name and the box CP, the
    # others are that tile misread; otherwise none is certain.
    by_entry = {}
    for r in results:
        if r.get("pokemon_id"):
            by_entry.setdefault(r["pokemon_id"], []).append(r)
    for same in by_entry.values():
        if len(same) < 2:
            continue
        clean = [r for r in same if r["exact"]]
        for r in same:
            if len(clean) == 1 and r is not clean[0]:
                r["status"], r["note"] = "duplicate", f"{clean[0]['name']} 칸을 잘못 읽은 것"
            elif len(clean) != 1:
                r["status"], r["note"] = "ambiguous", "두 칸이 같은 개체를 가리킴"
    # A tile found nowhere (리지 799) is often a tile found elsewhere (리자몽05 799) read badly while
    # scrolling: the same column a few frames away, with the same CP or a CP one misread digit off.
    found = [r for r in results if r["status"] == "match" and r.get("frame") is not None]
    for r in results:
        if r["status"] not in ("not_in_box", "cp_mismatch") or r.get("frame") is None:
            continue
        twin = next((m for m in found if m.get("column") == r.get("column")
                     and abs(m["frame"] - r["frame"]) <= NEARBY_FRAMES
                     and (m["cp"] == r["cp"] or _one_digit_off(m["cp"], r["cp"])
                          and (m.get("species") == r.get("species") or _sparkle_digit(m["cp"], r["cp"])))), None)
        if twin:
            r["status"], r["note"] = "duplicate", f"{twin['name']} 칸을 잘못 읽은 것"
    return results


def _one_digit_off(a: int, b: int) -> bool:
    a, b = str(a), str(b)
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    return _sparkle_digit(int(a), int(b))


def _sparkle_digit(a: int, b: int) -> bool:
    """922 read as 8922: the sparkles beside the CP taken for one more digit in front."""
    a, b = sorted((str(a), str(b)), key=len)
    return len(b) == len(a) + 1 and b.endswith(a)
