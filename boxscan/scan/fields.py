"""Turn OCR lines into field candidates and group frames by individual.

Every value stays a candidate with its source frames. Nothing here is an approved box entry.
"""
import difflib
import re
from collections import Counter

from . import hangul

CP =re.compile(r"[cC][pP]\s*(\d{3,4})\b")
# Other readings of the CP line kept as candidates (spec 5.3): a fifth digit stuck on ("CP34921"), or
# the number alone when "CP" was read as a separate word ("3492" big and centred near the top).
CP_LONG = re.compile(r"[cC][pP]\s*(\d{4})\d\b")
CP_ALONE = re.compile(r"^(\d{3,4})$")
HP = re.compile(r"(\d{1,3})\s*/\s*(\d{1,3})\s*[Hh][Pp]")
# Appraisal caption: "이 마기라스(을)를 잡은 날과 장소는 ..." names the species, not the nickname.
# The appraisal caption names the species: "이 개구마르(을)를 잡은 날과 장소는 …" for a catch, and
# "이 개구마르(은)는 2026-11-01에 … 근처" for one from an egg, research or a trade (2026-12-01 recording).
SPECIES = re.compile(r"이\s+(\S.*?)\s*\((?:(?:을|를)\)(?:를|을)?\s*잡은|(?:은|는)\)(?:는|은)?\s*\d{4}\s*[-•.]\s*\d)")
APPRAISAL_LABELS = {"공격", "방어", "방에", "HP", "Hp"}
# "반짝반짝 포켓몬" under the name marks a lucky Pokémon; OCR sometimes garbles the last word.
LUCKY = re.compile(r"반짝반짝\s*포")
# Shadow Pokémon have a "정화" (purify) button on the detail screen. Not yet checked against a
# real shadow recording, so it only prefills the checkbox.
PURIFY_BUTTON = re.compile(r"^정화$")
# Detail screen labels under the type row, and the special background note on the moves screen.
DYNAMAX = re.compile(r"^다이맥스$")
GIGANTAMAX = re.compile(r"^거다이맥")
BACKGROUND = re.compile(r"배경은")
MEGA_TIMER = re.compile(r"남은\s*시간")
# The "메가진화" button below the 강화 row: shown only while the Pokémon is not Mega Evolved. A
# "남은 시간" timer is also shown then (2026-11-30 recording: 한카리아스 with the button and 남은 시간
# 19:01), so the button rules the timer out. A user tag with the same text sits above the type row.
MEGA_BUTTON = re.compile(r"^메가\s*진화$")
POWER_UP_BUTTON = re.compile(r"^강화$")
# Management code the user typed into the in-game nickname (spec 6.3): the species name with a
# two- or three-digit number at the end ("망나뇽01", "망나뇽 001"). The number counts within the
# species, so the species read on screen picks the entry. The earlier "PK2" form is still read.
# Only an exact reading counts; OCR guesses ("망나뇽O1") are not repaired.
CODE = re.compile(r"(?<![A-Za-z0-9])[Pp][Kk]\s?(\d{1,4})(?!\d)")
NICKNAME_CODE = re.compile(r"(?<![0-9])(\d{2,3})$")
# 맥스기술: names start with 다이 or 거다이; the row above shows "레벨 N" or LOCKED per move. The header
# alone on its line (OCR also gave "맥스기숙", "닉스기술"); Eternatus's move text has "맥스기술" mid-sentence.
MAX_HEADER = re.compile(r"^[^가-힣]{0,2}[맥닉]스기[술숙][^가-힣]{0,2}$")
# The section always has three columns in the same order: the attack (its name differs by Pokémon),
# then 다이월 (Max Guard) and 다이리커버리 (Max Spirit). The header is centred over the middle one.
MAX_FIXED = {2: "다이월", 3: "다이리커버리"}
MAX_SPACING = 0.265  # column distance as a share of the screen width (332 and 720 px recordings)
# Crowned Zacian and Zamazenta use their own Max Attack, 거수참 and 거수탄 in the Korean client (game
# master max_behemoth_blade / max_behemoth_bash), whose names do not start with 다이. Eternatus's
# 다이맥스포 (max_dynamax_cannon) does.
MAX_MOVE = re.compile(r"^(?:(?:거다이|다이)[가-힣]{1,8}|거수[참탄])$")
MAX_LEVEL = re.compile(r"레벨\s*(\d)")
# A move at the top level shows "MAX!" instead of 레벨 3 (OCR also gave "MAXE").
MAX_TOP = re.compile(r"^MAX", re.IGNORECASE)
MAX_TOP_LEVEL = 3
# Move rows: a Korean name on the left and its power on the same row at the right, such as
# "지진 … 140+28". The second number is a bonus: "기술 날씨 보너스" or "메가진화 보너스" on the
# line below says which. Rows that also show a cost with a comma ("해방 … 100,000") or that are
# buttons are not moves.
POWER = re.compile(r"^(\d{1,3})(?:\s*\+\s*(\d{1,3}))?$")
NAME_EDGES = re.compile(r"^[^가-힣]+|[^가-힣]+$")
MOVE_NAME = re.compile(r"^(?:10)?[가-힣]{2,12}$")  # 10만볼트 and 10만마력 are the only names with digits
COST = re.compile(r"\d{1,3}(?:,\d{3})+")
# Button labels on a move-like row (a label, then a cost on the right). 진화 is the evolve button with
# its candy cost ("진화 ● 50"), read as a move on 2026-11-29 recordings.
BUTTONS = {"해방", "해빙", "해벙", "애방", "해바", "해밤", "강화", "강차", "감화", "교환", "교한", "교체", "합체", "진화",
           "사용한다", "사용하다"}
