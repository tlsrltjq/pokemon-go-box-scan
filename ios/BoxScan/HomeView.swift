import SwiftUI

/// The scan tab's first screen: what waits to be looked at, how to scan, and the button that begins.
struct HomeView: View {
    @EnvironmentObject private var model: ScanModel
    @EnvironmentObject private var program: Program
    @State private var position = ScrollPosition(edge: .top)
    /// Whether the steps are open, once the user has said so. Before that they are for whoever has not scanned yet.
    @State private var steps: Bool?
    @State private var everything = false
    @State private var deleting: ScanRow?
    /// Of the scans that are done with, so many are listed at first.
    private static let few = 3

    var body: some View {
        let rows = program.rows, waiting = rows.filter(\.waits), past = rows.filter { !$0.waits }
        ScrollView {
            VStack(spacing: 14) {
                // Low: what is under it is what this screen is opened for.
                VStack(alignment: .leading, spacing: 0) {
                    Text("박스 스캔").font(.title.weight(.heavy)).accessibilityAddTraits(.isHeader)
                    Text("포켓몬 GO 화면을 이 아이폰 안에서만 읽습니다").font(.subheadline)
                }
                .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                .foregroundStyle(Color.words)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(EdgeInsets(top: 0, leading: 20, bottom: 26, trailing: 20))
                .background { Landscape().ignoresSafeArea(edges: .top).padding(.top, -400) }

                VStack(spacing: 14) {
                    if let message = model.message { Notice(text: message) }
                    if case .failed(let why) = program.state { Failed(why: why) }
                    if model.phase == .saving { saving }
                    if !waiting.isEmpty { list("확인할 스캔", waiting) }
                    how(open: steps ?? rows.isEmpty)
                    if !past.isEmpty { list("지난 스캔", everything ? past : Array(past.prefix(Self.few)), of: past.count) }
                    Text("로그인이 없고, 읽은 것은 밖으로 보내지 않습니다.")
                        .font(.footnote)
                        .foregroundStyle(Color.quiet)
                }
                .padding(.horizontal, 16)
            }
            .padding(.bottom, 16)
        }
        .scrollPosition($position)
        .onChange(of: model.message) { showMessage() }
        .background(Color.ground)
        .safeAreaInset(edge: .bottom) { start }
        .toolbarTitleDisplayMode(.inline)
        .toolbar {
            CommonTools()
            ToolbarItem(placement: .topBarTrailing) {
                Button("설정", systemImage: "gearshape") { program.way = [.settings] }
            }
        }
        .confirmationDialog("이 스캔을 지울까요? 되돌릴 수 없습니다. 박스에 저장한 포켓몬은 그대로 남습니다.",
                            isPresented: Binding { deleting != nil } set: { if !$0 { deleting = nil } },
                            titleVisibility: .visible, presenting: deleting) { row in
            Button("지우기", role: .destructive) { Task { await program.delete(row) } }
        }
    }

    /// Why a scan did not start or ended is said at the top, and the start button works wherever the page stands.
    private func showMessage() {
        if model.message != nil { withAnimation { position.scrollTo(edge: .top) } }
    }

    /// The scan is over but not in a file yet: how much is left, and that nothing has to be done.
    private var saving: some View {
        Card(title: model.leftOver ? "지난 스캔을 저장하는 중" : "스캔을 저장하는 중") {
            Text(model.unread > 0 ? "남은 화면 \(model.unread)장을 읽고 있습니다" : "곧 끝납니다")
                .font(.body.weight(.semibold))
            Text(model.leftOver
                 ? "지난 스캔이 끝나기 전에 앱이 꺼져서, 그때 찍어 둔 화면을 마저 읽습니다. 이 앱을 열어 두면 끝까지 읽습니다."
                 : "넘기는 속도를 아이폰이 따라가지 못한 만큼은 이렇게 끝난 뒤에 읽습니다. 다 읽으면 확인 화면이 열립니다.")
                .font(.footnote)
                .foregroundStyle(Color.quiet)
        }
    }

    /// The way to start a scan, and what to choose in the window that the iPhone opens then.
    private var start: some View {
        BottomBar {
            if model.phase == .home {
                Text("나오는 창에서 ‘전체 화면 공유’를 고르세요").font(.footnote).foregroundStyle(Color.quiet)
            }
            Button(buttonName) {
                model.start(for: program.profile.isEmpty ? nil : program.profile)
                showMessage()  // it may be the same one again
            }
            .buttonStyle(MainButton())
            .disabled(model.phase != .home)
        }
    }

