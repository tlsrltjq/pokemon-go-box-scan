import ActivityKit
import SwiftUI
import UIKit

/// A scan file in the app's folder, which the Files app shows as "박스 스캔".
struct SavedScan: Identifiable, Hashable {
    var url: URL
    var manifest: Manifest
    var bytes: Int

    var id: String { url.lastPathComponent }
    static func == (a: SavedScan, b: SavedScan) -> Bool { a.id == b.id }
    func hash(into hasher: inout Hasher) { hasher.combine(id) }

    var title: String { manifest.created.formatted(Self.day) }
    private static let day = Date.FormatStyle(locale: Locale(identifier: "ko_KR"))
        .month(.wide).day().weekday(.abbreviated).hour().minute()
}

/// Runs a scan from the start button to the saved file.
@MainActor
final class ScanModel: ObservableObject {
    enum Phase { case home, starting, scanning, saving }

    @Published private(set) var phase = Phase.home
    @Published private(set) var pokemon: [Checklist] = []
    @Published private(set) var missed: Checklist?
    /// The game is in front, so the screen is being read.
    @Published private(set) var reading = false
    @Published private(set) var started: Date?
    @Published private(set) var saved: [SavedScan] = []
    /// Why the last scan did not start or ended by itself.
    @Published var message: String?
    @Published var path: [SavedScan] = []

    @AppStorage("sound") var sound = true
    @AppStorage("window") var shape = StatusWindow.Shape.small
    @AppStorage("island") var island = true
    /// Not remembered: it is about this one scan.
    @Published var allShiny = false

    let window = StatusWindow()
    private let sounds = Sounds()
    private var signals = Signals()
    private var capture: ScreenCapture?
    private var runner: ScanRunner?
    private var activity: Activity<ScanActivity>?
    private var shown: ScanActivity.ContentState?
    private var device: DeviceWatch?
    private var file: URL?
    private var background = UIBackgroundTaskIdentifier.invalid

