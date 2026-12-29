#if canImport(Vision)
import CoreText
import CoreVideo
import ImageIO
import VideoToolbox
import XCTest
@testable import ScanCore

/// Made-up screens, laid out like the game's and handed over in the phone's picture format, go the whole way: bars,
/// text, checklist, file. Nothing of a real scan is used.
final class ScanTests: XCTestCase {
    private var folder: URL!

    override func setUpWithError() throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    private var manifest: Manifest {
        Manifest(app: "test", system: "test", recognizer: "", created: Date(timeIntervalSince1970: 1.8e9), allShiny: false)
    }

    /// The file is left at BOXSCAN_PHONE_FILE for tests/test_phone.py, which brings it into the computer's program.
    func testAScanOfTwoPokemonBecomesAFile() throws {
        let file = ProcessInfo.processInfo.environment["BOXSCAN_PHONE_FILE"].map { URL(fileURLWithPath: $0) }
        try scan(with: Drawn(), to: file ?? folder.appendingPathComponent("scan.boxscan"))
    }

    func testAppleVisionReadsTheSame() throws {
        let reader = TextReader(), picture = folder.appendingPathComponent("picture.jpg")
        try XCTUnwrap(Screen(Made.all[0].detail.buffer(kCVPixelFormatType_32BGRA))).save(to: picture)
        do {
            _ = try reader.read(picture, frame: 1)
        } catch {  // GitHub's virtual Macs
            throw XCTSkip("Apple Vision cannot read on this computer: \(error.described)")
        }
        print("Apple Vision:", reader.chipError.map { "on the processor only, because \($0)" } ?? "on the chip of its choice")
        try scan(with: reader, to: folder.appendingPathComponent("scan.boxscan"))
    }

    private func scan(with reader: ScreenReader, to file: URL) throws {
        let queue = DispatchQueue(label: "test")
        let working = folder.appendingPathComponent("scan")
        let writer = try ScanWriter(folder: working, manifest: manifest, queue: queue, reader: reader)
        for frame in Self.frames { try show(frame, writer, queue) }
        let saved = try finished(writer, queue, to: file)
        print(saved.recognizer, saved.measured.textRuns, "screens in", saved.measured.textSeconds, "seconds")
        checkThatEverythingWasRead(saved)
        XCTAssertEqual(writer.pictures, 6)
        XCTAssertEqual(saved.measured.details, 4)
        XCTAssertEqual(saved.measured.detailsUnread, 0)
        XCTAssertEqual(saved.measured.appraised, 2)
        XCTAssertEqual(try ScanFile.manifest(of: file), saved)
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
    }

    /// The made-up screens, and the numbers of their pictures: each stays for three seconds.
    private static let made = Made.all.flatMap(\.screens), frames = [1, 4, 7, 10, 13, 16]

    /// A phone sends no new frame while nothing moves.
    private func show(_ frame: Int, _ writer: ScanWriter, _ queue: DispatchQueue) throws {
        let picture = Self.made[(frame - 1) / 3]
        let screen = try XCTUnwrap(Screen(picture.buffer(kCVPixelFormatType_420YpCbCr8BiPlanarFullRange)))
        let first = (frame - 1) * ScanLimits.ticksPerSecond
        queue.sync {
            for n in 0..<(3 * ScanLimits.ticksPerSecond) { writer.tick(first + n, n == 0 ? screen : nil) }
        }
    }

    private func finished(_ writer: ScanWriter, _ queue: DispatchQueue, to file: URL) throws -> Manifest {
        let done = expectation(description: "saved")
        var result: Result<Manifest, Error>?
        queue.async {
            writer.finish(to: file) {
                result = $0
                done.fulfill()
            }
        }
        wait(for: [done], timeout: 120)
        return try XCTUnwrap(result).get()
    }

    private func checkThatEverythingWasRead(_ saved: Manifest) {
        XCTAssertEqual(saved.measured.textFailures, 0, saved.measured.textError ?? "")
        XCTAssertEqual(saved.seconds, 18)
        XCTAssertEqual(saved.pokemon.map(\.cp), Made.all.map(\.cp))
        XCTAssertEqual(saved.pokemon.map(\.species), Made.all.map(\.name))
        XCTAssertEqual(saved.pokemon.map(\.missing), [[], []])
        XCTAssertEqual(saved.pokemon.map { $0.wanted.count }, [3, 3])
    }

