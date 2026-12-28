import Foundation

/// A regular expression used the way boxscan/scan/fields.py uses Python's `re`, so that a rule here can be compared
/// with its original line by line.
struct Pattern {
    private let expression: NSRegularExpression

    init(_ pattern: String, ignoringCase: Bool = false) {
        expression = try! NSRegularExpression(pattern: pattern, options: ignoringCase ? [.caseInsensitive] : [])
    }

    /// `re.search`: the groups of the first match (the whole match first), or nil.
    func search(_ text: String) -> [String?]? {
        expression.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)).map { groups($0, text) }
    }

    /// `re.finditer`
    func all(_ text: String) -> [[String?]] {
        expression.matches(in: text, range: NSRange(text.startIndex..., in: text)).map { groups($0, text) }
    }

    func matches(_ text: String) -> Bool { search(text) != nil }

    /// `re.sub` with nothing.
    func removed(from text: String) -> String {
        expression.stringByReplacingMatches(in: text, range: NSRange(text.startIndex..., in: text), withTemplate: "")
    }

    private func groups(_ match: NSTextCheckingResult, _ text: String) -> [String?] {
        (0..<match.numberOfRanges).map { Range(match.range(at: $0), in: text).map { String(text[$0]) } }
    }
}

extension String {
    var stripped: String { trimmingCharacters(in: .whitespacesAndNewlines) }
}

/// `difflib.SequenceMatcher(None, a, b).ratio()`: how alike two names are, from 0 to 1.
func similarity(_ first: String, _ second: String) -> Double {
    let a = Array(first.unicodeScalars), b = Array(second.unicodeScalars)
    if a.isEmpty && b.isEmpty { return 1 }

    func matching(_ aRange: Range<Int>, _ bRange: Range<Int>) -> Int {
        var best = (a: aRange.lowerBound, b: bRange.lowerBound, size: 0)
        var ending: [Int: Int] = [:]  // position in b: length of the match that ends there and at the row before
        for i in aRange {
            var row: [Int: Int] = [:]
            for j in bRange where a[i] == b[j] {
                let size = (ending[j - 1] ?? 0) + 1
                row[j] = size
                if size > best.size { best = (i - size + 1, j - size + 1, size) }
            }
            ending = row
        }
        guard best.size > 0 else { return 0 }
        return best.size + matching(aRange.lowerBound..<best.a, bRange.lowerBound..<best.b)
            + matching((best.a + best.size)..<aRange.upperBound, (best.b + best.size)..<bRange.upperBound)
    }
    return 2 * Double(matching(0..<a.count, 0..<b.count)) / Double(a.count + b.count)
}

private let initials = Array("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ".unicodeScalars)
private let finals = Array("ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ".unicodeScalars)
private let medials = Array("ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ".unicodeScalars)

/// A name letter by letter (자모), as boxscan/scan/hangul.py takes it apart: 뮤츠 is ㅁㅠㅊㅡ.
func letters(_ name: String) -> String {
    var found = String.UnicodeScalarView()
    for scalar in name.unicodeScalars {
        let code = Int(scalar.value) - 0xAC00
        guard (0..<11172).contains(code) else {
            found.append(scalar)
            continue
        }
        found.append(initials[code / 588])
        found.append(medials[code % 588 / 28])
        if code % 28 > 0 { found.append(finals[code % 28 - 1]) }
    }
    return String(found)
}

/// One name read twice, of which one letter in four may be misread (hangul.NAME_SIMILARITY).
func sameName(_ first: String, _ second: String) -> Bool {
    first == second || similarity(letters(first), letters(second)) >= 0.75
}
