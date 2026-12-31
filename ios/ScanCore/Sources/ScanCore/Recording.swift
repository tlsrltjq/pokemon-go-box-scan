#if canImport(Vision)
import AVFoundation
import Foundation

/// Reads a recording of the screen, as the iPhone's own screen recording makes it, in place of the live screen. What
/// was on the screen at every tenth of a second goes to the same writer, so an ordinary scan comes of it. The text sets
/// the pace: the recording is decoded only a little ahead of it.
///
/// The recording lies in the scan's folder. When the app is ended in the middle, `takeUp` goes on with it.
///
/// What changes here is used on `queue` only, or under the lock of `state`.
final class RecordingReader: @unchecked Sendable {
    /// How far the reading is, in seconds of the recording. Everything before `seconds` has been read.
    struct Progress: Equatable {
        var seconds = 0.0
        /// How long the part is that is read; 0 until that is known.
        var all = 0.0
    }

    struct Refusal: LocalizedError, Equatable {
        var errorDescription: String?

        init(_ text: String) { errorDescription = text }

        static let unreadable = Refusal("영상을 열 수 없습니다. 아이폰의 화면 기록으로 찍은 영상인지 확인해 주세요.")
        static let wide = Refusal("가로로 찍힌 영상은 읽을 수 없습니다. 아이폰을 세로로 두고 찍은 영상을 골라 주세요.")
        static let full = Refusal("읽은 화면을 저장하지 못했습니다. 아이폰의 저장 공간을 확인해 주세요.")
        /// The user did not want it any more.
        static let dropped = Refusal("영상 읽기를 그만두었습니다.")
    }

    /// Called on the scan's own queue when more has been read.
    var changed: ((ScanState, Progress) -> Void)?
    /// What went wrong before the end of the recording. What had been read until then became the scan.
    private(set) var broken: Refusal?

    /// So many pictures may wait for their text while the recording is decoded further.
    var ahead = 8
    /// So many seconds of a recording are read.
    var longest = ScanLimits.maxSeconds
    /// So often the same place is tried again when the decoder gives up.
    private static let tries = 3
    /// The file that holds the places where the reading began, a line each: one more at every start of the app.
    private static let begun = "recording-begun"

    private enum Wish { case go, rest, enough, drop }

    private let movie: AVURLAsset
    private let queue = DispatchQueue(label: "boxscan.scan", qos: .userInitiated)
    private let decoding = DispatchQueue(label: "boxscan.recording", qos: .userInitiated)
    private let writer: ScanWriter
    private let first: Int  // the tick to begin with
    private var progress = Progress()  // of the decoder

    private let state = NSCondition()
    private var wish = Wish.go
    private var waiting = 0
    private var full = false
    private var began = Date()  // later by the time in which the app was not in front
    private var rested: Date?

    /// `movie` has to be in `folder` already.
    init(_ movie: URL, folder: URL, manifest: Manifest, reader: ScreenReader = TextReader(),
         left: LeftOver? = nil) throws {
        self.movie = AVURLAsset(url: movie)
        first = Self.place(left)
        progress.seconds = Double(first) / Double(ScanLimits.ticksPerSecond)
        writer = try ScanWriter(folder: folder, manifest: manifest, queue: queue, reader: reader, left: left,
                                inOrder: true)
        writer.changed = { [weak self] _ in self?.tell() }
        writer.broken = { [weak self] in self?.change { self?.full = true } }
    }

    /// Writes a picture (ScanWriter.picture).
    var picture: (Screen, URL) throws -> Void {
        get { writer.picture }
        set { writer.picture = newValue }
    }

    /// Goes on with a recording that the app was ended in the middle of. Nil when `folder` holds none, or when the
    /// app ended twice at the same place of it: then what was read before that is an ordinary cut-off scan.
    static func takeUp(_ folder: URL, reader: ScreenReader = TextReader()) throws -> RecordingReader? {
        guard let movie = movie(in: folder) else { return nil }
        let left = LeftOver(folder), begun = (try? String(contentsOf: folder.appendingPathComponent(begun), encoding: .utf8))
        let manifest = left?.manifest
            ?? (try? Manifest(Data(contentsOf: folder.appendingPathComponent(ScanFile.manifest))))
        guard let manifest, (begun ?? "").split(separator: "\n").filter({ $0 == "\(place(left))" }).count < 2 else {
            try? FileManager.default.removeItem(at: movie)
            return nil
        }
        return try RecordingReader(movie, folder: folder, manifest: manifest, reader: reader, left: left)
    }

    /// The tick at which the reading goes on.
    private static func place(_ left: LeftOver?) -> Int {
        Int(((left?.manifest.seconds ?? 0) * Double(ScanLimits.ticksPerSecond)).rounded(.up))
    }

