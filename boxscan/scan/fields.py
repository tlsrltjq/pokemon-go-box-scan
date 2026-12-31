"""Turn OCR lines into field candidates (one frame at a time). Grouping frames by individual is in
grouping.py (split off 2026-12-10, review checklist 3-1 (다)).

Every value stays a candidate with its source frames. Nothing here is an approved box entry.
"""
import difflib
import re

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
# The blank after 이 is sometimes lost ("이개구마르(을)를": 10 of 1,217 pictures with the Android app's recognizer).
SPECIES = re.compile(r"(?:이\s+|^이)(\S.*?)\s*\((?:(?:을|를)\)(?:를|을)?\s*잡은|(?:은|는)\)(?:는|은)?\s*\d{4}\s*[-•.]\s*\d)")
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
# "메가진화로 포켓몬의 사탕, CP 증가", right of the mega level icons (megaicons reads those). OCR garbles
# it ("에가진화로 포겟몬의", "CP 주가"); the icons themselves settle whether it is the row.
MEGA_ROW = re.compile(r"진화로|CP\s*[증주출]\s*가")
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
# The iPhone app's own window over the game is in its pictures too, with a mark for each screen
# (ios/BoxScan/StatusWindow.swift). These words are no names of moves. In the small window and the flat strip the marks
# stand side by side, with the Pokémon's name above them or to their right. In the upright strip they stand one above
# the other in a column at the edge of the screen, right beside the rows of the game, and there are no other words.
WINDOW_MARKS = {"상세", "기술", "조사", "맥스"}
WINDOW_COLUMN = 0.13  # a share of the width; on an iPhone 17e the upright strip ends at 0.118
WINDOW_FIRST_MARK = re.compile(r"^상세(?:\s|$)")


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

    def on_row_of(line, other):
        return abs(centre(other) - centre(line)) <= max(8, line["box"][3] * 0.6)

    marks = [line for line in lines
             if line["text"].strip() in WINDOW_MARKS or WINDOW_FIRST_MARK.match(line["text"].strip())]
    lines = [line for line in lines if not any(line is mark for mark in marks)]
    side_by_side = [mark for mark in marks if WINDOW_FIRST_MARK.match(mark["text"].strip()) and (
        mark["box"][0] + mark["box"][2] > WINDOW_COLUMN * width and mark["box"][0] < (1 - WINDOW_COLUMN) * width
        or mark["text"].strip() not in WINDOW_MARKS
        or any(other is not mark and on_row_of(mark, other) for other in marks))]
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
        # "• 10만볼트": the digits are part of the name, not an icon. Also in "10 만 볼 트" and "• 10만볼트 그", where
        # the letters of the name have spaces between them in the line.
        if name.startswith("만") and re.search(r"(?<!\d)1[0O]\s*" + r"\s*".join(map(re.escape, name)), line["text"]):
            name = "10" + name
        if x > 0.3 * width or not MOVE_NAME.match(name) or name in BUTTONS or centre(line) < STATUS_BAR * width:
            continue
        same_row = [other for other in lines if other is not line and on_row_of(line, other)]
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
            # The app's own window has its marks below the name, its flat strip to the left of it.
            in_window = any(0 < centre(mark) - centre(line) <= 3 * h or on_row_of(line, mark) and mark["box"][0] < x
                            for mark in side_by_side)
            if not plus and not in_window and not MAX_MOVE.match(name) \
                    and (max_header is None or centre(line) < max_header):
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
CANDY_LABEL = re.compile(r"^\W*(\S[^의]{0,9}?)\s*의\s*사[탕팅당항랑렁]$")
# Windows OCR garbles 사탕XL in many ways (사ÜXL, 사팅ⅨL, 사Eö\\XL, 사랑)(L) but always keeps the last L
# (2026-12-22, eight recordings).
CANDY_XL_LABEL = re.compile(r"^\W*(\S[^의]{0,9}?)\s*의\s*사.{0,6}L$")
ENERGY_LABEL = re.compile(r"^([가-힣]{1,8}?)(?:의)?\s*(메가|원시)\s*에너지$")
STARDUST_LABEL = re.compile(r"^[별벌빌변]의\s*모[래레게계]$")
AMOUNT = re.compile(r"^[^0-9]{0,2}\s*(\d{1,3}(?:,\d{3})*|\d+)$")
# The same with the icon left of the number read as a digit or two ("0 746", "•0100", "9316").
ICON_AMOUNT = re.compile(r"^([^0-9]{0,3})((?:\d\s+)?)(\d{1,3}(?:,\d{3})+|\d+)$")
# Sizes on that row as shares of the screen width, measured on 884 px iPhone recordings read at 720 px:
# a digit is 17.4 px wide and 24 px high; the icon with its gap takes 44 px and is 33 px high or more.
DIGIT_WIDTH, ICON_WIDTH, ICON_HEIGHT = 17.4 / 720, 44 / 720, 30 / 720


