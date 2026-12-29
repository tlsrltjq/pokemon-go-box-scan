import Foundation
import XCTest
@testable import ScanCore

final class DataFolderTests: XCTestCase {
    private var root = URL(fileURLWithPath: "/")
    private var data: DataFolder { DataFolder(root.appendingPathComponent("data")) }

    override func setUpWithError() throws {
        root = FileManager.default.temporaryDirectory.appendingPathComponent("data-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: root)
    }

    private func write(_ text: String, _ path: String) throws {
        let place = root.appendingPathComponent(path)
        try FileManager.default.createDirectory(at: place.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(text.utf8).write(to: place)
    }

    private func read(_ path: String) -> String? {
        (try? Data(contentsOf: root.appendingPathComponent(path))).map { String(decoding: $0, as: UTF8.self) }
    }

    private func request(_ path: String) throws -> URL {
        try XCTUnwrap(URL(string: "boxscan://localhost/p/p-12ab34/api/" + path))
    }

    /// A seed as harness/phone_seed.py makes one: a box, or none, and game data with the version that is in use.
    private func seed(_ name: String, made: Int, madeUp: Bool = false, box: String?) throws -> URL {
        try write("""
            {"made": "2026-12-\(made)T12:00:00+00:00", "made_up": \(madeUp), "boss": "그란돈", "tier": "5",
            "box": \(box == nil ? 0 : 3), "reference": "v\(made)"}
            """, "\(name)/seed.json")
        if let box {
            try write(box, "\(name)/profiles/p-12ab34/box.sqlite3")
            try write("[]", "\(name)/profiles.json")
        }
        for list in ["reference", "raid-bosses"] {
            try write("v\(made)\n", "\(name)/\(list)/current")
            try write("\(list) of \(made)", "\(name)/\(list)/v\(made)/data.json")
        }
        try write("tiers of the computer", "\(name)/raid-bosses/max-tiers.json")
        return root.appendingPathComponent(name)
    }

    func testTheFirstStartTakesEverythingAndTheNextOnesNothing() throws {
        let first = try seed("first", made: 10, box: "the computer's box")
        // As a signed app has them: not to be written.
        try FileManager.default.setAttributes([.posixPermissions: 0o444],
                                              ofItemAtPath: first.path + "/profiles/p-12ab34/box.sqlite3")
        let planted = try data.plant(first)
        XCTAssertEqual(planted.change, .whole)
        XCTAssertEqual(planted.seed.reference, "v10")
        XCTAssertEqual(read("data/raid-bosses/v10/data.json"), "raid-bosses of 10")
        try write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")  // it may be written now
        XCTAssertEqual(try data.plant(first).change, .nothing)
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the phone's box")
    }

    func testALaterBuildBringsGameDataAndLeavesTheBox() throws {
        try data.plant(seed("first", made: 10, box: "the computer's box"))
        try write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")
        try write("the phone's profiles", "data/profiles.json")
        try write("a scan", "data/0B3D915D-3C52-4D8F-9E57-0A5C1D2E3F40/phone.json")
        try write("tiers seen on the phone", "data/raid-bosses/max-tiers.json")
        try write("a result", "data/raid-bosses/cache/saved.json")

        let second = try seed("second", made: 12, box: "a newer box of the computer")
        let planted = try data.plant(second)
        XCTAssertEqual(planted.change, .gameData)
        XCTAssertEqual(planted.seed.reference, "v12")
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the phone's box")
        XCTAssertEqual(read("data/profiles.json"), "the phone's profiles")
        XCTAssertEqual(read("data/0B3D915D-3C52-4D8F-9E57-0A5C1D2E3F40/phone.json"), "a scan")
        XCTAssertEqual(read("data/raid-bosses/max-tiers.json"), "tiers seen on the phone")
        XCTAssertEqual(read("data/raid-bosses/cache/saved.json"), "a result")
        for list in ["reference", "raid-bosses"] {
            XCTAssertEqual(read("data/\(list)/current"), "v12\n")
            XCTAssertEqual(read("data/\(list)/v12/data.json"), "\(list) of 12")
            XCTAssertNil(read("data/\(list)/v10/data.json"))  // the version before is not kept
        }
        XCTAssertEqual(try data.plant(second).change, .nothing)

        // An older build over a newer one changes nothing, nor does one with a made-up box.
        XCTAssertEqual(try data.plant(seed("older", made: 11, box: "x")).change, .nothing)
        XCTAssertEqual(try data.plant(seed("made-up", made: 20, madeUp: true, box: "x")).change, .nothing)
        XCTAssertEqual(read("data/reference/current"), "v12\n")
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the phone's box")
    }

    func testAMadeUpBoxGivesWay() throws {
        try data.plant(seed("made-up", made: 10, madeUp: true, box: "made up"))
        XCTAssertEqual(try data.plant(seed("another", made: 9, madeUp: true, box: "another one")).change, .whole)
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "another one")
        // Something was saved into it: the next made-up one stays away, and the user's own box does not.
        data.changed(by: try request("scans/0b3d/individuals/0/approve"))
        XCTAssertEqual(try data.plant(seed("third", made: 12, madeUp: true, box: "third")).change, .nothing)
        XCTAssertEqual(try data.plant(seed("mine", made: 8, box: "the computer's box")).change, .whole)
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the computer's box")
        XCTAssertEqual(try data.plant(seed("fourth", made: 14, madeUp: true, box: "fourth")).change, .nothing)
    }

    /// An app for others comes with game data and nobody's box (phone_seed.py game).
    func testAnAppWithoutABoxBeginsEmptyAndTakesNoneAway() throws {
        XCTAssertEqual(try data.plant(seed("release", made: 10, box: nil)).change, .whole)
        XCTAssertNil(read("data/profiles.json"))
        XCTAssertEqual(read("data/raid-bosses/v10/data.json"), "raid-bosses of 10")
        // The app makes a profile, and Pokémon are saved into it. The next version leaves both.
        try write("the phone's profiles", "data/profiles.json")
        try write("the phone's box", "data/profiles/p-56cd78/box.sqlite3")
        data.changed(by: try request("pokemon"))
        XCTAssertEqual(try data.plant(seed("update", made: 12, box: nil)).change, .gameData)
        XCTAssertEqual(read("data/profiles.json"), "the phone's profiles")
        XCTAssertEqual(read("data/profiles/p-56cd78/box.sqlite3"), "the phone's box")
        XCTAssertEqual(read("data/reference/current"), "v12\n")
        XCTAssertEqual(try data.plant(seed("mine", made: 14, box: "the computer's box")).change, .gameData)
        XCTAssertNil(read("data/profiles/p-12ab34/box.sqlite3"))

        // Over a made-up box it is a whole new beginning.
        try FileManager.default.removeItem(at: data.folder)
        try data.plant(seed("made-up", made: 10, madeUp: true, box: "made up"))
        XCTAssertEqual(try data.plant(seed("release", made: 10, box: nil)).change, .whole)
        XCTAssertNil(read("data/profiles/p-12ab34/box.sqlite3"))
    }

    func testABackupMakesAMadeUpBoxTheUsersOwn() throws {
        let first = try seed("made-up", made: 20, madeUp: true, box: "made up")
        try data.plant(first)
        try write("the restored box", "data/profiles/p-12ab34/box.sqlite3")
        data.changed(by: try request("backups/restore"))
        data.changed(by: try request("pokemon/0b3d"))  // what is changed later does not make it less the user's own
        XCTAssertEqual(try data.plant(first).change, .nothing)
        XCTAssertEqual(try data.plant(seed("another", made: 21, madeUp: true, box: "another one")).change, .nothing)
        // The computer's copy brings the game data that knows its names, and leaves the box.
        XCTAssertEqual(try data.plant(seed("mine", made: 18, box: "the computer's box")).change, .gameData)
        XCTAssertEqual(read("data/reference/current"), "v18\n")
        XCTAssertEqual(try data.plant(seed("next", made: 23, box: "x")).change, .gameData)
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the restored box")
    }

    func testGameDataThatABackupLeftOutComesBack() throws {
        let first = try seed("first", made: 10, box: "the computer's box")
        try data.plant(first)
        try write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")
        try FileManager.default.removeItem(at: root.appendingPathComponent("data/reference"))
        XCTAssertEqual(try data.plant(first).change, .gameData)
        XCTAssertEqual(read("data/reference/v10/data.json"), "reference of 10")
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the phone's box")
    }

    func testAFolderThatSaysNothingOfItselfIsTakenForABoxOfTheOwner() throws {
        try write("a box", "data/profiles/p-12ab34/box.sqlite3")
        XCTAssertEqual(try data.plant(seed("made-up", made: 10, madeUp: true, box: "x")).change, .nothing)
        XCTAssertEqual(try data.plant(seed("mine", made: 10, box: "x")).change, .gameData)
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "a box")
        XCTAssertEqual(read("data/reference/current"), "v10\n")
    }

