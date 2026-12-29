import Foundation

/// The program's data folder on the phone, and what each build of the app brings along for it: its seed
/// (harness/phone_seed.py), a copy of a computer's boxes and game data, its game data alone, or a made-up box for
/// trying the app.
///
/// The first start copies the whole seed. From then on the boxes in the folder are the phone's own: what is saved from
/// scans is only there. So a later build brings newer game data and boss lists, and never another box. Only a made-up
/// box gives way: to the user's own, and as long as nothing was saved into it to another made-up one. When a backup
/// was restored into it, it is a box of the user's own.
struct DataFolder {
    /// What the seed says about itself (seed.json); the folder keeps it to know which one it was made from.
    struct Seed: Decodable, Equatable, Sendable {
        /// When it was made: "2026-12-28T12:05:09+00:00".
        var made: String
        var madeUp: Bool
        /// The raid that the trial calculates.
        var boss: String
        var tier: String
        /// How many Pokémon the first box had then.
        var box: Int
        var reference: String

        enum CodingKeys: String, CodingKey {
            case made, madeUp = "made_up", boss, tier, box, reference
        }
    }

    enum Change: Equatable { case whole, gameData, nothing }

    /// What anybody's folder has the same of: it comes from the computer, and the next build brings it again.
    static let gameData = ["reference", "raid-bosses", "events", "releases", "availability", "research", "sprites"]
    /// What the phone itself has put among that: the tiers that the user has seen in the game, and saved results.
    static let own = ["max-tiers.json", "cache"]
    /// What a phone's backup (iCloud, a computer) need not hold: the next build brings it, the program fetches it or
    /// works it out again. The boss lists are not among it, since the tiers that the user has set lie between them.
    static let notBackedUp = gameData.filter { $0 != "raid-bosses" } + ["raid-bosses/cache", "downloads", "lists.json"]
    private static let stamp = "seed.json"

    /// What the user has done to the folder, as the file "used" in it says.
    private enum Use: String {
        /// Something was saved or changed.
        case changed
        /// A backup has taken the place of the box.
        case restored
    }

    var folder: URL
    private let files = FileManager.default

    init(_ folder: URL) {
        self.folder = folder
    }

    /// Brings the folder up to date with the seed of this build. Cut short at any point, the next start does it again.
    @discardableResult
    func plant(_ source: URL) throws -> (change: Change, seed: Seed) {
        let text = try Data(contentsOf: source.appendingPathComponent(Self.stamp))
        let new = try JSONDecoder().decode(Seed.self, from: text)
        let change = try change(to: new, text, from: source)
        switch change {
        case .whole: try replace(with: source)
        case .gameData: try renew(from: source, text)
        case .nothing: break
        }
        // The boxes and the scans are only here: they belong into a backup. A file that the program writes anew loses
        // the mark, and has it again at the next start.
        for name in ["", "raid-bosses"] { exclude(false, folder.appendingPathComponent(name)) }
        for name in Self.notBackedUp { exclude(true, folder.appendingPathComponent(name)) }
        return (change, seed ?? new)
    }

    /// To be called for each request that has changed something in the folder (Place.changes).
    func changed(by request: URL) {
        let now: Use = request.lastPathComponent == "restore" ? .restored : .changed
        guard use != .restored, use != now else { return }
        try? Data(now.rawValue.utf8).write(to: folder.appendingPathComponent("used"), options: .atomic)
    }

    private var use: Use? {
        (try? String(contentsOf: folder.appendingPathComponent("used"), encoding: .utf8)).flatMap(Use.init)
    }

    /// What the folder was made from; nil before the first start.
    private var seed: Seed? {
        (try? Data(contentsOf: folder.appendingPathComponent(Self.stamp)))
            .flatMap { try? JSONDecoder().decode(Seed.self, from: $0) }
    }

    private func change(to new: Seed, _ text: Data, from source: URL) throws -> Change {
        guard files.fileExists(atPath: folder.path) else { return .whole }
        // Left out of a backup, the game data is missing on a phone that was set up from one.
        let missing = Self.gameData.contains { name in
            files.fileExists(atPath: source.appendingPathComponent(name).path)
                && !files.fileExists(atPath: folder.appendingPathComponent(name).path)
        }
        let same = (try? Data(contentsOf: folder.appendingPathComponent(Self.stamp))) == text
        guard let old = seed else { return new.madeUp ? .nothing : .gameData }
        if same { return missing ? .gameData : .nothing }
        if old.madeUp, use != .restored { return !new.madeUp || use == nil ? .whole : .nothing }
        // Made-up game data knows none of the names in a real box.
        if new.madeUp { return .nothing }
        return missing || old.madeUp || new.made > old.made ? .gameData : .nothing
    }

    private func replace(with source: URL) throws {
        let partial = folder.appendingPathExtension("partial")
        try? files.removeItem(at: partial)
        try copy(source, to: partial)
        if files.fileExists(atPath: folder.path) { try files.removeItem(at: folder) }
        try files.moveItem(at: partial, to: folder)
    }

    private func renew(from source: URL, _ text: Data) throws {
        for name in Self.gameData {
            let from = source.appendingPathComponent(name), to = folder.appendingPathComponent(name)
            guard files.fileExists(atPath: from.path) else { continue }
            try files.createDirectory(at: to, withIntermediateDirectories: true)
            let brought = children(of: from)
            for child in brought {
                let place = to.appendingPathComponent(child), there = files.fileExists(atPath: place.path)
                if there, Self.own.contains(child) { continue }
                // "current" names the version to read: it goes last, when that version is there.
                if child == "current" { continue }
                if there { try files.removeItem(at: place) }
                try copy(from.appendingPathComponent(child), to: place)
            }
            if brought.contains("current") {
                let place = to.appendingPathComponent("current")
                try Data(contentsOf: from.appendingPathComponent("current")).write(to: place, options: .atomic)
            }
            for child in children(of: to) where !brought.contains(child) && !Self.own.contains(child) {
                try files.removeItem(at: to.appendingPathComponent(child))
            }
        }
        try text.write(to: folder.appendingPathComponent(Self.stamp), options: .atomic)
    }

    /// What comes out of the app may be marked as not to be written; the program writes to the box's file.
    private func copy(_ source: URL, to place: URL) throws {
        try files.copyItem(at: source, to: place)
        func open(_ item: URL) {
            var folder: ObjCBool = false
            _ = files.fileExists(atPath: item.path, isDirectory: &folder)
            try? files.setAttributes([.posixPermissions: folder.boolValue ? 0o755 : 0o644], ofItemAtPath: item.path)
        }
        open(place)
        let all = files.enumerator(at: place, includingPropertiesForKeys: nil)
        while let item = all?.nextObject() as? URL { open(item) }
    }

    private func children(of place: URL) -> [String] {
        ((try? files.contentsOfDirectory(atPath: place.path)) ?? []).sorted()
    }

    private func exclude(_ excluded: Bool, _ place: URL) {
        #if canImport(Darwin)
        guard files.fileExists(atPath: place.path) else { return }
        var place = place, values = URLResourceValues()
        values.isExcludedFromBackup = excluded
        try? place.setResourceValues(values)
        #endif
    }
}
