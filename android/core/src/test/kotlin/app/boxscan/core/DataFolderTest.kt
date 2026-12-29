package app.boxscan.core

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.File
import java.io.InputStream
import java.nio.file.Files

/** The same cases as the iPhone app's (ios/ScanCore/Tests/ScanCoreTests/DataFolderTests.swift). */
class DataFolderTest {
    private val root: File = Files.createTempDirectory("boxscan-data").toFile()
    private val data = DataFolder(File(root, "data"))

    @After
    fun remove() {
        root.deleteRecursively()
    }

    /** A folder of the computer in the place of the app's own file. */
    private class Folder(private val root: File) : DataFolder.Source {
        override fun children(folder: String): List<String> = File(root, folder).list().orEmpty().sorted()
        override fun open(name: String): InputStream? = File(root, name).takeIf { it.isFile }?.inputStream()
    }

    private fun write(text: String, path: String) {
        File(root, path).apply { parentFile?.mkdirs() }.writeText(text)
    }

    private fun read(path: String): String? = File(root, path).takeIf { it.isFile }?.readText()

    private fun request(path: String) = "https://app.example/p/p-12ab34/api/$path"

    /** A seed as harness/phone_seed.py makes one: a box, and game data with the version that is in use. */
    private fun seed(name: String, made: Int, madeUp: Boolean = false, box: String): DataFolder.Source {
        write(
            """{"made": "2026-12-${made}T12:00:00+00:00", "made_up": $madeUp, "boss": "그란돈", "tier": "5", "box": 3,
            "reference": "v$made"}""",
            "$name/seed.json",
        )
        write(box, "$name/profiles/p-12ab34/box.sqlite3")
        write("[]", "$name/profiles.json")
        for (list in listOf("reference", "raid-bosses")) {
            write("v$made\n", "$name/$list/current")
            write("$list of $made", "$name/$list/v$made/data.json")
        }
        write("tiers of the computer", "$name/raid-bosses/max-tiers.json")
        return Folder(File(root, name))
    }

    private fun plant(source: DataFolder.Source) = data.plant(source).change

    @Test
    fun theFirstStartTakesEverythingAndTheNextOnesNothing() {
        val first = seed("first", made = 10, box = "the computer's box")
        val planted = data.plant(first)
        assertEquals(DataFolder.Change.Whole, planted.change)
        assertEquals("v10", planted.seed.reference)
        assertEquals("raid-bosses of 10", read("data/raid-bosses/v10/data.json"))
        assertEquals("the computer's box", read("data/profiles/p-12ab34/box.sqlite3"))
        assertFalse(File(root, "data.partial").exists())
        write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")
        assertEquals(DataFolder.Change.Nothing, plant(first))
        assertEquals("the phone's box", read("data/profiles/p-12ab34/box.sqlite3"))
    }

    @Test
    fun aStartThatWasCutShortBeginsAnew() {
        write("half of it", "data.partial/profiles.json")
        write("of another seed", "data.partial/left.json")
        assertEquals(DataFolder.Change.Whole, plant(seed("first", made = 10, box = "the computer's box")))
        assertEquals("[]", read("data/profiles.json"))
        assertNull(read("data/left.json"))
    }

    @Test
    fun aLaterBuildBringsGameDataAndLeavesTheBox() {
        plant(seed("first", made = 10, box = "the computer's box"))
        write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")
        write("the phone's profiles", "data/profiles.json")
        write("a scan", "data/0B3D915D-3C52-4D8F-9E57-0A5C1D2E3F40/phone.json")
        write("tiers seen on the phone", "data/raid-bosses/max-tiers.json")
        write("a result", "data/raid-bosses/cache/saved.json")

        val second = seed("second", made = 12, box = "a newer box of the computer")
        val planted = data.plant(second)
        assertEquals(DataFolder.Change.GameData, planted.change)
        assertEquals("v12", planted.seed.reference)
        assertEquals("the phone's box", read("data/profiles/p-12ab34/box.sqlite3"))
        assertEquals("the phone's profiles", read("data/profiles.json"))
        assertEquals("a scan", read("data/0B3D915D-3C52-4D8F-9E57-0A5C1D2E3F40/phone.json"))
        assertEquals("tiers seen on the phone", read("data/raid-bosses/max-tiers.json"))
        assertEquals("a result", read("data/raid-bosses/cache/saved.json"))
        for (list in listOf("reference", "raid-bosses")) {
            assertEquals("v12\n", read("data/$list/current"))
            assertEquals("$list of 12", read("data/$list/v12/data.json"))
            assertFalse(File(root, "data/$list/v10").exists())  // the version before is not kept
        }
        assertEquals(DataFolder.Change.Nothing, plant(second))

        // An older build over a newer one changes nothing, nor does one with a made-up box.
        assertEquals(DataFolder.Change.Nothing, plant(seed("older", made = 11, box = "x")))
        assertEquals(DataFolder.Change.Nothing, plant(seed("made-up", made = 20, madeUp = true, box = "x")))
        assertEquals("v12\n", read("data/reference/current"))
        assertEquals("the phone's box", read("data/profiles/p-12ab34/box.sqlite3"))
    }

