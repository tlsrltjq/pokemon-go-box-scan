package app.boxscan.core

import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import kotlin.math.max

/**
 * Keeps the time of a scan. The capture sends up to 60 frames a second while something moves and none while nothing
 * does, so the newest one is looked at ten times a second and the others are let go at once.
 */
class ScanRunner(
    folder: File,
    manifest: Manifest,
    reader: ScreenReader,
    pictures: PictureWriter,
    processor: () -> Double = { 0.0 },
) {
    /** Called on the scan's own thread when the longest scan is reached. */
    var limit: (() -> Unit)? = null

    /** Called on the scan's own thread when a Pokémon's checklist or the number of pictures to be read changed. */
    var changed: ((ScanState) -> Unit)?
        get() = writer.changed
        set(value) {
            writer.changed = value
        }

    /** Called on the scan's own thread when the screens can no longer be written: the phone's storage is full, say. */
    var broken: (() -> Unit)?
        get() = writer.broken
        set(value) {
            writer.broken = value
        }

    private val queue = Executors.newSingleThreadScheduledExecutor { Thread(it, "boxscan.scan") }
    private val writer = ScanWriter(folder, manifest, queue, reader, pictures, processor)
    private val lock = Any()
    private var newest: Frame? = null
    private var received = 0
    private var over = false  // with `lock`
    private var reading = false
    private var resume = System.nanoTime()
    private var origin: Long? = null  // when tick 0 was, or would have been before the last break
    private var tick = 0
    private var unreadable = 0  // frames in a row
    private val timer = queue.scheduleAtFixedRate(
        { runCatching { look() }.onFailure { error -> writer.measure { it.textError = error.described } } },
        0, STEP, TimeUnit.NANOSECONDS,
    )

    /** Every captured frame, from any thread. One that comes after the end is let go at once. */
    fun offer(frame: Frame) {
        synchronized(lock) {
            if (over) {
                frame.close()
                return
            }
            newest?.close()
            newest = frame
            received += 1
        }
    }

    /**
     * Read only while the game is in front. This app's own screens name the same values as the game's.
     */
    fun read(on: Boolean) {
        onQueue {
            if (on == reading) return@onQueue
            reading = on
            writer.behind = on
            writer.forget()
            if (origin != null) tick += ScanLimits.TICKS_PER_SECOND  // keeps the stretches apart
            origin = null
            resume = System.nanoTime() + SETTLE
        }
    }

    fun measure(change: (Measurements) -> Unit) {
        onQueue {
            writer.measure(change)
            writer.saveManifest()
        }
    }

    /** Reads what is still waiting and packs the file. Only the first call does; a second one is told so. */
    fun finish(to: File, completion: (Result<Manifest>) -> Unit) {
        val first = synchronized(lock) { !over.also { over = true } }
        if (!first) {
            completion(Result.failure(IllegalStateException("이미 끝난 스캔")))
            return
        }
        timer.cancel(false)
        queue.execute {
            reading = false
            val screens = synchronized(lock) {
                newest?.close()
                newest = null
                received
            }
            writer.measure { it.screens = screens }
            writer.finish(to) { result ->
                completion(result)
                queue.shutdown()
            }
        }
    }

    /** On the scan's own thread; false when the scan is over. */
    private fun onQueue(work: () -> Unit): Boolean =
        try {
            queue.execute(work)
            true
        } catch (_: RejectedExecutionException) {
            false
        }

    private fun take(): Frame? = synchronized(lock) { newest.also { newest = null } }

    private fun look() {
        val now = System.nanoTime()
        if (!reading || now - resume < 0) return
        origin?.let { if (now - (it + tick * STEP) < 0) return }
        val frame = take()
        val began = origin ?: run {  // time starts with the first frame
            if (frame == null) return
            (now - tick * STEP).also { origin = it }
        }
        val due = ((now - began) / STEP).toInt()
        if (due - tick > CATCH_UP) {
            val seconds = (due - tick).toDouble() / ScanLimits.TICKS_PER_SECOND
            writer.measure {
                it.pauses += 1
                it.longestPause = max(it.longestPause, seconds)
            }
            tick = due
        }
        var screen: Screen? = null
        if (frame != null) {
            val format = frame.format
            screen = frame.use { runCatching { it.pixels() }.getOrNull() }?.let(::Screen)
            unreadable = if (screen == null) unreadable + 1 else 0
            val failed = unreadable > 1  // a single one: the capture was just closed
            writer.measure {
                it.screenFormat = format
                if (failed) it.textError = "읽을 수 없는 화면 형식: $format"
            }
        }
        while (tick <= due) {
            if (tick >= ScanLimits.MAX_SECONDS * ScanLimits.TICKS_PER_SECOND) {
                reading = false
                limit?.invoke()
                return
            }
            writer.tick(tick, screen)
            screen = null
            tick += 1
        }
    }

    private companion object {
        const val STEP = 1_000_000_000L / ScanLimits.TICKS_PER_SECOND

        /** A tick that comes late is made up for up to this many; after that the time in between is a gap. */
        const val CATCH_UP = 3

        /** The game slides in over this app for a moment. Only what is on the screen after that is looked at. */
        const val SETTLE = 400_000_000L
    }
}
