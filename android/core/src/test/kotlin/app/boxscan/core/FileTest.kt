package app.boxscan.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.util.zip.ZipEntry
import java.util.zip.ZipFile

/** The scan file's own parts, without pictures of a phone. */
class FileTest {
    private fun manifest(): Manifest {
        val pokemon = Checklist.all(listOf(ScreenReading(3, cp = 500, maxHP = 90, species = "하나몬")), emptyList())
            .map { it.copy(read = setOf(Checklist.Screen.Detail, Checklist.Screen.MaxMoves)) }
        return Manifest(
            app = "1", system = "Android", recognizer = "made-up", created = "2001-09-09T01:46:40Z", seconds = 12.5,
            allShiny = true, pokemon = pokemon, measured = Measurements(detailsUnread = 4, heat = listOf("0초 보통")),
        )
    }

    @Test
    fun theManifestComesBackTheSame() {
        assertEquals(manifest(), Manifest.decoded(manifest().encoded()))
    }

    /** The names that boxscan/scan/phone.py and the iPhone app use. */
    @Test
    fun theManifestHasTheNamesThatTheComputerKnows() {
        val found = Json.parseToJsonElement(String(manifest().encoded())).jsonObject
        assertEquals("boxscan-phone/1", found.getValue("format").jsonPrimitive.content)
        assertEquals(10, found.getValue("ticks_per_second").jsonPrimitive.int)
        assertTrue(found.getValue("all_shiny").jsonPrimitive.boolean)
        assertEquals("made-up", found.getValue("recognizer").jsonPrimitive.content)
        assertEquals("2001-09-09T01:46:40Z", found.getValue("created").jsonPrimitive.content)
        val pokemon = found.getValue("pokemon").jsonArray[0].jsonObject
        fun screens(key: String) = pokemon.getValue(key).jsonArray.map { it.jsonPrimitive.content }.toSet()
        assertEquals(setOf("detail", "max_moves"), screens("read"))
        assertEquals(setOf("detail", "appraisal"), screens("wanted"))
        assertFalse("nickname" in pokemon)  // unknown: left out
        val measured = found.getValue("measured").jsonObject
        assertEquals(4, measured.getValue("details_unread").jsonPrimitive.int)
        assertEquals(0, measured.getValue("text_runs_behind").jsonPrimitive.int)
        assertFalse("text_error" in measured)
        // A newer app's file with a value this one does not know.
        val newer = String(manifest().encoded()).replaceFirst("{", "{\"later\":[1,2],")
        assertEquals(manifest(), Manifest.decoded(newer.toByteArray()))
    }

    @Test
    fun aPackedFolderIsAZipWithTheManifestFirst() {
        val folder = Files.createTempDirectory("boxscan").toFile()
        try {
            val parts = linkedMapOf(
                ScanFile.MANIFEST to manifest().encoded(), ScanFile.TEXT to "{}\n".toByteArray(),
                ScanFile.BARS to ByteArray(0), ScanFile.picture(12) to ByteArray(5000) { (it % 251).toByte() },
                ScanFile.picture(3) to "picture".toByteArray(),
            )
            for ((name, data) in parts) File(folder, name).writeBytes(data)
            File(folder, "notes.txt").writeText("left out")
            val file = File(folder, "made up.boxscan")
            ScanFile.pack(folder, file)
            ScanFile.pack(folder, file)  // again over the first one
            assertEquals(manifest(), ScanFile.manifest(file))
            ZipFile(file).use { zip ->
                val entries = zip.entries().toList()
                assertEquals(
                    listOf(ScanFile.MANIFEST, ScanFile.TEXT, ScanFile.BARS, "frame-003.jpg", "frame-012.jpg"),
                    entries.map { it.name },
                )
                for (entry in entries) {
                    // Without compression: the computer refuses anything that could grow when it is read.
                    assertEquals(entry.name, ZipEntry.STORED, entry.method)
                    assertEquals(entry.name, entry.size, entry.compressedSize)
                    assertArrayEquals(entry.name, parts[entry.name], zip.getInputStream(entry).readBytes())
                }
            }
            assertArrayEquals(byteArrayOf(0x50, 0x4B, 3, 4), file.readBytes().copyOf(4))
            assertFalse(File(folder, "made up.boxscan.partial").exists())
        } finally {
            folder.deleteRecursively()
        }
    }
}
