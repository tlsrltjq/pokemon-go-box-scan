import XCTest
@testable import ScanCore

/// The rules answer the made-up cases of phone/cases.json as Python does (harness/phone_cases.py wrote the answers).
/// The Android app's copy of the rules answers the same file (android/core).
final class RulesTests: XCTestCase {
    private static let cases: Cases = {
        var url = URL(fileURLWithPath: #filePath)  // ios/ScanCore/Tests/ScanCoreTests/RulesTests.swift
        for _ in 0..<5 { url.deleteLastPathComponent() }
        url.appendPathComponent("phone/cases.json")
        return try! JSONDecoder().decode(Cases.self, from: Data(contentsOf: url))
    }()

    func testScreens() {
        XCTAssertGreaterThan(Self.cases.screens.count, 100)
        for (index, item) in Self.cases.screens.enumerated() {
            let found = Fields.read(item.lines.map(\.line), frame: 1, width: item.width)
            XCTAssertEqual(Short(found), item.answer, "screen \(index)")
        }
    }

    func testScans() {
        for (index, item) in Self.cases.scans.enumerated() {
            let frames = item.frames.map(\.reading)
            XCTAssertEqual(Grouping.groups(frames).map { $0[0].frame }, item.answer.groups, "scan \(index)")
            let found = Checklist.all(frames, item.appraisals.map(\.appraisal))
            XCTAssertEqual(found.map(Pokemon.init), item.answer.pokemon, "scan \(index)")
        }
    }

    func testBars() {
        for (index, item) in Self.cases.bars.enumerated() {
            let found = Bars.read(item.pixels)
            XCTAssertEqual(found?.map { [$0.iv, $0.fillEnd] }, item.answer, "image \(index)")
        }
    }

    func testAppraisals() {
        for (index, item) in Self.cases.readings.enumerated() {
            let found = Appraisal.group(item.readings.map(\.reading), ticksPerSecond: item.fps)
            XCTAssertEqual(found.count, item.answer.count, "readings \(index)")
            for (window, answer) in zip(found, item.answer) {
                XCTAssertEqual(window.start, answer.start, accuracy: 0.001, "readings \(index)")
                XCTAssertEqual(window.end, answer.end, accuracy: 0.001, "readings \(index)")
                XCTAssertEqual(window.iv, answer.iv, "readings \(index)")
            }
        }
    }

    /// The CP leaves the picture first when the user scrolls; only before that a missing one says something.
    func testAScrolledScreenIsToldApart() {
        func shown(_ y: Int, width: Int = 720) -> Bool {
            let lines = [TextLine(text: "CP500", confidence: 1, box: [9, 9, 9, 9]),
                         TextLine(text: "90 / 90 HP", confidence: 1, box: [300, y, 120, 24])]
            return Fields.headShown(TextFrame(frame: 1, width: width, height: width * 2, lines: lines))
        }
        XCTAssertTrue(shown(726))
        XCTAssertTrue(shown(335, width: 332))
        XCTAssertFalse(shown(500))
        XCTAssertFalse(shown(90))
        XCTAssertFalse(Fields.headShown(TextFrame(frame: 1, width: 720, height: 1560, lines: [])))
    }

    func testAlikeByLetters() {
        for item in Self.cases.letters {
            XCTAssertEqual(similarity(letters(item.names[0]), letters(item.names[1])), item.answer, accuracy: 0.00001,
                           "\(item.names)")
        }
        XCTAssertTrue(sameName("테오키스", "테호키스"))
        XCTAssertFalse(sameName("이상해풀", "이상해꽃"))
    }

    func testAlike() {
        for item in Self.cases.alike {
            XCTAssertEqual(similarity(item.names[0], item.names[1]), item.answer, accuracy: 0.00001, "\(item.names)")
        }
    }
}

final class SignalsTests: XCTestCase {
    private func pokemon(_ number: Int, cp: Int?, read: Set<Checklist.Screen>) -> Checklist {
        let frame = ScreenReading(frame: number * 10, cp: cp, maxHP: 100, species: "하나몬\(number)")
        var found = Checklist.all([frame], [])[0]
        (found.number, found.read) = (number, read)
        return found
    }