    init() {
        for (name, front) in [(UIApplication.didEnterBackgroundNotification, false),
                              (UIApplication.willEnterForegroundNotification, true)] {
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.appIsInFront(front) }
            }
        }
        window.noted = { [weak self] state, size in
            self?.runner?.measure {
                $0.window = state
                if let size { $0.windowSize = size }
            }
        }
        recover()
        load()
    }

    // MARK: - A scan

    func start() {
        guard phase == .home else { return }
        message = ScreenCapture.unavailable
        guard message == nil else { return }
        (pokemon, missed, signals, shown) = ([], nil, Signals(), nil)
        phase = .starting
        do {
            try sounds.begin()
            let created = Date()
            let name = "박스 스캔 " + Self.stamp.string(from: created)
            file = Self.folder.appendingPathComponent(name).appendingPathExtension("boxscan")
            let runner = try ScanRunner(
                folder: Self.working.appendingPathComponent(name),
                manifest: Manifest(app: Self.version, system: "iOS \(UIDevice.current.systemVersion)",
                                   recognizer: "", created: created, allShiny: allShiny))
            runner.changed = { [weak self] found in
                DispatchQueue.main.async { self?.update(found) }
            }
            runner.limit = { [weak self] in
                DispatchQueue.main.async {
                    self?.finish("10분을 다 읽어서 저장했습니다. 이어서 하려면 다시 시작해 주세요.", alone: true)
                }
            }
            self.runner = runner
        } catch {
            fail("스캔을 준비하지 못했습니다: \(error.localizedDescription)")
            return
        }
        window.prepare(shape)
        let opening = shape == .none ? shape.name : "\(shape.name) 안 열림"
        runner?.measure { $0.window = opening }

        let capture = ScreenCapture()
        capture.screen = { [weak runner = self.runner] in runner?.offer($0) }
        capture.started = { [weak self] source in DispatchQueue.main.async { self?.captureStarted(source) } }
        capture.ended = { [weak self] end in DispatchQueue.main.async { self?.captureEnded(end) } }
        self.capture = capture
        capture.choose()
    }

    func stop() {
        guard phase == .scanning else { return }
        finish(nil, alone: false)
    }

    private func captureStarted(_ source: String) {
        guard phase == .starting else { return }
        phase = .scanning
        started = Date()
        if let runner {
            device = DeviceWatch(runner)
            runner.measure { $0.source = source }
        }
        if island, ActivityAuthorizationInfo().areActivitiesEnabled {
            activity = try? Activity.request(attributes: ScanActivity(),
                                             content: ActivityContent(state: .init(), staleDate: nil))
        }
        show(.init())
        appIsInFront(UIApplication.shared.applicationState != .background)
    }

    private func captureEnded(_ end: CaptureEnd) {
        switch phase {
        case .starting: fail(end.byUser ? nil : end.message)
        case .scanning: finish(end.message + " 읽은 데까지 저장했습니다.", alone: true)
        case .home, .saving: break
        }
    }

    private func appIsInFront(_ front: Bool) {
        guard phase == .scanning else { return }
        reading = !front
        runner?.read(!front)
        if !front { window.check() }
    }

    private func update(_ found: [Checklist]) {
        pokemon = found
        guard phase == .scanning, let progress = ScanProgress(found) else { return }
        let signal = signals.next(progress)
        missed = signal.missed
        if sound, let tone = signal.sound {
            sounds.play(tone == .tick ? .tick : tone == .chime ? .chime : .missed)
        }
        show(progress.current.state(missed: missed))
    }

    private func show(_ state: ScanActivity.ContentState) {
        guard state != shown else { return }
        shown = state
        window.show(state)
        if let activity { Task { await activity.update(ActivityContent(state: state, staleDate: nil)) } }
    }

    /// `alone`: the scan ended without the user asking for it in this app, so a sound says so.
    private func finish(_ reason: String?, alone: Bool) {
        guard phase == .scanning, let runner, let file else { return }
        phase = .saving
        reading = false
        message = reason
        if alone, sound { sounds.play(.ended) }
        device?.stop()
        device = nil
        let stopped = reason ?? "사용자가 중지"
        runner.measure { $0.stopped = stopped }
        capture?.stop()
        capture = nil
        window.close()
        endActivity()
        // The app may be behind the game, without the capture that kept it running.
        background = UIApplication.shared.beginBackgroundTask { [weak self] in self?.mayRest() }
        runner.finish(to: file) { result in
            DispatchQueue.main.async { [self] in
                self.runner = nil
                phase = .home
                sounds.end()
                load()
                switch result {
                case .success: path = saved.filter { $0.url.lastPathComponent == file.lastPathComponent }
                case .failure(let error): message = "저장하지 못했습니다: \(error.localizedDescription)"
                }
                mayRest()
            }
        }
    }

    private func mayRest() {
        UIApplication.shared.endBackgroundTask(background)
        background = .invalid
    }

    private func fail(_ reason: String?) {
        message = reason
        phase = .home
        capture = nil
        window.close()
        sounds.end()
        if let runner, let file {
            runner.finish(to: file) { _ in try? FileManager.default.removeItem(at: file) }
        }
        runner = nil
    }

    private func endActivity() {
        guard let activity else { return }
        self.activity = nil
        Task { await activity.end(nil, dismissalPolicy: .immediate) }
    }

    // MARK: - Saved files

    private static let folder = URL.documentsDirectory
    private static let working = URL.applicationSupportDirectory.appendingPathComponent("scans")
    private static let stamp: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd HHmmss"
        return formatter
    }()
    private static let version: String = {
        let info = Bundle.main.infoDictionary ?? [:]
        return "\(info["CFBundleShortVersionString"] ?? "?") (\(info["CFBundleVersion"] ?? "?"))"
    }()

    func load() {
        let files = (try? FileManager.default.contentsOfDirectory(
            at: Self.folder, includingPropertiesForKeys: [.fileSizeKey])) ?? []
        saved = files.filter { $0.pathExtension == "boxscan" }.compactMap { url -> SavedScan? in
            guard let manifest = try? ScanFile.manifest(of: url) else { return nil }
            let bytes = (try? url.resourceValues(forKeys: [.fileSizeKey]))?.fileSize ?? 0
            return SavedScan(url: url, manifest: manifest, bytes: bytes)
        }.sorted { $0.manifest.created > $1.manifest.created }
    }

    func delete(_ scan: SavedScan) {
        try? FileManager.default.removeItem(at: scan.url)
        path = []
        load()
    }

    /// A scan the app was stopped in the middle of: what was read until then becomes a file.
    private func recover() {
        for activity in Activity<ScanActivity>.activities {
            Task { await activity.end(nil, dismissalPolicy: .immediate) }
        }
        let folders = (try? FileManager.default.contentsOfDirectory(at: Self.working, includingPropertiesForKeys: nil))
            ?? []
        for folder in folders {
            let manifest = folder.appendingPathComponent(ScanFile.manifest)
            if var found = (try? Data(contentsOf: manifest)).flatMap({ try? Manifest($0) }), found.seconds > 0 {
                found.measured.stopped = "앱이 도중에 꺼짐"
                try? found.encoded().write(to: manifest)
                let name = folder.lastPathComponent
                try? ScanFile.pack(folder, to: Self.folder.appendingPathComponent(name).appendingPathExtension("boxscan"))
                message = "지난 스캔 도중에 앱이 꺼졌습니다. 그때까지 읽은 것은 아래에 저장해 두었습니다."
            }
            try? FileManager.default.removeItem(at: folder)
        }
    }

    #if DEBUG
    /// Made-up scans, for looking at the screens in the simulator.
    func pretend(_ pokemon: [Checklist], scanning: Bool, missed: Checklist? = nil) {
        (self.pokemon, self.missed) = (pokemon, missed)
        if scanning {
            (phase, started) = (.scanning, Date(timeIntervalSinceNow: -72))
            window.prepare(shape)
            if let last = pokemon.last { show(last.state(missed: missed)) }
        }
    }
    #endif
}

