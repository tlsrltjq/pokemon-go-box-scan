package app.boxscan.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.io.File
import java.io.IOException
import java.io.InputStream

/**
 * The program's data folder on the phone, and what each build of the app brings along for it: its seed
 * (harness/phone_seed.py), game data alone, a copy of a computer's boxes too, or a made-up box for trying the app.
 *
 * The first start copies the whole seed. From then on the boxes in the folder are the phone's own: what is saved from
 * scans is only there. So a later build brings newer game data and boss lists, and never another box. Only a made-up
 * box gives way: to the user's own, and as long as nothing was saved into it to another made-up one. When a backup was
 * restored into it, it is a box of the user's own. The iPhone app's rules (ios/ScanCore/Sources/ScanCore/DataFolder.swift).
 */
class DataFolder(val folder: File) {
    /** What the seed says about itself (seed.json); the folder keeps it to know which one it was made from. */
    @Serializable
    data class Seed(
        /** When it was made: "2026-12-28T12:05:09+00:00". */
        val made: String,
        @SerialName("made_up") val madeUp: Boolean,
        /** The raid that the trial calculates. */
        val boss: String,
        val tier: String,
        /** How many Pokémon the first box had then. */
        val box: Int,
        val reference: String,
    )

    enum class Change { Whole, GameData, Nothing }

    class Planted(val change: Change, val seed: Seed)

    /** The seed as a build carries it. A name goes from the seed's own folder on, with slashes; "" is that folder. */
    interface Source {
        fun children(folder: String): List<String>

        /** What is in a file; null when it is a folder. */
        fun open(name: String): InputStream?
    }

    /** What the user has done to the folder, as the file "used" in it says. */
    private enum class Use(val word: String) {
        /** Something was saved or changed. */
        Changed("changed"),

        /** A backup has taken the place of the box. */
        Restored("restored"),
    }

    /** Brings the folder up to date with the seed of this build. Cut short at any point, the next start does it again. */
    fun plant(source: Source): Planted {
        val text = source.open(STAMP)?.use { it.readBytes() } ?: throw IOException("$STAMP: 앱에 들어 있지 않음")
        val new = json.decodeFromString(Seed.serializer(), String(text))
        val change = change(new, text, source)
        when (change) {
            Change.Whole -> replace(source)
            Change.GameData -> renew(source, text)
            Change.Nothing -> Unit
        }
        return Planted(change, seed ?: new)
    }

    /** To be called for each request that has changed something in the folder (Place.changes). */
    fun changed(by: String) {
        val now = if (Place.lastPart(by) == "restore") Use.Restored else Use.Changed
        val before = use
        if (before == Use.Restored || before == now) return
        quietly { ScanFile.replace(File(folder, USED), now.word.toByteArray()) }
    }

    private val use: Use?
        get() {
            val word = runCatching { File(folder, USED).readText() }.getOrNull()
            return Use.entries.firstOrNull { it.word == word }
        }

    /** What the folder was made from; null before the first start. */
    private val seed: Seed?
        get() = runCatching { json.decodeFromString(Seed.serializer(), File(folder, STAMP).readText()) }.getOrNull()

    private fun change(new: Seed, text: ByteArray, source: Source): Change {
        if (!folder.exists()) return Change.Whole
        // Left out of what is copied to a new phone (res/xml/data_extraction_rules.xml), the game data is missing there.
        val missing = source.children("").any { it in GAME_DATA && !File(folder, it).exists() }
        val old = seed ?: return if (new.madeUp) Change.Nothing else Change.GameData
        val same = runCatching { File(folder, STAMP).readBytes() }.getOrNull()?.contentEquals(text) == true
        val renewed = if (missing) Change.GameData else Change.Nothing
        return when {
            same -> renewed
            old.madeUp && use != Use.Restored -> if (!new.madeUp || use == null) Change.Whole else Change.Nothing
            // Made-up game data knows none of the names in a real box.
            new.madeUp -> Change.Nothing
            old.madeUp || new.made > old.made -> Change.GameData
            else -> renewed
        }
    }

    private fun replace(source: Source) {
        val partial = File(folder.path + ".partial")
        remove(partial)
        copy(source, "", partial)
        remove(folder)
        if (!partial.renameTo(folder)) throw IOException("${folder.name}: 데이터 폴더를 옮기지 못함")
    }

    private fun renew(source: Source, text: ByteArray) {
        for (list in source.children("").filter { it in GAME_DATA }) {
            val to = File(folder, list).apply { mkdirs() }
            val brought = source.children(list)
            for (child in brought) {
                val place = File(to, child)
                if (place.exists() && child in OWN) continue
                // "current" names the version to read: it goes last, when that version is there.
                if (child == CURRENT) continue
                remove(place)
                copy(source, "$list/$child", place)
            }
            if (CURRENT in brought) {
                val version = source.open("$list/$CURRENT")?.use { it.readBytes() } ?: continue
                ScanFile.replace(File(to, CURRENT), version)
            }
            to.list().orEmpty().filter { it !in brought && it !in OWN }.forEach { remove(File(to, it)) }
        }
        ScanFile.replace(File(folder, STAMP), text)
    }

    private fun copy(source: Source, name: String, place: File) {
        val content = if (name.isEmpty()) null else source.open(name)
        if (content != null) {
            content.use { from -> place.outputStream().use { from.copyTo(it) } }
            return
        }
        place.mkdirs()
        for (child in source.children(name)) {
            copy(source, if (name.isEmpty()) child else "$name/$child", File(place, child))
        }
    }

    private fun remove(place: File) {
        if (place.exists() && !place.deleteRecursively()) throw IOException("${place.name}: 지우지 못함")
    }

    companion object {
        /** What anybody's folder has the same of: it comes from the computer, and the next build brings it again. */
        val GAME_DATA = listOf("reference", "raid-bosses", "events", "releases", "availability", "research", "sprites")

        /** What the phone itself has put among that: the tiers that the user has seen in the game, and saved results. */
        val OWN = listOf("max-tiers.json", "cache")

        private const val STAMP = "seed.json"
        private const val USED = "used"
        private const val CURRENT = "current"
    }
}
