package app.boxscan.core

import kotlinx.serialization.KSerializer
import java.io.File
import java.io.RandomAccessFile
import kotlin.math.max

/**
 * What a scan left in its folder when the app was ended in the middle of it: by the system for want of memory, by the
 * user, by an error. The last line of a file or the last picture may be cut off in the middle.
 */
internal class LeftOver(
    val manifest: Manifest,
    val text: List<TextFrame>,
    val bars: List<BarReading>,
    /** The pictures whose text was not read yet. */
    val unread: List<Int>,
) {
    /** Leaves whole lines and whole pictures only. */
    fun rewrite(folder: File) {
        val lines = text.map { json.encodeToString(TextFrame.serializer(), it) }
        ScanFile.replace(File(folder, ScanFile.TEXT), lines.joinToString("") { it + "\n" }.toByteArray())
        val values = bars.map { json.encodeToString(BarReading.serializer(), it) }
        ScanFile.replace(File(folder, ScanFile.BARS), values.joinToString("") { it + "\n" }.toByteArray())
        for (file in pictures(folder).values) if (!whole(file)) file.delete()
    }

    companion object {
        /** Holds the numbers of the pictures whose text was begun, a line each. */
        const val BEGUN = "reading"

        /** A picture that was begun this often and gave no text is left out, or the app might end at every start. */
        private const val TRIES = 2

        fun of(folder: File): LeftOver? {
            val manifest = runCatching { Manifest.decoded(File(folder, ScanFile.MANIFEST).readBytes()) }.getOrNull()
                ?: return null
            val pictures = pictures(folder).filterValues(::whole)
            if (pictures.isEmpty()) return null
            val text = lines(File(folder, ScanFile.TEXT), TextFrame.serializer())
                .filter { it.frame in pictures }.distinctBy { it.frame }.sortedBy { it.frame }
            val bars = mutableListOf<BarReading>()
            for (one in lines(File(folder, ScanFile.BARS), BarReading.serializer())) {
                if (bars.isEmpty() || one.tick > bars.last().tick) bars.add(one)
            }
            val done = text.map { it.frame }.toSet()
            val begun = runCatching { File(folder, BEGUN).readLines() }.getOrDefault(emptyList())
                .mapNotNull { it.toIntOrNull() }.groupingBy { it }.eachCount()
            val (hopeless, unread) = pictures.keys.filter { it !in done }.sorted()
                .partition { (begun[it] ?: 0) >= TRIES }
            val last = (bars.lastOrNull()?.tick ?: -1) + 1
            manifest.seconds = max(
                manifest.seconds, max(last.toDouble() / ScanLimits.TICKS_PER_SECOND, pictures.keys.max().toDouble()),
            )
            manifest.measured.apply {
                // Counted again, from the text that is there and from what is read now.
                details = 0
                detailsUnread = 0
                textFailures = hopeless.size
                if (hopeless.isNotEmpty()) textError = "두 번 시도해도 읽지 못한 그림: ${hopeless.joinToString()}"
                val before = stopped
                if (before == null) {
                    stopped = "앱이 도중에 꺼짐"
                } else if (ENDED !in before) {
                    stopped = before + ENDED
                }
            }
            return LeftOver(manifest, text, bars, unread)
        }

        private const val ENDED = ", 저장하는 도중에 앱이 꺼짐"
        private val NAME = Regex("""frame-(\d{3})\.jpg""")

        private fun pictures(folder: File): Map<Int, File> = (folder.listFiles() ?: emptyArray())
            .mapNotNull { file -> NAME.matchEntire(file.name)?.let { it.groupValues[1].toInt() to file } }.toMap()

        /** A JPEG begins and ends with a mark of its own. */
        private fun whole(file: File): Boolean = runCatching {
            RandomAccessFile(file, "r").use {
                val start = it.readUnsignedShort()
                it.seek(it.length() - 2)
                start == 0xFFD8 && it.readUnsignedShort() == 0xFFD9
            }
        }.getOrDefault(false)

        /** The lines that can be read. */
        private fun <Line> lines(file: File, kind: KSerializer<Line>): List<Line> =
            runCatching { file.readLines() }.getOrDefault(emptyList())
                .mapNotNull { line -> runCatching { json.decodeFromString(kind, line) }.getOrNull() }
    }
}
