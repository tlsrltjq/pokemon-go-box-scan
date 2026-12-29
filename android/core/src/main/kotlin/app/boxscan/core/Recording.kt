package app.boxscan.core

import java.io.File
import java.io.IOException
import java.util.concurrent.Executors
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

/** A recording of a phone's screen, which only a phone (or a test) knows how to open. */
interface Film : AutoCloseable {
    /** How it is seen, upright when it was taken so. */
    val width: Int
    val height: Int

    /** In seconds. */
    val length: Double

    /** The pictures from that time on, in the order of their times. A few that come before it may be among them. */
    fun play(from: Double): Pictures

    interface Pictures : AutoCloseable {
        /** The next one; null at the end. It is closed before the one after the next is asked for. */
        fun next(): Shown?
    }

    /** A picture that is on the screen from `time` on, in seconds. */
    interface Shown : Frame {
        val time: Double
    }
}

/**
 * Reads a recording of the screen, as the phone's own screen recorder makes it, in place of the live screen. What was
 * on the screen at every tenth of a second goes to the same writer, so an ordinary scan comes of it. The text sets the
 * pace: the recording is decoded only a little ahead of it.
 *
 * The scan's folder remembers which recording it is. When the app is ended in the middle, `takeUp` goes on with it.
 *
 * What changes here is used on `queue` only, or under `lock`.
 */
