import SwiftUI

/// A part of a text that comes with the app: a title with its paragraphs.
struct TextPart: Sendable {
    var title: String
    var paragraphs: [String] = []

    /// The parts of a text in which a title begins with "# " or "## " as in the project's documents. Its lines are
    /// broken for a wide page, and some have a line of signs under them; a phone breaks them where its own page ends.
    static func all(in text: String) -> [TextPart] {
        var parts: [TextPart] = [], lines: [String] = []
        func endParagraph() {
            if !lines.isEmpty, !parts.isEmpty { parts[parts.count - 1].paragraphs.append(lines.joined(separator: " ")) }
            lines = []
        }
        for line in text.split(separator: "\n", omittingEmptySubsequences: false) {
            let words = line.trimmingCharacters(in: .whitespaces)
            if let mark = ["# ", "## "].first(where: line.hasPrefix) {
                endParagraph()
                parts.append(TextPart(title: String(line.dropFirst(mark.count))))
            } else if words.allSatisfy("=-".contains) {
                endParagraph()
            } else {
                lines.append(words)
            }
        }
        endParagraph()
        return parts
    }

    /// One of the app's own texts.
    static func own(_ name: String, _ kind: String) async -> [TextPart] {
        await away {
            let file = Bundle.main.url(forResource: name, withExtension: kind)
            return all(in: file.flatMap { try? String(contentsOf: $0, encoding: .utf8) } ?? "")
        }
    }
}

/// What the app does with what it sees. privacy.md is also the page that a store links to: both have to say the same,
/// and what the app does (docs/iphone-release.md 4.8).
struct PrivacyView: View {
    @State private var parts: [TextPart] = []

    var body: some View {
        TextPage(title: "개인정보처리방침",
                 lines: parts.flatMap { [.heading($0.title)] + $0.paragraphs.map(TextPage.Line.paragraph) })
            .task { parts = await TextPart.own("privacy", "md") }
    }
}

/// Whose work the app is built on, and under which terms. A title opens its text.
struct LicencesView: View {
    @State private var parts: [TextPart] = []
    @State private var open: Set<Int> = []
    #if SELFTEST
    static var allOpen = false
    #endif

    var body: some View {
        TextPage(title: "오픈소스와 데이터 출처", lines: lines)
            .task {
                parts = await TextPart.own("licences", "txt")
                #if SELFTEST
                if Self.allOpen { open = Set(parts.indices) }
                #endif
            }
    }

    private var lines: [TextPage.Line] {
        guard let list = parts.first else { return [] }  // it says in short what there is
        var lines = [.heading(list.title)] + list.paragraphs.map(TextPage.Line.paragraph) + [.heading("사용권 원문")]
        for (number, part) in parts.enumerated().dropFirst() {
            let isOpen = open.contains(number)
            lines.append(.title(part.title, isOpen) { if isOpen { open.remove(number) } else { open.insert(number) } })
            if isOpen { lines += part.paragraphs.map(TextPage.Line.paragraph) }
        }
        return lines
    }
}

/// A long text to read. What is far down is only laid out when it is reached. For that all its lines stand in one list
/// and go by their numbers there: where two have the same name, one of them is not drawn.
private struct TextPage: View {
    enum Line {
        case heading(String)
        /// One that begins with "- " is a point of a list.
        case paragraph(String)
        /// It opens the text under it.
        case title(String, _ isOpen: Bool, press: () -> Void)
    }

    var title: String
    var lines: [Line]

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                ForEach(lines.indices, id: \.self) { view(of: lines[$0]) }
            }
            .padding(EdgeInsets(top: 4, leading: 20, bottom: 24, trailing: 20))
        }
        .background(Color.ground)
        .navigationTitle(title)
        .toolbarTitleDisplayMode(.inline)
    }

    @ViewBuilder private func view(of line: Line) -> some View {
        switch line {
        case .heading(let text):
            Text(text).font(.headline).foregroundStyle(Color.words).padding(.top, 14).accessibilityAddTraits(.isHeader)
        case .paragraph(let text):
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                if text.hasPrefix("- ") { Text("•").accessibilityHidden(true) }
                Text(text.hasPrefix("- ") ? String(text.dropFirst(2)) : text).textSelection(.enabled)
            }
            .font(.subheadline)
            .foregroundStyle(Color.quiet)
        case .title(let text, let isOpen, let press):
            Button(action: press) {
                HStack {
                    Text(text).foregroundStyle(Color.words).multilineTextAlignment(.leading)
                    Spacer()
                    Image(systemName: "chevron.down").font(.footnote.weight(.semibold)).foregroundStyle(Color.quiet)
                        .rotationEffect(.degrees(isOpen ? 180 : 0))
                }
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint(isOpen ? "접기" : "펼치기")
        }
    }
}
