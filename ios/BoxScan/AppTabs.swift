import QuickLook
import SwiftUI

/// The app's five parts, as the web app has them, and what lies over all of them.
struct AppTabs: View {
    @EnvironmentObject private var program: Program
    @EnvironmentObject private var model: ScanModel  // the number on the scan tab comes from its files too

    var body: some View {
        TabView(selection: Binding { program.part } set: { program.choose($0) }) {
            ForEach(Part.allCases) { part in
                Tab(part.name, systemImage: part.symbol, value: part) {
                    if part == .scan { ScanTab() } else { WebTabScreen(part: part) }
                }
                .badge(part == .scan ? program.waiting : 0)
            }
        }
        .tabViewBottomAccessory(isEnabled: program.work != nil) {
            HStack(spacing: 10) {
                if program.work?.stopped != true { ProgressView() }
                Text(program.work?.words ?? "").font(.subheadline).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
                Spacer()
                Group {
                    if program.work?.stopped == true {
                        Button("이어서 계산") { program.goOn() }
                    } else {
                        Button("취소") { program.stopWork() }
                    }
                }
                .font(.subheadline.weight(.semibold))
                .fixedSize()
            }
            .padding(.horizontal, 18)
        }
        .sheet(isPresented: $program.searching) { SearchView() }
        .quickLookPreview($program.picture)
        .alert("하지 못했습니다", isPresented: Binding { program.problem != nil } set: { if !$0 { program.problem = nil } }) {
            Button("확인") {}
        } message: {
            Text(program.problem ?? "")
        }
    }
}

extension Part {
    var symbol: String {
        switch self {
        case .scan: "viewfinder"
        case .box: "square.grid.2x2.fill"
        case .battle: "bolt.fill"
        case .schedule: "calendar"
        case .growth: "chart.line.uptrend.xyaxis"
        }
    }
}

/// The scan tab: starting one, what was read, and the settings.
struct ScanTab: View {
    @EnvironmentObject private var program: Program
    @EnvironmentObject private var model: ScanModel

    var body: some View {
        NavigationStack(path: $program.way) {
            Group {
                switch model.phase {
                case .scanning: ScanningView()
                case .recording: RecordingView()
                case .home, .starting, .saving: HomeView()
                }
            }
            .navigationDestination(for: Program.Screen.self) { screen in
                switch screen {
                case .review(let name): ReviewView(name: name)
                case .record(let name): SavedScanView(name: name)
                case .settings: SettingsView()
                case .trial: TrialView()
                case .privacy: PrivacyView()
                case .licences: LicencesView()
                }
            }
        }
    }
}

/// A tab with pages of the program.
struct WebTabScreen: View {
    let part: Part
    @EnvironmentObject private var program: Program

    var body: some View {
        NavigationStack {
            if program.started != nil {
                WebTabPage(tab: program.tab(part))
            } else {
                StartingView().toolbarTitleDisplayMode(.inline).navigationTitle(part.name)
            }
        }
    }
}

/// The page itself, under a bar that has the colour of the sky in the page's heading.
private struct WebTabPage: View {
    @EnvironmentObject private var program: Program
    @ObservedObject var tab: WebTab

    var body: some View {
        WebTabView(tab: tab)
            .background(Color.ground)
            .toolbarTitleDisplayMode(.inline)
            .toolbar {
                if tab.part.pages.count > 1 {
                    ToolbarItem(placement: .principal) { pages }.sharedBackgroundVisibility(.hidden)
                } else {
                    ToolbarItem(placement: .principal) {
                        Text(tab.part.pages[0].name).font(.headline).opacity(tab.scrolled ? 1 : 0)
                            .animation(.easeOut(duration: 0.15), value: tab.scrolled)
                    }
                    .sharedBackgroundVisibility(.hidden)
                }
                CommonTools()
            }
            .toolbarBackground(Color.sky, for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .onAppear { tab.begin() }
    }

    private var pages: some View {
        Picker("화면", selection: Binding { tab.page } set: { tab.go($0) }) {
            ForEach(tab.part.pages) { Text($0.name).tag($0.path) }
        }
        .pickerStyle(.segmented)
        .frame(width: 190)
    }
}

/// What every tab has in its bar: the search, and whose box it is when there are several.
struct CommonTools: ToolbarContent {
    @EnvironmentObject private var program: Program

    var body: some ToolbarContent {
        if program.profiles.count > 1 {
            ToolbarItem(placement: .topBarLeading) { ProfileMenu() }
        }
        ToolbarItem(placement: .topBarTrailing) {
            Button("찾기", systemImage: "magnifyingglass") { program.searching = true }
                .disabled(program.started == nil)
        }
    }
}

struct ProfileMenu: View {
    @EnvironmentObject private var program: Program

    var body: some View {
        Menu {
            Picker("프로필", selection: Binding { program.profile } set: { program.use($0) }) {
                ForEach(program.profiles) { Text($0.name).tag($0.id) }
            }
        } label: {
            if let shown = program.profiles.first(where: { $0.id == program.profile }) {
                HStack(spacing: 6) {
                    Circle().fill(shown.ink).frame(width: 10, height: 10)
                    Text(shown.name).lineLimit(1).frame(maxWidth: 90)
                }
                .font(.subheadline.weight(.semibold))
            }
        }
        .accessibilityLabel("프로필 바꾸기")
    }
}

extension Program.Profile {
    var ink: Color {
        let value = UInt32(color.dropFirst(), radix: 16) ?? 0x6B7280
        return Color(red: Double(value >> 16 & 255) / 255, green: Double(value >> 8 & 255) / 255,
                     blue: Double(value & 255) / 255)
    }
}

/// In place of a page while the program is starting, and why it did not start.
struct StartingView: View {
    @EnvironmentObject private var program: Program

    var body: some View {
        VStack(spacing: 14) {
            if case .failed(let why) = program.state {
                ScrollView { Failed(why: why).padding(16) }
            } else {
                ProgressView()
                Text("박스를 여는 중입니다").font(.subheadline).foregroundStyle(Color.quiet)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color.ground)
    }
}

/// The program did not start: what can be done, and what to send to whoever looks into it.
struct Failed: View {
    let why: String
    @State private var copied = false

    var body: some View {
        Card(title: "박스를 열지 못했습니다") {
            Text("아이폰의 저장 공간이 모자라지 않은지 확인하고, 앱을 완전히 껐다가 다시 열어 보세요. 그래도 안 되면 아래 내용을 복사해 두세요. 저장한 박스는 지워지지 않았습니다.")
                .font(.subheadline)
            Text(why).font(.caption.monospaced()).foregroundStyle(Color.quiet).textSelection(.enabled).lineLimit(14)
            Button(copied ? "복사했습니다" : "내용 복사") {
                UIPasteboard.general.string = "박스 스캔 \(ScanModel.version)\n\(why)"
                copied = true
            }
            .font(.body.weight(.semibold))
        }
    }
}
