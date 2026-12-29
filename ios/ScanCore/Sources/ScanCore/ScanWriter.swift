#if canImport(Vision)
import Foundation

/// What a scan has read so far, and how many of its pictures are still to be read.
struct ScanState: Equatable {
    var pokemon: [Checklist] = []
    var unread = 0
    /// The newest screen seems to show this one, which is not in the list yet.
    var newcomer: Checklist?
    /// The reading is so far behind that all of this may well be about a Pokémon that has left the screen.
    var late = false

    /// `newer` are the pictures taken after the newest one that has been read, `stay` is how long the user looks at one
    /// Pokémon. Late when the screen has been newer than what is known for half of that time, until it is a quarter:
    /// two limits, so that what the phone shows does not flicker. One picture alone was only just taken and does not
    /// begin it. Measured with recordings of the game, docs/phone-apps.md, 3.
    static func isLate(_ newer: [Int], stay: Double, already: Bool) -> Bool {
        guard let first = newer.first, let last = newer.last, already || newer.count > 1 else { return false }
        return Double(last - first + 1) >= stay * (already ? 0.25 : 0.5)  // one picture a second
    }

    /// The middle of the last five Pokémon's times, in seconds.
    static func stay(_ pokemon: [Checklist]) -> Double {
        let starts = pokemon.suffix(6).map(\.start)
        let times = zip(starts, starts.dropFirst()).map { $1 - $0 }.sorted()
        return times.isEmpty ? 8 : times[times.count / 2]
    }
}

/// Reads the captured screens and writes them into a folder while the scan runs, so that nothing is lost when the app
/// is stopped. Ten times a second the IV bars, once a second a picture of the screen (when it changed) and its text.
///
/// Everything happens on `queue`; only the text is read on a queue of its own, because one screen takes about a
/// quarter of a second. Without a chip it can take seconds, and the reading gets behind. Then the newest picture comes
/// first, so that the checklist is about the Pokémon on the screen, and the older ones are read when there is time, at
/// the latest when the scan ends.
final class ScanWriter {
    let folder: URL
    private(set) var manifest: Manifest
    private(set) var pictures = 0
    private(set) var state = ScanState()
    /// The number of the first picture whose text is still to be read.
    var firstUnread: Int? { unread.min() }
    /// Called on `queue` when a Pokémon's checklist changed or a picture came or was read.
    var changed: ((ScanState) -> Void)?
    /// Called on `queue` when three pictures in a row could not be written: the phone's storage is full, say.
    var broken: (() -> Void)?
    /// Whether the game is in front.
    var behind = false
    /// Writes a picture. The tests also use one of their own.
    var picture: (Screen, URL) throws -> Void = { try $0.save(to: $1) }

    /// How much of a processor core the text may take while the game is in front. iOS ends an app behind another one
    /// that uses more than about 80 % of one for a minute.
    private static let textShare = 0.4

    private let queue: DispatchQueue
    private let textQueue = DispatchQueue(label: "boxscan.text", qos: .userInitiated)
    private let reader: ScreenReader
    /// The oldest picture is read first: a recording waits for the reader, so nothing has to keep up with it.
    private let inOrder: Bool
    private let textFile: FileHandle
    private let barFile: FileHandle
    private let begunFile: FileHandle  // for the next start, if the app ends: which pictures' text was begun
    private let encoder = JSONEncoder()

    private var frames: [ScreenReading] = []  // in the order of their numbers
    private var readings: [BarReading] = []
    private var unread: [Int] = []  // the numbers of the pictures whose text is not here yet, in order
    private var toRead: [Int] = []  // of these, the ones not begun
    private var latest: Screen?
    private var latestBars: [Bars.Bar]?
    private var savedCopy: [UInt8] = []
    private var savedSecond = -1
    private var unsaved = 0  // pictures in a row that could not be written
    private var cut = false  // something was not written, or not to its end
    private var appraisals = 0  // how many the checklists were made with

    init(folder: URL, manifest: Manifest, queue: DispatchQueue, reader: ScreenReader = TextReader(),
         left: LeftOver? = nil, inOrder: Bool = false) throws {
        (self.folder, self.manifest, self.queue, self.reader) = (folder, manifest, queue, reader)
        self.inOrder = inOrder
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try left?.rewrite(folder)
        func open(_ name: String) throws -> FileHandle {
            let url = folder.appendingPathComponent(name)
            if left == nil || !FileManager.default.fileExists(atPath: url.path) { try Data().write(to: url) }
            let file = try FileHandle(forWritingTo: url)
            _ = try file.seekToEnd()
            return file
        }
        textFile = try open(ScanFile.text)
        barFile = try open(ScanFile.bars)
        begunFile = try open(LeftOver.begun)
        encoder.outputFormatting = .withoutEscapingSlashes
        self.manifest.recognizer = reader.version
        if let left {
            readings = left.bars
            for text in left.text { take(text) }
        }
        saveManifest()
        if let left {
            for frame in left.unread { read(frame) }
            review()
        }
    }

