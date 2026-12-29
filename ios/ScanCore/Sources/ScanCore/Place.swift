import Foundation

/// A part of the app, one tab each: the five that the computer's web app has, with the same pages in each
/// (boxscan/server/web/common.js, NAV_SECTIONS; tests/test_phone_server.py compares the two).
enum Part: String, CaseIterable, Identifiable {
    case scan, box, battle, schedule, growth

    struct Page: Hashable, Identifiable {
        var path: String, name: String
        var id: String { path }
    }

    var id: String { rawValue }

    var name: String {
        switch self {
        case .scan: "스캔"
        case .box: "박스"
        case .battle: "배틀"
        case .schedule: "일정"
        case .growth: "육성"
        }
    }

    /// The scan's own page is only shown for a scan (Place.scan): the tab begins with a screen of the app.
    var pages: [Page] {
        switch self {
        case .scan: [Page(path: "", name: "스캔")]
        case .box: [Page(path: "box", name: "내 박스")]
        case .battle: [Page(path: "raid", name: "레이드"), Page(path: "max", name: "맥스배틀")]
        case .schedule: [Page(path: "events", name: "이벤트"), Page(path: "research", name: "리서치")]
        case .growth: [Page(path: "growth", name: "목표"), Page(path: "rankings", name: "순위")]
        }
    }
}

/// What an address of the program's own pages stands for in the app, so that a link leads to the right tab:
/// "boxscan://localhost/p/p-12ab34/raid?species=…".
struct Place: Equatable {
    enum Kind: Equatable {
        /// A page of a tab.
        case page(Part, String)
        /// The page of a scan, where its Pokémon are looked at and saved.
        case scan(String)
        /// The scan page without a scan; in the app that is the first screen of the tab.
        case start
        /// A picture that a scan was read from.
        case picture
        /// Anything else that the program answers.
        case other
    }

    var kind: Kind
    /// Whose box it is ("p-12ab34"); nil when the address leaves it open.
    var profile: String?

    init(_ url: URL) {
        var parts = url.path(percentEncoded: false).split(separator: "/", omittingEmptySubsequences: false).dropFirst()
        if parts.count >= 2, parts.first == "p" {
            profile = String(parts[parts.startIndex + 1])
            parts = parts.dropFirst(2)
        }
        let path = parts.joined(separator: "/")
        let asked = URLComponents(url: url, resolvingAgainstBaseURL: true)?.queryItems ?? []
        if path.isEmpty {
            let scan = asked.first { $0.name == "scan" }?.value ?? ""
            kind = scan.isEmpty ? .start : .scan(scan)
        } else if let part = Part.allCases.first(where: { $0.pages.contains { $0.path == path } }) {
            kind = .page(part, path)
        } else if path == "raids" {  // its address until 2026-12: the program moves it on
            kind = .page(.battle, "raid")
        } else if path.range(of: "^api/scans/[^/]+/(frames|evidence)/[0-9]+$", options: .regularExpression) != nil {
            kind = .picture
        } else {
            kind = .other
        }
    }

    /// Whether a request changes what is saved, so that a page which was read before may be out of date. What only
    /// calculates is sent the same way as what saves.
    static func changes(_ method: String, _ url: URL) -> Bool {
        !["GET", "HEAD"].contains(method) && !["recommend", "cached", "preview"].contains(url.lastPathComponent)
    }

    /// Whether a request is for a recommendation, which can take long: the user may not want to wait for it.
    static func calculates(_ url: URL) -> Bool { url.lastPathComponent == "recommend" }
}

/// Finding a name as the web app's quick search does (common.js, searchMatch): "마기" and "ㅁㄱㄹ" both find 마기라스.
enum NameSearch {
    private static let first = Array("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ")

    /// The first consonant of every syllable; what is no Korean syllable stays as it is.
    static func initials(_ text: String) -> String {
        String(text.precomposedStringWithCanonicalMapping.map { character in
            guard let scalar = character.unicodeScalars.first, character.unicodeScalars.count == 1,
                  (0xAC00..<0xAC00 + 11172).contains(scalar.value) else { return character }
            return first[Int(scalar.value - 0xAC00) / 588]
        })
    }

    static func matches(_ text: String?, _ query: String) -> Bool {
        let wanted = plain(query), text = plain(text ?? "")
        if wanted.isEmpty || text.contains(wanted) { return true }
        return wanted.allSatisfy { ("ㄱ"..."ㅎ").contains($0) } && initials(text).contains(wanted)
    }

    private static func plain(_ text: String) -> String {
        text.precomposedStringWithCanonicalMapping.filter { !$0.isWhitespace }.lowercased()
    }
}
