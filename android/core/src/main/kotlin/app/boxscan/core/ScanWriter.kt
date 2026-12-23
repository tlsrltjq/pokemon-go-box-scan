package app.boxscan.core

import java.io.File
import java.io.OutputStream
import java.util.concurrent.Executor
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.min

/**
 * Reads the captured screens and writes them into a folder while the scan runs, so that nothing is lost when the app
 * is stopped. Ten times a second the IV bars, once a second a picture of the screen (when it changed) and its text.
 *
 * Everything happens on `queue`, one thread; only the text is read on a thread of its own, because one screen takes
 * a good part of a second.
 */
class ScanWriter(
    val folder: File,
    manifest: Manifest,
    private val queue: Executor,
    private val reader: ScreenReader,
    private val pictures: PictureWriter,
    /** The seconds of processor time that this app has used on all cores together. */
    private val processor: () -> Double = { 0.0 },
) {
    var manifest: Manifest = manifest.copy(recognizer = reader.version)
        private set
    var saved = 0  // pictures
        private set
    var pokemon: List<Checklist> = emptyList()
        private set

    /** Called on `queue` when a Pokémon's checklist changed. */
    var changed: ((List<Checklist>) -> Unit)? = null

    /** Whether the game is in front. */
    @Volatile var behind = false

    private val textQueue = Executors.newSingleThreadExecutor { Thread(it, "boxscan.text").apply { isDaemon = true } }
    private val textFile: OutputStream
    private val barFile: OutputStream

    private val frames = mutableListOf<ScreenReading>()
    private val readings = mutableListOf<BarReading>()
    private var latest: Screen? = null
    private var latestBars: List<Bars.Bar>? = null
    private var savedCopy = ByteArray(0)
    private var savedSecond = -1
    private var waiting = 0
    private var appraisals = 0  // how many the checklists were made with

    init {
        folder.mkdirs()
        textFile = File(folder, ScanFile.TEXT).outputStream()
        barFile = File(folder, ScanFile.BARS).outputStream()
        saveManifest()
    }

    /**
     * One tenth of a second of the scan. `screen` is null while the phone sends no new frame, which it does not as
     * long as nothing on the screen moves.
     */
    fun tick(index: Int, screen: Screen?) {
        if (screen != null) {
            latest = screen
            latestBars = screen.bars
        }
        val latest = latest ?: return
        manifest.seconds = (index + 1).toDouble() / ScanLimits.TICKS_PER_SECOND
        latestBars?.let { bars ->
            val reading = BarReading(index, bars.map { it.iv }, bars.map { it.distance })
            readings.add(reading)
            write(json.encodeToString(BarReading.serializer(), reading), barFile)
        }
        val second = index / ScanLimits.TICKS_PER_SECOND
        if (second > savedSecond) {
            savedSecond = second
            save(latest, second + 1)
        }
        // An appraisal counts once its bars have settled, without waiting for the next picture.
        if (latestBars != null && settled().size != appraisals) review()
    }

    /** The capture was interrupted or this app was in front: what was on the screen before says nothing any more. */
    fun forget() {
        latest = null
        latestBars = null
        savedCopy = ByteArray(0)
    }

    fun measure(change: (Measurements) -> Unit) = change(manifest.measured)

    fun saveManifest() {
        quietly {
            val partial = File(folder, ScanFile.MANIFEST + ".partial")
            partial.writeBytes(manifest.encoded())
            val target = File(folder, ScanFile.MANIFEST)
            if (!partial.renameTo(target)) {
                target.delete()
                partial.renameTo(target)
            }
        }
    }

    /** Reads the screens still waiting, then packs the folder into a file and removes it. */
    fun finish(to: File, completion: (Result<Manifest>) -> Unit) {
        behind = false
        textQueue.execute {
            queue.execute {
                review()
                manifest.pokemon = pokemon
                countCovered()
                saveManifest()
                quietly { textFile.close() }
                quietly { barFile.close() }
                completion(
                    runCatching {
                        ScanFile.pack(folder, to)
                        folder.deleteRecursively()
                        manifest
                    },
                )
            }
        }
        textQueue.shutdown()
    }

    private fun save(screen: Screen, frame: Int) {
        val copy = screen.thumbnail
        if (Screen.same(copy, savedCopy)) return
        val file = File(folder, ScanFile.picture(frame))
        try {
            pictures.write(screen.pixels, file)
        } catch (error: Exception) {
            file.delete()
            measure { it.textError = "그림 저장: ${error.described}" }
            return
        }
        savedCopy = copy
        saved += 1
        waiting += 1
        measure { it.textWaiting = max(it.textWaiting, waiting) }
        val behind = this.behind
        textQueue.execute {
            val start = System.nanoTime()
            val spent = processor()
            val result = runCatching { reader.read(file, frame) }
            val seconds = (System.nanoTime() - start) / 1e9
            queue.execute {
                waiting -= 1
                measure {
                    it.textRuns += 1
                    if (behind) it.textRunsBehind += 1
                    it.textSeconds += seconds
                    it.textSlowest = max(it.textSlowest, seconds)
                }
                result.onSuccess { text ->
                    write(json.encodeToString(TextFrame.serializer(), text), textFile)
                    frames.add(Fields.read(text.lines, frame, text.width))
                    review()
                }.onFailure { error ->
                    measure {
                        it.textFailures += 1
                        it.textError = error.described
                    }
                }
            }
            // On a slow phone a screen can take seconds of the processor's time, which the game needs too. The next
            // ones wait then, and what is left over is read when the scan ends.
            val rest = (processor() - spent) / TEXT_SHARE - seconds
            if (rest > 0 && this.behind) Thread.sleep((min(rest, 5.0) * 1000).toLong())
        }
    }

    private fun settled(): List<Appraisal> = Appraisal.group(readings).filter { it.iv != null }

    private fun review() {
        val windows = settled()
        appraisals = windows.size
        val found = Checklist.all(frames, windows)
        if (found != pokemon) {
            pokemon = found
            changed?.invoke(found)
        }
    }

    /** Signs that something lay over the values: a detail screen with its HP but no CP, an appraisal without a name. */
    private fun countCovered() {
        val details = frames.filter { it.maxHP != null }
        val appraised = pokemon.filter { Checklist.Screen.Appraisal in it.read }
        measure {
            it.details = details.size
            it.detailsUnread = details.count { frame -> frame.cp == null }
            it.appraised = appraised.size
            it.appraisedUnread = appraised.count { one -> one.species == null }
        }
    }

    private fun write(line: String, file: OutputStream) {
        quietly { file.write((line + "\n").toByteArray()) }
    }

    companion object {
        /**
         * How much of a processor core the text may take while the game is in front, the same as on an iPhone, where
         * the system ends an app that takes much more.
         */
        const val TEXT_SHARE = 0.4
    }
}
