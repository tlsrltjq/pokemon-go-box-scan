#if canImport(Vision)
import Foundation

/// Reads the captured screens and writes them into a folder while the scan runs, so that nothing is lost when the app
/// is stopped. Ten times a second the IV bars, once a second a picture of the screen (when it changed) and its text.
///
/// Everything happens on `queue`; only the text is read on a queue of its own, because one screen takes about a
/// quarter of a second.
final class ScanWriter {
    let folder: URL
    private(set) var manifest: Manifest
    private(set) var pictures = 0
    private(set) var pokemon: [Checklist] = []
    /// Called on `queue` when a Pokémon's checklist changed.
    var changed: (([Checklist]) -> Void)?
    /// Whether the game is in front.
    var behind = false

    /// How much of a processor core the text may take while the game is in front. iOS ends an app behind another one
    /// that uses more than about 80 % of one for a minute.
    private static let textShare = 0.4

    private let queue: DispatchQueue
    private let textQueue = DispatchQueue(label: "boxscan.text", qos: .userInitiated)
    private let reader: ScreenReader
    private let textFile: FileHandle
    private let barFile: FileHandle
    private let encoder = JSONEncoder()

    private var frames: [ScreenReading] = []
    private var readings: [BarReading] = []
    private var latest: Screen?
    private var latestBars: [Bars.Bar]?
    private var savedCopy: [UInt8] = []
    private var savedSecond = -1
    private var waiting = 0
    private var appraisals = 0  // how many the checklists were made with

    init(folder: URL, manifest: Manifest, queue: DispatchQueue, reader: ScreenReader = TextReader()) throws {
        (self.folder, self.manifest, self.queue, self.reader) = (folder, manifest, queue, reader)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        func open(_ name: String) throws -> FileHandle {
            let url = folder.appendingPathComponent(name)
            try Data().write(to: url)
            return try FileHandle(forWritingTo: url)
        }
        textFile = try open(ScanFile.text)
        barFile = try open(ScanFile.bars)
        encoder.outputFormatting = .withoutEscapingSlashes
        self.manifest.recognizer = reader.version
        saveManifest()
    }

    /// One tenth of a second of the scan. `screen` is nil while the phone sends no new frame, which it does not as long
    /// as nothing on the screen moves.
    func tick(_ index: Int, _ screen: Screen?) {
        if let screen {
            latest = screen
            latestBars = screen.bars
        }
        guard let latest else { return }
        manifest.seconds = Double(index + 1) / Double(ScanLimits.ticksPerSecond)
        if let latestBars {
            let reading = BarReading(tick: index, iv: latestBars.map(\.iv), distance: latestBars.map(\.distance))
            readings.append(reading)
            write(reading, to: barFile)
        }
        let second = index / ScanLimits.ticksPerSecond
        if second > savedSecond {
            savedSecond = second
            save(latest, frame: second + 1)
        }
        // An appraisal counts once its bars have settled, without waiting for the next picture.
        if latestBars != nil, settled().count != appraisals { review() }
    }

    /// The capture was interrupted or this app was in front: what was on the screen before says nothing any more.
    func forget() {
        latest = nil
        latestBars = nil
        savedCopy = []
    }

    func measure(_ change: (inout Measurements) -> Void) {
        change(&manifest.measured)
    }

    func saveManifest() {
        try? manifest.encoded().write(to: folder.appendingPathComponent(ScanFile.manifest), options: .atomic)
    }

    /// Reads the screens still waiting, then packs the folder into a file and removes it.
    func finish(to file: URL, completion: @escaping (Result<Manifest, Error>) -> Void) {
        behind = false
        textQueue.async { [self] in
            queue.async { [self] in
                review()
                manifest.pokemon = pokemon
                countCovered()
                saveManifest()
                try? textFile.close()
                try? barFile.close()
                completion(Result {
                    try ScanFile.pack(folder, to: file)
                    try FileManager.default.removeItem(at: folder)
                    return manifest
                })
            }
        }
    }

    private func save(_ screen: Screen, frame: Int) {
        let copy = screen.thumbnail
        if Screen.same(copy, savedCopy) { return }
        let url = folder.appendingPathComponent(ScanFile.picture(frame))
        do {
            try screen.save(to: url)
        } catch {
            measure { $0.textError = "그림 저장: \(error.described)" }
            return
        }
        savedCopy = copy
        pictures += 1
        waiting += 1
        manifest.measured.textWaiting = max(manifest.measured.textWaiting, waiting)
        let behind = self.behind
        textQueue.async { [self] in
            let start = DispatchTime.now(), spent = Processor.seconds
            let result = Result { try autoreleasepool { try reader.read(url, frame: frame) } }
            let seconds = Double(DispatchTime.now().uptimeNanoseconds - start.uptimeNanoseconds) / 1e9
            let chipError = reader.chipError
            queue.async { [self] in
                waiting -= 1
                measure {
                    $0.textChipError = chipError
                    $0.textRuns += 1
                    $0.textRunsBehind += behind ? 1 : 0
                    $0.textSeconds += seconds
                    $0.textSlowest = max($0.textSlowest, seconds)
                }
                switch result {
                case .success(let text):
                    write(text, to: textFile)
                    frames.append(Fields.read(text.lines, frame: frame, width: text.width))
                    review()
                case .failure(let error):
                    measure {
                        $0.textFailures += 1
                        $0.textError = error.described
                    }
                }
            }
            // Without a chip a screen can take seconds of the processor's time. The next ones wait then, and what is
            // left over is read when the scan ends.
            let rest = (Processor.seconds - spent) / Self.textShare - seconds
            if rest > 0, queue.sync(execute: { self.behind }) { Thread.sleep(forTimeInterval: min(rest, 5)) }
        }
    }

    private func settled() -> [Appraisal] { Appraisal.group(readings).filter { $0.iv != nil } }

    private func review() {
        let windows = settled()
        appraisals = windows.count
        let found = Checklist.all(frames, windows)
        if found != pokemon {
            pokemon = found
            changed?(found)
        }
    }

    /// Signs that something lay over the values: a detail screen with its HP but no CP, an appraisal without a name.
    private func countCovered() {
        let details = frames.filter { $0.maxHP != nil }
        let appraised = pokemon.filter { $0.read.contains(.appraisal) }
        measure {
            $0.details = details.count
            $0.detailsUnread = details.filter { $0.cp == nil }.count
            $0.appraised = appraised.count
            $0.appraisedUnread = appraised.filter { $0.species == nil }.count
        }
    }

    private func write(_ value: some Encodable, to file: FileHandle) {
        guard var line = try? encoder.encode(value) else { return }
        line.append(0x0A)
        try? file.write(contentsOf: line)
    }
}

enum Processor {
    /// The time that this app has used on all cores together.
    static var seconds: Double { Double(clock_gettime_nsec_np(CLOCK_PROCESS_CPUTIME_ID)) / 1e9 }
}
#endif