    /// Reading takes longer than looking: the newest picture is read next, the older ones after it.
    func testASlowPhoneReadsTheNewestPictureFirst() throws {
        let queue = DispatchQueue(label: "test"), slow = DispatchSemaphore(value: 0)
        let reader = Drawn { _ in
            slow.wait()
            slow.signal()  // for the next one
        }
        let writer = try ScanWriter(folder: folder.appendingPathComponent("scan"), manifest: manifest, queue: queue,
                                    reader: reader)
        var states: [ScanState] = []
        writer.changed = { states.append($0) }
        for frame in Self.frames {
            try show(frame, writer, queue)
            while reader.order.isEmpty { Thread.sleep(forTimeInterval: 0.005) }  // begun before the second comes
        }
        slow.signal()
        let saved = try finished(writer, queue, to: folder.appendingPathComponent("scan.boxscan"))
        XCTAssertEqual(reader.order, [1, 16, 13, 10, 7, 4])
        XCTAssertEqual(saved.measured.textWaiting, 6)
        checkThatEverythingWasRead(saved)
        var waiting: [Int] = []
        for state in states where waiting.last != state.unread { waiting.append(state.unread) }
        XCTAssertEqual(waiting, [1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1, 0])
        // Late until the newest picture is read. Then the Pokémon on the screen is known, though from one picture.
        let first = try XCTUnwrap(states.firstIndex { $0.late }), last = try XCTUnwrap(states.lastIndex { $0.late })
        XCTAssertEqual(states[first...last].map(\.unread), [2, 3, 4, 5, 6, 5])  // they are three seconds apart
        XCTAssertTrue(states[first...last].allSatisfy(\.late))
        XCTAssertEqual(states[last + 1].newcomer?.species, Made.all.last?.name)
        XCTAssertNil(states.last?.newcomer)
        // As long as a Pokémon lacks something it is known that this may still come, and no sound warns about it.
        var signals = Signals()
        for state in states {
            for one in state.pokemon { XCTAssertTrue(one.complete || one.unread, "\(one)") }
            if let progress = ScanProgress(state.pokemon) { XCTAssertNil(signals.next(progress).missed) }
        }
    }

    func testLateIsMeasuredByTheUsersPace() {
        func said(_ stay: Double, _ newer: [Int]) -> [Bool] {
            var late = false, all: [Bool] = []
            for count in newer {
                late = ScanState.isLate(Array(100..<(100 + count)), stay: stay, already: late)
                all.append(late)
            }
            return all
        }
        XCTAssertEqual(said(8, [0, 1, 3, 4, 3, 2, 1, 3, 4, 0]),
                       [false, false, false, true, true, true, false, false, true, false])
        XCTAssertEqual(said(16, [4, 7, 8, 4, 3]), [false, false, true, true, false])  // slower: more may wait
        XCTAssertFalse(ScanState.isLate([90], stay: 8, already: false))  // it stood still for long, then it changed
        XCTAssertTrue(ScanState.isLate([90, 93], stay: 8, already: false))
        // The first one was swiped past in two seconds. A phone that keeps up always has one picture that is just taken.
        XCTAssertEqual(said(2, [1, 0, 1, 2, 1, 0, 1]), [false, false, false, true, true, false, false])
        XCTAssertFalse(ScanState.isLate([], stay: 0, already: true))

        func shown(_ starts: [Double]) -> [Checklist] {
            starts.map { start in
                var one = Checklist.all([ScreenReading(frame: 1, cp: 10, maxHP: 10, species: "하나몬")], [])[0]
                one.start = start
                return one
            }
        }
        XCTAssertEqual(ScanState.stay([]), 8)
        XCTAssertEqual(ScanState.stay(shown([5])), 8)
        XCTAssertEqual(ScanState.stay(shown([5, 17])), 12)
        XCTAssertEqual(ScanState.stay(shown([0, 100, 105, 111, 171, 176, 182])), 6)  // one long look changes little
    }

