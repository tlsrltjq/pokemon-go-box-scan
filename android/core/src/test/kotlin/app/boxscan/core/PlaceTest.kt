package app.boxscan.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.text.Normalizer

/** The iPhone app's cases (ios/ScanCore/Tests/ScanCoreTests/PlaceTests.swift), and whatTakesLong, which it has not. */
class PlaceTest {
    private fun place(address: String) = Place.of("https://app.example$address")

    @Test
    fun aLinkLeadsToTheTabOfItsPage() {
        fun page(part: Part, path: String) = Place.Kind.Page(part, path)
        val expected = listOf(
            "box" to page(Part.Box, "box"), "box#0b3d915d" to page(Part.Box, "box"),
            "raid?species=%EA%B7%B8%EB%9E%80%EB%8F%88&tier=5" to page(Part.Battle, "raid"),
            "max" to page(Part.Battle, "max"), "events" to page(Part.Schedule, "events"),
            "research" to page(Part.Schedule, "research"), "growth" to page(Part.Growth, "growth"),
            "rankings?kind=raid" to page(Part.Growth, "rankings"), "raids" to page(Part.Battle, "raid"),
            "" to Place.Kind.Start, "?scan=" to Place.Kind.Start, "?scan=0b3d915d-1" to Place.Kind.Scan("0b3d915d-1"),
            "?from=box&scan=0b3d915d-1#3" to Place.Kind.Scan("0b3d915d-1"),
            "api/scans/0b3d915d-1/frames/3" to Place.Kind.Picture,
            "api/scans/0b3d915d-1/evidence/12" to Place.Kind.Picture,
            "api/scans/0b3d915d-1" to Place.Kind.Other, "api/exports/box.xlsx" to Place.Kind.Other,
            "boxes" to Place.Kind.Other,
        )
        for ((address, kind) in expected) {
            assertEquals(address, Place(kind, "p-12ab34"), place("/p/p-12ab34/$address"))
        }
    }

    @Test
    fun anAddressWithoutAProfile() {
        assertNull(place("/raid").profile)
        assertEquals(Place.Kind.Page(Part.Battle, "raid"), place("/raid").kind)
        assertEquals(Place.Kind.Start, place("/").kind)
        assertEquals(Place.Kind.Start, place("").kind)
        assertEquals(Place.Kind.Other, place("/assets/style.css").kind)
        assertEquals(Place.Kind.Other, place("/p").kind)
    }

    @Test
    fun whatARequestChanges() {
        fun changes(method: String, path: String) = Place.changes(method, "https://app.example/p/p-12ab34/api/$path")
        assertTrue(changes("POST", "scans/0b3d/individuals/0/approve"))
        assertTrue(changes("DELETE", "pokemon/0b3d"))
        assertTrue(changes("PUT", "growth"))
        assertTrue(changes("POST", "backups/restore"))
        assertFalse(changes("GET", "pokemon"))
        assertFalse(changes("POST", "raid/recommend"))
        assertFalse(changes("POST", "raids/current/cached?week=1"))
        assertFalse(changes("POST", "backups/preview"))
    }

    @Test
    fun whatTakesLong() {
        fun calculates(path: String) = Place.calculates("https://app.example/p/p-12ab34/api/$path")
        assertTrue(calculates("raid/recommend"))
        assertTrue(calculates("max/recommend"))
        assertTrue(calculates("raids/current/recommend"))
        assertFalse(calculates("raids/current/cached"))
        assertFalse(calculates("raid/options?species=recommend"))
    }

    @Test
    fun whatTheServerIsAskedFor() {
        val raid = "/p/x/raid?species=%EA%B0%80&tier=5"
        assertEquals(raid, Place.target("https://a.b$raid#top"))
        assertEquals("/", Place.target("https://a.b"))
        assertEquals("/?scan=1", Place.target("https://a.b/?scan=1"))
        assertEquals("그란돈 1+1 100%", Place.decoded("%EA%B7%B8%EB%9E%80%EB%8F%88 1+1 100%"))
    }

    @Test
    fun everyPageIsInOneTab() {
        val pages = Part.entries.flatMap { it.pages.asList() }.map { it.path }
        assertEquals(pages.size, pages.toSet().size)
        assertEquals(8, pages.size)
    }

    @Test
    fun partsAndInitialsFindAName() {
        assertEquals("ㅁㄱㄹㅅ 01", NameSearch.initials("마기라스 01"))
        for (query in listOf("", " ", "마기", "라스", "ㅁㄱㄹ", "ㄱㄹㅅ", "마 기", "ㅁㄱ ㄹㅅ")) {
            assertTrue(query, NameSearch.matches("마기라스", query))
        }
        for (query in listOf("마라", "ㅁㄹ", "ㅁ기", "마기라스1", "x")) {
            assertFalse(query, NameSearch.matches("마기라스", query))
        }
        assertTrue(NameSearch.matches("폴리곤Z", "곤z"))
        assertTrue(NameSearch.matches("또도가스", "ㄸㄷ"))
        assertFalse(NameSearch.matches(null, "ㄱ"))
        assertTrue(NameSearch.matches(null, ""))
        // A name whose letters come in parts (NFD), as a file system may give it.
        fun parts(text: String) = Normalizer.normalize(text, Normalizer.Form.NFD)
        assertTrue(NameSearch.matches(parts("마기라스"), "마기"))
        assertTrue(NameSearch.matches("마기라스", parts("ㅁㄱㄹ")))
    }
}
