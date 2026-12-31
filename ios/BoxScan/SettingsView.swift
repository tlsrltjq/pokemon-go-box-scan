import SwiftUI

/// How a scan tells the user what it has read, whose boxes there are, and what of them is on this phone.
struct SettingsView: View {
    @EnvironmentObject private var model: ScanModel
    @EnvironmentObject private var program: Program
    @State private var facts: Facts?
    @State private var naming: Naming?
    @State private var name = ""
    @State private var removing: Program.Profile?
    @State private var clearing = false

    /// The window that asks for a profile's name.
    private enum Naming: Equatable { case new, old(Program.Profile) }

    private struct Facts: Sendable { var box: Int, scans: Int64, all: Int64 }

    var body: some View {
        Form {
            Section {
                Toggle("소리로 알리기", isOn: $model.sound)
                Toggle("다이내믹 아일랜드에 표시", isOn: $model.island)
                Picker("게임 위 작은 창", selection: $model.shape) {
                    ForEach(StatusWindow.Shape.allCases) { Text($0.name).tag($0) }
                }
            } header: {
                Text("스캔하는 동안")
            } footer: {
                Text("세로 띠는 화면 왼쪽 위에 두면 CP와 기술을 가리지 않습니다. 작은 창과 가는 띠는 위에서는 CP를, 아래에서는 게임의 단추를 가립니다.")
            }
            .listRowBackground(Color.surface)
            if program.started != nil {
                profiles
                data
            }
            Section {
                NavigationLink("추천 계산 시험", value: Program.Screen.trial)
                NavigationLink("개인정보처리방침", value: Program.Screen.privacy)
                NavigationLink("오픈소스와 데이터 출처", value: Program.Screen.licences)
                LabeledContent("버전", value: ScanModel.version)
            } footer: {
                Text("로그인이 없고, 읽은 것은 밖으로 보내지 않습니다. 인터넷은 보스, 이벤트, 필드 리서치, 출시 목록을 새로 받을 때만 씁니다. 앱을 보고 있는 동안 목록이 오래되면 저절로 받으며, 보통 하루에 1 MB가 되지 않습니다.\n\n박스 스캔은 개인이 만든 비공식 앱입니다. 포켓몬 GO를 운영하는 Scopely, 포켓몬컴퍼니, 닌텐도와 관계가 없고 이들이 승인한 앱이 아닙니다. 포켓몬과 포켓몬 GO는 각 권리자의 상표입니다.")
            }
            .listRowBackground(Color.surface)
        }
        .tint(Color.accent)
        .scrollContentBackground(.hidden)
        .background(Color.ground)
        .navigationTitle("설정")
        .toolbarTitleDisplayMode(.inline)
        .task(id: program.profile) { await count() }
        .alert(naming == .new ? "새 프로필" : "프로필 이름 바꾸기",
               isPresented: Binding { naming != nil } set: { if !$0 { naming = nil } }) {
            TextField("예: 본계", text: $name)
            Button("취소", role: .cancel) {}
            Button(naming == .new ? "만들기" : "바꾸기") { save() }
        } message: {
            Text("1~20자로 정하세요.")
        }
        .confirmationDialog("‘\(removing?.name ?? "")’ 프로필과 그 박스를 지울까요? 앱에서 되돌릴 수 없습니다. 먼저 백업해 두면 다시 가져올 수 있습니다.",
                            isPresented: Binding { removing != nil } set: { if !$0 { removing = nil } },
                            titleVisibility: .visible, presenting: removing) { profile in
            Button("지우기", role: .destructive) { Task { await program.remove(profile) } }
        }
        .confirmationDialog("확인을 끝낸 스캔 \(past.count)개를 지울까요? 되돌릴 수 없습니다. 박스에 저장한 포켓몬은 그대로 남습니다.",
                            isPresented: $clearing, titleVisibility: .visible) {
            Button("지우기", role: .destructive) {
                Task {
                    for row in past { await program.delete(row, staying: true) }
                    await count()
                }
            }
        }
    }