# The 필드 효과 panel under the moves (메가뮤츠의 "미래예지+"): a "사용한다" button with its mega energy and
# candy cost, "사용한다  ● 75  ● 5". The candy count at the right looked like a move's power (2026-12-03
# Windows OCR read it as a move "사용한다" with power 5). A number in the middle of the row is a cost:
# move rows show only the power at the right.
MIDDLE_COST = re.compile(r"^[^가-힣]{0,3}\d{1,3}$")
# The 강화 button row: the next power-up's stardust on the left and candy (or XL) on the right,
# "강화  ₩ 4,000  • 3". OCR often turns the icons into ₩ or •.
POWER_UP_BUTTON = re.compile(r"^(?:강화|강차|감화)$")
NUMBER = re.compile(r"\d[\d,]*")
# "체육관 배틀 & 레이드배틀" tab header, also when OCR garbles it.
MOVE_HEADER = re.compile(r"체육관|채육관|제육|레이드|레미드")
# The phone's status bar: the clock at the left and the battery percentage at the right, such as
# "16:3츜결 … 79" (2026-12-08, Windows OCR: the icons after the clock read as Hangul and the battery
# as the power, so 해무기 got a charged attack "츜결" with power 79). No move row is that high: the
# band is a share of the width so that it holds for 332 and 720 px wide frames.
STATUS_BAR = 0.1


def parse_moves(lines: list[dict], width: int | None, name_only: bool = False) -> list[dict]:
    """Return move rows top to bottom with role fast, charged or unknown (header not visible).

    With `name_only`, return instead the rows whose name was read but no power at the right (Windows
    OCR often misses the small power digits, 2026-12-08: 카운터, 물기, 미러코트). They are kept apart:
    only a name the species can learn exactly is used, and only when no row with a power gave that
    slot (fields._moves, analysis.apply_reference). They need the tab header above, so the role is
    known, and are never taken below the 맥스기술 header."""
    if not lines:
        return []
    width = width or max(line["box"][0] + line["box"][2] for line in lines)

    def centre(line):
        return line["box"][1] + line["box"][3] / 2

    headers = [centre(line) for line in lines if MOVE_HEADER.search(line["text"])]
    max_header = min((centre(line) for line in lines if MAX_HEADER.match(line["text"].strip())), default=None)
    rows = []
    for line in lines:
        x, _, w, h = line["box"]
        name = NAME_EDGES.sub("", line["text"].strip())
        # Windows OCR sometimes puts spaces between the letters of a name, "0 오버 히 트 -" for
        # 오버히트 (2026-12-08, 레시라무 and 샹델라: the charged attack was never read). Such a name is
        # taken only with a power at the right, so that captions such as "레이드에서 잡음" stay out.
        spaced = not MOVE_NAME.match(name) and bool(MOVE_NAME.match(compact := re.sub(r"\s+", "", name)))
        if spaced:
            name = compact
        if name.startswith("만") and re.search(r"(?<!\d)1[0O]\s*" + re.escape(name), line["text"]):
            name = "10" + name  # "• 10만볼트": the digits are part of the name, not an icon
        if x > 0.3 * width or not MOVE_NAME.match(name) or name in BUTTONS or centre(line) < STATUS_BAR * width:
            continue
        same_row = [other for other in lines if other is not line
                    and abs(centre(other) - centre(line)) <= max(8, h * 0.6)]
        if any(COST.search(other["text"]) for other in same_row):
            continue
        if any(0.3 * width < other["box"][0] and other["box"][0] + other["box"][2] < 0.7 * width
               and MIDDLE_COST.match(other["text"].strip()) for other in same_row):
            continue
        powers = [match for other in same_row
                  if other["box"][0] > 0.7 * width and (match := POWER.match(other["text"].strip()))]
        if not powers and spaced:
            continue
        if not powers and not any(other["box"][0] > 0.7 * width for other in same_row):
            plus = bool(re.search(r"[가-힣]\s*\+", line["text"]))
            if not plus and not MAX_MOVE.match(name) and (max_header is None or centre(line) < max_header):
                rows.append({"name": name, "power": None, "mega_plus": False, "boost": None, "boost_kind": None,
                             "y": centre(line), "height": h, "name_only": True})
            continue
        if len(powers) != 1:
            continue
        boost_kind = None
        if powers[0][2]:
            below = [other["text"] for other in lines
                     if 0 < centre(other) - centre(line) <= max(30, h * 2.2)]
            boost_kind = ("mega" if any("메가" in text for text in below)
                          else "weather" if any("날씨" in text for text in below) else None)
        # "마지막일침+" with "메가진화 보너스" below: an additional charged attack that only a mega
        # evolved Pokémon has. It is not one of the regular move slots.
        plus = bool(re.search(r"[가-힣]\s*\+", line["text"])) or boost_kind == "mega"
        rows.append({"name": name, "power": int(powers[0][1]), "mega_plus": plus,
                     "boost": int(powers[0][2]) if powers[0][2] else None, "boost_kind": boost_kind,
                     "y": centre(line), "height": h, "name_only": False})
    rows.sort(key=lambda row: row["y"])
    powered = [row for row in rows if not row["name_only"]]
    wanted = [row for row in rows if row["name_only"]] if name_only else powered
    # Other text can contain the header's words ("슈퍼 메가 레이드에서 잡은 …" above the moves), so the
    # tab header is the lowest such line that still has move rows below it.
    header = max((y for y in headers if wanted and y < wanted[-1]["y"]), default=None)
    if header is None and name_only:
        return []
    # A name-only row is the fast move only when nothing read, with or without a power, is above it.
    first = min((row["y"] for row in (rows if name_only else powered) if header is None or row["y"] > header),
                default=None)
    result = []
    for row in wanted:
        if header is not None and row["y"] <= header:
            continue
        # The fast move sits right under the tab header; a first row further down means the
        # fast move was not read in this frame.
        if row.pop("mega_plus"):
            row["role"] = "mega_plus"
        elif header is None:
            row["role"] = "unknown"
        elif row["y"] == first and row["y"] - header <= 3 * row["height"]:
            row["role"] = "fast"
        else:
            row["role"] = "charged"
        del row["y"], row["height"], row["name_only"]
        result.append(row)
    return result


