import Foundation
import XCTest
@testable import ScanCore

final class PlaceTests: XCTestCase {
    private func place(_ address: String) throws -> Place {
        Place(try XCTUnwrap(URL(string: "boxscan://localhost" + address)))
    }

    func testALinkLeadsToTheTabOfItsPage() throws {
        let expected: [(String, Place.Kind)] = [
            ("/p/p-12ab34/box", .page(.box, "box")), ("/p/p-12ab34/box#0b3d915d", .page(.box, "box")),
            ("/p/p-12ab34/raid?species=%EA%B7%B8%EB%9E%80%EB%8F%88&tier=5", .page(.battle, "raid")),
            ("/p/p-12ab34/max", .page(.battle, "max")), ("/p/p-12ab34/events", .page(.schedule, "events")),
            ("/p/p-12ab34/research", .page(.schedule, "research")), ("/p/p-12ab34/growth", .page(.growth, "growth")),
            ("/p/p-12ab34/rankings?kind=raid", .page(.growth, "rankings")), ("/p/p-12ab34/raids", .page(.battle, "raid")),
            ("/p/p-12ab34/", .start), ("/p/p-12ab34/?scan=", .start), ("/p/p-12ab34/?scan=0b3d915d-1", .scan("0b3d915d-1")),
            ("/p/p-12ab34/api/scans/0b3d915d-1/frames/3", .picture),
            ("/p/p-12ab34/api/scans/0b3d915d-1/evidence/12", .picture),
            ("/p/p-12ab34/api/scans/0b3d915d-1", .other), ("/p/p-12ab34/api/exports/box.xlsx", .other),
            ("/p/p-12ab34/boxes", .other),
        ]
        for (address, kind) in expected {
            let found = try place(address)
            XCTAssertEqual(found.kind, kind, address)
            XCTAssertEqual(found.profile, "p-12ab34", address)
        }
    }

    func testAnAddressWithoutAProfile() throws {
        XCTAssertEqual(try place("/raid"), try place("/raid"))
        XCTAssertNil(try place("/raid").profile)
        XCTAssertEqual(try place("/raid").kind, .page(.battle, "raid"))
        XCTAssertEqual(try place("/").kind, .start)
        XCTAssertEqual(try place("").kind, .start)
        XCTAssertEqual(try place("/assets/style.css").kind, .other)
        XCTAssertEqual(try place("/p").kind, .other)
    }

    func testWhatARequestChanges() throws {
        func changes(_ method: String, _ path: String) throws -> Bool {
            Place.changes(method, try XCTUnwrap(URL(string: "boxscan://localhost/p/p-12ab34/api/" + path)))
        }
        XCTAssertTrue(try changes("POST", "scans/0b3d/individuals/0/approve"))
        XCTAssertTrue(try changes("DELETE", "pokemon/0b3d"))
        XCTAssertTrue(try changes("PUT", "growth"))
        XCTAssertTrue(try changes("POST", "backups/restore"))
        XCTAssertFalse(try changes("GET", "pokemon"))
        XCTAssertFalse(try changes("POST", "raid/recommend"))
        XCTAssertFalse(try changes("POST", "raids/current/cached?week=1"))
        XCTAssertFalse(try changes("POST", "backups/preview"))
    }

    func testWhatCanTakeLong() throws {
        func calculates(_ path: String) throws -> Bool {
            Place.calculates(try XCTUnwrap(URL(string: "boxscan://localhost/p/p-12ab34/api/" + path)))
        }
        XCTAssertTrue(try calculates("raid/recommend"))
        XCTAssertTrue(try calculates("max/recommend"))
        XCTAssertTrue(try calculates("raids/current/recommend"))
        XCTAssertFalse(try calculates("raids/current/cached"))
        XCTAssertFalse(try calculates("raid/options?species=recommend"))
    }

    func testEveryPageIsInOneTab() {
        let pages = Part.allCases.flatMap(\.pages).map(\.path)
        XCTAssertEqual(Set(pages).count, pages.count)
        XCTAssertEqual(pages.count, 8)
    }
}

final class NameSearchTests: XCTestCase {
    func testPartsAndInitialsFindAName() {
        XCTAssertEqual(NameSearch.initials("마기라스 01"), "ㅁㄱㄹㅅ 01")
        for query in ["", " ", "마기", "라스", "ㅁㄱㄹ", "ㄱㄹㅅ", "마 기", "ㅁㄱ ㄹㅅ"] {
            XCTAssertTrue(NameSearch.matches("마기라스", query), query)
        }
        for query in ["마라", "ㅁㄹ", "ㅁ기", "마기라스1", "x"] {
            XCTAssertFalse(NameSearch.matches("마기라스", query), query)
        }
        XCTAssertTrue(NameSearch.matches("폴리곤Z", "곤z"))
        XCTAssertTrue(NameSearch.matches("또도가스", "ㄸㄷ"))
        XCTAssertFalse(NameSearch.matches(nil, "ㄱ"))
        XCTAssertTrue(NameSearch.matches(nil, ""))
        // A name whose letters come in parts (NFD), as a file system may give it.
        XCTAssertTrue(NameSearch.matches("마기라스".decomposedStringWithCanonicalMapping, "마기"))
        XCTAssertTrue(NameSearch.matches("마기라스", "ㅁㄱㄹ".decomposedStringWithCanonicalMapping))
    }
}
