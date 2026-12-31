#if canImport(Vision)
import AVFoundation
import XCTest
@testable import ScanCore

/// The made-up screens of ScanTests as a recording: a film of them is made and read again.
final class RecordingTests: XCTestCase {
    private var folder: URL!
    /// Where the scan is made, with the recording in it.
    private var working: URL { folder.appendingPathComponent("scan") }
    private var file: URL { folder.appendingPathComponent("scan.boxscan") }

    override func setUpWithError() throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: working, withIntermediateDirectories: true)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    /// The second screen comes just before a second is full and the third one just after it.
    private static let starts = [0, 2.95, 6.05, 9, 12, 15], numbers = [1, 4, 8, 10, 13, 16]

    /// The recording is left at BOXSCAN_RECORDING_FILE for the app's own test (ios/simulator-test.sh), which also cuts
    /// its end off.
    func testARecordingGivesTheSameScanAsTheScreen() throws {
        let movie = try film(inPlay: true), reader = Drawn()
        if let place = ProcessInfo.processInfo.environment["BOXSCAN_RECORDING_FILE"] {
            try? FileManager.default.removeItem(atPath: place)
            try FileManager.default.copyItem(atPath: movie.path, toPath: place)
        }
        let recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: reader)
        var told: [RecordingReader.Progress] = []
        recording.changed = { told.append($1) }
        let saved = try read(recording).get()
        XCTAssertEqual(reader.order, Self.numbers)
        checkThatEverythingWasRead(saved)
        XCTAssertEqual(saved.measured.recording?.size, "720×1560")
        XCTAssertEqual(try XCTUnwrap(saved.measured.recording?.length), 18, accuracy: 0.1)
        XCTAssertGreaterThan(try XCTUnwrap(saved.measured.recording?.took), 0)
        XCTAssertEqual(saved.measured.stopped, "영상이 끝남")
        XCTAssertGreaterThan(saved.measured.screens, 40)
        XCTAssertEqual(try ScanFile.manifest(of: file), saved)
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
        XCTAssertNil(try part("recording.mov"))
        XCTAssertEqual(told.last, .init(seconds: 18, all: 18))
        XCTAssertEqual(told.map(\.seconds), told.map(\.seconds).sorted())
        // The bars were on the screen from 6.05 to 9 and from 15 to 18 seconds.
        let ticks = try bars()
        XCTAssertEqual(ticks.map(\.tick), Array(61..<90) + Array(150..<180))
        XCTAssertEqual(ticks.first?.iv, Made.all[0].iv)
        XCTAssertEqual(ticks.last?.iv, Made.all[1].iv)
    }

    func testAppleVisionReadsItToo() throws {
        let movie = try film()
        let result = read(try RecordingReader(movie, folder: working, manifest: Self.manifest))
        let saved = try result.get()
        if saved.measured.textFailures == saved.measured.textRuns {  // GitHub's virtual Macs
            throw XCTSkip("Apple Vision cannot read on this computer: \(saved.measured.textError ?? "?")")
        }
        checkThatEverythingWasRead(saved)
    }

    /// Another app is in front for a while: nothing is read meanwhile, and nothing is lost.
    func testItRestsWhileTheAppIsNotInFront() throws {
        let movie = try film()
        var recording: RecordingReader?
        let reader = Drawn { if $0 == 8 { recording?.rest(true) } }
        recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: reader)
        recording?.ahead = 0
        var last = RecordingReader.Progress()
        recording?.changed = { last = $1 }
        let done = expectation(description: "read")
        var result: Result<Manifest, Error>?
        recording?.read(to: file) {
            result = $0
            done.fulfill()
        }
        while reader.order.count < 3 { Thread.sleep(forTimeInterval: 0.01) }
        Thread.sleep(forTimeInterval: 0.6)
        XCTAssertEqual(reader.order, [1, 4, 8])
        XCTAssertLessThan(last.seconds, 9)
        recording?.rest(false)
        wait(for: [done], timeout: 60)
        XCTAssertEqual(reader.order, Self.numbers)
        checkThatEverythingWasRead(try XCTUnwrap(result).get())
    }

    func testTheUserCanEndItAndKeepWhatWasRead() throws {
        let movie = try film()
        var recording: RecordingReader?
        let reader = Drawn { if $0 == 10 { recording?.stop(keeping: true) } }
        recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: reader)
        recording?.ahead = 0
        let saved = try read(XCTUnwrap(recording)).get()
        XCTAssertEqual(reader.order, [1, 4, 8, 10])
        XCTAssertEqual(saved.pokemon.map(\.cp), [Made.all[0].cp])  // one picture alone is no Pokémon yet
        XCTAssertEqual(saved.measured.stopped, "사용자가 중지")
        XCTAssertLessThan(saved.seconds, 12)
    }

    func testTheUserCanGiveItUp() throws {
        let movie = try film()
        var recording: RecordingReader?
        let reader = Drawn { if $0 == 8 { recording?.stop(keeping: false) } }
        recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: reader)
        XCTAssertEqual(refusal(try read(XCTUnwrap(recording))), .dropped)
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
    }

    /// The app is ended in the middle. The next start goes on at the same place of the recording.
    func testARecordingThatWasCutOffIsReadToTheEnd() throws {
        let left = try cutOff(), reader = Drawn()
        let recording = try XCTUnwrap(try RecordingReader.takeUp(left, reader: reader))
        var first: RecordingReader.Progress?
        recording.changed = { first = first ?? $1 }
        let saved = try read(recording).get()
        XCTAssertGreaterThanOrEqual(try XCTUnwrap(first?.seconds), 9)  // all before the tenth picture was read
        XCTAssertEqual(reader.order, [10, 13, 14, 16])  // the screen of 14 is the one of 13, seen anew
        checkThatEverythingWasRead(saved)
        XCTAssertEqual(saved.measured.stopped, "영상이 끝남")
        XCTAssertNil(saved.measured.recording?.took)
        XCTAssertFalse(FileManager.default.fileExists(atPath: left.path))
    }

    /// A recording that ends the app must not end it at every start. What was read before that place is kept.
    func testARecordingThatEndsTheAppTwiceIsLeftOut() throws {
        let left = try cutOff(), begun = left.appendingPathComponent("recording-begun")
        XCTAssertEqual(try String(contentsOf: begun, encoding: .utf8), "0\n")
        try Data("0\n130\n130\n".utf8).write(to: begun)
        XCTAssertNil(try RecordingReader.takeUp(left, reader: Drawn()))
        XCTAssertNil(RecordingReader.movie(in: left))
        let done = expectation(description: "taken up")
        var saved: Manifest?
        ScanWriter.takeUp(left, to: file, queue: DispatchQueue(label: "test"), reader: Drawn(), changed: { _ in }) {
            saved = try? $0.get()
            done.fulfill()
        }
        wait(for: [done], timeout: 60)
        XCTAssertEqual(saved?.pokemon.map(\.cp), [Made.all[0].cp])
        XCTAssertEqual(saved?.seconds, 13)
    }

    /// The rest of the recording cannot be read any more. What was read of it before is all there is now.
    func testWhatWasReadOfARecordingThatIsSpoiltIsKept() throws {
        let left = try cutOff(), reader = Drawn()
        try Data("no film".utf8).write(to: try XCTUnwrap(RecordingReader.movie(in: left)))
        let recording = try XCTUnwrap(try RecordingReader.takeUp(left, reader: reader))
        let saved = try read(recording).get()
        XCTAssertEqual(recording.broken, .unreadable)
        XCTAssertEqual(saved.measured.stopped, RecordingReader.Refusal.unreadable.localizedDescription)
        XCTAssertEqual(reader.order, [10, 13])  // the pictures that still waited for their text
        XCTAssertEqual(saved.pokemon.map(\.cp), [Made.all[0].cp])
        XCTAssertEqual(try ScanFile.manifest(of: file), saved)
        XCTAssertFalse(FileManager.default.fileExists(atPath: left.path))
    }

    /// The end of the film is missing, as when it was not copied to its end. Every picture before that place is read,
    /// also those that the decoder had ready when it came to it.
    func testWhatComesBeforeTheBrokenPartIsKept() async throws {
        let movie = try film(inPlay: true), lost = try await cut(movie, at: 13)
        let recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: Drawn())
        let saved = try read(recording).get()
        print("broken after", saved.seconds, "seconds:", recording.broken?.localizedDescription ?? "nothing")
        XCTAssertEqual(try XCTUnwrap(recording.broken?.localizedDescription).prefix(13), "영상을 읽지 못했습니다:")
        XCTAssertEqual(saved.measured.stopped, recording.broken?.localizedDescription)
        XCTAssertEqual(saved.pokemon.first?.cp, Made.all[0].cp)
        XCTAssertEqual(saved.pokemon.first?.missing, [])
        XCTAssertEqual(saved.seconds, lost, accuracy: 0.1)
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
    }

    /// The phone's storage is full from the fourth picture on.
    func testAFullPhoneEndsTheReading() throws {
        let recording = try RecordingReader(film(), folder: working, manifest: Self.manifest, reader: Drawn())
        var written = 0
        recording.picture = { screen, picture in
            written += 1
            guard written <= 3 else { throw CocoaError(.fileWriteOutOfSpace) }
            try screen.save(to: picture)
        }
        let saved = try read(recording).get()
        XCTAssertEqual(recording.broken, .full)
        XCTAssertEqual(written, 6)
        XCTAssertEqual(saved.pokemon.map(\.cp), [Made.all[0].cp])
        XCTAssertEqual(saved.measured.stopped, RecordingReader.Refusal.full.localizedDescription)
    }

    func testOtherFoldersHoldNoRecording() throws {
        XCTAssertNil(try RecordingReader.takeUp(working))
        XCTAssertNil(try RecordingReader.takeUp(folder.appendingPathComponent("nothing")))
        // Ended while the recording was being brought: there is no scan yet.
        _ = try film(Array(Self.shown.prefix(1)), until: 1)
        XCTAssertNil(try RecordingReader.takeUp(working))
        XCTAssertNil(RecordingReader.movie(in: working))
    }

    /// Photos can turn a film without touching its pictures.
    func testAFilmThatIsStoredTurnedIsReadUpright() throws {
        let made = Made.all[0]
        let movie = try film([(0, made.detail), (1, made.appraisal)], until: 3, turned: true)
        let reader = Drawn(), saved = try read(RecordingReader(movie, folder: working, manifest: Self.manifest, reader: reader)).get()
        XCTAssertEqual(saved.measured.recording?.size, "720×1560")
        XCTAssertEqual(reader.order, [1, 2])
        XCTAssertEqual(Set(try bars().map(\.iv)), [made.iv])
    }

    func testWhatCannotBeRead() throws {
        let wide = try film([(0, Made.all[0].detail)], until: 1, wide: true)
        XCTAssertEqual(refusal(read(try RecordingReader(wide, folder: working, manifest: Self.manifest))), .wide)
        try FileManager.default.createDirectory(at: working, withIntermediateDirectories: true)
        let other = working.appendingPathComponent("recording.mov")
        try Data("no film".utf8).write(to: other)
        XCTAssertEqual(refusal(read(try RecordingReader(other, folder: working, manifest: Self.manifest))), .unreadable)
        XCTAssertFalse(FileManager.default.fileExists(atPath: working.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))  // an empty scan would be no use
    }

    func testOnlySoMuchOfALongOneIsRead() throws {
        XCTAssertEqual(ScanLimits.maxSeconds, 600)  // the computer takes no more either (boxscan/scan/phone.py)
        let made = Made.all[0], movie = try film([(0, made.detail), (58.5, made.appraisal)], until: 75, every: 20)
        let recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: Empty())
        recording.longest = 60
        let saved = try read(recording).get()
        XCTAssertEqual(saved.seconds, 60)
        XCTAssertEqual(saved.measured.stopped, "영상이 길어 앞의 1분만 읽음")
        XCTAssertEqual(try bars().map(\.tick), Array(585..<600))
        XCTAssertNotNil(try part(ScanFile.picture(60)))
        XCTAssertNil(try part(ScanFile.picture(61)))
    }

    // MARK: - Tools

    private static let manifest = Manifest(app: "test", system: "test", recognizer: "",
                                           created: Date(timeIntervalSince1970: 1.8e9), allShiny: false)
    private static let shown = Array(zip(starts, Made.all.flatMap(\.screens)))

    private func read(_ recording: RecordingReader) -> Result<Manifest, Error> {
        let done = expectation(description: "read")
        var result: Result<Manifest, Error>?
        recording.read(to: file) {
            result = $0
            done.fulfill()
        }
        wait(for: [done], timeout: 120)
        return result ?? .failure(CocoaError(.fileReadUnknown))
    }

    private func refusal(_ result: Result<Manifest, Error>) -> RecordingReader.Refusal? {
        if case .failure(let error) = result { return error as? RecordingReader.Refusal }
        return nil
    }

    private func checkThatEverythingWasRead(_ saved: Manifest) {
        XCTAssertEqual(saved.measured.textFailures, 0, saved.measured.textError ?? "")
        XCTAssertEqual(saved.seconds, 18)
        XCTAssertEqual(saved.pokemon.map(\.cp), Made.all.map(\.cp))
        XCTAssertEqual(saved.pokemon.map(\.species), Made.all.map(\.name))
        XCTAssertEqual(saved.pokemon.map(\.missing), [[], []])
    }

    /// A part of the scan's file, which holds its parts as they are: a head of 30 bytes, the name, the part.
    private func part(_ name: String) throws -> Data? {
        let data = try Data(contentsOf: file)
        guard let place = data.range(of: Data(name.utf8)) else { return nil }
        let size = data[(place.lowerBound - 8)..<(place.lowerBound - 4)].reversed().reduce(0) { $0 << 8 | Int($1) }
        return data[place.upperBound..<(place.upperBound + size)]
    }

    private func bars() throws -> [BarReading] {
        try XCTUnwrap(try part(ScanFile.bars)).split(separator: 0x0A)
            .map { try JSONDecoder().decode(BarReading.self, from: Data($0)) }
    }

    /// The scan's folder as the next start finds it, of an app that ended while the tenth picture was read.
    private func cutOff() throws -> URL {
        let movie = try film(), never = DispatchSemaphore(value: 0)
        let reader = Drawn { if $0 == 10 { never.wait() } }
        let recording = try RecordingReader(movie, folder: working, manifest: Self.manifest, reader: reader)
        recording.ahead = 1
        recording.read(to: file) { _ in }
        let picture = working.appendingPathComponent(ScanFile.picture(13))
        while !FileManager.default.fileExists(atPath: picture.path) || reader.order.last != 10 {
            Thread.sleep(forTimeInterval: 0.01)
        }
        Thread.sleep(forTimeInterval: 0.3)  // the decoder waits there
        let left = folder.appendingPathComponent("left")
        try FileManager.default.copyItem(at: working, to: left)  // this process still holds the first one's files
        return left
    }

    /// Cuts a film off in the middle of a picture that begins at `time` or a little later. Says when the first picture
    /// begins that is lost with it: they lie in the order in which they are decoded, and one that is shown earlier than
    /// the one before it cannot be decoded without that one.
    private func cut(_ movie: URL, at time: Double) async throws -> Double {
        let tracks = try await AVURLAsset(url: movie).loadTracks(withMediaType: .video)
        let place = try XCTUnwrap(tracks.first?.makeSampleCursorAtFirstSampleInDecodeOrder())
        while place.presentationTimeStamp.seconds < time { XCTAssertEqual(place.stepInDecodeOrder(byCount: 1), 1) }
        let bytes = place.currentSampleStorageRange
        var lost = place.presentationTimeStamp.seconds
        while place.stepInDecodeOrder(byCount: 1) == 1 { lost = min(lost, place.presentationTimeStamp.seconds) }
        let file = try FileHandle(forWritingTo: movie)
        try file.truncate(atOffset: UInt64(bytes.offset + bytes.length / 2))
        try file.close()
        return lost
    }

    /// Makes a film: each picture from its time on, sent again now and then as a phone does while something moves.
    /// `inPlay`: with its list of pictures at the beginning, so that it can be opened when its end is missing.
    private func film(_ shown: [(Double, Picture)] = RecordingTests.shown, until end: Double = 18, every step: Double = 0.37,
                      turned: Bool = false, wide: Bool = false, inPlay: Bool = false) throws -> URL {
        let movie = working.appendingPathComponent(RecordingReader.name + ".mov")
        try? FileManager.default.removeItem(at: movie)
        let writer = try AVAssetWriter(outputURL: movie, fileType: .mov), lying = turned || wide
        writer.shouldOptimizeForNetworkUse = inPlay
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: lying ? 1560 : 720,
            AVVideoHeightKey: lying ? 720 : 1560,
            AVVideoColorPropertiesKey: [AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
                                        AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
                                        AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2],
            AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: 8_000_000]])
        if turned { input.transform = CGAffineTransform(a: 0, b: 1, c: -1, d: 0, tx: 720, ty: 0) }
        let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: nil)
        writer.add(input)
        XCTAssertTrue(writer.startWriting())
        writer.startSession(atSourceTime: .zero)
        for (index, (start, picture)) in shown.enumerated() {
            let next = index + 1 < shown.count ? shown[index + 1].0 : end
            let buffer = lying ? picture.lying : picture.buffer(kCVPixelFormatType_32BGRA)
            for time in stride(from: start, to: next, by: step) {
                while !input.isReadyForMoreMediaData { Thread.sleep(forTimeInterval: 0.002) }
                XCTAssertTrue(adaptor.append(buffer, withPresentationTime: CMTime(seconds: time, preferredTimescale: 600)))
            }
        }
        input.markAsFinished()
        writer.endSession(atSourceTime: CMTime(seconds: end, preferredTimescale: 600))
        let done = expectation(description: "film")
        writer.finishWriting { done.fulfill() }
        wait(for: [done], timeout: 60)
        XCTAssertEqual(writer.status, .completed, "\(String(describing: writer.error))")
        return movie
    }
}