class RecordingReader private constructor(
    private val folder: File, private val address: String, private val open: (String) -> Film, manifest: Manifest,
    reader: ScreenReader, pictures: PictureWriter, left: LeftOver?,
) {
    /** How far the reading is, in seconds of the recording. Everything before `seconds` has been read. */
    data class Progress(
        val seconds: Double = 0.0,
        /** How long the part is that is read; 0 until that is known. */
        val all: Double = 0.0,
    )

    /** Why a recording is not read, for the user. Nothing of it is kept: it is still where the user chose it. */
    class Refusal(message: String, val dropped: Boolean = false) : IOException(message)

    /** Called on the scan's own thread when more has been read. */
    @Volatile var changed: ((ScanState, Progress) -> Unit)? = null

    /** So many pictures may wait for their text while the recording is decoded further. */
    var ahead = 8

    /** So many seconds of a recording are read. */
    var longest = ScanLimits.MAX_SECONDS

    private enum class Wish { Go, Rest, Enough, Drop }

    private val queue = Executors.newSingleThreadExecutor { Thread(it, "boxscan.scan") }
    private val writer = ScanWriter.ofRecording(folder, manifest, queue, reader, pictures, left)
    private val first = place(left)  // the tick to begin with
    private var progress = Progress(first / SECOND)  // of the decoder

    private val lock = ReentrantLock()
    private val news = lock.newCondition()
    private var wish = Wish.Go
    private var waiting = 0
    private var began = System.nanoTime()  // later by the time in which the app was not in front
    private var rested: Long? = null

    /** `address` is what `open` finds the recording by, now and at the next start. */
    constructor(
        folder: File, address: String, open: (String) -> Film, manifest: Manifest, reader: ScreenReader,
        pictures: PictureWriter,
    ) : this(folder, address, open, manifest, reader, pictures, null)

    init {
        ScanFile.replace(File(folder, ADDRESS), address.toByteArray())
        writer.changed = { tell() }
    }

    /** An app that is not in front leaves the decoder to the others. Reading goes on at the same place afterwards. */
    fun rest(on: Boolean) = change {
        if (wish != Wish.Go && wish != Wish.Rest) return@change
        wish = if (on) Wish.Rest else Wish.Go
        val since = rested
        if (on) {
            rested = since ?: System.nanoTime()
        } else if (since != null) {
            began += System.nanoTime() - since
            rested = null
        }
    }

    /** Ends the reading here. What was read so far becomes the scan, or nothing is kept. */
    fun stop(keeping: Boolean) = change { wish = if (keeping) Wish.Enough else Wish.Drop }

    fun measure(change: (Measurements) -> Unit) {
        quietly { queue.execute { writer.measure(change) } }  // refused when the scan is over
    }

    /** Reads the recording and packs what was read into `to`. The result comes on the scan's own thread, once. */
    fun read(to: File, completion: (Result<Manifest>) -> Unit) {
        fun done(result: Result<Manifest>) {
            completion(result)
            queue.shutdown()
        }
        Thread({
            try {
                runCatching { open(address) }.getOrElse { throw Refusal(UNREADABLE) }.use(::go)
                queue.execute { writer.finish(to, ::done) }
            } catch (error: Exception) {
                val why = error as? Refusal ?: Refusal("영상을 읽지 못했습니다: ${error.described}")
                queue.execute { writer.drop { done(Result.failure(why)) } }
            }
        }, "boxscan.recording").start()
    }

    /** Hands the writer what was on the screen at each tick: the last picture that began at that time or before it. */
    private fun go(film: Film) {
        if (film.length <= 0 || film.width <= 0) throw Refusal(UNREADABLE)
        if (film.height <= film.width) throw Refusal(WIDE)
        val ticks = ceil(min(film.length, longest.toDouble()) * SECOND).toInt()
        var tick = min(first, ticks)
        var pictures = 0
        var tried = 0  // at the same place
        File(folder, BEGUN).appendText("$tick\n")
        onQueue {
            writer.measure { it.recording = Measurements.Recording("${film.width}×${film.height}", film.length) }
            writer.saveManifest()
            progress = Progress(tick / SECOND, ticks / SECOND)
            tell()
        }

        /** `shown` stays on the screen until `time`. */
        fun show(shown: Film.Shown?, time: Double) {
            var frame = shown  // it is looked at once
            while (tick < ticks && tick / SECOND < time) {
                val screen = frame?.pixels()?.let(::Screen)
                frame = null
                onQueue {
                    writer.tick(tick, screen)
                    if (tick % ScanLimits.TICKS_PER_SECOND == 0) {
                        progress = progress.copy(seconds = tick / SECOND)
                        tell()
                    }
                }
                tick += 1
            }
        }

        while (tick < ticks) {
            if (!wanted()) return end("사용자가 중지", pictures)
            val from = tick
            var shown: Film.Shown? = null
            try {
                // A little earlier: what was on the screen at the tick may have begun before it.
                film.play(max(0.0, tick / SECOND - 0.5)).use { played ->
                    var ended = false
                    while (tick < ticks && !ended && wanted(resting = false)) {
                        val next = played.next()
                        if (next == null) {
                            show(shown, Double.POSITIVE_INFINITY)
                            ended = true
                        } else {
                            pictures += 1
                            show(shown, next.time)
                            shown?.close()
                            shown = next
                        }
                    }
                    shown?.close()
                }
            } catch (error: Refusal) {
                throw error
            } catch (error: Exception) {
                // The phone may take the decoder away for another app.
                tried = if (tick == from) tried + 1 else 1
                if (tried >= TRIES) throw error
                Thread.sleep(500)
            }
        }
        onQueue {
            progress = progress.copy(seconds = progress.all)
            tell()
        }
        wanted(most = 0)
        val longer = film.length > longest + 1
        end(if (longer) "영상이 길어 앞의 ${longest / 60}분만 읽음" else "영상이 끝남", pictures)
    }

    private fun end(stopped: String, pictures: Int) {
        val took = lock.withLock { (System.nanoTime() - began) / 1e9 }
        onQueue {
            writer.measure {
                it.stopped = stopped
                it.screens = pictures
                if (first == 0) it.recording?.took = took
            }
        }
    }

    private fun onQueue(work: () -> Unit) {
        queue.submit(work).get()
    }

    // What the user wants

    private fun change(how: () -> Unit) = lock.withLock {
        how()
        news.signalAll()
    }

    /**
     * Whether to go on. Waits while this app is not in front, and until no more than so many pictures wait for their
     * text. With `resting` false it does not wait for the app to come back, and is false meanwhile.
     */
    private fun wanted(most: Int = ahead, resting: Boolean = true): Boolean = lock.withLock {
        while (wish == Wish.Rest && resting || wish == Wish.Go && waiting > most) news.await()
        if (wish == Wish.Drop) throw Refusal("영상 읽기를 그만두었습니다.", dropped = true)
        wish == Wish.Go
    }

    private fun tell() {
        change { waiting = writer.state.unread }
        val unread = writer.firstUnread
        val done = if (unread == null) progress.seconds else min(progress.seconds, unread - 1.0)
        changed?.invoke(writer.state, progress.copy(seconds = done))
    }

    companion object {
        /** Holds in the scan's folder what the recording is found by. */
        private const val ADDRESS = "recording"

        /** Holds the places where the reading began, a line each: one more at every start of the app. */
        private const val BEGUN = "recording-begun"

        /** So often the same place is tried again when the decoder gives up. */
        private const val TRIES = 3
        private const val SECOND = ScanLimits.TICKS_PER_SECOND.toDouble()
        private const val UNREADABLE = "영상을 열 수 없습니다. 휴대폰의 화면 녹화로 찍은 영상인지 확인해 주세요."
        private const val WIDE = "가로로 찍힌 영상은 읽을 수 없습니다. 휴대폰을 세로로 두고 찍은 영상을 골라 주세요."

        /** Whether a scan's folder is of a recording. */
        fun isIn(folder: File): Boolean = File(folder, ADDRESS).exists()

        /**
         * Goes on with a recording that the app was ended in the middle of. Null when `folder` holds none, or when the
         * app ended twice at the same place of it: then what was read before that is an ordinary cut-off scan.
         */
        fun takeUp(
            folder: File, open: (String) -> Film, reader: ScreenReader, pictures: PictureWriter,
        ): RecordingReader? {
            if (!isIn(folder)) return null
            val address = File(folder, ADDRESS).readText()
            val left = LeftOver.of(folder)
            val manifest = left?.manifest
                ?: runCatching { Manifest.decoded(File(folder, ScanFile.MANIFEST).readBytes()) }.getOrNull()
            val begun = runCatching { File(folder, BEGUN).readLines() }.getOrDefault(emptyList())
            if (manifest == null || begun.count { it == "${place(left)}" } >= 2) {
                File(folder, ADDRESS).delete()
                return null
            }
            return RecordingReader(folder, address, open, manifest, reader, pictures, left)
        }

        /** The tick at which the reading goes on. */
        private fun place(left: LeftOver?): Int = ceil((left?.manifest?.seconds ?: 0.0) * SECOND).toInt()
    }
}