def parse_power_up(lines: list[dict]) -> dict | None:
    """Stardust and candy of the next power-up, read on the 강화 button's row."""
    def centre(line):
        return line["box"][1] + line["box"][3] / 2

    for button in lines:
        if not POWER_UP_BUTTON.match(button["text"].strip()):
            continue
        x, _, w, h = button["box"]
        numbers = []
        for other in sorted(lines, key=lambda line: line["box"][0]):
            if other is button or other["box"][0] <= x + w or abs(centre(other) - centre(button)) > max(10, h * 0.8):
                continue
            found = NUMBER.findall(other["text"])
            if found and (value := found[-1].replace(",", "")).isdigit():
                numbers.append(int(value))
        if numbers and numbers[0] >= 90:  # the smallest cost is 200 stardust (90 lucky and purified)
            return {"stardust": numbers[0], "candy": numbers[1] if len(numbers) > 1 else None}
    return None


def parse_max_moves(lines: list[dict], width: int | None = None) -> list[dict]:
    """맥스기술 by column (slot 1 attack, 2 다이월, 3 다이리커버리) with the 레벨 N / LOCKED status shown
    above each. The column comes from the position, so a garbled or unread name in columns 2 and 3
    still counts when its status was read, and a garbled name there is replaced by the fixed one."""
    header = next((line for line in lines if MAX_HEADER.match(line["text"].strip())), None)
    if header is None:
        return []
    hx, top, hw, _ = header["box"]
    centre = hx + hw / 2
    spacing = width * MAX_SPACING if width else hw * 1.85

    def slot(line):
        if line["box"][1] <= top or line["box"][1] - top > spacing * 1.6:
            return None
        offset = (line["box"][0] + line["box"][2] / 2 - centre) / spacing
        column = round(offset) + 2
        return column if column in (1, 2, 3) and abs(offset - (column - 2)) < 0.45 else None

    found: dict[int, dict] = {}
    for line in lines:
        text = line["text"].strip()
        column = slot(line)
        if column is None:
            continue
        name = NAME_EDGES.sub("", text)
        if MAX_LEVEL.search(text) or "LOCK" in text.upper() or MAX_TOP.match(text):
            level = MAX_LEVEL.search(text)
            level = int(level[1]) if level else MAX_TOP_LEVEL if MAX_TOP.match(text) else None
            move = found.setdefault(column, {"slot": column, "name": None, "level": None, "locked": False})
            move["level"] = move["level"] or level
            move["locked"] = move["locked"] or (not level and "LOCK" in text.upper())
        elif (MAX_MOVE.match(name) and not GIGANTAMAX.match(text) and name != "다이맥스") or \
                (column in MAX_FIXED and name.startswith("다이") and len(name) >= 3):
            move = found.setdefault(column, {"slot": column, "name": None, "level": None, "locked": False})
            move["name"] = MAX_FIXED.get(column, name)
    for move in found.values():
        if move["level"] is not None:
            move["locked"] = False
        if move["name"] is None:
            move["name"] = MAX_FIXED.get(move["slot"])
    return [found[column] for column in sorted(found) if found[column]["name"]]


