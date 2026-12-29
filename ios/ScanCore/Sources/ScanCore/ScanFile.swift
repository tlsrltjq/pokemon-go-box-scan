import Foundation

/// How the phone held up during a scan. The first version of the app is there to answer these questions; the numbers
/// go into the file as well.
struct Measurements: Codable, Equatable {
    // Does reading text work behind the game?
    var textRuns = 0
    var textRunsBehind = 0
    var textFailures = 0
    var textError: String?
    var textChipError: String?
    var textSeconds = 0.0
    var textSlowest = 0.0
    var textWaiting = 0  // the most screens waiting to be read at one time

    /// A recording that was read in place of the screen.
    struct Recording: Codable, Equatable {
        var size: String  // "1170×2532"
        var length: Double
        /// How long the phone read it, in seconds. Not known when the app was ended in the middle.
        var took: Double?
    }
    var recording: Recording?

    // Does the capture run without a break?
    var screens = 0
    var source: String?  // what the user chose to share
    var screenFormat: String?
    var pauses = 0  // the app got no time for more than 0.3 seconds
    var longestPause = 0.0
    var stopped: String?

    // Heat, battery, processor, memory
    var heat: [String] = []
    var batteryStart: Double?
    var batteryEnd: Double?
    var charging = false
    var processorAverage = 0  // percent of one core
    var processorBusiest = 0  // during a minute; at about 80 iOS ends an app behind another one
    var memoryMegabytes = 0

    // Does the window cover what must be read?
    var window: String?
    var windowSize: String?
    var details = 0  // screens that showed the HP, not scrolled down
    var detailsUnread = 0  // the CP was not read on them
    var appraised = 0
    var appraisedUnread = 0  // the Pokémon was never named
}

/// manifest.json, the first entry of a scan file. The computer needs the first part (boxscan/scan/phone.py); the rest is
/// for the app's own list and for finding out how a scan went.
struct Manifest: Codable, Equatable {
    static let format = "boxscan-phone/1"

    var format = Manifest.format
    var app: String
    var system: String
    var recognizer: String
    var created: Date
    var seconds = 0.0
    var ticksPerSecond = ScanLimits.ticksPerSecond
    var allShiny = false
    var pokemon: [Checklist] = []
    var measured = Measurements()

    func encoded() throws -> Data {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return try encoder.encode(self)
    }

    init(app: String, system: String, recognizer: String, created: Date, allShiny: Bool) {
        (self.app, self.system, self.recognizer) = (app, system, recognizer)
        (self.created, self.allShiny) = (created, allShiny)
    }

    init(_ data: Data) throws {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        self = try decoder.decode(Manifest.self, from: data)
    }
}

/// A .boxscan file: a zip without compression (the pictures are JPEG already) of manifest.json, ocr.jsonl, bars.jsonl
/// and frame-NNN.jpg, in that order.
enum ScanFile {
    static let manifest = "manifest.json", text = "ocr.jsonl", bars = "bars.jsonl"
    static func picture(_ frame: Int) -> String { String(format: "frame-%03d.jpg", frame) }

    static func pack(_ folder: URL, to target: URL) throws {
        let pictures = try FileManager.default.contentsOfDirectory(atPath: folder.path)
            .filter { $0.hasPrefix("frame-") && $0.hasSuffix(".jpg") }.sorted()
        let partial = target.appendingPathExtension("partial")
        do {
            try write([manifest, text, bars] + pictures, of: folder, to: partial)
        } catch {
            try? FileManager.default.removeItem(at: partial)  // most likely there is no room, and it takes what is left
            throw error
        }
        try? FileManager.default.removeItem(at: target)
        try FileManager.default.moveItem(at: partial, to: target)
    }

    private static func write(_ names: [String], of folder: URL, to place: URL) throws {
        try Data().write(to: place)
        let file = try FileHandle(forWritingTo: place)
        defer { try? file.close() }
        var directory = Data()
        var offset = 0, count = 0
        for name in names {
            let data = try Data(contentsOf: folder.appendingPathComponent(name))
            let shared = header(data, name: name), letters = Data(name.utf8)
            let local = joined(Data([0x50, 0x4B, 3, 4]), shared, letters)
            directory.append(joined(Data([0x50, 0x4B, 1, 2, 20, 0]), shared, bytes(0, 10), bytes(offset, 4), letters))
            try file.write(contentsOf: local)
            try file.write(contentsOf: data)
            offset += local.count + data.count
            count += 1
        }
        try file.write(contentsOf: directory)
        try file.write(contentsOf: joined(Data([0x50, 0x4B, 5, 6]), bytes(0, 4), bytes(count, 2), bytes(count, 2),
                                          bytes(directory.count, 4), bytes(offset, 4), bytes(0, 2)))
    }

    /// The manifest of a file this app packed, without reading the rest.
    static func manifest(of url: URL) throws -> Manifest {
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        guard let head = try file.read(upToCount: 30), head.count == 30, head.prefix(4) == Data([0x50, 0x4B, 3, 4]) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let size = Array(head[22..<26]).reversed().reduce(0) { $0 << 8 | Int($1) }
        try file.seek(toOffset: UInt64(30 + manifest.utf8.count))
        return try Manifest(file.read(upToCount: size) ?? Data())
    }

    /// The part that the local and the central header share: version to the length of the extra field.
    private static func header(_ data: Data, name: String) -> Data {
        joined(bytes(20, 2), bytes(0, 6), bytes(0x21, 2),  // stored; 1 January 1980
               bytes(Int(checksum(data)), 4), bytes(data.count, 4), bytes(data.count, 4), bytes(name.utf8.count, 2),
               bytes(0, 2))
    }

    /// A number with its lowest byte first.
    static func bytes(_ value: Int, _ count: Int) -> Data {
        Data((0..<count).map { UInt8(truncatingIfNeeded: value >> (8 * $0)) })
    }

    static func joined(_ parts: Data...) -> Data { parts.reduce(into: Data()) { $0.append($1) } }

    private static let table: [UInt32] = (0..<256).map { start in
        (0..<8).reduce(UInt32(start)) { value, _ in value & 1 == 1 ? 0xEDB8_8320 ^ (value >> 1) : value >> 1 }
    }

    static func checksum(_ data: Data) -> UInt32 {
        ~data.reduce(~UInt32(0)) { table[Int(($0 ^ UInt32($1)) & 255)] ^ ($0 >> 8) }
    }
}
