import Foundation

/// One line of text on a saved screen. The box is in pixels from the top left: x, y, width, height (the same as
/// boxscan/platforms/mac/vision_ocr.swift writes).
struct TextLine: Codable, Equatable {
    var text: String
    var confidence: Double
    var box: [Int]

    var left: Double { Double(box[0]) }
    var top: Double { Double(box[1]) }
    var width: Double { Double(box[2]) }
    var height: Double { Double(box[3]) }
    var right: Double { left + width }
    var centreX: Double { left + width / 2 }
    var centreY: Double { top + height / 2 }
}

/// The lines on one saved screen, a line of ocr.jsonl.
struct TextFrame: Codable, Equatable {
    var frame: Int
    var width: Int
    var height: Int
    var lines: [TextLine]
}

/// What one saved screen shows, as far as the phone needs it to say which screens of a Pokémon have been read.
/// The computer reads the values again from the same lines when the scan is brought over.
struct ScreenReading: Equatable {
    struct Move: Equatable {
        enum Role: String { case fast, charged, unknown, megaPlus = "mega_plus" }
        var name: String
        var role: Role
    }

    var frame: Int  // 1 is the first second of the scan
    var cp: Int?
    var maxHP: Int?
    var species: String?
    var nickname: String?
    var code: String?
    var moves: [Move] = []
    var maxState: String?
    var maxMoves: [String] = []
    /// Moves whose name was read but not the power at the right of it.
    var moveNames: [Move] = []

    var seconds: Double { Double(frame - 1) }
    var fast: String? { moves.first { $0.role == .fast }?.name }
}