    func testOneSoundPerUpdateTheMostImportantFirst() {
        var signals = Signals()
        func sound(_ all: Checklist...) -> Signals.Sound? { signals.next(ScanProgress(all)!).sound }
        XCTAssertNil(sound(pokemon(1, cp: nil, read: [])))
        XCTAssertEqual(sound(pokemon(1, cp: 10, read: [.detail])), .tick)
        XCTAssertNil(sound(pokemon(1, cp: 10, read: [.detail])))
        XCTAssertEqual(sound(pokemon(1, cp: 10, read: [.detail, .appraisal])), .chime)
        XCTAssertNil(sound(pokemon(1, cp: 10, read: [.detail, .appraisal])))
        let done = pokemon(1, cp: 10, read: [.detail, .appraisal]), half = pokemon(2, cp: 20, read: [.detail])
        XCTAssertEqual(sound(done, half), .tick)
        // Moved on before the second was complete: said once, not before the third's CP is read.
        XCTAssertNil(sound(half, pokemon(3, cp: nil, read: [])))
        XCTAssertEqual(sound(half, pokemon(3, cp: 30, read: [.detail])), .missed)
        XCTAssertNil(sound(half, pokemon(3, cp: 30, read: [.detail])))
        // Back to the one that was missed: the third is now the one before it, on purpose.
        var back = pokemon(4, cp: 20, read: [.detail])
        back.species = half.species
        XCTAssertEqual(sound(pokemon(3, cp: 30, read: [.detail]), back), .tick)
    }

    /// When the reading gets behind, the newest picture is read first, and what lies before it later.
    func testPicturesReadLaterMakeNoSoundTwiceAndNoFalseWarning() {
        var signals = Signals()
        func next(_ all: Checklist...) -> (sound: Signals.Sound?, missed: Checklist?) { signals.next(ScanProgress(all)!) }
        // Pictures of the first one are still waiting when the second is on the screen: nothing is said about it.
        var waiting = pokemon(1, cp: 10, read: [.detail])
        waiting.unread = true
        var found = next(waiting, pokemon(2, cp: 20, read: [.detail, .appraisal]))
        XCTAssertEqual(found.sound, .chime)
        XCTAssertNil(found.missed)
        // One more turns up between the two, so the second is the third now, and an earlier picture of it is read.
        var later = pokemon(2, cp: 20, read: [.detail, .appraisal])
        (later.number, later.start) = (3, 17)
        var between = pokemon(2, cp: 15, read: [.detail, .appraisal])
        between.start = 14
        found = next(waiting, between, later)
        XCTAssertNil(found.sound)
        XCTAssertNil(found.missed)
        // All are read, and the one before still lacks a screen: now it is said, once.
        between.read = [.detail]
        found = next(waiting, between, later)
        XCTAssertEqual(found.sound, .missed)
        XCTAssertEqual(found.missed, between)
        between.start = 13
        found = next(waiting, between, later)
        XCTAssertNil(found.sound)
        XCTAssertEqual(found.missed, between)
    }

    func testANewPokemonIsShownAtOnceAndCountsWithItsSecondScreen() throws {
        var frame = 0
        func screen(_ cp: Int?, _ name: String?) -> ScreenReading {
            frame += 1
            return ScreenReading(frame: frame, cp: cp, maxHP: cp.map { $0 / 10 }, species: name)
        }
        func check(_ frames: [ScreenReading], _ names: [String], _ newcomer: String?, line: UInt = #line) {
            let all = Checklist.all(frames, []), next = Checklist.newcomer(frames, number: names.count + 1)
            XCTAssertEqual(all.map(\.species), names, line: line)
            XCTAssertEqual(next?.species, newcomer, line: line)
        }
        let one = [screen(500, "하나몬"), screen(500, "하나몬"), screen(500, "하나몬")]
        check([], [], nil)
        check([one[0]], ["하나몬"], nil)
        check(one, ["하나몬"], nil)
        let two = one + [screen(700, "두몬")]
        check(two, ["하나몬"], "두몬")
        let newcomer = try XCTUnwrap(Checklist.newcomer(two, number: 2))
        XCTAssertEqual(newcomer.read, [.detail])
        XCTAssertFalse(newcomer.complete)
        let blank = two + [screen(nil, nil)]
        check(blank, ["하나몬"], "두몬")  // says nothing: still open
        check(blank + [screen(700, "두몬")], ["하나몬", "두몬"], nil)
        check(two + [screen(500, "하나몬")], ["하나몬"], nil)  // it was only misread
        check(two + [screen(900, "세몬")], ["하나몬", "두몬"], "세몬")
    }

    func testAPokemonWithPicturesStillWaitingIsMarked() {
        func screen(_ frame: Int, _ cp: Int, _ name: String) -> ScreenReading {
            ScreenReading(frame: frame, cp: cp, maxHP: cp / 10, species: name)
        }
        let frames = [screen(3, 500, "하나몬"), screen(4, 500, "하나몬"), screen(9, 700, "두몬"), screen(10, 700, "두몬"),
                      screen(20, 900, "세몬"), screen(21, 900, "세몬")]
        func marks(_ unread: Int...) -> [Bool] { Checklist.all(frames, [], unread: unread).map(\.unread) }
        XCTAssertEqual(marks(), [false, false, false])
        XCTAssertEqual(marks(1), [true, false, false])
        XCTAssertEqual(marks(6), [true, true, false])  // before the second one or after the first: not known yet
        XCTAssertEqual(marks(12), [false, true, true])
        XCTAssertEqual(marks(22), [false, false, true])
    }
}

// MARK: - cases.json

private struct Cases: Decodable {
    struct Screen: Decodable { var width: Int, lines: [Line], answer: Short }
    struct Scan: Decodable {
        struct Answer: Decodable { var groups: [Int], pokemon: [Pokemon] }
        var frames: [Short], appraisals: [Window], answer: Answer
    }
    struct Image: Decodable {
        var rows: [Rows], answer: [[Int]]?