    #if canImport(Darwin)
    func testOnlyWhatComesAgainIsLeftOutOfABackup() throws {
        let first = try seed("first", made: 10, box: "x")
        try data.plant(first)
        func excluded(_ path: String) throws -> Bool? {
            try URL(fileURLWithPath: root.appendingPathComponent(path).path)  // a new one: what is asked is remembered
                .resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup
        }
        // What the program fetches and works out itself comes between the starts.
        try write("a list", "data/downloads/raidboss.json")
        try write("when they came", "data/lists.json")
        try write("a result", "data/raid-bosses/cache/saved.json")
        // An older build of the app has left the boss lists out as a whole. Its mark is copied from a folder that has
        // one: when macOS is asked to set it, it does so a second time a moment later, and a mark that was taken away
        // in between is there again for up to 0.4 s, or for good. On a phone the mark is as old as that build.
        let marked = root.appendingPathComponent("data/reference").path
        let bosses = root.appendingPathComponent("data/raid-bosses").path
        XCTAssertEqual(copyfile(marked, bosses, nil, copyfile_flags_t(COPYFILE_XATTR)), 0)
        XCTAssertEqual(try excluded("data/raid-bosses"), true)
        XCTAssertEqual(try data.plant(first).change, .nothing)
        for path in ["", "/profiles", "/profiles.json", "/raid-bosses", "/raid-bosses/max-tiers.json"] {
            XCTAssertEqual(try excluded("data" + path), false, path)
        }
        for path in ["/reference", "/downloads", "/lists.json", "/raid-bosses/cache"] {
            XCTAssertEqual(try excluded("data" + path), true, path)
        }
    }

    /// A new phone that was set up from the old one's backup: all that was marked is missing.
    func testAPhoneThatWasSetUpFromABackup() throws {
        let build = try seed("build", made: 10, box: "the computer's box")
        try write("events of the build", "build/events/current")
        try data.plant(build)
        try write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")
        try write("tiers seen on the phone", "data/raid-bosses/max-tiers.json")
        for name in DataFolder.notBackedUp { try? FileManager.default.removeItem(at: data.folder.appendingPathComponent(name)) }
        XCTAssertEqual(try data.plant(build).change, .gameData)
        XCTAssertEqual(read("data/reference/v10/data.json"), "reference of 10")
        XCTAssertEqual(read("data/events/current"), "events of the build")
        XCTAssertEqual(read("data/raid-bosses/current"), "v10\n")
        XCTAssertEqual(read("data/raid-bosses/max-tiers.json"), "tiers seen on the phone")
        XCTAssertEqual(read("data/profiles/p-12ab34/box.sqlite3"), "the phone's box")
    }
    #endif
}
