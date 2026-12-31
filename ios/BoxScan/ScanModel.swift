import ActivityKit
import PhotosUI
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

    static let day = Date.FormatStyle(locale: Locale(identifier: "ko_KR"))
        .month(.wide).day().weekday(.abbreviated).hour().minute()
    /// Without the day of the week: beside the buttons of a bar there is no room for it (12월 30일 오전 10:09).
    static let short = Date.FormatStyle(locale: Locale(identifier: "ko_KR")).month(.wide).day().hour().minute()
}

/// Runs a scan from the start button to the saved file.
@MainActor
final class ScanModel: ObservableObject {
    /// `recording`: a recording is read in place of the screen.
    enum Phase { case home, starting, scanning, saving, recording }

    /// What the app remembers of a scan beside its file, by the file's name.
    struct Note: Codable, Equatable {
        /// Whose box it is for: the profile that was shown when the scan began.
        var profile: String?
        /// The user has looked at it and is done with it.
        var done = false
        /// What the program said of it last. The list shows that until the program has started.
        var known: Program.Scan?
    }

    @Published private(set) var phase = Phase.home { didSet { if phase != oldValue { turned() } } }
    @Published private(set) var pokemon: [Checklist] = []
    @Published private(set) var missed: Checklist?
    /// Pictures whose text is still to be read: when the reading gets behind, the rest is read when the scan is over.
    @Published private(set) var unread = 0
    /// While saving or reading a recording: it is one from before, which the app was ended in the middle of.
    @Published private(set) var leftOver = false
    /// How far a recording was read.
    @Published private(set) var progress = RecordingReader.Progress()
    /// The game is in front, so the screen is being read.
    @Published private(set) var reading = false
    @Published private(set) var started: Date?
    @Published private(set) var saved: [SavedScan] = []
    @Published private(set) var notes = ScanModel.keptNotes()
    /// Why the last scan did not start or ended by itself.
    @Published var message: String?
    /// Called when a scan has become a file, and whenever the files were read again.
    var ended: (SavedScan) -> Void = { _ in }
    var loaded: () -> Void = {}
    /// Called when a scan begins or is over.
    var turned: () -> Void = {}

    @AppStorage("sound") var sound = true
    // Not the older key "window": the upright strip shall come up where another shape was chosen before it existed.
    @AppStorage("windowShape") var shape = StatusWindow.Shape.side
    @AppStorage("island") var island = true
    /// Not remembered: it is about this one scan.
    @Published var allShiny = false