def parse_nickname(lines: list[dict]) -> str | None:
    """The name line on the detail screen: centred right above the HP line, skipping the
    "반짝반짝 포켓몬" label. It shows the nickname when one is set, otherwise the species."""
    hp = next((line for line in lines if HP.search(line["text"])), None)
    if hp is None:
        return None
    x, top, w, h = hp["box"]
    centre = x + w / 2

    def fits(line):
        lx, ly, lw, lh = line["box"]
        gap = top - (ly + lh)
        return (line is not hp and -2 <= gap <= 8 * max(h, 1) and abs(lx + lw / 2 - centre) <= max(40, lw / 2)
                and not LUCKY.search(line["text"]) and re.search(r"[가-힣A-Za-z]", line["text"]))

    candidates = [line for line in lines if fits(line)]
    if not candidates:
        return None
    return max(candidates, key=lambda line: line["box"][1])["text"].strip() or None


def parse_code(texts: list[str], nickname: str | None = None) -> str | None:
    codes = {int(match[1]) for text in texts for match in CODE.finditer(text) if int(match[1])}
    if not codes and nickname:
        codes = {number for number in [nickname_code(nickname)] if number}
    return f"{codes.pop():02d}" if len(codes) == 1 else None


def nickname_code(nickname: str, species: str | None = None) -> int | None:
    """The number at the end of a nickname. With the species known, only what follows its name counts,
    so a name that ends in a digit (폴리곤2) is not mistaken for a number."""
    text = re.sub(r"^[^가-힣A-Za-z0-9]*R?(?=[가-힣])", "", nickname.strip())  # icon read as "R" or a symbol
    if species:
        # The nickname may be misread by a letter where the species was read right or corrected
        # (샹델라01 read as 상델라01, 2026-12-03 Windows OCR).
        head = text[:len(species)]
        if head != species and hangul.similarity(head, species) < hangul.NAME_SIMILARITY:
            return None
        text = text[len(species):]
        match = re.fullmatch(r"\s*(\d{2,3})", text)
    else:
        match = NICKNAME_CODE.search(text)
    return int(match[1]) if match and int(match[1]) > 0 else None


# Resources on the detail screen: a number above its label ("20" over "그란돈의 사탕"). OCR often reads
# 사탕 as 사팅/사당/사항 and puts an icon character in front of the number.
CANDY_LABEL = re.compile(r"^([가-힣]{1,8}?)\s*의\s*사[탕팅당항]\s*(XL)?$")
ENERGY_LABEL = re.compile(r"^([가-힣]{1,8}?)\s*(메가|원시)\s*에너지$")
STARDUST_LABEL = re.compile(r"^[별벌빌변]의\s*모[래레게계]$")
AMOUNT = re.compile(r"^[^0-9]{0,2}\s*(\d{1,3}(?:,\d{3})*|\d+)$")


def _amount_above(label: dict, lines: list[dict]) -> int | None:
    lx, ly, lw, lh = label["box"]
    centre = lx + lw / 2
    best = None
    for line in lines:
        x, y, w, h = line["box"]
        gap = ly - (y + h)
        match = AMOUNT.match(line["text"].strip())
        if match and -2 <= gap <= 3 * max(lh, 1) and abs(x + w / 2 - centre) <= max(lw, 60):
            if best is None or gap < best[0]:
                best = (gap, int(match[1].replace(",", "")))
    return best[1] if best else None


def parse_resources(lines: list[dict]) -> dict:
    """Candy, candy XL and mega/primal energy of the family, and the account's stardust."""
    found: dict = {}
    for line in lines:
        text = line["text"].strip()
        if match := CANDY_LABEL.match(text):
            amount = _amount_above(line, lines)
            if amount is not None:
                found.setdefault("family", match[1])
                found["xl" if match[2] else "candy"] = amount
        elif match := ENERGY_LABEL.match(text):
            amount = _amount_above(line, lines)
            if amount is not None:
                found.setdefault("family", match[1])
                found["energy"], found["energy_kind"] = amount, match[2]
        elif STARDUST_LABEL.match(text):
            amount = _amount_above(line, lines)
            if amount is not None:
                found["stardust"] = amount
    return found