    /// The app is ended in the middle of a scan. What it leaves in the folder is taken up again at the next start.
    func testAScanThatWasCutOffIsReadToTheEnd() throws {
        let left = try cutOff("사용자가 중지"), reader = Drawn()
        var states: [ScanState] = []
        let saved = try XCTUnwrap(try takenUp(left, reader) { states.append($0) })
        checkThatEverythingWasRead(saved)
        XCTAssertEqual(reader.order, [16, 13, 10, 7])
        XCTAssertEqual(states.first?.unread, 4)
        XCTAssertEqual(states.last?.unread, 0)
        XCTAssertEqual(saved.measured.stopped, "사용자가 중지, 저장하는 도중에 앱이 꺼짐")
        XCTAssertEqual(saved.measured.details, 4)
        XCTAssertEqual(try ScanFile.manifest(of: file), saved)
        XCTAssertFalse(FileManager.default.fileExists(atPath: left.path))
        let data = try Data(contentsOf: file)
        XCTAssertNotNil(data.range(of: Data(ScanFile.picture(16).utf8)))
        XCTAssertNil(data.range(of: Data(ScanFile.picture(19).utf8)))  // the one that was cut off
        XCTAssertNotNil(data.range(of: Data(#""tick":179"#.utf8)))
        XCTAssertNil(data.range(of: Data(#""tick":180"#.utf8)))
    }

    /// Every picture that ended the app twice is left out, however many there are, or it would end at every start.
    func testPicturesThatEndTheAppAreLeftOut() throws {
        let bad = [7, 13]
        var left = try cutOff(nil), ends = [7]
        while ends.count < 10 {
            let queue = DispatchQueue(label: "test"), never = DispatchSemaphore(value: 0)
            let over = expectation(description: "the app ended or got through")
            let reader = Drawn { frame in
                guard bad.contains(frame) else { return }
                over.fulfill()
                never.wait()
            }
            ScanWriter.takeUp(left, to: file, queue: queue, reader: reader, changed: { _ in }) { _ in over.fulfill() }
            wait(for: [over], timeout: 120)
            guard let end = reader.order.last, bad.contains(end) else { break }
            ends.append(end)
            queue.sync {}  // the texts that were read before it are written there
            let next = folder.appendingPathComponent("left \(ends.count)")
            try FileManager.default.copyItem(at: left, to: next)
            left = next
        }
        XCTAssertEqual(ends, [7, 13, 13, 7])
        let saved = try ScanFile.manifest(of: file)
        XCTAssertEqual(saved.measured.textFailures, 2)
        XCTAssertEqual(saved.measured.textError, "두 번 시도해도 읽지 못한 그림: 7, 13")
        XCTAssertEqual(saved.measured.stopped, "앱이 도중에 꺼짐, 저장하는 도중에 앱이 꺼짐")
        XCTAssertEqual(saved.pokemon.map(\.cp), Made.all.map(\.cp))
        let data = try Data(contentsOf: file)
        for frame in bad { XCTAssertNotNil(data.range(of: Data(ScanFile.picture(frame).utf8))) }
    }

    func testAFolderWithoutAPictureIsNoScan() throws {
        let empty = folder.appendingPathComponent("empty")
        XCTAssertNil(try takenUp(empty, Drawn()))
        _ = try ScanWriter(folder: empty, manifest: manifest, queue: DispatchQueue(label: "test"), reader: Drawn())
        XCTAssertTrue(FileManager.default.fileExists(atPath: empty.path))
        XCTAssertNil(try takenUp(empty, Drawn()))
        XCTAssertFalse(FileManager.default.fileExists(atPath: empty.path))
    }

    /// The app ended while the folder of a scan that was already packed was being removed.
    func testWhatIsLeftOfARemovedFolderDoesNotReplaceTheFile() throws {
        let left = try cutOff(nil), whole = Data("the whole scan".utf8)
        try whole.write(to: file)
        try FileManager.default.removeItem(at: left.appendingPathComponent(ScanFile.manifest))  // goes first
        XCTAssertNil(try takenUp(left, Drawn()))
        XCTAssertEqual(try Data(contentsOf: file), whole)
        XCTAssertFalse(FileManager.default.fileExists(atPath: left.path))
    }

    /// The phone's storage is full from the fourth picture on. The app hears of it, and what was read before is a whole
    /// file, though a line of it was cut off in the middle.
    func testAFullPhoneIsSaidAndSpoilsNothing() throws {
        let queue = DispatchQueue(label: "test"), working = folder.appendingPathComponent("scan")
        let writer = try ScanWriter(folder: working, manifest: manifest, queue: queue, reader: Drawn())
        writer.picture = { screen, picture in
            guard picture.lastPathComponent > ScanFile.picture(7) else { return try screen.save(to: picture) }
            try Data(count: 900).write(to: picture)
            let text = try FileHandle(forWritingTo: working.appendingPathComponent(ScanFile.text))
            try text.seekToEnd()
            try text.write(contentsOf: Data(#"{"frame":10,"width":720,"hei"#.utf8))
            throw CocoaError(.fileWriteOutOfSpace)
        }
        var told: [Int] = []
        writer.broken = { told.append(writer.pictures) }
        for frame in Self.frames { try show(frame, writer, queue) }
        let saved = try finished(writer, queue, to: file)
        XCTAssertEqual(told, [3])
        XCTAssertEqual(saved.measured.textError, "그림 저장: 저장 공간이 모자랍니다")
        XCTAssertEqual(saved.pokemon.map(\.cp), [Made.all[0].cp])
        let data = try Data(contentsOf: file)
        XCTAssertNotNil(data.range(of: Data(ScanFile.picture(7).utf8)))
        XCTAssertNil(data.range(of: Data(ScanFile.picture(10).utf8)))
        XCTAssertNil(data.range(of: Data(#""hei"#.utf8 + [0x0A])))
        XCTAssertNil(data.range(of: Data(#"{"frame":10,"#.utf8)))
    }

    /// Neither is there room for the file: the folder stays, and the next start makes the file of it.
    func testAScanThatCouldNotBePackedIsKept() throws {
        let queue = DispatchQueue(label: "test"), working = folder.appendingPathComponent("scan")
        let writer = try ScanWriter(folder: working, manifest: manifest, queue: queue, reader: Drawn())
        for frame in Self.frames { try show(frame, writer, queue) }
        let nowhere = folder.appendingPathComponent("not there/scan.boxscan")
        XCTAssertThrowsError(try finished(writer, queue, to: nowhere))
        let saved = try XCTUnwrap(try takenUp(working, Drawn()))
        XCTAssertEqual(saved.pokemon.map(\.cp), Made.all.map(\.cp))
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
    }

    /// Where `takenUp` puts the scan.
    private var file: URL { folder.appendingPathComponent("left.boxscan") }

    /// The folder of a scan whose app ended while the third of six pictures was being read, with the last line of each
    /// file and the last picture cut off in the middle.
    private func cutOff(_ stopped: String?) throws -> URL {
        let queue = DispatchQueue(label: "test"), never = DispatchSemaphore(value: 0)
        let reader = Drawn { frame in
            if frame > 4 { never.wait() }
        }
        let working = folder.appendingPathComponent("scan")
        let writer = try ScanWriter(folder: working, manifest: manifest, queue: queue, reader: reader)
        for frame in Self.frames {
            try show(frame, writer, queue)
            while frame <= 7, reader.order.count < (frame + 2) / 3 { Thread.sleep(forTimeInterval: 0.005) }
        }
        queue.sync {  // the first two texts are written there
            writer.measure { $0.stopped = stopped }
            writer.saveManifest()
        }
        // A copy, as the next start would find it: this process still holds the first folder's files.
        let left = folder.appendingPathComponent("left")
        try FileManager.default.copyItem(at: working, to: left)
        func append(_ words: String, to name: String) throws {
            let url = left.appendingPathComponent(name)
            var data = try Data(contentsOf: url)
            data.append(Data(words.utf8))
            try data.write(to: url)
        }
        try append(#"{"frame":7,"width":720,"hei"#, to: ScanFile.text)
        try append(#"{"tick":180,"iv":[1"#, to: ScanFile.bars)
        let whole = try Data(contentsOf: left.appendingPathComponent(ScanFile.picture(16)))
        try Data(whole.prefix(900)).write(to: left.appendingPathComponent(ScanFile.picture(19)))
        return left
    }

    private func takenUp(_ left: URL, _ reader: ScreenReader,
                         changed: @escaping (ScanState) -> Void = { _ in }) throws -> Manifest? {
        let done = expectation(description: "taken up")
        var result: Result<Manifest?, Error>?
        ScanWriter.takeUp(left, to: file, queue: DispatchQueue(label: "test"), reader: reader, changed: changed) {
            result = $0
            done.fulfill()
        }
        wait(for: [done], timeout: 120)
        return try XCTUnwrap(result).get()
    }

    func testOnlyTheGameIsRead() throws {
        let runner = try ScanRunner(folder: folder.appendingPathComponent("scan"), manifest: manifest, reader: Drawn())
        let type = kCVPixelFormatType_420YpCbCr8BiPlanarFullRange
        runner.offer(Made.all[1].detail.buffer(type))  // this app in front: left alone
        Thread.sleep(forTimeInterval: 0.6)
        runner.offer(Made.all[0].detail.buffer(type))  // the game's last frame before the app knows that it is behind
        runner.read(true)
        Thread.sleep(forTimeInterval: 1.8)
        runner.read(false)
        runner.offer(Made.all[1].appraisal.buffer(type))
        Thread.sleep(forTimeInterval: 0.6)
        let done = expectation(description: "saved"), file = folder.appendingPathComponent("scan.boxscan")
        var result: Result<Manifest, Error>?
        runner.finish(to: file) {
            result = $0
            done.fulfill()
        }
        wait(for: [done], timeout: 120)
        let saved = try XCTUnwrap(result).get()
        XCTAssertEqual(saved.pokemon.map(\.cp), [Made.all[0].cp])
        XCTAssertEqual(saved.measured.screens, 3)
        XCTAssertEqual(saved.measured.textRuns, 1)
        XCTAssertEqual(saved.measured.textRunsBehind, 1)
        XCTAssertEqual(saved.measured.screenFormat, "720×1560 420f")
        XCTAssertGreaterThan(saved.seconds, 0.9)
        XCTAssertLessThan(saved.seconds, 2.5)
    }

    /// iOS would end the app if it kept the processor busy behind the game.
    func testTextThatTakesMuchOfTheProcessorIsSpreadOut() throws {
        let queue = DispatchQueue(label: "test"), reader = Busy()
        let writer = try ScanWriter(folder: folder.appendingPathComponent("scan"), manifest: manifest, queue: queue,
                                    reader: reader)
        queue.sync {
            writer.behind = true
            for (second, picture) in Made.all.flatMap(\.screens).enumerated() {
                writer.tick(second * ScanLimits.ticksPerSecond, Screen(picture.buffer(kCVPixelFormatType_32BGRA)))
            }
        }
        Thread.sleep(forTimeInterval: 0.9)
        let done = expectation(description: "saved")
        queue.async { writer.finish(to: self.folder.appendingPathComponent("scan.boxscan")) { _ in done.fulfill() } }
        wait(for: [done], timeout: 60)
        XCTAssertEqual(reader.started.count, 6)
        XCTAssertGreaterThan(reader.started[1] - reader.started[0], 0.45)  // 0.2 seconds of work are 0.4 of a core
        XCTAssertLessThan(reader.started[5] - reader.started[4], 0.45)  // the scan is over: no more waiting
    }

    func testColoursAndBarsInEveryFormat() throws {
        let made = Made.all[0]
        for type in [kCVPixelFormatType_32BGRA, kCVPixelFormatType_420YpCbCr8BiPlanarFullRange,
                     kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange] {
            let screen = try XCTUnwrap(Screen(made.appraisal.buffer(type)))
            XCTAssertEqual(screen.pixels.width, ScanLimits.frameWidth)
            XCTAssertEqual(screen.bars?.map(\.iv), made.iv, "\(type)")
            for (x, y, colour) in made.appraisal.patches {
                let at = (y * screen.pixels.width + x) * 4
                for (n, value) in colour.enumerated() {
                    XCTAssertEqual(Int(screen.pixels.bytes[at + n]), value, accuracy: 6, "\(type) \(x) \(y)")
                }
            }
            XCTAssertTrue(Screen.same(screen.thumbnail, screen.thumbnail))
            let other = try XCTUnwrap(Screen(made.detail.buffer(type)))
            XCTAssertFalse(Screen.same(screen.thumbnail, other.thumbnail))
        }
    }
}

/// What the made-up screens show. tests/test_phone.py expects the same.
struct Made {
    var name: String, cp: Int, hp: Int, fast: (String, Int), charged: (String, Int), iv: [Int]
    /// How many of its three mega level icons are full; nil when the game shows none.
    var mega: Int?

    static let all = [
        Made(name: "마기라스", cp: 3818, hp: 187, fast: ("물기", 6), charged: ("스톤에지", 100), iv: [15, 14, 13], mega: 2),
        Made(name: "토게키스", cp: 3104, hp: 158, fast: ("애교부리기", 20), charged: ("에어슬래시", 90), iv: [1, 12, 0]),
    ]

    var screens: [Picture] { [detail, moves, appraisal] }

    var detail: Picture {
        let picture = Picture()
        picture.head(self)
        if let mega { picture.megaRow(full: mega, 1230) }
        picture.text("이 \(name)(을)를 잡은 날과 장소는 2024-03-02", centre: 360, 1420, 24)
        return picture
    }

    var moves: Picture {
        let picture = Picture()
        picture.text("체육관 배틀 & 레이드", left: 60, 500, 30)
        for (y, move) in [(570, fast), (730, charged)] {
            picture.text(move.0, left: 90, y, 32)
            picture.text("\(move.1)", left: 610, y, 32)
        }
        return picture
    }

    var appraisal: Picture {
        let picture = Picture()
        picture.head(self)
        picture.bars(iv)
        picture.text("이 \(name)(을)를 잡은 날과 장소는 2024-03-02", centre: 360, 1420, 24)
        return picture
    }
}

/// Stands in for Apple Vision: gives back the words that were drawn on the picture with this number, after `wait`.
final class Drawn: ScreenReader {
    let version = "drawn", chipError: String? = nil
    /// The pictures in the order in which they were begun.
    var order: [Int] { lock.withLock { begun } }

    private let pictures = Made.all.flatMap(\.screens)
    private let wait: (Int) -> Void
    private let lock = NSLock()
    private var begun: [Int] = []

    init(wait: @escaping (Int) -> Void = { _ in }) { self.wait = wait }

    func read(_ url: URL, frame: Int) throws -> TextFrame {
        lock.withLock { begun.append(frame) }
        wait(frame)
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { throw CocoaError(.fileReadCorruptFile) }
        return TextFrame(frame: frame, width: image.width, height: image.height,
                         lines: pictures[(frame - 1) / 3].lines)
    }
}

/// Keeps the processor busy for a fifth of a second a picture and finds nothing.
private final class Busy: ScreenReader {
    let version = "busy", chipError: String? = nil
    private(set) var started: [TimeInterval] = []

    func read(_ url: URL, frame: Int) throws -> TextFrame {
        started.append(ProcessInfo.processInfo.systemUptime)
        let end = Processor.seconds + 0.2
        while Processor.seconds < end {}
        return TextFrame(frame: frame, width: 720, height: 1560, lines: [])
    }
}

/// A screen of 720 × 1560 points and pixels, counted from the top left.
final class Picture {
    private let picture: CVPixelBuffer
    private let context: CGContext
    /// Points whose colour is known: x, y, [red, green, blue].
    private(set) var patches: [(Int, Int, [Int])] = []
    private(set) var lines: [TextLine] = []

    init() {
        var made: CVPixelBuffer?
        CVPixelBufferCreate(nil, 720, 1560, kCVPixelFormatType_32BGRA, nil, &made)
        picture = made!
        CVPixelBufferLockBaseAddress(picture, [])
        context = CGContext(
            data: CVPixelBufferGetBaseAddress(picture), width: 720, height: 1560, bitsPerComponent: 8,
            bytesPerRow: CVPixelBufferGetBytesPerRow(picture), space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        context.translateBy(x: 0, y: 1560)
        context.scaleBy(x: 1, y: -1)
        context.textMatrix = CGAffineTransform(scaleX: 1, y: -1)
        fill([252, 252, 252], CGRect(x: 0, y: 0, width: 720, height: 1560))
        text("9:41", left: 60, 40, 26)
        patch(20, 800)
    }

    deinit { CVPixelBufferUnlockBaseAddress(picture, []) }

    func fill(_ colour: [Int], _ box: CGRect) {
        context.setFillColor(CGColor(srgbRed: CGFloat(colour[0]) / 255, green: CGFloat(colour[1]) / 255,
                                     blue: CGFloat(colour[2]) / 255, alpha: 1))
        context.fill(box)
    }

    private func patch(_ x: Int, _ y: Int) {
        let at = CVPixelBufferGetBaseAddress(picture)! + y * CVPixelBufferGetBytesPerRow(picture) + x * 4
        let bytes = at.assumingMemoryBound(to: UInt8.self)
        patches.append((x, y, [Int(bytes[2]), Int(bytes[1]), Int(bytes[0])]))
    }

    func head(_ made: Made) {
        fill([120, 184, 120], CGRect(x: 0, y: 160, width: 720, height: 420))
        patch(360, 300)
        text("CP\(made.cp)", centre: 360, 112, 46)
        text(made.name, centre: 360, 664, 44)
        text("\(made.hp) / \(made.hp) HP", centre: 360, 738, 24)
    }

    /// The row of round icons that megaicons.py reads, with the words of the game beside it.
    func megaRow(full: Int, _ y: Int) {
        for icon in 0..<3 {
            let (red, green, blue) = icon < full ? (218, 48, 113) : (206, 210, 207)
            context.setFillColor(CGColor(srgbRed: CGFloat(red) / 255, green: CGFloat(green) / 255,
                                         blue: CGFloat(blue) / 255, alpha: 1))
            context.fillEllipse(in: CGRect(x: 122 + 50 * Double(icon) - 19.5, y: Double(y) - 19.5, width: 39, height: 39))
            fill([235, 235, 235], CGRect(x: 118 + 50 * icon, y: y - 8, width: 8, height: 16))
        }
        text("메가진화로 포켓몬의 사탕, CP 증가", left: 262, y, 24)
    }

    /// The bars where ivbars.py looks for them: 332 dots a row, from 62 % of the height down.
    func bars(_ values: [Int]) {
        let dot = 720.0 / 332, top = 1560 * Bars.searchTop
        let segments = [(39, 77), (78, 116), (117, 155)]
        for (row, value) in zip([100, 130, 160], values) {
            let y = top + Double(row) * dot
            text(["공격", "방어", "HP"][row / 30 - 3], left: 86, Int(y) - 26, 22)
            for (index, (start, end)) in segments.enumerated() {
                let filled = min(5, max(0, value - index * 5))
                let middle = Double(start) + Double(filled) / 5 * Double(end - start)
                func piece(_ from: Double, _ to: Double, _ colour: [Int]) {
                    guard to > from else { return }
                    fill(colour, CGRect(x: from * dot, y: y - 3 * dot, width: (to - from) * dot, height: 6 * dot))
                    if to - from > 6 { patch(Int((from + to) / 2 * dot), Int(y)) }
                }
                piece(Double(start), middle, value == 15 ? [207, 102, 118] : [229, 152, 66])
                piece(middle, Double(end), [218, 218, 218])
            }
        }
    }

    func text(_ words: String, centre x: Double, _ y: Int, _ size: Double) { text(words, x, y, size, centred: true) }
    func text(_ words: String, left x: Double, _ y: Int, _ size: Double) { text(words, x, y, size, centred: false) }

    private func text(_ words: String, _ x: Double, _ y: Int, _ size: Double, centred: Bool) {
        let font = CTFontCreateWithName("AppleSDGothicNeo-SemiBold" as CFString, size, nil)
        let ink = CGColor(srgbRed: 0.25, green: 0.38, blue: 0.4, alpha: 1)
        let line = CTLineCreateWithAttributedString(NSAttributedString(string: words, attributes: [
            .init(kCTFontAttributeName as String): font, .init(kCTForegroundColorAttributeName as String): ink]))
        let width = CTLineGetTypographicBounds(line, nil, nil, nil)
        let left = centred ? x - width / 2 : x
        context.textPosition = CGPoint(x: left, y: Double(y) + size * 0.36)
        CTLineDraw(line, context)
        lines.append(TextLine(text: words, confidence: 1,
                              box: [Int(left), y - Int(size / 2), Int(width), Int(size)]))
    }

    /// The picture as the phone's capture would give it.
    func buffer(_ type: OSType) -> CVPixelBuffer {
        var made: CVPixelBuffer?, session: VTPixelTransferSession?
        CVPixelBufferCreate(nil, 720, 1560, type, nil, &made)
        VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &session)
        let matrix = kCVImageBufferYCbCrMatrix_ITU_R_709_2
        VTSessionSetProperty(session!, key: kVTPixelTransferPropertyKey_DestinationYCbCrMatrix, value: matrix)
        XCTAssertEqual(VTPixelTransferSessionTransferImage(session!, from: picture, to: made!), 0)
        if type != kCVPixelFormatType_32BGRA {
            CVBufferSetAttachment(made!, kCVImageBufferYCbCrMatrixKey, matrix, .shouldPropagate)
        }
        return made!
    }
}
#endif
