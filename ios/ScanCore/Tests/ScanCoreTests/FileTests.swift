import XCTest
@testable import ScanCore

/// The scan file's own parts, without pictures of a phone.
final class FileTests: XCTestCase {
    private func manifest() -> Manifest {
        var made = Manifest(app: "1", system: "iOS", recognizer: "made up", created: Date(timeIntervalSince1970: 1e9),
                            allShiny: true)
        var pokemon = Checklist.all([ScreenReading(frame: 3, cp: 500, maxHP: 90, species: "하나몬")], [])
        pokemon[0].read = [.detail, .maxMoves]
        made.pokemon = pokemon
        made.seconds = 12.5
        made.measured.detailsUnread = 4
        made.measured.textChipError = "made up"
        made.measured.heat = ["0초 보통"]
        return made
    }

    func testAFullPhoneIsKnownByItsErrors() {
        let inner = NSError(domain: NSPOSIXErrorDomain, code: Int(ENOSPC))
        let outer = NSError(domain: "somebody", code: 7, userInfo: [NSUnderlyingErrorKey: NSError(
            domain: NSCocoaErrorDomain, code: 512, userInfo: [NSUnderlyingErrorKey: inner])])
        for error in [CocoaError(.fileWriteOutOfSpace) as Error, POSIXError(.ENOSPC), inner, outer] {
            XCTAssertTrue(error.isFullStorage, "\(error)")
            XCTAssertEqual(error.described, "저장 공간이 모자랍니다")
        }
        let other = CocoaError(.fileReadCorruptFile)
        XCTAssertFalse(other.isFullStorage)
        XCTAssertTrue(other.described.hasSuffix("(NSCocoaErrorDomain 259)"), other.described)
    }

    /// What was begun is taken away: it would take the room that is left.
    func testNothingIsLeftOfAFileThatCouldNotBeMade() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        try manifest().encoded().write(to: folder.appendingPathComponent(ScanFile.manifest))  // the text is missing
        let file = folder.appendingPathComponent("made up.boxscan")
        XCTAssertThrowsError(try ScanFile.pack(folder, to: file))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path), [ScanFile.manifest])
    }

    func testTheManifestComesBackTheSame() throws {
        XCTAssertEqual(try Manifest(manifest().encoded()), manifest())
    }

    func testAPackedFolderIsAZipWithTheManifestFirst() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let parts = [ScanFile.manifest: try manifest().encoded(), ScanFile.text: Data("{}\n".utf8),
                     ScanFile.bars: Data(), ScanFile.picture(12): Data((0..<5000).map { UInt8($0 % 251) }),
                     ScanFile.picture(3): Data("picture".utf8)]
        for (name, data) in parts { try data.write(to: folder.appendingPathComponent(name)) }
        try Data("left out".utf8).write(to: folder.appendingPathComponent("notes.txt"))
        let file = folder.appendingPathComponent("made up.boxscan")
        try ScanFile.pack(folder, to: file)
        try ScanFile.pack(folder, to: file)  // again over the first one
        XCTAssertEqual(try ScanFile.manifest(of: file), manifest())

        // What another program finds from the directory at the end of the file.
        let data = [UInt8](try Data(contentsOf: file))
        func number(_ at: Int, _ count: Int) -> Int { (0..<count).reduce(0) { $0 | Int(data[at + $1]) << (8 * $1) } }
        let end = data.count - 22
        XCTAssertEqual(number(end, 4), 0x0605_4B50)
        XCTAssertEqual(number(end + 10, 2), parts.count)
        var at = number(end + 16, 4)
        XCTAssertEqual(at + number(end + 12, 4), end)
        var names: [String] = []
        while at < end {
            XCTAssertEqual(number(at, 4), 0x0201_4B50)
            let size = number(at + 24, 4), letters = number(at + 28, 2), start = number(at + 42, 4)
            let name = String(decoding: data[(at + 46)..<(at + 46 + letters)], as: UTF8.self)
            let body = Data(data[(start + 30 + letters)..<(start + 30 + letters + size)])
            XCTAssertEqual(body, parts[name], name)
            XCTAssertEqual(number(at + 16, 4), Int(ScanFile.checksum(body)))
            XCTAssertEqual(number(start, 4), 0x0403_4B50)
            names.append(name)
            at += 46 + letters
        }
        XCTAssertEqual(names, [ScanFile.manifest, ScanFile.text, ScanFile.bars, "frame-003.jpg", "frame-012.jpg"])
        XCTAssertEqual(ScanFile.checksum(Data("123456789".utf8)), 0xCBF4_3926)
    }
}