/// Finds no text at all.
private final class Empty: ScreenReader {
    let version = "empty", chipError: String? = nil

    func read(_ url: URL, frame: Int) throws -> TextFrame { TextFrame(frame: frame, width: 720, height: 1560, lines: []) }
}

private extension Picture {
    /// The picture lying on its left side: a film that is stored like this says that it is to be turned to the right.
    var lying: CVPixelBuffer {
        let upright = buffer(kCVPixelFormatType_32BGRA)
        var made: CVPixelBuffer?
        CVPixelBufferCreate(nil, 1560, 720, kCVPixelFormatType_32BGRA, nil, &made)
        let turned = made!
        CVPixelBufferLockBaseAddress(upright, .readOnly)
        CVPixelBufferLockBaseAddress(turned, [])
        defer {
            CVPixelBufferUnlockBaseAddress(upright, .readOnly)
            CVPixelBufferUnlockBaseAddress(turned, [])
        }
        let from = CVPixelBufferGetBaseAddress(upright)!, to = CVPixelBufferGetBaseAddress(turned)!
        let (wide, long) = (CVPixelBufferGetBytesPerRow(upright), CVPixelBufferGetBytesPerRow(turned))
        for y in 0..<720 {
            for x in 0..<1560 {
                let pixel = from.loadUnaligned(fromByteOffset: x * wide + (719 - y) * 4, as: UInt32.self)
                to.storeBytes(of: pixel, toByteOffset: y * long + x * 4, as: UInt32.self)
            }
        }
        return turned
    }
}
#endif