def _amount(line: dict, width: int | None) -> int | None:
    """The number in a candy, XL or energy line, without the icon in front of it. Windows OCR reads the
    round candy icon as 9 or 0 ("9316" for 316, "00" for 0); the line is then higher than digits are and
    wider than its digits need."""
    match = ICON_AMOUNT.match(line["text"].strip())
    if not match:
        return None
    prefix, icon, digits = match[1], match[2], match[3].replace(",", "")
    _, _, w, h = line["box"]
    if not prefix and not icon and width and h >= ICON_HEIGHT * width:
        if len(digits) == 1 and w < ICON_WIDTH * width:
            return None  # the icon alone; the number is a line of its own
        if w >= (DIGIT_WIDTH * len(digits) + (ICON_WIDTH - DIGIT_WIDTH) / 2) * width:
            digits = digits[1:]
    return int(digits) if digits else None


def _amount_above(label: dict, lines: list[dict], read) -> int | None:
    lx, ly, lw, lh = label["box"]
    centre = lx + lw / 2
    best = None
    for line in lines:
        x, y, w, h = line["box"]
        gap = ly - (y + h)
        if -2 <= gap <= 3 * max(lh, 1) and abs(x + w / 2 - centre) <= max(lw, 60):
            amount = read(line)
            if amount is not None and (best is None or gap < best[0]):
                best = (gap, amount)
    return best[1] if best else None


def _stardust(line: dict) -> int | None:
    match = AMOUNT.match(line["text"].strip())
    return int(match[1].replace(",", "")) if match else None


def parse_resources(lines: list[dict], width: int | None = None) -> dict:
    """Candy, candy XL and mega/primal energy of the family, and the account's stardust. `xl_unread`
    marks a 사탕XL label whose number was not read: the count is unknown, not 0."""
    found: dict = {}
    energy_family = None
    for line in lines:
        text = line["text"].strip()
        if match := CANDY_XL_LABEL.match(text) or CANDY_LABEL.match(text):
            key = "xl" if text.endswith("L") else "candy"
            amount = _amount_above(line, lines, lambda item: _amount(item, width))
            if amount is not None:
                if key == "candy" or "family" not in found:
                    found["family"] = match[1]  # the XL label is garbled more often
                found[key] = amount
            elif key == "xl":
                found["xl_unread"] = True
        elif match := ENERGY_LABEL.match(text):
            amount = _amount_above(line, lines, lambda item: _amount(item, width))
            if amount is not None:
                energy_family = match[1]
                found["energy"], found["energy_kind"] = amount, match[2]
        elif STARDUST_LABEL.match(text):
            amount = _amount_above(line, lines, _stardust)
            if amount is not None:
                found["stardust"] = amount
    if energy_family:
        found.setdefault("family", energy_family)  # names the evolved species (망나뇽), not the candy's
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
    if resources := parse_resources(lines, width):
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
    if width and (row := next((line["box"] for line in lines if MEGA_ROW.search(line["text"])), None)):
        found["mega_row"] = round((row[1] + row[3] / 2) / width, 4)  # height as a share of the screen width
    labels = APPRAISAL_LABELS.intersection(texts)
    if "공격" in labels and len(labels) >= 2 or "species" in found:
        found["screen"] = "APPRAISAL"
    elif "cp" in found or "hp" in found:
        found["screen"] = "DETAIL"
    elif "moves" in found:
        found["screen"] = "DETAIL_MOVES"
    return found
