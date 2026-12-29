package app.boxscan.core

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File
import java.io.IOException
import java.util.Locale
import java.util.zip.CRC32
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream

/**
 * How the phone held up during a scan. The first version of the app is there to answer these questions; the numbers
 * go into the file as well. The names in the file are the iPhone app's (ios/ScanCore/Sources/ScanCore/ScanFile.swift).
 */
@Serializable
data class Measurements(
    // Does reading text work behind the game?
    @SerialName("text_runs") var textRuns: Int = 0,
    @SerialName("text_runs_behind") var textRunsBehind: Int = 0,
    @SerialName("text_failures") var textFailures: Int = 0,
    @SerialName("text_error") var textError: String? = null,
    @SerialName("text_seconds") var textSeconds: Double = 0.0,
    @SerialName("text_slowest") var textSlowest: Double = 0.0,
    @SerialName("text_waiting") var textWaiting: Int = 0,  // the most screens waiting to be read at one time

    var recording: Recording? = null,

    // Does the capture run without a break?
    var screens: Int = 0,
    var device: String? = null,  // maker and model: the screens differ from phone to phone
    var source: String? = null,  // the size of what the user chose to share
    @SerialName("screen_format") var screenFormat: String? = null,
    var pauses: Int = 0,  // the app got no time for more than 0.3 seconds
    @SerialName("longest_pause") var longestPause: Double = 0.0,
    var stopped: String? = null,

    // Heat, battery, processor, memory
    var heat: List<String> = emptyList(),
    @SerialName("battery_start") var batteryStart: Double? = null,
    @SerialName("battery_end") var batteryEnd: Double? = null,
    var charging: Boolean = false,
    @SerialName("processor_average") var processorAverage: Int = 0,  // percent of one core
    @SerialName("processor_busiest") var processorBusiest: Int = 0,  // during a minute
    @SerialName("memory_megabytes") var memoryMegabytes: Int = 0,

    // Does the window cover what must be read?
    var window: String? = null,
    @SerialName("window_size") var windowSize: String? = null,
    var details: Int = 0,  // screens that showed the HP, not scrolled down
    @SerialName("details_unread") var detailsUnread: Int = 0,  // the CP was not read on them
    var appraised: Int = 0,
    @SerialName("appraised_unread") var appraisedUnread: Int = 0,  // the Pokémon was never named
) {
    /** A recording that was read in place of the screen. */
    @Serializable
    data class Recording(
        val size: String,  // "1080×2400"
        val length: Double,
        /** How long the phone read it, in seconds. Not known when the app was ended in the middle. */
        var took: Double? = null,
    )
}

/**
 * manifest.json, the first entry of a scan file. The computer needs the first part (boxscan/scan/phone.py); the rest is
 * for the app's own list and for finding out how a scan went.
 */
@Serializable
data class Manifest(
    val format: String = FORMAT,
    val app: String,
    val system: String,
    val recognizer: String,
    val created: String,  // "2026-12-23T05:00:00Z"
    var seconds: Double = 0.0,
    @SerialName("ticks_per_second") val ticksPerSecond: Int = ScanLimits.TICKS_PER_SECOND,
    @SerialName("all_shiny") val allShiny: Boolean = false,
    var pokemon: List<Checklist> = emptyList(),
    val measured: Measurements = Measurements(),
) {
    fun encoded(): ByteArray = json.encodeToString(serializer(), this).toByteArray()

    companion object {
        const val FORMAT = "boxscan-phone/1"

        fun decoded(data: ByteArray): Manifest = json.decodeFromString(serializer(), String(data))
    }
}

/** Every value is written, also the ones that are still as they began; what is unknown is left out. */
@OptIn(ExperimentalSerializationApi::class)
internal val json = Json {
    encodeDefaults = true
    explicitNulls = false
    ignoreUnknownKeys = true
}

/**
 * A .boxscan file: a zip without compression (the pictures are JPEG already) of manifest.json, ocr.jsonl, bars.jsonl
 * and frame-NNN.jpg, in that order. The iPhone app writes the same file; docs/phone-apps.md describes it.
 */
object ScanFile {
    const val MANIFEST = "manifest.json"
    const val TEXT = "ocr.jsonl"
    const val BARS = "bars.jsonl"
    const val SUFFIX = ".boxscan"

    /** The files' time inside the zip: the scan's own time is in the manifest. */
    private const val NOON_2000 = 946_728_000_000L

    fun picture(frame: Int): String = String.format(Locale.ROOT, "frame-%03d.jpg", frame)

    /** Writes a file in one step: when the app ends in the middle, the old one is still there. */
    fun replace(target: File, data: ByteArray) {
        val partial = File(target.path + ".partial")
        partial.writeBytes(data)
        move(partial, target)
    }

    private fun move(partial: File, target: File) {
        if (partial.renameTo(target)) return
        target.delete()
        if (!partial.renameTo(target)) throw IOException("${target.name}: 파일을 옮기지 못함")
    }

    fun pack(folder: File, target: File) {
        val names = folder.list() ?: emptyArray()
        val pictures = names.filter { it.startsWith("frame-") && it.endsWith(".jpg") }.sorted()
        val partial = File(target.path + ".partial")
        try {
            ZipOutputStream(partial.outputStream().buffered()).use { zip ->
                for (name in listOf(MANIFEST, TEXT, BARS) + pictures) {
                    val data = File(folder, name).readBytes()
                    val entry = ZipEntry(name)
                    entry.method = ZipEntry.STORED
                    entry.size = data.size.toLong()
                    entry.compressedSize = data.size.toLong()
                    entry.crc = CRC32().also { it.update(data) }.value
                    entry.time = NOON_2000
                    zip.putNextEntry(entry)
                    zip.write(data)
                    zip.closeEntry()
                }
            }
        } catch (error: IOException) {
            partial.delete()  // most likely there is no room for it, and it takes what is left
            throw error
        }
        move(partial, target)
    }

    /** The manifest of a packed file, without reading the rest. */
    fun manifest(of: File): Manifest = ZipFile(of).use { zip ->
        val entry = zip.getEntry(MANIFEST) ?: throw IOException("${of.name}: 스캔 파일이 아님")
        zip.getInputStream(entry).use { Manifest.decoded(it.readBytes()) }
    }
}
