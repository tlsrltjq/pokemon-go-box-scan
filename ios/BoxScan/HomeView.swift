import SwiftUI

struct HomeView: View {
    @EnvironmentObject private var model: ScanModel
    @EnvironmentObject private var trial: Trial
    @State private var position = ScrollPosition(edge: .top)

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                // Low: the steps are what this screen is opened for.
                VStack(alignment: .leading, spacing: 0) {
                    Text("박스 스캔").font(.title.weight(.heavy)).accessibilityAddTraits(.isHeader)
                    Text("포켓몬 GO 화면을 이 아이폰 안에서만 읽습니다").font(.subheadline)
                }
                .foregroundStyle(Color.words)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(EdgeInsets(top: 6, leading: 20, bottom: 26, trailing: 20))
                .background { Landscape().ignoresSafeArea(edges: .top).padding(.top, -400) }

                VStack(spacing: 14) {
                    if let message = model.message { Notice(text: message) }
                    if model.phase == .saving { saving }
                    newScan
                    if !model.saved.isEmpty { savedScans }
                    recommending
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
        .toolbar(.hidden, for: .navigationBar)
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
                 : "넘기는 속도를 아이폰이 따라가지 못한 만큼은 이렇게 끝난 뒤에 읽습니다. 다 읽으면 저장한 스캔이 열립니다.")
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
                model.start()
                showMessage()  // it may be the same one again
            }
            .buttonStyle(MainButton())
            .disabled(model.phase != .home)
        }
    }

    private var newScan: some View {
        Card(title: "포켓몬마다 이 순서로 보여 주세요") {
            VStack(alignment: .leading, spacing: 9) {
                Step(1, "상세 화면", "CP·HP·이름이 보이게 1~2초")
                Step(2, "기술", "아래로 스크롤해 기술 줄까지")
                Step(3, "조사 화면", "IV 막대가 다 찰 때까지")
                Step(4, "다음 포켓몬", "옆으로 넘겨 같은 순서로")
            }
            Divider().overlay(Color.rule)
            Toggle("소리로 알리기", isOn: $model.sound)
            Toggle("다이내믹 아일랜드에 표시", isOn: $model.island)
            HStack {
                Text("게임 위 작은 창")
                Spacer()
                Picker("게임 위 작은 창", selection: $model.shape) {
                    ForEach(StatusWindow.Shape.allCases) { Text($0.name).tag($0) }
                }
                .labelsHidden()
            }
            Toggle(isOn: $model.allShiny) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("모두 이로치")
                    Text("게임에서 ‘이로치’로 검색한 상태로 찍을 때만").font(.caption).foregroundStyle(Color.quiet)
                }
            }
            Text("‘스캔 시작’을 누르고 빨간 녹화 표시가 뜨면 포켓몬 GO로 가서 넘기면 됩니다. 한 번에 10분까지 읽습니다.")
                .font(.footnote)
                .foregroundStyle(Color.quiet)
        }
        .tint(Color.accent)
    }

    private var buttonName: String {
        switch model.phase {
        case .saving: model.unread > 0 ? "저장하는 중 · 남은 화면 \(model.unread)장" : "저장하는 중"
        case .starting: "화면 공유를 기다리는 중"
        case .home, .scanning: "스캔 시작"
        }
    }

    /// The way to the trial of the computer's Python inside the app (docs/phone-apps.md 8.7).
    private var recommending: some View {
        Card(title: "추천 계산 시험") {
            Text("컴퓨터에서 쓰는 추천 계산을 이 아이폰 안에서 돌려 보고 걸리는 시간을 잽니다.")
                .font(.subheadline)
                .foregroundStyle(Color.quiet)
            Button("시험 열기") { trial.open = true }
                .font(.body.weight(.semibold))
        }
    }

    private var savedScans: some View {
        Card(title: "저장한 스캔") {
            VStack(spacing: 0) {
                ForEach(model.saved) { scan in
                    if scan != model.saved.first { Divider().overlay(Color.rule) }
                    Button { model.path = [scan] } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(scan.title).font(.body.weight(.semibold)).foregroundStyle(Color.words)
                                Text(scan.summary).font(.footnote).foregroundStyle(Color.quiet)
                            }
                            Spacer()
                            Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                                .foregroundStyle(Color.quiet)
                        }
                        .padding(.vertical, 10)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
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
