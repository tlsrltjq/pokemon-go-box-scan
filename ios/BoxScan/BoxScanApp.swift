import SwiftUI

@main
struct BoxScanApp: App {
    @StateObject private var model = ScanModel()
    @StateObject private var trial = Trial()

    var body: some Scene {
        WindowGroup {
            NavigationStack(path: $model.path) {
                Group {
                    if model.phase == .scanning { ScanningView() } else { HomeView() }
                }
                .navigationDestination(for: SavedScan.self) { SavedScanView(scan: $0) }
                .navigationDestination(isPresented: $trial.open) { TrialView() }
            }
            .environmentObject(model)
            .environmentObject(trial)
            .tint(Color.accent)
            #if DEBUG
            .onAppear { Pretend.show(in: model) }
            #endif
            #if SELFTEST
            .task { await trial.selfTestIfAsked() }
            #endif
        }
    }
}

#if DEBUG
/// `-pretend scanning|missed|saved`: made-up content for screenshots in the simulator.
enum Pretend {
    @MainActor static func show(in model: ScanModel) {
        let words = ProcessInfo.processInfo.arguments
        guard let index = words.firstIndex(of: "-pretend"), index + 1 < words.count else { return }
        func pokemon(_ number: Int, _ name: String, _ cp: Int, _ read: Set<Checklist.Screen>,
                     wanted: Set<Checklist.Screen> = [.detail, .moves, .appraisal]) -> Checklist {
            var frame = ScreenReading(frame: number * 20, cp: cp, maxHP: 100, species: name)
            frame.nickname = name
            var made = Checklist.all([frame], [])[0]
            (made.number, made.read, made.wanted) = (number, read, wanted)
            return made
        }
        let all = [
            pokemon(1, "마기라스", 3818, [.detail, .moves, .appraisal]),
            pokemon(2, "토게키스", 3332, [.detail, .appraisal], wanted: [.detail, .appraisal]),
            pokemon(3, "맘모꾸리", 2790, [.detail, .moves]),
            pokemon(4, "한카리아스", 3962, [.detail, .moves]),
        ]
        switch words[index + 1] {
        case "scanning": model.pretend(Array(all.prefix(2)) + [all[3]], scanning: true)
        case "missed": model.pretend(all, scanning: true, missed: all[2])
        case "saved":
            var manifest = Manifest(app: "0.1.0 (1)", system: "iOS 27.2", recognizer: "apple-vision-ko-en/rev4",
                                    created: Date(), allShiny: false)
            manifest.seconds = 192
            manifest.pokemon = all
            manifest.measured = Measurements(
                textRuns: 148, textRunsBehind: 148, textSeconds: 41.4, textSlowest: 0.6, textWaiting: 2, screens: 9120,
                screenFormat: "720×1560 420f", stopped: "사용자가 중지", heat: ["0초 보통", "140초 조금 따뜻함"],
                batteryStart: 0.82, batteryEnd: 0.79, memoryMegabytes: 92, window: "작은 창 열림",
                windowSize: "540×206", details: 40, detailsUnread: 2, appraised: 3, appraisedUnread: 0)
            model.path = [SavedScan(url: URL(fileURLWithPath: "/박스 스캔.boxscan"), manifest: manifest, bytes: 14_200_000)]
        default: break
        }
    }
}
#endif
