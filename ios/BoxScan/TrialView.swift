import SwiftUI
import UIKit

/// The trial of docs/phone-apps.md 8.7: how long this phone takes for a raid recommendation, in the computer's Python
/// inside the app.
@MainActor
final class Trial: ObservableObject {
    static let rounds = 3

    @Published private(set) var runs: [Engine.Timed.Run] = []
    @Published private(set) var party: [String] = []
    @Published private(set) var box: Int?
    @Published private(set) var timing = false
    @Published private(set) var problem: String?
    /// The app went behind another one while a run was being timed. iOS stops the app there, so that run's time
    /// holds the wait as well.
    @Published private(set) var behind = false
    private var heat: [String] = []
    private let program: Program

    init(_ program: Program) {
        self.program = program
        NotificationCenter.default.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil,
                                               queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.wentBehind() }
        }
    }

    private func wentBehind() {
        if timing { behind = true }
    }

    /// Calculates the seed's boss a few times, one after another, and keeps how long each took.
    func time() {
        guard let started = program.started, !timing else { return }
        (timing, runs, party, box, problem, behind) = (true, [], [], nil, nil, false)
        heat = [ProcessInfo.processInfo.thermalState.name]
        UIApplication.shared.isIdleTimerDisabled = true  // a screen that locks would stop the calculation
        let seed = started.seed
        Task {
            for _ in 0..<Self.rounds where problem == nil {
                switch await away({ Result { try Engine.shared.measure(species: seed.boss, tier: seed.tier) } }) {
                case .success(let timed):
                    runs += timed.runs
                    (party, box) = (timed.party, timed.box)
                    problem = timed.detail
                case .failure(let error):
                    problem = error.localizedDescription
                }
                let now = ProcessInfo.processInfo.thermalState.name
                if heat.last != now { heat.append(now) }
            }
            UIApplication.shared.isIdleTimerDisabled = false
            timing = false
        }
    }

    /// The address of the battle screen that calculates the seed's boss as soon as it opens.
    static func raid(_ seed: DataFolder.Seed) -> String {
        "raid?species=\(seed.boss.inAddress)&tier=\(seed.tier)"
    }

    /// What to send back after a try on a real phone.
    var record: String {
        var head = "박스 스캔 \(ScanModel.version) · \(Self.device) · iOS \(UIDevice.current.systemVersion)"
        var lines: [String] = []
        switch program.state {
        case .on(let started):
            head += " · Python \(started.info.python)"
            lines.append("Python 켜기 \(started.loading.plain)초 · 프로그램 준비 \(started.preparing.plain)초"
                         + (started.compiled ? "" : " (새로 깐 뒤 첫 실행)"))
            lines.append("데이터: \(started.seed.words)" + (box.map { " · 잰 박스 \($0)마리" } ?? ""))
        case .failed(let text): lines.append("Python을 켜지 못함: \(text)")
        case .off, .starting: lines.append("Python을 아직 켜지 않음")
        }
        if let started = program.started, !runs.isEmpty {
            let times = runs.map { $0.status == 200 ? "\($0.seconds.plain)초" : "실패(\($0.status))" }
            lines.append("추천 계산(\(started.seed.boss) \(started.seed.tier)성): " + times.joined(separator: " · ")
                         + (party.isEmpty ? "" : " · 파티 \(party.count)마리"))
        }
        if behind { lines.append("재는 동안 앱이 뒤로 갔음: 위 시간에 멈춰 있던 시간이 들어 있음") }
        if let problem { lines.append("오류: \(problem)") }
        if !heat.isEmpty { lines.append("발열: " + heat.joined(separator: " → ")) }
        if ProcessInfo.processInfo.isLowPowerModeEnabled { lines.append("저전력 모드 켜짐") }
        lines.append("메모리 \(DeviceWatch.memory())MB")
        return ([head] + lines).joined(separator: "\n")
    }

    /// "iPhone17,3"; in a simulator the model that it stands for.
    private static let device: String = {
        if let model = ProcessInfo.processInfo.environment["SIMULATOR_MODEL_IDENTIFIER"] { return "\(model) 시뮬레이터" }
        var system = utsname()
        uname(&system)
        return withUnsafeBytes(of: &system.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    }()
}

