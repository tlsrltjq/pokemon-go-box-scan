package app.boxscan.core

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.OutputStream
import java.util.concurrent.ConcurrentLinkedDeque
import java.util.concurrent.Executor
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.min

/** What a scan has read so far, and how many of its pictures are still to be read. */
data class ScanState(
    val pokemon: List<Checklist> = emptyList(),
    val unread: Int = 0,
    /** The newest screen seems to show this one, which is not in the list yet. */
    val newcomer: Checklist? = null,
    /** The reading is so far behind that all of this may well be about a Pokémon that has left the screen. */
    val late: Boolean = false,
) {
    companion object {
        /**
         * `newer` are the pictures taken after the newest one that has been read, `stay` is how long the user looks at
         * one Pokémon. Late when the screen has been newer than what is known for half of that time, until it is a
         * quarter: two limits, so that what the phone shows does not flicker. One picture alone was only just taken and
         * does not begin it. Measured with recordings of the game, docs/phone-apps.md, 3.
         */
        fun late(newer: List<Int>, stay: Double, already: Boolean): Boolean {
            if (newer.size < if (already) 1 else 2) return false
            val seconds = newer.last() - newer.first() + 1  // one picture a second
            return seconds >= stay * if (already) 0.25 else 0.5
        }

        /** The middle of the last five Pokémon's times, in seconds. */
        fun stay(pokemon: List<Checklist>): Double {
            val times = pokemon.takeLast(6).zipWithNext { one, next -> next.start - one.start }.sorted()
            return if (times.isEmpty()) 8.0 else times[times.size / 2]
        }
    }
}

/**
 * Reads the captured screens and writes them into a folder while the scan runs, so that nothing is lost when the app
 * is stopped. Ten times a second the IV bars, once a second a picture of the screen (when it changed) and its text.
 *
 * Everything happens on `queue`, one thread; only the text is read on a thread of its own, because one screen takes
 * a good part of a second. A slow phone gets behind with it. Then the newest picture comes first, so that the
 * checklist is about the Pokémon on the screen, and the older ones are read when there is time, at the latest when
 * the scan ends.
 */