        var pixels: Pixels {
            var bytes: [UInt8] = []
            for rows in rows {
                let row = rows.runs.flatMap { run in
                    [[UInt8]](repeating: [16, 8, 0].map { UInt8(run.colour >> $0 & 255) } + [255], count: run.count)
                        .flatMap { $0 }
                }
                for _ in 0..<rows.count { bytes += row }
            }
            return Pixels(width: Bars.referenceWidth, height: bytes.count / 4 / Bars.referenceWidth, bytes: bytes)
        }
    }
    struct Readings: Decodable { var fps: Double, readings: [Tick], answer: [Window] }
    struct Alike: Decodable { var names: [String], answer: Double }

    var screens: [Screen], scans: [Scan], bars: [Image], readings: [Readings], alike: [Alike], letters: [Alike]
}

/// [text, x, y, width, height]
private struct Line: Decodable {
    var line: TextLine

    init(from decoder: Decoder) throws {
        var row = try decoder.unkeyedContainer()
        let text = try row.decode(String.self)
        line = TextLine(text: text, confidence: 1, box: try (0..<4).map { _ in try row.decode(Int.self) })
    }
}

/// [how many rows, [how many pixels, "rrggbb"], ...]
private struct Rows: Decodable {
    struct Run: Decodable {
        var count: Int, colour: Int

        init(from decoder: Decoder) throws {
            var row = try decoder.unkeyedContainer()
            count = try row.decode(Int.self)
            colour = Int(try row.decode(String.self), radix: 16)!
        }
    }
    var count: Int, runs: [Run] = []

    init(from decoder: Decoder) throws {
        var row = try decoder.unkeyedContainer()
        count = try row.decode(Int.self)
        while !row.isAtEnd { runs.append(try row.decode(Run.self)) }
    }
}

/// [tick, [attack, defense, HP]]
private struct Tick: Decodable {
    var reading: BarReading

    init(from decoder: Decoder) throws {
        var row = try decoder.unkeyedContainer()
        let tick = try row.decode(Int.self)
        reading = BarReading(tick: tick, iv: try row.decode([Int].self), distance: [0, 0, 0])
    }
}

/// [start, end, [attack, defense, HP] or null]
private struct Window: Decodable {
    var start: Double, end: Double, iv: [Int]?

    init(from decoder: Decoder) throws {
        var row = try decoder.unkeyedContainer()
        start = try row.decode(Double.self)
        end = try row.decode(Double.self)
        iv = try row.decode([Int]?.self)
    }

    var appraisal: Appraisal { Appraisal(start: start, end: end, iv: iv) }
}

/// A parsed screen as harness/phone_cases.py writes it.
private struct Short: Decodable, Equatable {
    var frame: Int?, cp: Int?, max_hp: Int?, species: String?, nickname: String?, code: String?, max_state: String?
    var moves: [[String]]?, move_names: [[String]]?, max_moves: [String]?

    init(_ found: ScreenReading) {
        (cp, max_hp, species, nickname) = (found.cp, found.maxHP, found.species, found.nickname)
        (code, max_state) = (found.code, found.maxState)
        moves = found.moves.isEmpty ? nil : found.moves.map { [$0.name, $0.role.rawValue] }
        move_names = found.moveNames.isEmpty ? nil : found.moveNames.map { [$0.name, $0.role.rawValue] }
        max_moves = found.maxMoves.isEmpty ? nil : found.maxMoves
    }

    var reading: ScreenReading {
        func rows(_ short: [[String]]?) -> [ScreenReading.Move] {
            (short ?? []).map { ScreenReading.Move(name: $0[0], role: ScreenReading.Move.Role(rawValue: $0[1])!) }
        }
        return ScreenReading(frame: frame!, cp: cp, maxHP: max_hp, species: species, nickname: nickname, code: code,
                             moves: rows(moves), maxState: max_state, maxMoves: max_moves ?? [],
                             moveNames: rows(move_names))
    }
}

/// One Pokémon of a scan as live._checklist gives it.
private struct Pokemon: Decodable, Equatable {
    var species: String?, nickname: String?, cp: Int?, start_seconds: Double, has: [String: Bool], complete: Bool

    init(_ found: Checklist) {
        (species, nickname, cp, start_seconds) = (found.species, found.nickname, found.cp, found.start)
        has = Dictionary(uniqueKeysWithValues: found.wanted.map { ($0.rawValue, found.read.contains($0)) })
        complete = found.complete
    }
}
