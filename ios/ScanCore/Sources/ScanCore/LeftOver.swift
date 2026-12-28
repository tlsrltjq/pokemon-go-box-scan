import Foundation

/// What a scan left in its folder when the app was ended in the middle of it: by the system for want of memory, by the
/// user, by an error. The last line of a file or the last picture may be cut off in the middle.
struct LeftOver {
    /// Holds the numbers of the pictures whose text was begun, a line each.
    static let begun = "reading"
    /// A picture that was begun this often and gave no text is left out, or the app might end at every start.
    private static let tries = 2

    let manifest: Manifest
    let text: [TextFrame]
    let bars: [BarReading]
    /// The pictures whose text was not read yet.
    let unread: [Int]

    private static let ended = ", 저장하는 도중에 앱이 꺼짐"
    private static let name = Pattern(#"^frame-(\d{3})\.jpg$"#)

    init?(_ folder: URL) {
        guard let data = try? Data(contentsOf: folder.appendingPathComponent(ScanFile.manifest)),
              var manifest = try? Manifest(data) else { return nil }
        let pictures = Set(Self.pictures(folder).filter { Self.whole($0.value) }.keys)
        guard let newest = pictures.max() else { return nil }

        var text: [Int: TextFrame] = [:]
        for one in Self.lines(TextFrame.self, folder.appendingPathComponent(ScanFile.text))
        where pictures.contains(one.frame) && text[one.frame] == nil {
            text[one.frame] = one
        }
        var bars: [BarReading] = []
        for one in Self.lines(BarReading.self, folder.appendingPathComponent(ScanFile.bars)) {
            if let last = bars.last, one.tick <= last.tick { continue }
            bars.append(one)
        }
        var begun: [Int: Int] = [:]
        let numbers = (try? Data(contentsOf: folder.appendingPathComponent(Self.begun))) ?? Data()
        for line in numbers.split(separator: 0x0A) {
            if let frame = Int(String(decoding: line, as: UTF8.self)) { begun[frame, default: 0] += 1 }
        }
        let missing = pictures.filter { text[$0] == nil }.sorted()
        let hopeless = missing.filter { begun[$0, default: 0] >= Self.tries }

        let ticks = (bars.last?.tick ?? -1) + 1
        manifest.seconds = max(manifest.seconds, Double(ticks) / Double(ScanLimits.ticksPerSecond), Double(newest))
        // Counted again, from the text that is there and from what is read now.
        manifest.measured.details = 0
        manifest.measured.detailsUnread = 0
        manifest.measured.textFailures = hopeless.count
        if !hopeless.isEmpty {
            manifest.measured.textError = "두 번 시도해도 읽지 못한 그림: "
                + hopeless.map(String.init).joined(separator: ", ")
        }
        if let before = manifest.measured.stopped {
            if !before.contains(Self.ended) { manifest.measured.stopped = before + Self.ended }
        } else {
            manifest.measured.stopped = "앱이 도중에 꺼짐"
        }

        self.manifest = manifest
        self.text = text.values.sorted { $0.frame < $1.frame }
        self.bars = bars
        unread = missing.filter { !hopeless.contains($0) }
    }

    /// Leaves whole lines and whole pictures only.
    func rewrite(_ folder: URL) throws {
        try Self.write(text, folder.appendingPathComponent(ScanFile.text))
        try Self.write(bars, folder.appendingPathComponent(ScanFile.bars))
        for (_, picture) in Self.pictures(folder) where !Self.whole(picture) {
            try FileManager.default.removeItem(at: picture)
        }
    }

    private static func pictures(_ folder: URL) -> [Int: URL] {
        var found: [Int: URL] = [:]
        let files = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        for file in files ?? [] {
            if let number = name.search(file.lastPathComponent)?[1].flatMap({ Int($0) }) { found[number] = file }
        }
        return found
    }

    /// A JPEG begins and ends with a mark of its own. The end's cannot be part of a picture.
    private static func whole(_ picture: URL) -> Bool {
        guard let data = try? Data(contentsOf: picture, options: .mappedIfSafe) else { return false }
        return data.prefix(2) == Data([0xFF, 0xD8]) && data.suffix(16).range(of: Data([0xFF, 0xD9])) != nil
    }

    /// The lines that can be read.
    private static func lines<Line: Decodable>(_ kind: Line.Type, _ file: URL) -> [Line] {
        let data = (try? Data(contentsOf: file)) ?? Data(), decoder = JSONDecoder()
        return data.split(separator: 0x0A).compactMap { try? decoder.decode(kind, from: Data($0)) }
    }

    private static func write<Line: Encodable>(_ lines: [Line], _ file: URL) throws {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .withoutEscapingSlashes
        var data = Data()
        for line in lines {
            data.append(try encoder.encode(line))
            data.append(0x0A)
        }
        try data.write(to: file, options: .atomic)
    }
}
