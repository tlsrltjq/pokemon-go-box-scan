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
        try scan(with: Drawn(Made.all.flatMap(\.screens)), to: file ?? folder.appendingPathComponent("scan.boxscan"))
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
        var tick = 0
        func show(_ picture: Picture, seconds: Int) throws {
            let screen = try XCTUnwrap(Screen(picture.buffer(kCVPixelFormatType_420YpCbCr8BiPlanarFullRange)))
            queue.sync {
                // A phone sends no new frame while nothing moves.
                for n in 0..<(seconds * ScanLimits.ticksPerSecond) {
                    writer.tick(tick, n == 0 ? screen : nil)
                    tick += 1
                }
            }
        }
        for picture in Made.all.flatMap(\.screens) { try show(picture, seconds: 3) }
        let done = expectation(description: "saved")
        var result: Result<Manifest, Error>?
        queue.async {
            writer.finish(to: file) {
                result = $0
                done.fulfill()
            }
        }
        wait(for: [done], timeout: 120)
        let saved = try XCTUnwrap(result).get()
        print(saved.recognizer, saved.measured.textRuns, "screens in", saved.measured.textSeconds, "seconds")
        XCTAssertEqual(saved.measured.textFailures, 0, saved.measured.textError ?? "")
        XCTAssertEqual(saved.seconds, 18)
        XCTAssertEqual(writer.pictures, 6)
        XCTAssertEqual(saved.pokemon.map(\.cp), Made.all.map(\.cp))
        XCTAssertEqual(saved.pokemon.map(\.species), Made.all.map(\.name))
        XCTAssertEqual(saved.pokemon.map(\.missing), [[], []])
        XCTAssertEqual(saved.pokemon.map { $0.wanted.count }, [3, 3])
        XCTAssertEqual(try ScanFile.manifest(of: file), saved)
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
    }

    func testOnlyTheGameIsRead() throws {
        let runner = try ScanRunner(folder: folder.appendingPathComponent("scan"), manifest: manifest,
                                    reader: Drawn([Made.all[0].detail]))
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
private struct Made {
    var name: String, cp: Int, hp: Int, fast: (String, Int), charged: (String, Int), iv: [Int]

    static let all = [
        Made(name: "마기라스", cp: 3818, hp: 187, fast: ("물기", 6), charged: ("스톤에지", 100), iv: [15, 14, 13]),
        Made(name: "토게키스", cp: 3104, hp: 158, fast: ("애교부리기", 20), charged: ("에어슬래시", 90), iv: [1, 12, 0]),
    ]

    var screens: [Picture] { [detail, moves, appraisal] }

    var detail: Picture {
        let picture = Picture()
        picture.head(self)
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

/// Stands in for Apple Vision: gives back the words that were drawn, picture by picture.
private final class Drawn: ScreenReader {
    let version = "drawn", chipError: String? = nil
    private var pictures: [Picture]

    init(_ pictures: [Picture]) { self.pictures = pictures }

    func read(_ url: URL, frame: Int) throws -> TextFrame {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil), !pictures.isEmpty
        else { throw CocoaError(.fileReadCorruptFile) }
        return TextFrame(frame: frame, width: image.width, height: image.height, lines: pictures.removeFirst().lines)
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
private final class Picture {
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