    let window = StatusWindow()
    private let sounds = Sounds()
    private var signals = Signals()
    private var capture: ScreenCapture?
    private var runner: ScanRunner?
    private var recording: RecordingReader?
    private var bringing: Task<Void, Never>?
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
        takeUp()
        load()
    }

    // MARK: - A scan

    func start(for profile: String?) {
        guard phase == .home else { return }
        message = ScreenCapture.unavailable
        guard message == nil else { return }
        (pokemon, missed, unread, signals, shown) = ([], nil, 0, Signals(), nil)
        phase = .starting
        do {
            try sounds.begin()
            let new = newScan(for: profile)
            file = new.file
            let runner = try ScanRunner(folder: new.folder, manifest: new.manifest)
            runner.changed = { [weak self] state in
                DispatchQueue.main.async { self?.update(state) }
            }
            runner.limit = { [weak self] in
                DispatchQueue.main.async {
                    self?.finish("10분이 다 되어 스캔을 끝냈습니다.", advice: "이어서 하려면 다시 시작해 주세요.")
                }
            }
            runner.broken = { [weak self] in
                DispatchQueue.main.async {
                    self?.finish("화면을 저장하지 못해 스캔을 끝냈습니다.", advice: "아이폰의 저장 공간을 확인해 주세요.")
                }
            }
            self.runner = runner
        } catch {
            fail("스캔을 준비하지 못했습니다: \(error.plain)")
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

    func stop() { finish(nil) }

    /// Where a new scan is made and where its file goes. Remembers whose box it is for.
    private func newScan(for profile: String?) -> (folder: URL, file: URL, manifest: Manifest) {
        let created = Date(), name = "박스 스캔 " + Self.stamp.string(from: created)
        note(name + ".boxscan") { $0.profile = profile }
        return (Self.working.appendingPathComponent(name),
                Self.folder.appendingPathComponent(name).appendingPathExtension("boxscan"),
                Manifest(app: Self.version, system: "iOS \(UIDevice.current.systemVersion)", recognizer: "",
                         created: created, allShiny: allShiny))
    }

    private func captureStarted(_ source: String) {
        guard phase == .starting else { return }
        phase = .scanning
        started = Date()
        if let runner {
            device = DeviceWatch { [weak runner] in runner?.measure($0) }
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
        case .scanning: finish(end.message)
        case .home, .saving, .recording: break
        }
    }

    private func appIsInFront(_ front: Bool) {
        recording?.rest(!front)
        if front, phase == .home { load() }  // the Files app shows the same folder: scans may have come or gone there
        guard phase == .scanning else { return }
        reading = !front
        runner?.read(!front)
        if !front { window.check() }
    }

    private func update(_ state: ScanState) {
        (pokemon, unread) = (state.pokemon, state.unread)
        guard phase == .scanning else { return }
        guard !state.late, state.newcomer == nil, let progress = ScanProgress(state.pokemon) else {
            // No sound as long as it is not certain which Pokémon is on the screen.
            missed = nil
            let newcomer = state.late ? nil : state.newcomer
            show(newcomer?.state(missed: nil) ?? .init(late: state.late))
            return
        }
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

    /// `reason`: why the scan ended without the user asking for it in this app, which a sound tells too. `advice` goes
    /// with it once the scan is saved.
    private func finish(_ reason: String?, advice: String? = nil) {
        guard phase == .scanning, let runner, let file else { return }
        phase = .saving
        reading = false
        message = reason
        if reason != nil, sound { sounds.play(.ended) }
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
                case .success:
                    if let reason {
                        message = [reason, "읽은 데까지 저장했습니다.", advice].compactMap { $0 }.joined(separator: " ")
                    }
                    if let scan = saved.first(where: { $0.id == file.lastPathComponent }) { ended(scan) }
                case .failure(let error): message = "저장하지 못했습니다: \(error.plain) \(Self.kept)"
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

    // MARK: - A recording

    /// Reads a recording that was chosen in Photos, in place of the screen.
    func read(_ chosen: PhotosPickerItem, for profile: String?) {
        guard phase == .home else { return }
        (message, pokemon, unread, progress) = (nil, [], 0, .init())
        phase = .recording
        bringing = Task {
            let brought = await Result { try await chosen.loadTransferable(type: Movie.self) }
            let movie = try? brought.get()?.file
            guard !Task.isCancelled else {
                if let movie { try? FileManager.default.removeItem(at: movie) }
                return
            }
            phase = .home
            if let movie { return read(movie, for: profile) }
            if case .failure(let error) = brought, error.isFullStorage {
                message = "아이폰의 저장 공간이 모자라 영상을 가져오지 못했습니다. 공간을 비운 뒤 다시 골라 주세요."
            } else {
                message = "영상을 가져오지 못했습니다. iCloud에만 있는 영상이면 사진 앱에서 한 번 열어 내려받은 뒤 다시 골라 주세요."
            }
        }
    }

    /// `movie` is the app's own copy. It goes when it has been read.
    func read(_ movie: URL, for profile: String?) {
        guard phase == .home else { return }
        (message, pokemon, unread, progress) = (nil, [], 0, .init())
        let new = newScan(for: profile)
        do {
            // In the scan's folder, so that the next start goes on with it when the app is ended in the middle.
            try FileManager.default.createDirectory(at: new.folder, withIntermediateDirectories: true)
            let place = new.folder.appendingPathComponent(RecordingReader.name).appendingPathExtension(movie.pathExtension)
            try FileManager.default.moveItem(at: movie, to: place)
            run(try RecordingReader(place, folder: new.folder, manifest: new.manifest), to: new.file)
        } catch {
            try? FileManager.default.removeItem(at: movie)
            try? FileManager.default.removeItem(at: new.folder)
            message = "영상을 읽을 준비를 하지 못했습니다: \(error.plain)"
        }
    }

    private func run(_ recording: RecordingReader, to file: URL) {
        (self.recording, self.file, phase) = (recording, file, .recording)
        UIApplication.shared.isIdleTimerDisabled = true  // a phone that locks its screen would stop the reading
        device = DeviceWatch { [weak recording] in recording?.measure($0) }
        recording.changed = { [weak self] state, progress in
            DispatchQueue.main.async {
                guard let self, self.phase == .recording else { return }
                (self.pokemon, self.unread, self.progress) = (state.pokemon, state.unread, progress)
            }
        }
        recording.read(to: file) { result in
            let broken = recording.broken
            DispatchQueue.main.async { [self] in recordingEnded(broken, result, file) }
        }
    }

    /// Ends the reading of a recording: what was read so far becomes the scan, or nothing is kept.
    func stopRecording(keeping: Bool) {
        guard phase == .recording else { return }
        if let recording { return recording.stop(keeping: keeping) }
        bringing?.cancel()  // it is not here yet
        phase = .home
    }

    /// `broken`: why it is not all that the recording holds.
    private func recordingEnded(_ broken: RecordingReader.Refusal?, _ result: Result<Manifest, Error>, _ file: URL) {
        device?.stop()
        (device, recording) = (nil, nil)
        UIApplication.shared.isIdleTimerDisabled = false
        phase = .home
        leftOver = false
        load()
        switch result {
        case .success(let manifest):
            if let broken {
                let until = manifest.seconds.spelled  // the scan's own record tells the cause (SavedScanView)
                message = broken == .full ? "\(broken.localizedDescription) 영상의 \(until)까지 읽은 것은 저장했습니다."
                    : "영상을 끝까지 읽지 못해 \(until)까지 읽은 것만 저장했습니다. 사진 앱에서 영상이 끝까지 나오는지 확인해 주세요."
            } else if let whole = manifest.measured.recording?.length, whole > Double(ScanLimits.maxSeconds) + 1 {
                message = "영상이 \(ScanLimits.maxSeconds / 60)분보다 길어 앞의 \(ScanLimits.maxSeconds / 60)분만 읽었습니다. 뒷부분은 사진 앱에서 잘라 따로 골라 주세요."
            }
            if let scan = saved.first(where: { $0.id == file.lastPathComponent }) { ended(scan) }
        case .failure(let why as RecordingReader.Refusal):
            if why != .dropped { message = why.localizedDescription }
        case .failure(let error): message = "저장하지 못했습니다: \(error.plain) \(Self.kept)"
        }
    }

    // MARK: - Saved files

    private static let folder = URL.documentsDirectory
    private static let working = URL.applicationSupportDirectory.appendingPathComponent("scans")
    private static let kept = "찍은 화면은 지우지 않았으니, 저장 공간을 확인하고 앱을 껐다가 다시 열어 주세요."
    private static let stamp: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd HHmmss"
        return formatter
    }()
    static let version: String = {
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
        loaded()
    }

    func delete(_ scan: SavedScan) {
        try? FileManager.default.removeItem(at: scan.url)
        notes[scan.id] = nil
        keepNotes()
        load()
    }

    func note(_ name: String, _ change: (inout Note) -> Void) {
        var note = notes[name] ?? Note()
        change(&note)
        guard note != notes[name] else { return }
        notes[name] = note
        keepNotes()
    }

    /// What the program says of a profile's scans. One that it is reading keeps what was said of it before.
    func note(_ scans: [Program.Scan], of profile: String) {
        let known = Dictionary(scans.map { ($0.filename, $0) }, uniquingKeysWith: { first, _ in first })
        var notes = notes
        for (name, note) in notes where note.profile == profile && known[name]?.busy != true {
            notes[name]?.known = known[name]
        }
        guard notes != self.notes else { return }
        self.notes = notes
        keepNotes()
    }

    private static func keptNotes() -> [String: Note] {
        UserDefaults.standard.data(forKey: "scans")
            .flatMap { try? JSONDecoder().decode([String: Note].self, from: $0) } ?? [:]
    }

    private func keepNotes() {
        UserDefaults.standard.set(try? JSONEncoder().encode(notes), forKey: "scans")
    }

    /// Scans that the app was ended in the middle of. Their pictures that were still waiting are read now, and then
    /// each becomes a file. When the app is ended in this too, the next start goes on where it was.
    private func takeUp() {
        for activity in Activity<ScanActivity>.activities {
            Task { await activity.end(nil, dismissalPolicy: .immediate) }
        }
        let folders = (try? FileManager.default.contentsOfDirectory(at: Self.working, includingPropertiesForKeys: nil))
            ?? []
        guard !folders.isEmpty else { return }
        phase = .saving
        leftOver = true
        Task {
            var rest = folders.sorted { $0.lastPathComponent < $1.lastPathComponent }
            // A recording goes on after the others. One that cannot is a scan that was cut off, like them.
            if let folder = rest.first(where: { RecordingReader.movie(in: $0) != nil }) {
                recording = await away { try? RecordingReader.takeUp(folder) }
                if recording != nil {
                    rest.removeAll { $0 == folder }
                    file = Self.folder.appendingPathComponent(folder.lastPathComponent).appendingPathExtension("boxscan")
                }
            }
            takeUp(rest, DispatchQueue(label: "boxscan.left", qos: .userInitiated), TextReader(), count: 0, problem: nil)
        }
    }

    /// One folder after the other. `count` of them became files; `problem` is why another one did not.
    private func takeUp(_ folders: [URL], _ queue: DispatchQueue, _ reader: TextReader, count: Int, problem: Error?) {
        guard let folder = folders.first else {
            tookUp(count, problem)
            return
        }
        let rest = Array(folders.dropFirst())
        let file = Self.folder.appendingPathComponent(folder.lastPathComponent).appendingPathExtension("boxscan")
        ScanWriter.takeUp(folder, to: file, queue: queue, reader: reader, changed: { [weak self] state in
            DispatchQueue.main.async { self?.update(state) }
        }, completion: { result in
            DispatchQueue.main.async { [self] in
                switch result {
                case .success(let manifest):
                    takeUp(rest, queue, reader, count: count + (manifest == nil ? 0 : 1), problem: problem)
                case .failure(let error):
                    takeUp(rest, queue, reader, count: count, problem: error)
                }
            }
        })
    }

    private func tookUp(_ count: Int, _ problem: Error?) {
        phase = .home
        leftOver = false
        (pokemon, unread) = ([], 0)
        if count > 0 {
            message = "지난 스캔이 끝나기 전에 앱이 꺼졌습니다. 그때까지 찍은 화면을 읽어 아래 ‘확인할 스캔’에 두었습니다."
        }
        if let problem { message = "지난 스캔을 저장하지 못했습니다: \(problem.plain) \(Self.kept)" }
        load()
        if let recording, let file {
            leftOver = true
            run(recording, to: file)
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

    func pretend(saved scan: SavedScan) {
        saved = [scan]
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
              missed: missed.map { $0.missing.map(\.name).joined(separator: "·") },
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
    private let measure: (@escaping (inout Measurements) -> Void) -> Void
    private let start = Date()
    private var spent: [(at: Date, seconds: Double)] = []
    private var timer: Timer?

    init(_ measure: @escaping (@escaping (inout Measurements) -> Void) -> Void) {
        self.measure = measure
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
        measure {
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
    nonisolated static func memory() -> Int {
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
