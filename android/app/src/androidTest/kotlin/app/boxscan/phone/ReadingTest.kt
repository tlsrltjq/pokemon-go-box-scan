package app.boxscan.phone

import android.app.job.JobScheduler
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.os.Build
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.boxscan.core.Checklist
import app.boxscan.core.Manifest
import app.boxscan.core.Pixels
import app.boxscan.core.ScanFile
import app.boxscan.core.ScanLimits
import app.boxscan.core.ScanWriter
import app.boxscan.core.Screen
import app.boxscan.fixtures.Made
import app.boxscan.fixtures.Sheet
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.ByteBuffer
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * On a phone or an emulator: the made-up screens of the core's tests, drawn with the phone's own letters, are read by
 * the app's text engine and saved as a scan file. .github/workflows/android.yml then opens that file with the
 * computer's program (tests/test_phone.py). Nothing of a real scan is used, and nothing is captured here: that is
 * CaptureTest.
 */
@RunWith(AndroidJUnit4::class)
class ReadingTest {
    @Test
    fun theTextEngineReadsTwoMadeUpPokemon() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val folder = File(context.filesDir, "test")
        folder.deleteRecursively()
        folder.mkdirs()
        val file = File(folder, "made-up.boxscan")
        val working = File(folder, "scan")
        val queue = Executors.newSingleThreadExecutor()
        val reader = TextReader()
        val manifest = Manifest(
            app = "test", system = "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})", recognizer = "",
            created = "2027-01-15T08:00:00Z",
        )
        val writer = ScanWriter(working, manifest, queue, reader, Pictures)
        var tick = 0
        for (draw in Made.all.flatMap { it.screens }) {
            val screen = Screen(Painted().also(draw).pixels())
            queue.submit(
                Runnable {
                    for (n in 0 until 3 * ScanLimits.TICKS_PER_SECOND) {
                        writer.tick(tick, if (n == 0) screen else null)
                        tick += 1
                    }
                },
            ).get()
        }
        val done = CompletableFuture<Result<Manifest>>()
        queue.execute { writer.finish(file) { done.complete(it) } }
        val saved = done.get(300, TimeUnit.SECONDS).getOrThrow()
        queue.shutdown()
        reader.close()

        val measured = saved.measured
        Log.i("BoxScan", "${saved.recognizer}: ${measured.textRuns} screens in ${measured.textSeconds} seconds")
        val read = saved.pokemon.joinToString { "${it.species} ${it.cp} ${it.read.map { one -> one.raw }}" }
        Log.i("BoxScan", "read: $read")
        assertEquals(measured.textError.orEmpty(), 0, measured.textFailures)
        assertEquals(BuildConfig.RECOGNIZER, saved.recognizer)
        assertEquals(6, measured.textRuns)
        assertEquals(Made.all.map { it.cp }, saved.pokemon.map { it.cp })
        assertEquals(Made.all.map { it.name }, saved.pokemon.map { it.species })
        assertEquals(listOf(emptyList<Checklist.Screen>(), emptyList()), saved.pokemon.map { it.missing })
        assertEquals(listOf(3, 3), saved.pokemon.map { it.wanted.size })
        assertEquals(saved, ScanFile.manifest(file))
        assertFalse(working.exists())
        theEnginesOwnReportsAreNotPlanned(context)
    }

    /**
     * The text engine's library wants to send numbers about its use, and plans a job for that. The app has no
     * permission for the internet and leaves out the place they would be sent to (AndroidManifest.xml), so after all
     * that reading nothing is planned.
     */
    private fun theEnginesOwnReportsAreNotPlanned(context: Context) {
        val jobs = context.getSystemService(JobScheduler::class.java).allPendingJobs
        assertEquals(emptyList<String>(), jobs.map { it.service.className })
    }
}

/** A made-up screen on a bitmap, with the phone's own font. */
private class Painted : Sheet() {
    private val bitmap = Bitmap.createBitmap(Made.WIDTH, Made.HEIGHT, Bitmap.Config.ARGB_8888)
    private val canvas = Canvas(bitmap)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
    }

    fun pixels(): Pixels {
        val buffer = ByteBuffer.allocate(Made.WIDTH * Made.HEIGHT * 4)
        bitmap.copyPixelsToBuffer(buffer)
        return Pixels(Made.WIDTH, Made.HEIGHT, buffer.array())
    }

    override fun fill(colour: Int, left: Int, top: Int, right: Int, bottom: Int) {
        paint.color = colour or OPAQUE
        canvas.drawRect(left.toFloat(), top.toFloat(), right.toFloat(), bottom.toFloat(), paint)
    }

    override fun width(words: String, size: Double): Double {
        paint.textSize = size.toFloat()
        return paint.measureText(words).toDouble()
    }

    override fun draw(words: String, left: Double, middle: Int, size: Double) {
        paint.textSize = size.toFloat()
        paint.color = INK or OPAQUE
        canvas.drawText(words, left.toFloat(), middle + size.toFloat() * 0.36f, paint)
    }

    private companion object {
        const val OPAQUE = 0xFF000000.toInt()
    }
}