def _cp_candidates(lines: list[dict], width: int | None) -> list[int]:
    if not lines:
        return []
    width = width or max(line["box"][0] + line["box"][2] for line in lines)
    found = []
    for line in lines:
        text = line["text"].strip()
        x, y, w, h = line["box"]
        if match := CP.search(text) or CP_LONG.search(text):
            found.append(int(match[1]))
        elif ((match := CP_ALONE.match(text)) and y + h / 2 < 0.3 * width and h >= 0.05 * width
              and 0.3 * width < x + w / 2 < 0.7 * width):
            found.append(int(match[1]))
    return sorted(set(found))


# The type label on the detail screen, in the middle of the weight / height row ("드래곤 / 얼음").
TYPE_NAMES = {"노말": "NORMAL", "불꽃": "FIRE", "물": "WATER", "풀": "GRASS", "전기": "ELECTRIC", "얼음": "ICE",
              "격투": "FIGHTING", "독": "POISON", "땅": "GROUND", "비행": "FLYING", "에스퍼": "PSYCHIC", "벌레": "BUG",
              "바위": "ROCK", "고스트": "GHOST", "드래곤": "DRAGON", "악": "DARK", "강철": "STEEL", "페어리": "FAIRY"}
WEIGHT = re.compile(r"\d\s*kg")


def _type_name(token: str) -> str | None:
    token = re.sub(r"[^가-힣]", "", token)
    if token in TYPE_NAMES:
        return TYPE_NAMES[token]
    if len(token) < 2:  # one-letter types (물, 풀, 독, 땅, 악) only when read exactly
        return None
    close = difflib.get_close_matches(token, [n for n in TYPE_NAMES if len(n) >= 2], n=2, cutoff=0.5)
    return TYPE_NAMES[close[0]] if len(close) == 1 else None


def parse_types(lines: list[dict], width: int | None) -> list[str] | None:
    """The Pokémon's types from the label between weight and height, in game data names
    (["DRAGON", "ICE"]). None unless every part of the label is a type name."""
    if not lines:
        return None
    width = width or max(line["box"][0] + line["box"][2] for line in lines)
    weight = next((line for line in lines if WEIGHT.search(line["text"])), None)
    if weight is None:
        return None
    _, top, _, h = weight["box"]
    for line in lines:
        x, y, w, _ = line["box"]
        if 0 < y - top <= 2.5 * max(h, 1) and 0.33 * width <= x + w / 2 <= 0.67 * width:
            parts = [_type_name(part) for part in line["text"].split("/")]
            if 1 <= len(parts) <= 2 and all(parts) and len(set(parts)) == len(parts):
                return parts
    return None


def parse_frame(lines: list[dict], width: int | None = None) -> dict:
    texts = [line["text"].strip() for line in lines]
    found: dict = {"screen": "UNKNOWN"}
    if moves := parse_moves(lines, width):
        found["moves"] = moves
    if names := parse_moves(lines, width, name_only=True):
        found["move_names"] = names
    if max_moves := parse_max_moves(lines, width):
        found["max_moves"] = max_moves
    nickname = parse_nickname(lines)
    if nickname:
        found["nickname"] = nickname
    if code := parse_code(texts, nickname):
        found["code"] = code
    if candidates := _cp_candidates(lines, width):
        found["cp_candidates"] = candidates
    if resources := parse_resources(lines):
        found["resources"] = resources
    if power_up := parse_power_up(lines):
        found["power_up"] = power_up
    if types := parse_types(lines, width):
        found["types"] = types
    for text in texts:
        if "cp" not in found and (match := CP.search(text)):
            found["cp"] = int(match[1])
        if "hp" not in found and (match := HP.search(text)):
            current, maximum = int(match[1]), int(match[2])
            if 0 < current <= maximum:
                found["hp"] = {"current": current, "max": maximum}
        if "species" not in found and (match := SPECIES.search(text)):
            found["species"] = match[1]
        if LUCKY.search(text):
            found["lucky"] = True
        if PURIFY_BUTTON.match(text):
            found["purify_button"] = True
        if GIGANTAMAX.match(text):
            found["max_state"] = "gigantamax"
        elif DYNAMAX.match(text) and found.get("max_state") != "gigantamax":
            found["max_state"] = "dynamax"
        if BACKGROUND.search(text):
            found["background"] = True
        if MEGA_TIMER.search(text):
            found["mega_timer"] = True
    power_up_row = next((line["box"][1] for line in lines if POWER_UP_BUTTON.match(line["text"].strip())), None)
    if power_up_row is not None and any(MEGA_BUTTON.match(line["text"].strip()) and line["box"][1] > power_up_row
                                        for line in lines):
        found["mega_button"] = True
    labels = APPRAISAL_LABELS.intersection(texts)
    if "공격" in labels and len(labels) >= 2 or "species" in found:
        found["screen"] = "APPRAISAL"
    elif "cp" in found or "hp" in found:
        found["screen"] = "DETAIL"
    elif "moves" in found:
        found["screen"] = "DETAIL_MOVES"
    return found