    private var profiles: some View {
        Section {
            ForEach(program.profiles) { profile in
                Button { program.use(profile.id) } label: {
                    HStack(spacing: 10) {
                        Circle().fill(profile.ink).frame(width: 12, height: 12)
                        Text(profile.name).foregroundStyle(Color.words)
                        Spacer()
                        if profile.id == program.profile {
                            Image(systemName: "checkmark").fontWeight(.semibold).foregroundStyle(Color.accent)
                        }
                    }
                    .contentShape(Rectangle())
                }
                .accessibilityAddTraits(profile.id == program.profile ? .isSelected : [])
                .swipeActions {
                    // The last one stays: without a profile there is no box to show.
                    if program.profiles.count > 1 {
                        Button("지우기", role: .destructive) { removing = profile }.tint(Color.danger)
                    }
                    Button("이름") { ask(.old(profile), profile.name) }.tint(Color.accent)
                }
                .contextMenu {
                    Button("이름 바꾸기", systemImage: "pencil") { ask(.old(profile), profile.name) }
                    if program.profiles.count > 1 {
                        Button("지우기", systemImage: "trash", role: .destructive) { removing = profile }
                    }
                }
            }
            Button("새 프로필") { ask(.new, "") }
        } header: {
            Text("프로필")
        } footer: {
            Text("게임 계정마다 박스를 따로 둡니다. 이 아이폰에만 있는 이름표이며 로그인이 아닙니다. 길게 누르면 이름을 바꿀 수 있습니다.")
        }
        .listRowBackground(Color.surface)
    }

    private var data: some View {
        Section {
            LabeledContent("박스", value: facts.map { "\($0.box)마리" } ?? "")
            LabeledContent("게임 데이터를 복사한 날", value: program.started?.seed.day ?? "")
            LabeledContent("저장 공간", value: facts.map { $0.all.asSize } ?? "")
            Button("백업과 복원") { program.open("box#backup") }
            if !past.isEmpty {
                Button("확인을 끝낸 스캔 지우기 (\(past.count)개)", role: .destructive) { clearing = true }
                    .foregroundStyle(Color.danger)
            }
        } header: {
            Text("이 아이폰의 데이터")
        } footer: {
            Text("이 앱의 박스는 컴퓨터의 박스와 따로입니다. 컴퓨터의 지금 박스를 가져오려면 컴퓨터에서 만든 백업 파일을 아이폰으로 보낸 뒤 ‘백업과 복원’에서 고르세요. 앱을 업데이트하면 게임의 기준 데이터만 새것으로 바뀌고 박스는 그대로 남습니다. 앱을 지우면 박스도 지워지니 먼저 백업해 두세요.")
        }
        .listRowBackground(Color.surface)
    }

    private var past: [ScanRow] { program.rows.filter { !$0.waits } }

    private func ask(_ what: Naming, _ now: String) {
        (name, naming) = (now, what)
    }

    private func save() {
        let what = naming, wanted = name
        Task {
            switch what {
            case .new: await program.add(wanted)
            case .old(let profile): await program.rename(profile, to: wanted)
            case nil: break
            }
        }
    }

    private func count() async {
        struct Box: Decodable, Sendable {
            struct One: Decodable, Sendable {}
            var pokemon: [One]
        }
        guard let folder = program.started?.data else { return }
        let box = (try? await program.ask(Box.self, program.home + "api/pokemon").pokemon.count) ?? 0
        let scans = URL.documentsDirectory
        facts = await away { Facts(box: box, scans: scans.size, all: scans.size + folder.size) }
    }
}

extension DataFolder.Seed {
    /// The day that the game data was copied from the computer. The lists in it may be older: their pages say so.
    var day: String {
        guard !madeUp else { return "지어낸 데이터" }
        guard let date = ISO8601DateFormatter().date(from: made) else { return reference }
        return date.formatted(Date.FormatStyle(locale: Locale(identifier: "ko_KR")).month(.wide).day().weekday())
    }
}

private extension URL {
    /// What is in the folder takes so many bytes. A file with two names counts once.
    var size: Int64 {
        let keys: Set<URLResourceKey> = [.totalFileAllocatedSizeKey, .fileResourceIdentifierKey]
        var seen = Set<AnyHashable>(), sum: Int64 = 0
        let all = FileManager.default.enumerator(at: self, includingPropertiesForKeys: Array(keys))
        while let item = all?.nextObject() as? URL {
            guard let values = try? item.resourceValues(forKeys: keys) else { continue }
            if let id = values.fileResourceIdentifier as? AnyHashable, !seen.insert(id).inserted { continue }
            sum += Int64(values.totalFileAllocatedSize ?? 0)
        }
        return sum
    }
}

private extension Int64 {
    var asSize: String { formatted(.byteCount(style: .file)) }
}
