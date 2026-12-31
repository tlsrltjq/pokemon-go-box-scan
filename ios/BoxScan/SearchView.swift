import SwiftUI

/// Finds a Pokémon of the box, a raid boss or a screen by a part of its name, as the web app's quick search does
/// (common.js, paletteResults): "마기", "ㅁㄱㄹ", or the number that the box gave.
struct SearchView: View {
    @EnvironmentObject private var program: Program
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""
    @State private var typing = true
    @State private var box: [Entry] = []
    @State private var bosses: [String] = []

    struct Entry: Decodable, Identifiable, Hashable, Sendable {
        struct IV: Decodable, Hashable, Sendable { var attack: Int, defense: Int, stamina: Int }

        var id: String
        var code: String?
        var species: String?
        var nickname: String?
        var cp: Int?
        var iv: IV?
        var dex: Int?
        var form: String?
        var shiny: Bool?

        var note: String {
            let read = iv.map { "\($0.attack)/\($0.defense)/\($0.stamina)" } ?? "IV -"
            return "CP \(cp.map(String.init) ?? "-") · \(read)" + (nickname.map { " · \($0)" } ?? "")
        }
    }

    private struct Screen: Identifiable {
        var part: Part, page: Part.Page, note: String
        var id: String { page.path }

        static let all: [Screen] = {
            let notes = ["": "화면을 읽어 박스에 넣기", "box": "저장한 포켓몬 목록", "raid": "보스별 혼자 최단 처치 파티",
                         "max": "다이맥스·거다이맥스 파티", "events": "이벤트 달력·레이드 일정",
                         "research": "필드 리서치 보상과 100% CP", "growth": "키울 순서 뽑기, 저장한 목표",
                         "rankings": "타입별 어태커·탱커 순위"]
            return Part.allCases.flatMap { part in
                part.pages.map { Screen(part: part, page: $0, note: notes[$0.path] ?? "") }
            }
        }()
    }

    var body: some View {
        let mine = found, raids = query.trimmed.isEmpty ? [] : Array(bosses.lazy.filter { NameSearch.matches($0, query) }.prefix(5))
        let screens = Screen.all.filter { NameSearch.matches($0.page.name, query) || NameSearch.matches($0.note, query) }
        NavigationStack {
            List {
                if !mine.isEmpty {
                    Section("내 박스") {
                        ForEach(mine) { entry in
                            row(entry.species ?? "종 미확인", entry.code, entry.note) { Sprite(entry: entry) } action: {
                                program.open("box#" + entry.id)
                            }
                        }
                    }
                }
                if !raids.isEmpty {
                    Section("레이드 추천 열기") {
                        ForEach(raids, id: \.self) { name in
                            row(name, nil, "이 보스로 파티 계산") { symbol("bolt.fill") } action: {
                                program.open("raid?species=\(name.inAddress)&tier=5")
                            }
                        }
                    }
                }
                if !screens.isEmpty {
                    Section("화면") {
                        ForEach(screens) { screen in
                            row(screen.page.name, nil, screen.note) { symbol(screen.part.symbol) } action: {
                                program.open(screen.page.path)
                            }
                        }
                    }
                }
            }
            .listStyle(.insetGrouped)
            .scrollContentBackground(.hidden)
            .background(Color.ground)
            .overlay {
                if mine.isEmpty, raids.isEmpty, screens.isEmpty {
                    ContentUnavailableView("찾는 결과가 없습니다", systemImage: "magnifyingglass",
                                           description: Text("초성(ㅁㄱㄹㅅ)이나 관리 번호로도 찾을 수 있습니다."))
                }
            }
            .searchable(text: $query, isPresented: $typing, placement: .navigationBarDrawer(displayMode: .always),
                        prompt: "포켓몬·번호·보스·화면 (초성도 됨)")
            .autocorrectionDisabled()
            .textInputAutocapitalization(.never)
            .navigationTitle("찾기")
            .toolbarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("닫기", systemImage: "xmark") { dismiss() } }
            }
        }
        .task { await load() }
    }

    /// Every word has to be in the name or the nickname, or be the number.
    private var found: [Entry] {
        let words = query.split(whereSeparator: \.isWhitespace).map(String.init)
        guard !words.isEmpty else { return [] }
        return Array(box.lazy.filter { entry in
            words.allSatisfy { word in
                NameSearch.matches(entry.species, word) || NameSearch.matches(entry.nickname, word)
                    || Int(word) != nil && Int(word) == Int(entry.code ?? "")
            }
        }.prefix(8))
    }

    private func load() async {
        struct Box: Decodable, Sendable { var pokemon: [Entry] }
        struct Options: Decodable, Sendable { var species: [String] }
        async let mine = try? program.ask(Box.self, program.home + "api/pokemon").pokemon
        async let names = try? program.ask(Options.self, program.home + "api/raid/options").species
        (box, bosses) = (await mine ?? [], await names ?? [])
    }

    private func row(_ title: String, _ code: String?, _ note: String, @ViewBuilder picture: () -> some View,
                     action: @escaping () -> Void) -> some View {
        Button {
            dismiss()
            action()
        } label: {
            HStack(spacing: 12) {
                picture().frame(width: 38, height: 38)
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 5) {
                        Text(title).font(.body.weight(.semibold)).foregroundStyle(Color.words)
                        if let code { Text(code).font(.subheadline).monospacedDigit().foregroundStyle(Color.quiet) }
                    }
                    Text(note).font(.footnote).foregroundStyle(Color.quiet)
                }
                Spacer(minLength: 0)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .listRowBackground(Color.surface)
    }

    private func symbol(_ name: String) -> some View {
        Image(systemName: name).font(.body.weight(.semibold)).foregroundStyle(Color.accent)
            .frame(width: 38, height: 38)
            .background(Color.ground, in: Circle())
    }
}

/// A Pokémon's picture from the program (api/sprite); the first letter of its name where there is none.
struct Sprite: View {
    let entry: SearchView.Entry
    @State private var picture: UIImage?
    private static let kept = NSCache<NSString, UIImage>()

    var body: some View {
        ZStack {
            Circle().fill(Color.ground)
            if let picture {
                Image(uiImage: picture).resizable().scaledToFit().padding(2)
            } else {
                Text((entry.species ?? "?").prefix(1)).font(.body.weight(.bold)).foregroundStyle(Color.quiet)
            }
        }
        .accessibilityHidden(true)
        .task(id: entry) { picture = await load() }
    }

    private func load() async -> UIImage? {
        guard let dex = entry.dex else { return nil }
        var target = "/api/sprite?dex=\(dex)"
        if let form = entry.form, form != "Normal" { target += "&form=" + form.inAddress }
        if entry.shiny == true { target += "&shiny=1" }
        if let kept = Self.kept.object(forKey: target as NSString) { return kept }
        let asked = target
        let answer = await away { Engine.shared.request(method: "GET", target: asked, headers: [], body: Data()) }
        guard answer.status == 200, let picture = UIImage(data: answer.body) else { return nil }
        Self.kept.setObject(picture, forKey: target as NSString)
        return picture
    }
}

extension String {
    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }

    /// As a value in an address.
    var inAddress: String {
        let plain = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        return addingPercentEncoding(withAllowedCharacters: plain) ?? self
    }
}