def vote(values: list) -> dict | None:
    if not values:
        return None
    (value, count), = Counter(values).most_common(1)
    return {"value": value, "votes": count, "observations": len(values)}


def group_frames(frames: list[dict]) -> list[dict]:
    """Split a time-ordered frame list where a confident value changes.

    A new group starts when a frame shows a CP, max HP, species or normal attack that conflicts
    with the group so far and the next frame with such a value conflicts too. A single unmatched
    reading (for example a cropped CP) stays in the group. Users must confirm the boundaries.

    The normal attack matters when the user swipes to the next Pokémon while scrolled down: its
    moves show first, before its CP is on screen, and must not join the previous Pokémon.
    """
    groups: list[list[dict]] = []
    for index, frame in enumerate(frames):
        current = groups[-1] if groups else None
        if current is None:
            groups.append([frame])
        elif _conflicts(current, frame) and _confirmed(current, frames[index + 1:]):
            groups.append([frame])
        else:
            current.append(frame)
    return [_summarize(group) for group in groups]


def _confirmed(group: list[dict], following: list[dict]) -> bool:
    """Whether the next frame with a value also conflicts with the group.

    A frame that shows only moves (the screen scrolled down) settles nothing when its normal attack
    neither conflicts with nor matches the group's: with one Pokémon every 5 seconds the group often
    has a single moves reading, too few to conflict. Such a frame is skipped and the next frame
    decides (2026-11-29 recordings: the new Pokémon's first detail frame and its moves joined the
    previous one, so their moves were missing or crossed over).
    """
    for frame in following:
        if any(_value(frame, key) is not None for key in ("cp", "max_hp", "species", "code")):
            return _conflicts(group, frame)
        fast = _value(frame, "fast")
        if fast is None:
            continue
        if _conflicts(group, frame):
            return True
        seen = vote([v for f in group if (v := _value(f, "fast")) is not None])
        if seen and seen["value"] == fast:
            return False
    return False


def _cropped_cp(a: int, b: int) -> bool:
    """One CP is the other with its last digit cut off (2787 read as 278): the sprite or a sparkle
    covered the end of the number for a while (2026-11-30 capture: 한카리아스 split into 9)."""
    short, long = sorted((str(a), str(b)), key=len)
    return len(long) == len(short) + 1 and long.startswith(short)


def _cp_vote(values: list[int]) -> dict | None:
    """The CP vote, leaving out readings that are another reading with its last digit cut off."""
    whole = [v for v in values if not any(_cropped_cp(v, other) and len(str(other)) > len(str(v)) for other in values)]
    return vote(whole or values)


def _same_move_name(a: str, b: str) -> bool:
    """One normal attack read twice: a letter or so misread ("아다리걸기" for 안다리걸기). The shadow
    근육몬's last frame joined the next 글레이시아 and made it shadow (2026-12-01 capture). Different
    moves still split Pokémon with the same CP and HP (several 근육몬 CP1133 in the same capture)."""
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def _conflicts(group: list[dict], frame: dict) -> bool:
    for key in ("cp", "max_hp", "fast"):
        value = _value(frame, key)
        seen = vote([v for f in group if (v := _value(f, key)) is not None])
        if value is not None and seen and seen["votes"] >= 2 and value != seen["value"]:
            if key == "cp" and _cropped_cp(value, seen["value"]):
                continue
            if key == "fast" and _same_move_name(value, seen["value"]):
                continue
            return True
    for key in ("species", "code"):  # a different management code is a different individual
        value = frame.get(key)
        seen = {f[key] for f in group if key in f}
        if value and seen and value not in seen:
            return True
    return False


def _value(frame: dict, key: str):
    if key == "max_hp":
        return frame.get("hp", {}).get("max")
    if key == "fast":
        return next((move["name"] for move in frame.get("moves", []) if move.get("role") == "fast"), None)
    return frame.get(key)


def _summarize(group: list[dict]) -> dict:
    return {
        "frames": [frame["frame"] for frame in group],
        "start_seconds": group[0]["seconds"],
        "end_seconds": group[-1]["seconds"] + group[-1].get("duration", 1),
        "cp": _cp_vote([f["cp"] for f in group if "cp" in f]),
        "cp_candidates": [value for value, _ in Counter(
            c for f in group for c in f.get("cp_candidates", [f["cp"]] if "cp" in f else [])).most_common()],
        "max_hp": vote([f["hp"]["max"] for f in group if "hp" in f]),
        "species": vote([f["species"] for f in group if "species" in f]),
        "lucky": _lucky(group),
        "purify_button": _seen(group, "purify_button"),
        "moves": _moves(group),
        "max_state": _max_state(group),
        "max_moves": _max_moves(group),
        "background": _seen(group, "background"),
        "mega_timer": _seen(group, "mega_timer"),
        "mega_button": _seen(group, "mega_button"),
        "code": vote([f["code"] for f in group if "code" in f]),
        "resources": _resources(group),
        "power_up": _power_up(group),
        "types": vote(["/".join(f["types"]) for f in group if f.get("types")]),
        "nickname": vote([f["nickname"] for f in group if "nickname" in f]),
    }