    /// The recording in a scan's folder.
    static func movie(in folder: URL) -> URL? {
        let files = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        return files?.first { $0.deletingPathExtension().lastPathComponent == name }
    }

    /// What the recording is called in the scan's folder, without the ending that tells its kind.
    static let name = "recording"

    /// An app that is not in front may not use the decoder. Reading goes on at the same place afterwards.
    func rest(_ on: Bool) {
        change {
            guard wish == .go || wish == .rest else { return }
            wish = on ? .rest : .go
            if on {
                rested = rested ?? Date()
            } else if let rested {
                began += Date().timeIntervalSince(rested)
                self.rested = nil
            }
        }
    }

    /// Ends the reading here. What was read so far becomes the scan, or nothing is kept.
    func stop(keeping: Bool) {
        change { wish = keeping ? .enough : .drop }
    }

    func measure(_ change: @escaping (inout Measurements) -> Void) {
        queue.async { [self] in writer.measure(change) }
    }

    /// Reads the recording and packs what was read into `file`. The result comes on the scan's own queue. When
    /// something goes wrong on the way, what was read before that is kept (`broken`). After a `Refusal` nothing is:
    /// there was nothing yet, or the user did not want it. The recording is still where the user chose it.
    func read(to file: URL, completion: @escaping (Result<Manifest, Error>) -> Void) {
        func leave(_ error: Error) {
            let why = error as? Refusal ?? Refusal("영상을 읽지 못했습니다: \(error.described).")
            queue.async { [self] in
                if why == .dropped { writer.drop { completion(.failure(why)) } } else { keep(file, why, completion) }
            }
        }
        Task {
            do {
                let found = try await look()
                decoding.async { [self] in
                    do {
                        try go(through: found)
                        queue.async { [self] in writer.finish(to: file, completion: completion) }
                    } catch {
                        leave(error)
                    }
                }
            } catch {
                leave(error is Refusal ? error : Refusal.unreadable)
            }
        }
    }

    /// On `queue`. A scan in which there is nothing is none: then the reason is all that the user gets.
    private func keep(_ file: URL, _ why: Refusal, _ completion: @escaping (Result<Manifest, Error>) -> Void) {
        broken = why
        writer.measure { $0.stopped = why.localizedDescription }
        if why == .full, let copy = Self.movie(in: writer.folder) {
            // The app's own copy of the recording may take the room that the scan needs now. It may still be open, and
            // then only cutting it gives the room back at once.
            try? FileHandle(forWritingTo: copy).truncate(atOffset: 0)
            try? FileManager.default.removeItem(at: copy)
        }
        writer.finish(to: file) { result in
            guard (try? result.get())?.pokemon.isEmpty == true else { return completion(result) }
            try? FileManager.default.removeItem(at: file)
            completion(.failure(why))
        }
    }

    private struct Found {
        var track: AVAssetTrack
        /// Turns the pictures the right way up; nil when they are.
        var turn: AVVideoComposition?
        var recording: Measurements.Recording
        /// Tenths of a second to be read.
        var ticks: Int
    }

    private func look() async throws -> Found {
        guard let track = try await movie.loadTracks(withMediaType: .video).first else { throw Refusal.unreadable }
        let (size, turn, range) = try await track.load(.naturalSize, .preferredTransform, .timeRange)
        let shown = CGRect(origin: .zero, size: size).applying(turn).size
        guard range.duration.seconds > 0, shown.width > 0 else { throw Refusal.unreadable }
        guard shown.height > shown.width else { throw Refusal.wide }
        let length = range.end.seconds, read = min(length, Double(longest))
        let upright = turn.b == 0 && turn.c == 0 && turn.a > 0 && turn.d > 0
        return Found(track: track, turn: upright ? nil : try await .videoComposition(withPropertiesOf: movie),
                     recording: .init(size: "\(Int(shown.width))×\(Int(shown.height))", length: length),
                     ticks: Int((read * Double(ScanLimits.ticksPerSecond)).rounded(.up)))
    }