/// The rules of boxscan/scan/fields.py that the checklist needs. They are kept in step by made-up screens read by
/// both: harness/phone_cases.py writes phone/cases.json with Python's answers and ScanCoreTests compares.
enum Fields {
    private static let cp = Pattern(#"[cC][pP]\s*(\d{3,4})\b"#)
    private static let hp = Pattern(#"(\d{1,3})\s*/\s*(\d{1,3})\s*[Hh][Pp]"#)
    private static let species = Pattern(
        #"(?:이\s+|^이)(\S.*?)\s*\((?:(?:을|를)\)(?:를|을)?\s*잡은|(?:은|는)\)(?:는|은)?\s*\d{4}\s*[-•.]\s*\d)"#)
    private static let lucky = Pattern(#"반짝반짝\s*포"#)
    private static let dynamax = Pattern(#"^다이맥스$"#)
    private static let gigantamax = Pattern(#"^거다이맥"#)
    private static let code = Pattern(#"(?<![A-Za-z0-9])[Pp][Kk]\s?(\d{1,4})(?!\d)"#)
    private static let nicknameCode = Pattern(#"(?<![0-9])(\d{2,3})$"#)
    private static let nicknameEdge = Pattern(#"^[^가-힣A-Za-z0-9]*R?(?=[가-힣])"#)
    private static let letter = Pattern(#"[가-힣A-Za-z]"#)

    private static let maxHeader = Pattern(#"^[^가-힣]{0,2}[맥닉]스기[술숙][^가-힣]{0,2}$"#)
    private static let maxMove = Pattern(#"^(?:(?:거다이|다이)[가-힣]{1,8}|거수[참탄])$"#)
    private static let maxLevel = Pattern(#"레벨\s*(\d)"#)
    private static let maxTop = Pattern(#"^MAX"#, ignoringCase: true)
    private static let maxFixed = [2: "다이월", 3: "다이리커버리"]
    private static let maxSpacing = 0.265

    private static let power = Pattern(#"^(\d{1,3})(?:\s*\+\s*(\d{1,3}))?$"#)
    private static let nameEdges = Pattern(#"^[^가-힣]+|[^가-힣]+$"#)
    private static let moveName = Pattern(#"^(?:10)?[가-힣]{2,12}$"#)
    private static let plusName = Pattern(#"[가-힣]\s*\+"#)
    private static let spaces = Pattern(#"\s+"#)
    private static let cost = Pattern(#"\d{1,3}(?:,\d{3})+"#)
    private static let middleCost = Pattern(#"^[^가-힣]{0,3}\d{1,3}$"#)
    private static let moveHeader = Pattern(#"체육관|채육관|제육|레이드|레미드"#)
    private static let statusBar = 0.1
    // The words of the app's own window, which is in the pictures (ios/BoxScan/StatusWindow.swift): side by side with
    // the Pokémon's name above them or to their right, or in the upright strip one above the other, in a column at the
    // edge of the screen, and nothing else.
    private static let windowMarks: Set<String> = ["상세", "기술", "조사", "맥스"]
    private static let windowFirstMark = Pattern(#"^상세(?:\s|$)"#)
    private static let windowColumn = 0.13
    private static let head = 0.9
    private static let buttons: Set<String> = [
        "해방", "해빙", "해벙", "애방", "해바", "해밤", "강화", "강차", "감화", "교환", "교한", "교체", "합체", "진화",
        "사용한다", "사용하다"]

    static func read(_ lines: [TextLine], frame: Int, width: Int) -> ScreenReading {
        var found = ScreenReading(frame: frame)
        let rows = moves(lines, width: Double(width))
        (found.moves, found.moveNames) = (rows.powered, rows.names)
        found.maxMoves = maxMoves(lines, width: Double(width))
        found.nickname = nickname(lines)
        found.code = code(lines, nickname: found.nickname)
        for text in lines.map(\.text.stripped) {
            if found.cp == nil { found.cp = cp.search(text)?[1].flatMap { Int($0) } }
            if found.maxHP == nil, let match = hp.search(text), let now = Int(match[1]!), let most = Int(match[2]!),
               0 < now, now <= most {
                found.maxHP = most
            }
            if found.species == nil { found.species = species.search(text)?[1] }
            if gigantamax.matches(text) {
                found.maxState = "gigantamax"
            } else if dynamax.matches(text), found.maxState != "gigantamax" {
                found.maxState = "dynamax"
            }
        }
        return found
    }

    /// Whether a detail screen stands as it opened. The CP is 0.89 of the width above the HP line, which then lies one
    /// width down. Once the user scrolls to the moves the CP is out of the picture first, and nothing covers it.
    static func headShown(_ text: TextFrame) -> Bool {
        guard let line = text.lines.first(where: { hp.matches($0.text) }) else { return false }
        return line.top >= head * Double(text.width)
    }

    /// The rows with a power at the right, and those whose name alone was read.
    struct Moves {
        var powered: [ScreenReading.Move], names: [ScreenReading.Move]
    }

    private struct Row { var name: String, plus: Bool, y: Double, height: Double, alone: Bool }

    /// Move rows, top to bottom (fields.parse_moves). The small digits of the power are missed more often than the
    /// name. The computer then takes the name when the species can learn the move; the phone has no list of these and
    /// counts every name.
    static func moves(_ all: [TextLine], width: Double) -> Moves {
        func isMark(_ line: TextLine) -> Bool {
            windowMarks.contains(line.text.stripped) || windowFirstMark.matches(line.text.stripped)
        }
        func onRow(of line: TextLine, _ other: TextLine) -> Bool {
            abs(other.centreY - line.centreY) <= max(8, line.height * 0.6)
        }
        let marks = all.filter(isMark), lines = all.filter { !isMark($0) }
        let sideBySide = marks.enumerated().filter { index, mark in
            windowFirstMark.matches(mark.text.stripped)
                && (mark.right > windowColumn * width && mark.left < (1 - windowColumn) * width
                    || !windowMarks.contains(mark.text.stripped)
                    || marks.enumerated().contains { $0.offset != index && onRow(of: mark, $0.element) })
        }.map(\.element)
        let maxPart = lines.filter { maxHeader.matches($0.text.stripped) }.map(\.centreY).min() ?? Double.infinity
        var rows: [Row] = []
        for (index, line) in lines.enumerated() {
            var name = nameEdges.removed(from: line.text.stripped), spaced = false
            if !moveName.matches(name) {
                let compact = spaces.removed(from: name)  // "오버히 트" for 오버히트
                spaced = moveName.matches(compact)
                if spaced { name = compact }
            }
            if name.hasPrefix("만") {
                // "• 10만볼트": the digits are part of the name, not an icon. Also in "10 만 볼 트" and "• 10만볼트 그",
                // where the letters of the name have spaces between them in the line.
                let letters = name.map { NSRegularExpression.escapedPattern(for: String($0)) }
                if Pattern(#"(?<!\d)1[0O]\s*"# + letters.joined(separator: #"\s*"#)).matches(line.text) {
                    name = "10" + name
                }
            }
            if line.left > 0.3 * width || !moveName.matches(name) || buttons.contains(name)
                || line.centreY < statusBar * width { continue }
            let sameRow = lines.enumerated().filter { $0.offset != index && onRow(of: line, $0.element) }.map(\.element)
            if sameRow.contains(where: { cost.matches($0.text) }) { continue }
            if sameRow.contains(where: {
                0.3 * width < $0.left && $0.right < 0.7 * width && middleCost.matches($0.text.stripped)
            }) { continue }
            let atRight = sameRow.filter { $0.left > 0.7 * width }
            let powers = atRight.compactMap { power.search($0.text.stripped) }
            if atRight.isEmpty {
                // The app's own window has its marks below the name, its flat strip to the left of it.
                let inWindow = sideBySide.contains {
                    0 < $0.centreY - line.centreY && $0.centreY - line.centreY <= 3 * line.height
                        || onRow(of: line, $0) && $0.left < line.left
                }
                if !spaced, !inWindow, !plusName.matches(line.text),
                   !maxMove.matches(name), line.centreY < maxPart {
                    rows.append(Row(name: name, plus: false, y: line.centreY, height: line.height, alone: true))
                }
                continue
            }
            guard powers.count == 1 else { continue }
            var mega = false
            if powers[0][2] != nil {
                mega = lines.contains {
                    0 < $0.centreY - line.centreY && $0.centreY - line.centreY <= max(30, line.height * 2.2)
                        && $0.text.contains("메가")
                }
            }
            rows.append(Row(name: name, plus: plusName.matches(line.text) || mega, y: line.centreY,
                            height: line.height, alone: false))
        }
        rows = rows.enumerated().sorted { ($0.element.y, $0.offset) < ($1.element.y, $1.offset) }.map(\.element)
        let powered = rows.filter { !$0.alone }, names = rows.filter { $0.alone }
        // The tab header is the lowest line with its words that still has move rows below it.
        let headers = lines.filter { moveHeader.matches($0.text) }.map(\.centreY)
        func header(of rows: [Row]) -> Double? {
            guard let last = rows.last else { return nil }
            return headers.filter { $0 < last.y }.max()
        }
        let overNames = header(of: names)
        return Moves(
            powered: roles(powered, header: header(of: powered), all: powered),
            // Without the header it is not known which move a name is; other captions look the same.
            names: overNames == nil ? [] : roles(names, header: overNames, all: rows))
    }

    /// The normal attack is the first of `all` rows, right below the header.
    private static func roles(_ rows: [Row], header: Double?, all: [Row]) -> [ScreenReading.Move] {
        let top = header ?? -Double.infinity
        let first = all.first(where: { $0.y > top })?.y
        return rows.filter { $0.y > top }.map { row in
            let role: ScreenReading.Move.Role
            if row.plus {
                role = .megaPlus
            } else if let header {
                role = row.y == first && row.y - header <= 3 * row.height ? .fast : .charged
            } else {
                role = .unknown
            }
            return .init(name: row.name, role: role)
        }
    }

    /// The names of the 맥스기술 whose column was read (fields.parse_max_moves).
    static func maxMoves(_ lines: [TextLine], width: Double) -> [String] {
        guard let header = lines.first(where: { maxHeader.matches($0.text.stripped) }) else { return [] }
        let spacing = width * maxSpacing
        var names: [Int: String] = [:]
        var seen: Set<Int> = []
        for line in lines {
            guard line.top > header.top, line.top - header.top <= spacing * 1.6 else { continue }
            let offset = (line.centreX - header.centreX) / spacing
            let column = Int(offset.rounded(.toNearestOrEven)) + 2
            guard (1...3).contains(column), abs(offset - Double(column - 2)) < 0.45 else { continue }
            let text = line.text.stripped, name = nameEdges.removed(from: text)
            if maxLevel.matches(text) || text.uppercased().contains("LOCK") || maxTop.matches(text) {
                seen.insert(column)
            } else if maxMove.matches(name) && !gigantamax.matches(text) && name != "다이맥스"
                        || maxFixed[column] != nil && name.hasPrefix("다이") && name.unicodeScalars.count >= 3 {
                seen.insert(column)
                names[column] = maxFixed[column] ?? name
            }
        }
        return seen.sorted().compactMap { names[$0] ?? maxFixed[$0] }
    }

    /// The name line: centred right above the HP line, skipping "반짝반짝 포켓몬" (fields.parse_nickname).
    static func nickname(_ lines: [TextLine]) -> String? {
        guard let index = lines.firstIndex(where: { hp.matches($0.text) }) else { return nil }
        let below = lines[index]
        var best: TextLine?
        for (other, line) in lines.enumerated() where other != index {
            let gap = below.top - (line.top + line.height)
            guard -2 <= gap, gap <= 8 * max(below.height, 1),
                  abs(line.centreX - below.centreX) <= max(40, line.width / 2),
                  !lucky.matches(line.text), letter.matches(line.text) else { continue }
            if best == nil || line.top > best!.top { best = line }
        }
        let name = best?.text.stripped ?? ""
        return name.isEmpty ? nil : name
    }

    /// The management number: "PK2" anywhere, or the number at the end of the nickname (fields.parse_code).
    static func code(_ lines: [TextLine], nickname: String?) -> String? {
        var found = Set(lines.flatMap { code.all($0.text.stripped) }.compactMap { $0[1].flatMap { Int($0) } })
        found.remove(0)
        if found.isEmpty, let nickname,
           let match = nicknameCode.search(nicknameEdge.removed(from: nickname.stripped)),
           let number = Int(match[1]!), number > 0 {
            found = [number]
        }
        return found.count == 1 ? String(format: "%02d", found.first!) : nil
    }
}
