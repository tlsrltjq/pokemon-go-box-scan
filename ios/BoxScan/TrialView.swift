import SwiftUI
import UIKit
import WebKit

/// The trial of docs/phone-apps.md 8.7: the computer's Python inside the app. It starts Python, times a raid
/// recommendation and opens one of the computer's web screens. All of it happens on the phone.
@MainActor
final class Trial: ObservableObject {
    enum Python {
        case off, starting
        case on(Engine.Started)
        case failed(String)
    }

    static let rounds = 3

    /// The trial's screen is shown, and over it the web screen of this address.
    @Published var open = false
    @Published var page: String?
    @Published private(set) var python = Python.off
    @Published private(set) var runs: [Engine.Timed.Run] = []
    @Published private(set) var party: [String] = []
    @Published private(set) var timing = false
    @Published private(set) var problem: String?
    /// The app went behind another one while a run was being timed. iOS stops the app there, so that run's time
    /// holds the wait as well.
    @Published private(set) var behind = false
    private var heat: [String] = []

    let pages = Pages(engine: .shared)
    weak var web: WKWebView?

    init() {
        NotificationCenter.default.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil,
                                               queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.wentBehind() }
        }
    }

    private func wentBehind() {
        if timing { behind = true }
    }

    func start() {
        guard case .off = python else { return }
        python = .starting
        Task {
            switch await away({ Engine.shared.start() }) {
            case .success(let started): python = .on(started)
            case .failure(let error): python = .failed(error.localizedDescription)
            }
        }
    }

    /// Calculates the seed's boss a few times, one after another, and keeps how long each took.
    func time() {
        guard case .on(let started) = python, !timing else { return }
        (timing, runs, party, problem, behind) = (true, [], [], nil, false)
        heat = [ProcessInfo.processInfo.thermalState.name]
        UIApplication.shared.isIdleTimerDisabled = true  // a screen that locks would stop the calculation
        let seed = started.seed
        Task {
            for _ in 0..<Self.rounds where problem == nil {
                switch await away({ Result { try Engine.shared.measure(species: seed.boss, tier: seed.tier) } }) {
                case .success(let timed):
                    runs += timed.runs
                    party = timed.party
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
    static func raid(_ seed: Engine.Seed) -> String {
        let plain = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        let boss = seed.boss.addingPercentEncoding(withAllowedCharacters: plain) ?? seed.boss
        return "raid?species=\(boss)&tier=\(seed.tier)"
    }

    /// What to send back after a try on a real phone.
    var record: String {
        var head = "박스 스캔 \(ScanModel.version) · \(Self.device) · iOS \(UIDevice.current.systemVersion)"
        var lines: [String] = []
        switch python {
        case .on(let started):
            head += " · Python \(started.info.python)"
            lines.append("Python 켜기 \(started.loading.plain)초 · 프로그램 준비 \(started.preparing.plain)초"
                         + (started.compiled ? "" : " (새로 깐 뒤 첫 실행)"))
            lines.append("데이터: \(started.seed.words)")
        case .failed(let text): lines.append("Python을 켜지 못함: \(text)")
        case .off, .starting: lines.append("Python을 아직 켜지 않음")
        }
        if case .on(let started) = python, !runs.isEmpty {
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

    #if SELFTEST
    /// Only in a build with the SELFTEST condition, which ios/simulator-test.sh asks for; the app that Xcode
    /// builds has none of it. With BOXSCAN_SELFTEST set: starts Python, times a recommendation, lets the battle
    /// screen calculate one by itself, says each result in a line that begins with SELFTEST, and ends the app.
    /// "SELFTEST SHOT name" asks for a picture of the screen; the app goes on when the file "shot-name" appears in
    /// its temporary folder, or after a minute. Set to "start", it ends as soon as Python is ready.
    func selfTestIfAsked() async {
        guard ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] != nil else { return }
        func say(_ words: String) { fputs("SELFTEST \(words)\n", stderr) }
        func fail(_ why: String) -> Never {
            say("FAILED \(why)")
            exit(1)
        }
        func picture(_ name: String) async {
            // A picture of a simulator can take many seconds on a busy Mac, so the screen stays until it is taken.
            let taken = FileManager.default.temporaryDirectory.appendingPathComponent("shot-\(name)")
            try? FileManager.default.removeItem(at: taken)
            say("SHOT \(name)")
            for _ in 0..<240 where !FileManager.default.fileExists(atPath: taken.path) {
                try? await Task.sleep(for: .milliseconds(250))
            }
        }

        open = true
        start()
        while case .starting = python { try? await Task.sleep(for: .milliseconds(100)) }
        guard case .on(let started) = python else {
            if case .failed(let text) = python { fail("python: \(text)") }
            fail("python did not start")
        }
        say("python \(started.info.python) loading \(started.loading.plain) preparing \(started.preparing.plain)"
            + " compiled \(started.compiled) home \(started.info.home) box \(started.seed.box)"
            + " made-up \(started.seed.madeUp)")
        if ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] == "start" {
            say("DONE")
            exit(0)
        }

        time()
        while timing { try? await Task.sleep(for: .milliseconds(100)) }
        say("runs " + runs.map { "\($0.status):\($0.seconds.plain)" }.joined(separator: " ")
            + " party \(party.count) memory \(DeviceWatch.memory())MB")
        if let problem { fail("measure: \(problem)") }
        guard runs.count == Self.rounds, runs.allSatisfy({ $0.status == 200 }), !party.isEmpty else {
            fail("measure: not every run gave a party")
        }
        for line in record.split(separator: "\n") { say("record \(line)") }
        await picture("trial")

        page = started.info.home + Self.raid(started.seed)
        let look = """
            (() => { const result = document.querySelector("#result"), status = document.querySelector("#status");
            const list = document.querySelector("#raids-status");
            return JSON.stringify({ origin: location.origin, shown: !!result && !result.hidden,
            status: status ? status.textContent : "", members: document.querySelectorAll("#party > *").length,
            list: list ? list.textContent : "?",
            problems: (window.boxscanProblems || []).join(" | "), address: location.href }); })()
            """
        var seen: [String: Any] = [:]
        for _ in 0..<240 {  // two minutes
            try? await Task.sleep(for: .milliseconds(500))
            guard let web, let text = try? await web.evaluateJavaScript(look) as? String,
                  let found = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any]
            else { continue }
            seen = found
            let status = found["status"] as? String ?? ""
            if found["shown"] as? Bool == true || !(status.isEmpty || status.hasPrefix("계산하고")) { break }
        }
        say("page origin \(seen["origin"] ?? "?") shown \(seen["shown"] ?? "?") members \(seen["members"] ?? "?")"
            + " status [\(seen["status"] ?? "?")] list [\(seen["list"] ?? "?")] address \(seen["address"] ?? "?")"
            + " problems [\(seen["problems"] ?? "?")]")
        guard seen["shown"] as? Bool == true, (seen["members"] as? Int ?? 0) > 0,
              seen["origin"] as? String == Pages.origin
        else { fail("the battle screen did not show a party") }
        await picture("raid")
        // The party is further down the page than the first picture reaches.
        _ = try? await web?.evaluateJavaScript(
            "(() => { document.querySelector('#party').scrollIntoView({ block: 'center' }); return 'ok'; })()")
        await picture("party")

        // An address that the server moves, twice (/raids, to the profile's, to its raid page): a web view follows
        // no redirect of a scheme like this one, so each answer is a small page that goes on. The page it ends on
        // is the one that is open now, without the boss in its address.
        var arrived = ""
        if let web, let old = URL(string: Pages.origin + "/raids") {
            web.load(URLRequest(url: old))
            for _ in 0..<60 where arrived.isEmpty {
                try? await Task.sleep(for: .milliseconds(500))
                arrived = (try? await web.evaluateJavaScript(
                    "document.querySelector('#boss-list') && !location.search ? location.pathname : ''")
                    as? String) ?? ""
            }
        }
        say("moved /raids -> \(arrived)")
        guard arrived == started.info.home + "raid" else { fail("a moved address did not arrive") }

        // What that page's button for today's bosses asks for: the app's Python goes to no other computer.
        var refused = "?"
        if let web {
            let ask = "const answer = await fetch('api/raids/current/refresh', { method: 'POST' });"
                + " return answer.status + ' ' + (await answer.json()).detail;"
            refused = (try? await web.callAsyncJavaScript(ask, arguments: [:], in: nil, contentWorld: .page)
                as? String) ?? "?"
        }
        say("refresh \(refused)")
        guard refused.hasPrefix("502 "), refused.contains("받지 않습니다") else { fail("a download was not refused") }

        // More than a page may send (a screen recording is): refused before the app reads it.
        var large = "?"
        if let web {
            let ask = "const answer = await fetch('api/raid/recommend', { method: 'POST',"
                + " headers: { 'Content-Type': 'application/json' }, body: 'x'.repeat(17 * 1024 * 1024) });"
                + " return answer.status + ' ' + (await answer.json()).detail;"
            large = (try? await web.callAsyncJavaScript(ask, arguments: [:], in: nil, contentWorld: .page)
                as? String) ?? "?"
        }
        say("large \(large)")
        guard large.hasPrefix("413 ") else { fail("a body that is too large was not refused") }
        say("DONE")
        exit(0)
    }
    #endif
}

extension Engine.Seed {
    var words: String {
        madeUp ? "지어낸 박스 \(box)마리 · 지어낸 기준 자료" : "내 박스 \(box)마리 · 기준 자료 \(reference)"
    }
}

private extension Double {
    var plain: String { formatted(.number.precision(.fractionLength(2))) }
}

struct TrialView: View {
    @EnvironmentObject private var trial: Trial
    @State private var copied = false

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                about
                if case .on(let started) = trial.python {
                    timing(started)
                    screens(started)
                }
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
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(item: $trial.page) { target in
            WebScreen(pages: trial.pages, target: target) { trial.web = $0 }
                .ignoresSafeArea(edges: .bottom)
                .background(Color.ground)
                .navigationTitle("배틀")
                .navigationBarTitleDisplayMode(.inline)
        }
        .onAppear { trial.start() }
    }

    private var about: some View {
        Card(title: "이 아이폰 안의 Python") {
            switch trial.python {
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
            Text("컴퓨터에서 쓰는 계산 코드가 이 아이폰 안에서 그대로 돕니다. 인터넷도 컴퓨터도 쓰지 않습니다.")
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
        }
    }

    private var buttonName: String {
        if trial.timing { return "계산하는 중 (\(min(trial.runs.count + 1, Trial.rounds))/\(Trial.rounds))" }
        return trial.runs.isEmpty ? "시간 재기" : "다시 재기"
    }

    private func screens(_ started: Engine.Started) -> some View {
        Card(title: "화면") {
            Text("컴퓨터의 배틀 화면을 이 아이폰 안의 Python이 그립니다.").font(.subheadline)
            // Not while a run is timed: a screen's own calculation would share the processor with it.
            Button("배틀 화면 열기") { trial.page = started.info.home + "raid" }
                .font(.body.weight(.semibold))
                .disabled(trial.timing)
            Button("\(started.seed.boss) 추천을 화면에서 계산하기") {
                trial.page = started.info.home + Trial.raid(started.seed)
            }
            .font(.body.weight(.semibold))
            .disabled(trial.timing)
            Text("이 시험에서는 배틀 화면만 봅니다. 스캔 올리기와 새 자료 받기는 아직 아이폰 안에서 되지 않습니다.")
                .font(.footnote)
                .foregroundStyle(Color.quiet)
        }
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