    /// Takes up a scan that the app was ended in the middle of, from its folder: the pictures that were still waiting
    /// are read, then the file is packed and the folder removed. Without a picture in the folder there is no scan, and
    /// the result is nil.
    static func takeUp(_ folder: URL, to file: URL, queue: DispatchQueue, reader: ScreenReader,
                       changed: @escaping (ScanState) -> Void,
                       completion: @escaping (Result<Manifest?, Error>) -> Void) {
        queue.async {
            guard let left = LeftOver(folder) else {
                try? FileManager.default.removeItem(at: folder)
                completion(.success(nil))
                return
            }
            do {
                let writer = try ScanWriter(folder: folder, manifest: left.manifest, queue: queue, reader: reader,
                                            left: left)
                writer.changed = changed
                changed(writer.state)
                writer.finish(to: file) { result in completion(result.map { Optional($0) }) }
            } catch {
                completion(.failure(error))
            }
        }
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
                manifest.pokemon = state.pokemon
                let appraised = state.pokemon.filter { $0.read.contains(.appraisal) }
                manifest.measured.appraised = appraised.count
                manifest.measured.appraisedUnread = appraised.filter { $0.species == nil }.count
                saveManifest()
                try? textFile.close()
                try? barFile.close()
                try? begunFile.close()
                // One line that ends in the middle, and the computer would refuse the whole file.
                if cut { try? LeftOver(folder)?.rewrite(folder) }
                completion(Result {
                    try ScanFile.pack(folder, to: file)
                    // The manifest first: what is left when the app ends in the middle of this is no scan, and the
                    // next start does not put it in the place of the file.
                    try? FileManager.default.removeItem(at: folder.appendingPathComponent(ScanFile.manifest))
                    try? FileManager.default.removeItem(at: folder)
                    return manifest
                })
            }
        }
    }

    /// Gives the scan up: nothing of it is kept, the folder is removed.
    func drop(completion: @escaping () -> Void) {
        toRead = []
        textQueue.async { [self] in  // after the picture that is just being read
            queue.async { [self] in
                for file in [textFile, barFile, begunFile] { try? file.close() }
                try? FileManager.default.removeItem(at: folder)
                completion()
            }
        }
    }

    private func save(_ screen: Screen, frame: Int) {
        let copy = screen.thumbnail
        if Screen.same(copy, savedCopy) { return }
        let url = folder.appendingPathComponent(ScanFile.picture(frame))
        do {
            try picture(screen, url)
        } catch {
            try? FileManager.default.removeItem(at: url)
            measure { $0.textError = "그림 저장: \(error.described)" }
            cut = true
            unsaved += 1
            if unsaved == 3 { broken?() }
            return
        }
        unsaved = 0
        savedCopy = copy
        pictures += 1
        read(frame)
        manifest.measured.textWaiting = max(manifest.measured.textWaiting, unread.count)
        review()
    }

    /// One more picture whose text is to be read.
    private func read(_ frame: Int) {
        unread.append(frame)
        toRead.append(frame)
        textQueue.async { [self] in readNewest() }
    }

    /// On the text's queue, once for every picture.
    private func readNewest() {
        let next = queue.sync { () -> (frame: Int, behind: Bool)? in
            toRead.isEmpty ? nil : (inOrder ? toRead.removeFirst() : toRead.removeLast(), behind)
        }
        guard let next else { return }
        let frame = next.frame
        let url = folder.appendingPathComponent(ScanFile.picture(frame))
        let start = DispatchTime.now(), spent = Processor.seconds
        // Here the next start finds the picture at which the app ended.
        try? begunFile.write(contentsOf: Data("\(frame)\n".utf8))
        let result = Result { try autoreleasepool { try reader.read(url, frame: frame) } }
        let seconds = Double(DispatchTime.now().uptimeNanoseconds - start.uptimeNanoseconds) / 1e9
        let chipError = reader.chipError
        queue.async { [self] in
            unread.removeAll { $0 == frame }
            measure {
                $0.textChipError = chipError
                $0.textRuns += 1
                $0.textRunsBehind += next.behind ? 1 : 0
                $0.textSeconds += seconds
                $0.textSlowest = max($0.textSlowest, seconds)
            }
            switch result {
            case .success(let text):
                write(text, to: textFile)
                take(text)
            case .failure(let error):
                measure {
                    $0.textFailures += 1
                    $0.textError = error.described
                }
            }
            review()
        }
        // Without a chip a screen can take seconds of the processor's time. The next ones wait then, and what is
        // left over is read when the scan ends.
        let rest = (Processor.seconds - spent) / Self.textShare - seconds
        if rest > 0, queue.sync(execute: { self.behind }) { Thread.sleep(forTimeInterval: min(rest, 5)) }
    }

    /// The text of a picture, put where the picture belongs in time.
    private func take(_ text: TextFrame) {
        let reading = Fields.read(text.lines, frame: text.frame, width: text.width)
        let place = frames.lastIndex { $0.frame < reading.frame }
        frames.insert(reading, at: place.map { $0 + 1 } ?? 0)
        // A sign that something lay over the values: a detail screen with its HP but without the CP above it.
        if reading.maxHP != nil, Fields.headShown(text) {
            manifest.measured.details += 1
            if reading.cp == nil { manifest.measured.detailsUnread += 1 }
        }
    }

    private func settled() -> [Appraisal] { Appraisal.group(readings).filter { $0.iv != nil } }

    private func review() {
        let windows = settled()
        appraisals = windows.count
        let pokemon = Checklist.all(frames, windows, unread: unread)
        let newest = frames.last?.frame ?? 0
        let late = ScanState.isLate(unread.filter { $0 > newest }, stay: ScanState.stay(pokemon), already: state.late)
        let found = ScanState(pokemon: pokemon, unread: unread.count,
                              newcomer: Checklist.newcomer(frames, number: pokemon.count + 1), late: late)
        if found != state {
            state = found
            changed?(found)
        }
    }

    private func write(_ value: some Encodable, to file: FileHandle) {
        guard var line = try? encoder.encode(value) else { return }
        line.append(0x0A)
        do { try file.write(contentsOf: line) } catch { cut = true }
    }
}

enum Processor {
    /// The time that this app has used on all cores together.
    static var seconds: Double { Double(clock_gettime_nsec_np(CLOCK_PROCESS_CPUTIME_ID)) / 1e9 }
}
#endif