    /// Hands the writer what was on the screen at each tick: the last frame that began at that time or before it.
    private func go(through found: Found) throws {
        let second = Double(ScanLimits.ticksPerSecond)
        var tick = min(first, found.ticks), frames = 0, tried = (at: -1, times: 0)
        // For so many seconds the decoder is asked at once. It reads ahead, and what it has ready is lost when it fails:
        // up to a dozen pictures, another number each time. In short parts it gives every one before the broken place.
        var reach = Double.infinity
        note(tick)
        queue.sync {
            writer.measure { $0.recording = found.recording }
            writer.saveManifest()
            progress = Progress(seconds: Double(tick) / second, all: Double(found.ticks) / second)
            tell()
        }

        /// `frame` stays on the screen until `time`. It is nil when it was handed over at an earlier tick.
        func show(_ frame: inout CVPixelBuffer?, until time: Double) {
            while tick < found.ticks, Double(tick) / second < time {
                let screen = frame.flatMap { Screen($0) }
                frame = nil
                queue.sync {
                    writer.tick(tick, screen)
                    if tick % ScanLimits.ticksPerSecond == 0 {
                        progress.seconds = Double(tick) / second
                        tell()
                    }
                }
                tick += 1
            }
        }

        while tick < found.ticks {
            if try !wanted() { return end("사용자가 중지", frames) }
            // A little earlier: what was on the screen at the tick may have begun before it.
            let until = Double(tick) / second + reach
            let (part, output) = try open(found, from: max(0, Double(tick) / second - 0.5), until: until)
            var shown: CVPixelBuffer?
            while tick < found.ticks, try wanted(resting: false), let sample = output.copyNextSampleBuffer() {
                autoreleasepool {
                    guard let picture = sample.imageBuffer else { return }
                    frames += 1
                    show(&shown, until: sample.presentationTimeStamp.seconds)
                    shown = picture
                }
            }
            switch part.status {
            case .completed:
                show(&shown, until: until)
            case .failed where reach.isFinite:
                guard reach > 1 / second else { throw part.error ?? Refusal.unreadable }
                reach = max(reach / 2, 1 / second)
            case .failed:
                // The decoder is taken away when the app leaves the front, sometimes before the app is told.
                tried = (tick, tried.at == tick ? tried.times + 1 : 1)
                if tried.times < Self.tries { Thread.sleep(forTimeInterval: 0.5) } else { reach = 1 }
            default:
                part.cancelReading()
            }
        }
        queue.sync {
            progress.seconds = progress.all
            tell()
        }
        _ = try wanted(waiting: 0)
        let longer = found.recording.length > Double(longest) + 1
        end(longer ? "영상이 길어 앞의 \(longest / 60)분만 읽음" : "영상이 끝남", frames)
    }

    /// The recording from a place on, to its end when `until` is infinite. It is decoded at its own size: scaling every
    /// frame takes three times as long, and only ten of up to sixty frames a second are used.
    private func open(_ found: Found, from start: Double, until: Double) throws -> (AVAssetReader, AVAssetReaderOutput) {
        let part = try AVAssetReader(asset: movie)
        part.timeRange = CMTimeRange(start: CMTime(seconds: start, preferredTimescale: 600), duration: until.isFinite
            ? CMTime(seconds: until - start, preferredTimescale: 600) : .positiveInfinity)
        let format = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange]
        let output: AVAssetReaderOutput
        if let turn = found.turn {
            let turned = AVAssetReaderVideoCompositionOutput(videoTracks: [found.track], videoSettings: format)
            turned.videoComposition = turn
            output = turned
        } else {
            output = AVAssetReaderTrackOutput(track: found.track, outputSettings: format)
        }
        output.alwaysCopiesSampleData = false
        guard part.canAdd(output) else { throw Refusal.unreadable }
        part.add(output)
        guard part.startReading() else { throw part.error ?? Refusal.unreadable }
        return (part, output)
    }

    /// Remembers in the scan's folder where the reading begins.
    private func note(_ tick: Int) {
        let file = writer.folder.appendingPathComponent(Self.begun)
        let before = (try? Data(contentsOf: file)) ?? Data()
        try? (before + Data("\(tick)\n".utf8)).write(to: file)
    }

    private func end(_ stopped: String, _ frames: Int) {
        let took = state.withLock { Date().timeIntervalSince(began) }
        queue.sync {
            writer.measure {
                $0.stopped = stopped
                $0.screens = frames
                if first == 0 { $0.recording?.took = took }
            }
        }
    }

    // MARK: - What the user wants

    private func change(_ how: () -> Void) {
        state.withLock {
            how()
            state.broadcast()
        }
    }

    /// Whether to go on. Waits while this app is not in front, and until no more than so many pictures wait for their
    /// text. With `resting` false it does not wait for the app to come back, and is false meanwhile.
    private func wanted(waiting most: Int? = nil, resting: Bool = true) throws -> Bool {
        let limit = most ?? ahead
        return try state.withLock {
            while (wish == .rest && resting) || (wish == .go && waiting > limit) { state.wait() }
            if wish == .drop { throw Refusal.dropped }
            if full { throw Refusal.full }
            return wish == .go
        }
    }

    private func tell() {
        state.withLock {
            waiting = writer.state.unread
            state.broadcast()
        }
        var done = progress
        if let unread = writer.firstUnread { done.seconds = min(done.seconds, Double(unread - 1)) }
        changed?(writer.state, done)
    }
}
#endif