extension Checklist {
    /// The appraisal's line names the species; the detail screen only shows the nickname.
    var name: String? { species ?? nickname }

    func state(missed: Checklist?) -> ScanActivity.ContentState {
        .init(name: name,
              screens: Screen.allCases.filter { wanted.contains($0) || $0 == .moves }
                .map { ScreenMark(name: $0.name, read: read.contains($0)) },
              complete: complete,
              missed: missed.map { "앞 포켓몬: \($0.missing.map(\.name).joined(separator: "·")) 못 읽음" },
              count: number)
    }
}

extension Checklist.Screen {
    var name: String {
        switch self {
        case .detail: "상세"
        case .moves: "기술"
        case .appraisal: "조사"
        case .maxMoves: "맥스"
        }
    }
}

/// Heat, battery, processor and memory while a scan runs, every five seconds.
@MainActor
final class DeviceWatch {
    private let runner: ScanRunner
    private let start = Date()
    private var spent: [(at: Date, seconds: Double)] = []
    private var timer: Timer?

    init(_ runner: ScanRunner) {
        self.runner = runner
        UIDevice.current.isBatteryMonitoringEnabled = true
        look()
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.look() }
        }
    }

    func stop() {
        look()
        timer?.invalidate()
        UIDevice.current.isBatteryMonitoringEnabled = false
    }

    private func look() {
        let level = Double(UIDevice.current.batteryLevel), state = UIDevice.current.batteryState
        let heat = ProcessInfo.processInfo.thermalState.name, seconds = Int(Date().timeIntervalSince(start))
        let memory = Self.memory(), now = Date()
        spent.append((now, Processor.seconds))
        let average = share(since: spent[0])
        let long = now.timeIntervalSince(spent[0].at) >= 30  // the first seconds alone say little
        let minute = long ? share(since: spent.last { now.timeIntervalSince($0.at) >= 60 } ?? spent[0]) : 0
        runner.measure {
            if level >= 0 {
                $0.batteryStart = $0.batteryStart ?? level
                $0.batteryEnd = level
            }
            $0.charging = $0.charging || state == .charging || state == .full
            if $0.heat.last?.hasSuffix("초 " + heat) != true { $0.heat.append("\(seconds)초 \(heat)") }
            $0.processorAverage = average
            $0.processorBusiest = max($0.processorBusiest, minute)
            $0.memoryMegabytes = max($0.memoryMegabytes, memory)
        }
    }

    /// Percent of one processor core from then until the last look.
    private func share(since then: (at: Date, seconds: Double)) -> Int {
        guard let last = spent.last, last.at.timeIntervalSince(then.at) > 4 else { return 0 }
        return Int((last.seconds - then.seconds) / last.at.timeIntervalSince(then.at) * 100)
    }

    /// What the system counts against this app, in MB.
    private static func memory() -> Int {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        let result = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count)
            }
        }
        return result == KERN_SUCCESS ? Int(info.phys_footprint / 1_048_576) : 0
    }
}

extension ProcessInfo.ThermalState {
    var name: String {
        switch self {
        case .nominal: "보통"
        case .fair: "조금 따뜻함"
        case .serious: "뜨거움"
        case .critical: "매우 뜨거움"
        @unknown default: "알 수 없음"
        }
    }
}