class ScanWriter private constructor(
    val folder: File,
    manifest: Manifest,
    private val queue: Executor,
    private val reader: ScreenReader,
    private val pictures: PictureWriter,
    private val processor: () -> Double,
    left: LeftOver?,
    /** The oldest picture is read first: a recording waits for the reader, so nothing has to keep up with it. */
    private val inOrder: Boolean = false,
) {
    /** `processor` gives the seconds of processor time that this app has used on all cores together. */
    constructor(
        folder: File,
        manifest: Manifest,
        queue: Executor,
        reader: ScreenReader,
        pictures: PictureWriter,
        processor: () -> Double = { 0.0 },
    ) : this(folder, manifest, queue, reader, pictures, processor, null)

    var manifest: Manifest = manifest.copy(recognizer = reader.version)
        private set
    var saved = 0  // pictures
        private set
    var state = ScanState()
        private set

    /** The number of the first picture whose text is still to be read. */
    val firstUnread: Int? get() = unread.minOrNull()

    /** Called on `queue` when a Pokémon's checklist changed or a picture came or was read. */
    var changed: ((ScanState) -> Unit)? = null

    /** Called on `queue` when three pictures in a row could not be written: the phone's storage is full, say. */
    var broken: (() -> Unit)? = null

    /** Whether the game is in front. */
    @Volatile var behind = false

    private val textQueue = Executors.newSingleThreadExecutor { Thread(it, "boxscan.text").apply { isDaemon = true } }
    private val textFile: OutputStream
    private val barFile: OutputStream

    private val frames = mutableListOf<ScreenReading>()  // in the order of their numbers
    private val readings = mutableListOf<BarReading>()
    private val unread = mutableListOf<Int>()  // the numbers of the pictures whose text is not here yet, in order
    private val toRead = ConcurrentLinkedDeque<Int>()  // of these, the ones not begun; also used on the text's thread
    private var latest: Screen? = null
    private var latestBars: List<Bars.Bar>? = null
    private var savedCopy = ByteArray(0)
    private var savedSecond = -1
    private var unsaved = 0  // pictures in a row that could not be written
    private var cut = false  // something was not written, or not to its end
    private var appraisals = 0  // how many the checklists were made with

    init {
        folder.mkdirs()
        if (left != null) {
            left.rewrite(folder)
            readings += left.bars
            left.text.forEach(::take)
        }
        textFile = FileOutputStream(File(folder, ScanFile.TEXT), left != null)
        barFile = FileOutputStream(File(folder, ScanFile.BARS), left != null)
        saveManifest()
        if (left != null) {
            read(left.unread)
            review()
        }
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
        quietly { ScanFile.replace(File(folder, ScanFile.MANIFEST), manifest.encoded()) }
    }

    /** Reads the screens still waiting, then packs the folder into a file and removes it. */
    fun finish(to: File, completion: (Result<Manifest>) -> Unit) {
        behind = false
        textQueue.execute {
            queue.execute {
                review()
                manifest.pokemon = state.pokemon
                measure {
                    val appraised = state.pokemon.filter { one -> Checklist.Screen.Appraisal in one.read }
                    it.appraised = appraised.size
                    it.appraisedUnread = appraised.count { one -> one.species == null }
                }
                saveManifest()
                quietly { textFile.close() }
                quietly { barFile.close() }
                // One line that ends in the middle, and the computer would refuse the whole file.
                if (cut) quietly { LeftOver.of(folder)?.rewrite(folder) }
                completion(
                    runCatching {
                        ScanFile.pack(folder, to)
                        // The manifest first: what is left when the app ends in the middle of this is no scan, and
                        // the next start does not put it in the place of the file.
                        File(folder, ScanFile.MANIFEST).delete()
                        folder.deleteRecursively()
                        manifest
                    },
                )
            }
        }
        textQueue.shutdown()
    }

    /** Gives the scan up: nothing of it is kept, the folder is removed. */
    fun drop(completion: () -> Unit) {
        toRead.clear()
        textQueue.execute {  // after the picture that is just being read
            queue.execute {
                quietly { textFile.close() }
                quietly { barFile.close() }
                folder.deleteRecursively()
                completion()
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
            cut = true
            unsaved += 1
            if (unsaved == 3) broken?.invoke()
            return
        }
        unsaved = 0
        savedCopy = copy
        saved += 1
        read(listOf(frame))
        measure { it.textWaiting = max(it.textWaiting, unread.size) }
        review()
    }

    /** More pictures whose text is to be read. All of them wait before one is begun, so that this is the newest. */
    private fun read(numbers: List<Int>) {
        unread += numbers
        toRead += numbers
        repeat(numbers.size) { textQueue.execute(::readNewest) }
    }

    /** On the text's thread, once for every picture. */
    private fun readNewest() {
        val frame = (if (inOrder) toRead.pollFirst() else toRead.pollLast()) ?: return
        val behind = this.behind
        val start = System.nanoTime()
        val spent = processor()
        // Here the next start finds the picture at which the app ended.
        quietly { File(folder, LeftOver.BEGUN).appendText("$frame\n") }
        val result = runCatching { reader.read(File(folder, ScanFile.picture(frame)), frame) }
        val seconds = (System.nanoTime() - start) / 1e9
        queue.execute {
            unread.remove(frame)
            measure {
                it.textRuns += 1
                if (behind) it.textRunsBehind += 1
                it.textSeconds += seconds
                it.textSlowest = max(it.textSlowest, seconds)
            }
            result.onSuccess { text ->
                write(json.encodeToString(TextFrame.serializer(), text), textFile)
                take(text)
            }.onFailure { error ->
                measure {
                    it.textFailures += 1
                    it.textError = error.described
                }
            }
            review()
        }
        // On a slow phone a screen can take seconds of the processor's time, which the game needs too. The next
        // ones wait then, and what is left over is read when the scan ends.
        val rest = (processor() - spent) / TEXT_SHARE - seconds
        if (rest > 0 && this.behind) Thread.sleep((min(rest, 5.0) * 1000).toLong())
    }

    /** The text of a picture, put where the picture belongs in time. */
    private fun take(text: TextFrame) {
        val reading = Fields.read(text.lines, text.frame, text.width)
        frames.add(frames.indexOfLast { it.frame < reading.frame } + 1, reading)
        // A sign that something lay over the values: a detail screen with its HP but without the CP above it.
        if (reading.maxHP != null && Fields.headShown(text)) {
            measure {
                it.details += 1
                if (reading.cp == null) it.detailsUnread += 1
            }
        }
    }

    private fun settled(): List<Appraisal> = Appraisal.group(readings).filter { it.iv != null }

    private fun review() {
        val windows = settled()
        appraisals = windows.size
        val pokemon = Checklist.all(frames, windows, unread)
        val newest = frames.lastOrNull()?.frame ?: 0
        val late = ScanState.late(unread.filter { it > newest }, ScanState.stay(pokemon), state.late)
        val found = ScanState(pokemon, unread.size, Checklist.newcomer(frames, pokemon.size + 1), late)
        if (found != state) {
            state = found
            changed?.invoke(found)
        }
    }

    private fun write(line: String, file: OutputStream) {
        try {
            file.write((line + "\n").toByteArray())
        } catch (_: IOException) {
            cut = true
        }
    }

    companion object {
        /**
         * How much of a processor core the text may take while the game is in front, the same as on an iPhone, where
         * the system ends an app that takes much more.
         */
        const val TEXT_SHARE = 0.4

        /** For a recording (RecordingReader); `left` is what the app had read of it when it was ended. */
        internal fun ofRecording(
            folder: File, manifest: Manifest, queue: Executor, reader: ScreenReader, pictures: PictureWriter,
            left: LeftOver?,
        ) = ScanWriter(folder, manifest, queue, reader, pictures, { 0.0 }, left, inOrder = true)

        /**
         * Takes up a scan that the app was ended in the middle of, from its folder: the pictures that were still
         * waiting are read, then the file is packed and the folder removed. Without a picture in the folder there is
         * no scan, and the result is null.
         */
        fun takeUp(
            folder: File,
            to: File,
            queue: Executor,
            reader: ScreenReader,
            changed: (ScanState) -> Unit,
            completion: (Result<Manifest?>) -> Unit,
        ) = queue.execute {
            val writer = runCatching {
                LeftOver.of(folder)?.let { left ->
                    val pictures = PictureWriter { _, _ -> throw IllegalStateException("끝난 스캔") }
                    ScanWriter(folder, left.manifest, queue, reader, pictures, { 0.0 }, left)
                }
            }
            writer.onFailure { completion(Result.failure(it)) }.onSuccess {
                if (it == null) {
                    folder.deleteRecursively()
                    completion(Result.success(null))
                } else {
                    it.changed = changed
                    changed(it.state)
                    it.finish(to, completion)
                }
            }
        }
    }
}