XL_HIDDEN_MIN_FRAMES = 2


def _power_up(group: list[dict]) -> dict | None:
    """The most often read power-up stardust and candy across the group's frames."""
    dust = vote([f["power_up"]["stardust"] for f in group if f.get("power_up")])
    if dust is None:
        return None
    candy = vote([f["power_up"]["candy"] for f in group if f.get("power_up") and f["power_up"].get("candy") is not None])
    return {"stardust": dust["value"], "candy": candy["value"] if candy else None,
            "votes": dust["votes"], "observations": dust["observations"]}


def _resources(group: list[dict]) -> dict | None:
    """The most often read candy, XL, energy and stardust across the group's frames."""
    found = {}
    for key in ("family", "candy", "xl", "energy", "energy_kind", "stardust"):
        values = [f["resources"][key] for f in group if key in f.get("resources", {})]
        if values:
            found[key] = vote(values)["value"]
    # The game hides the 사탕XL count when it is 0. When the candy row was read on several frames and
    # XL never was, record 0 so a saved count from before is not kept; one frame is too little to say.
    candy_frames = sum(1 for f in group if "candy" in f.get("resources", {}))
    if "xl" not in found and candy_frames >= XL_HIDDEN_MIN_FRAMES:
        found["xl"], found["xl_hidden"] = 0, True
    return found or None


def _seen(group: list[dict], key: str) -> dict:
    """A screen label: True once seen; otherwise unknown (absence is not proof)."""
    votes = sum(1 for frame in group if frame.get(key))
    return {"value": True if votes else None, "votes": votes}


def _max_state(group: list[dict]) -> dict:
    """다이맥스 / 거다이맥스 from the screen label, or from the 맥스기술 panel, which the game shows only
    for those: crowned 자시안·자마젠타 and 무한다이노 look like their usual selves and the label is easy
    to miss (2026-12-03). A G-Max move (거다이…) makes it 거다이맥스."""
    states = [frame["max_state"] for frame in group if frame.get("max_state")]
    moves = _max_moves(group)
    gmax_move = any((move["name"] or "").startswith("거다이") for move in moves)
    value = "gigantamax" if "gigantamax" in states or gmax_move else "dynamax" if states or moves else None
    found = {"value": value, "votes": len(states)}
    if value and not states:
        found["from_max_moves"] = True
    return found


def _max_slot(move: dict) -> int:
    """The column of a move read before columns were kept: 다이월 and 다이리커버리 by their (garbled) name."""
    if move.get("slot") in (1, 2, 3):
        return move["slot"]
    name = move.get("name") or ""
    if name.startswith("다이리") or name.startswith("다이커"):
        return 3
    if len(name) == 3 and name.startswith("다이") and name[2] in "월윌웍웜왈월" and name != "다이웜":
        return 2
    return 1


def _max_moves(group: list[dict]) -> list[dict]:
    """Merge 맥스기술 across frames by column. Columns 2 and 3 have fixed names; the attack's name is
    the one read most often (a longer reading wins a tie, as names are often cut short). A level read
    in any frame wins; otherwise LOCKED read in any frame counts, since a frame that missed the small
    LOCKED label says nothing."""
    columns: dict[int, dict] = {}
    for frame in group:
        for move in frame.get("max_moves", []):
            column = _max_slot(move)
            entry = columns.setdefault(column, {"names": Counter(), "levels": Counter(), "locked": False})
            entry["names"][MAX_FIXED.get(column, move.get("name"))] += 1
            if move.get("level") is not None:
                entry["levels"][move["level"]] += 1
            entry["locked"] = entry["locked"] or bool(move.get("locked"))
    moves = []
    for column in sorted(columns):
        entry = columns[column]
        names = [(count, len(name or ""), name) for name, count in entry["names"].items() if name]
        if not names:
            continue
        level = entry["levels"].most_common(1)[0][0] if entry["levels"] else None
        moves.append({"name": max(names)[2], "level": level, "locked": level is None and entry["locked"]})
    return moves


def _lucky(group: list[dict]) -> dict:
    """True when the label is seen; False only when enough detail frames lack it."""
    detail = sum(1 for frame in group if frame.get("screen") == "DETAIL" or frame.get("lucky"))
    votes = sum(1 for frame in group if frame.get("lucky"))
    if votes >= 2 or (votes == 1 and detail <= 2):
        value = True
    elif votes == 0 and detail >= 3:
        value = False
    else:
        value = None
    return {"value": value, "votes": votes, "observations": detail}