extension DataFolder.Seed {
    var words: String {
        madeUp ? "지어낸 박스 · 지어낸 기준 자료" : (box > 0 ? "내 박스" : "빈 박스로 시작") + " · 기준 자료 \(reference)"
    }
}

private extension Double {
    var plain: String { formatted(.number.precision(.fractionLength(2))) }
}

struct TrialView: View {
    @EnvironmentObject private var program: Program
    @EnvironmentObject private var trial: Trial
    @State private var copied = false

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                about
                if let started = program.started { timing(started) }
                Card(title: "시험 기록") {
                    Text(trial.record).font(.footnote).foregroundStyle(Color.quiet).textSelection(.enabled)
                    Button(copied ? "복사했습니다" : "기록 복사") {
                        UIPasteboard.general.string = trial.record
                        copied = true
                    }
                    .font(.body.weight(.semibold))
                }
            }
            .padding(16)
        }
        .background(Color.ground)
        .navigationTitle("추천 계산 시험")
        .toolbarTitleDisplayMode(.inline)
    }

    private var about: some View {
        Card(title: "이 아이폰 안의 Python") {
            switch program.state {
            case .off, .starting:
                HStack(spacing: 10) {
                    ProgressView()
                    Text("켜는 중입니다. 앱을 새로 깐 뒤 처음에는 더 걸립니다.").font(.subheadline)
                }
            case .failed(let text):
                Notice(text: "Python을 켜지 못했습니다. 아래 기록을 복사해 보내 주세요.")
                Text(text).font(.caption.monospaced()).foregroundStyle(Color.quiet).textSelection(.enabled)
            case .on(let started):
                Fact("Python", started.info.python)
                Fact("켜는 데", "\((started.loading + started.preparing).plain)초")
                Fact("데이터", started.seed.words)
            }
            Text("컴퓨터에서 쓰는 계산 코드가 이 아이폰 안에서 그대로 돕니다. 계산에는 인터넷도 컴퓨터도 쓰지 않습니다.")
                .font(.footnote)
                .foregroundStyle(Color.quiet)
        }
    }

    private func timing(_ started: Engine.Started) -> some View {
        Card(title: "추천 시간") {
            Text("\(started.seed.boss) \(started.seed.tier)성 레이드 추천을 \(Trial.rounds)번 계산해 걸린 시간을 잽니다. 재는 동안 이 화면을 그대로 두세요.")
                .font(.subheadline)
            ForEach(Array(trial.runs.enumerated()), id: \.offset) { index, run in
                Fact("\(index + 1)번째", run.status == 200 ? "\(run.seconds.plain)초" : "실패(\(run.status))")
            }
            if let problem = trial.problem { Notice(text: problem) }
            if trial.behind { Notice(text: "재는 동안 앱이 뒤로 갔습니다. 멈춰 있던 시간이 들어가 길게 나왔으니 다시 재 주세요.") }
            Button(buttonName) { trial.time() }
                .buttonStyle(MainButton())
                .disabled(trial.timing)
            if !trial.party.isEmpty, !trial.timing {
                Text("추천된 파티: " + trial.party.joined(separator: ", "))
                    .font(.footnote)
                    .foregroundStyle(Color.quiet)
            }
            // Not while a run is timed: a screen's own calculation would share the processor with it.
            Button("배틀 화면에서 계산하기") { program.open(Trial.raid(started.seed)) }
                .font(.body.weight(.semibold))
                .disabled(trial.timing)
        }
    }

    private var buttonName: String {
        if trial.timing { return "계산하는 중 (\(min(trial.runs.count + 1, Trial.rounds))/\(Trial.rounds))" }
        return trial.runs.isEmpty ? "시간 재기" : "다시 재기"
    }
}

private struct Fact: View {
    var name: String, value: String

    init(_ name: String, _ value: String) {
        (self.name, self.value) = (name, value)
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(name).foregroundStyle(Color.quiet)
            Spacer()
            Text(value).multilineTextAlignment(.trailing)
        }
        .font(.subheadline)
    }
}