    private func how(open: Bool) -> some View {
        Card {
            Button { withAnimation(.easeOut(duration: 0.2)) { steps = !open } } label: {
                HStack {
                    Text("포켓몬마다 이 순서로 보여 주세요").font(.headline).foregroundStyle(Color.words)
                    Spacer()
                    Image(systemName: "chevron.down").font(.footnote.weight(.semibold)).foregroundStyle(Color.quiet)
                        .rotationEffect(.degrees(open ? 180 : 0))
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityAddTraits(.isHeader)
            .accessibilityHint(open ? "순서 접기" : "순서 펼치기")
            if open {
                VStack(alignment: .leading, spacing: 9) {
                    Step(1, "상세 화면", "CP·HP·이름이 보이게 1~2초")
                    Step(2, "기술", "아래로 스크롤해 기술 줄까지")
                    Step(3, "조사 화면", "IV 막대가 다 찰 때까지")
                    Step(4, "다음 포켓몬", "옆으로 넘겨 같은 순서로")
                }
                Text("‘스캔 시작’을 누르고 빨간 녹화 표시가 뜨면 포켓몬 GO로 가서 넘기면 됩니다. 한 번에 10분까지 읽습니다.")
                    .font(.footnote)
                    .foregroundStyle(Color.quiet)
            }
            Divider().overlay(Color.rule)
            Toggle(isOn: $model.allShiny) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("모두 이로치")
                    Text("게임에서 ‘이로치’로 검색한 상태로 찍을 때만").font(.caption).foregroundStyle(Color.quiet)
                }
            }
            .tint(Color.accent)
            Divider().overlay(Color.rule)
            RecordingPicker()
        }
    }

    private var buttonName: String {
        switch model.phase {
        case .saving: model.unread > 0 ? "저장하는 중 · 남은 화면 \(model.unread)장" : "저장하는 중"
        case .starting: "화면 공유를 기다리는 중"
        case .home, .scanning, .recording: "스캔 시작"
        }
    }

    private func list(_ title: String, _ rows: [ScanRow], of all: Int = 0) -> some View {
        Card(title: title) {
            VStack(spacing: 0) {
                ForEach(rows) { row in
                    if row.id != rows.first?.id { Divider().overlay(Color.rule) }
                    Button { program.open(row) } label: { ScanRowView(row: row) }
                        .buttonStyle(.plain)
                        .contextMenu {
                            if let file = row.file {
                                ShareLink("컴퓨터로 보내기", item: file.url)
                                Button("시험 기록", systemImage: "doc.text") { program.way = [.record(row.id)] }
                            }
                            Button("지우기", systemImage: "trash", role: .destructive) { deleting = row }
                        }
                }
            }
            if rows.count < all {
                Button("모두 보기 (\(all))") { withAnimation { everything = true } }.font(.subheadline.weight(.semibold))
            }
        }
    }
}

private struct ScanRowView: View {
    var row: ScanRow

    var body: some View {
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(row.title).font(.body.weight(.semibold)).foregroundStyle(Color.words)
                Text(row.summary).font(.footnote).foregroundStyle(row.read?.failed == true ? Color.warnText : .quiet)
            }
            Spacer()
            if row.read?.busy == true { ProgressView().controlSize(.small) }
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Color.quiet)
        }
        .padding(.vertical, 10)
        .contentShape(Rectangle())
    }
}

private struct Step: View {
    var number: Int, title: String, detail: String

    init(_ number: Int, _ title: String, _ detail: String) {
        (self.number, self.title, self.detail) = (number, title, detail)
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text("\(number)").font(.subheadline.weight(.heavy)).monospacedDigit().foregroundStyle(Color.accent)
                .frame(width: 14)
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.body.weight(.semibold))
                Text(detail).font(.subheadline).foregroundStyle(Color.quiet)
            }
        }
    }
}

extension SavedScan {
    var summary: String {
        let complete = manifest.pokemon.filter(\.complete).count, all = manifest.pokemon.count
        let count = all == 0 ? "읽은 포켓몬 없음" : complete == all ? "\(all)마리 다 읽음" : "\(all)마리 중 \(complete)마리 다 읽음"
        return "\(count) · \(manifest.seconds.spelled)"
    }
}

extension Double {
    /// Seconds as "3분 12초".
    var spelled: String {
        let seconds = Int(self)
        return seconds < 60 ? "\(seconds)초" : "\(seconds / 60)분 \(seconds % 60)초"
    }
}