def _charged_counts(group: list[dict], key: str, fast_name: str | None) -> tuple[list, set]:
    """Charged names by the number of frames that read them, and those read with another one."""
    counts = Counter()
    together = set()  # charged names seen in the same frame as another charged name
    for frame in group:
        names = {row["name"] for row in frame.get(key, [])
                 if row["role"] == "charged" or row["role"] == "unknown" and row["name"] != fast_name}
        names.discard(fast_name)
        counts.update(names)
        if len(names) == 2:
            together.update(names)
    return counts.most_common(), together


def _moves(group: list[dict]) -> dict:
    """Vote the fast move and up to two charged moves over the group's move rows.

    Rows read without a power (parse_moves name_only) are listed apart under "name_only", by votes,
    for a slot the rows with a power left empty; analysis takes from them only a name the species
    can learn exactly (apply_reference)."""
    rows = [row for frame in group for row in frame.get("moves", [])]
    fast = vote([row["name"] for row in rows if row["role"] == "fast"])
    fast_name = fast["value"] if fast else None
    frames_with_moves = sum(1 for frame in group if frame.get("moves"))
    ranked, together = _charged_counts(group, "moves", fast_name)
    top = ranked[0][1] if ranked else 0
    # The second charged move sits lower and is often scrolled out, so it may be read only once.
    # Keep it when it was frequent enough or appeared on screen together with the first.
    charged = [
        {"value": name, "votes": count, "observations": frames_with_moves}
        for name, count in ranked if count * 2 >= top or name in together
    ][:2]
    name_only = {}
    if not fast or not charged:
        names = [row for frame in group for row in frame.get("move_names", [])]
        seen = sum(1 for frame in group if frame.get("moves") or frame.get("move_names"))
        if not fast:
            name_only["fast"] = [{"value": name, "votes": count, "observations": seen} for name, count
                                 in Counter(row["name"] for row in names if row["role"] == "fast").most_common()]
        if not charged:
            ranked_names, together_names = _charged_counts(group, "move_names", fast_name)
            name_only["charged"] = [{"value": name, "votes": count, "observations": seen,
                                     "together": name in together_names} for name, count in ranked_names]
        name_only = {slot: options for slot, options in name_only.items() if options}

    def power(name):
        found = [row for row in rows if row["name"] == name]
        # The lowest row of the detail screen runs under the round menu button at the bottom right,
        # which hides the first digits of the power: 오버히트 160 read as "0" in three frames and as
        # 160 on the moves screen once (2026-12-08, 레시라무). A power that is only the last digits of
        # another reading of the same move counts for that longer reading.
        counts = Counter(row["power"] for row in found if row["power"] is not None)

        def whole(value):
            longer = [other for other in counts if other != value and str(other).endswith(str(value))]
            return max(longer, key=lambda other: (counts[other], other)) if value is not None and longer else value

        return vote([(whole(row["power"]), row["boost"], row["boost_kind"]) for row in found])["value"]

    mega_plus = vote([row["name"] for row in rows if row["role"] == "mega_plus"])
    for item in ([fast] if fast else []) + charged + ([mega_plus] if mega_plus else []):
        item["power"], item["boost"], item["boost_kind"] = power(item["value"])
    return {"fast": fast, "charged": charged, "mega_plus": mega_plus, "source": "ocr",
            **({"name_only": name_only} if name_only else {})}


def needs_moves(individual: dict) -> bool:
    moves = individual.get("moves") or {}
    return not moves.get("fast") or not moves.get("charged")


def fill_moves(individual: dict, group: list[dict], extra: list[dict]) -> list[str]:
    """Fill a missing normal attack or charged attacks from frames read densely from the video over
    the individual's own stretch (the moves screen is often on for about a second, between two of the
    one-per-second frames). Only empty slots are filled. A dense frame that shows another Pokémon
    (a conflicting CP, max HP, management code, species or a confidently different normal attack) is
    dropped. Returns the filled slots; the individual records what was read."""
    kept = [frame for frame in extra if not _conflicts(group, frame)]
    with_moves = [frame for frame in kept if frame.get("moves") or frame.get("move_names")]
    filled = []
    if with_moves:
        found = _moves(group + with_moves)
        moves = individual.setdefault("moves", {})
        if found.get("name_only"):  # the one-second and the dense frames together
            moves["name_only"] = found["name_only"]
        if not moves.get("fast") and found["fast"]:
            moves["fast"] = {**found["fast"], "source": "dense"}
            filled.append("fast")
        if len(moves.get("charged") or []) < len(found["charged"]):
            moves["charged"] = [{**move, "source": "dense"} for move in found["charged"]]
            filled.append("charged")
        if not moves.get("mega_plus") and found["mega_plus"]:
            moves["mega_plus"] = {**found["mega_plus"], "source": "dense"}
            filled.append("mega_plus")
    individual["moves_recovery"] = {"frames": len(extra), "dropped": len(extra) - len(kept),
                                    "with_moves": len(with_moves), "filled": filled}
    return filled