    @Test
    fun aMadeUpBoxGivesWay() {
        plant(seed("made-up", made = 10, madeUp = true, box = "made up"))
        assertEquals(DataFolder.Change.Whole, plant(seed("another", made = 9, madeUp = true, box = "another one")))
        assertEquals("another one", read("data/profiles/p-12ab34/box.sqlite3"))
        // Something was saved into it: the next made-up one stays away, and the user's own box does not.
        data.changed(by = request("scans/0b3d/individuals/0/approve"))
        assertEquals(DataFolder.Change.Nothing, plant(seed("third", made = 12, madeUp = true, box = "third")))
        assertEquals(DataFolder.Change.Whole, plant(seed("mine", made = 8, box = "the computer's box")))
        assertEquals("the computer's box", read("data/profiles/p-12ab34/box.sqlite3"))
        assertEquals(DataFolder.Change.Nothing, plant(seed("fourth", made = 14, madeUp = true, box = "fourth")))
    }

    @Test
    fun aBackupMakesAMadeUpBoxTheUsersOwn() {
        val first = seed("made-up", made = 20, madeUp = true, box = "made up")
        plant(first)
        write("the restored box", "data/profiles/p-12ab34/box.sqlite3")
        data.changed(by = request("backups/restore"))
        data.changed(by = request("pokemon/0b3d"))  // what is changed later does not make it less the user's own
        assertEquals(DataFolder.Change.Nothing, plant(first))
        assertEquals(DataFolder.Change.Nothing, plant(seed("another", made = 21, madeUp = true, box = "another one")))
        // The computer's copy brings the game data that knows its names, and leaves the box.
        assertEquals(DataFolder.Change.GameData, plant(seed("mine", made = 18, box = "the computer's box")))
        assertEquals("v18\n", read("data/reference/current"))
        assertEquals(DataFolder.Change.GameData, plant(seed("next", made = 23, box = "x")))
        assertEquals("the restored box", read("data/profiles/p-12ab34/box.sqlite3"))
    }

    @Test
    fun gameDataThatWasNotCopiedToANewPhoneComesBack() {
        val first = seed("first", made = 10, box = "the computer's box")
        plant(first)
        write("the phone's box", "data/profiles/p-12ab34/box.sqlite3")
        write("tiers seen on the phone", "data/raid-bosses/max-tiers.json")  // these are copied
        File(root, "data/reference").deleteRecursively()
        assertEquals(DataFolder.Change.GameData, plant(first))
        assertEquals("reference of 10", read("data/reference/v10/data.json"))
        assertEquals("the phone's box", read("data/profiles/p-12ab34/box.sqlite3"))
        assertEquals("tiers seen on the phone", read("data/raid-bosses/max-tiers.json"))
    }

    @Test
    fun aFolderThatSaysNothingOfItselfIsTakenForABoxOfTheOwner() {
        write("a box", "data/profiles/p-12ab34/box.sqlite3")
        assertEquals(DataFolder.Change.Nothing, plant(seed("made-up", made = 10, madeUp = true, box = "x")))
        assertEquals(DataFolder.Change.GameData, plant(seed("mine", made = 10, box = "x")))
        assertEquals("a box", read("data/profiles/p-12ab34/box.sqlite3"))
        assertEquals("v10\n", read("data/reference/current"))
    }
}
