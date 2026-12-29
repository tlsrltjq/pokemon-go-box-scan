package app.boxscan.phone

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.Locale
import kotlin.concurrent.thread

/**
 * The computer's program inside the app: it starts, answers, and calculates a raid for the box that the build has put
 * into the app. The times go to the log (`adb logcat -s BoxScan`): an emulator's, not a phone's.
 */
@RunWith(AndroidJUnit4::class)
class EngineTest {
    private val app = InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as BoxScanApp
    private val engine = app.engine

    private fun say(words: String) = Log.i("BoxScan", "EngineTest: $words")

    private val Double.two: String get() = String.format(Locale.ROOT, "%.2f", this)

    private fun <T> timed(work: () -> T): Pair<T, Double> {
        val began = System.nanoTime()
        val result = work()
        return result to (System.nanoTime() - began) / 1e9
    }

    @Test
    fun theProgramStartsAndCalculatesWhileItAnswers() {
        val started = engine.started.getOrThrow()
        say(
            "python ${started.info.python}, first start ${started.first}: data folder ${started.planting.two} s, " +
                "Python ${started.loading.two} s, program ${started.preparing.two} s",
        )
        val box = "${started.info.home}api/pokemon"
        val (first, long) = timed { engine.request("GET", box) }
        assertEquals(first.refusal, 200, first.status)
        val all = Json.parseToJsonElement(String(first.body)).jsonObject.getValue("pokemon").jsonArray.size
        assertTrue("the box is empty", all > 0)
        say("the box of $all: ${long.two} s, then " + List(5) { timed { engine.request("GET", box) }.second.two })

        val (boss, tier) = started.seed.boss to started.seed.tier
        repeat(3) {
            val timed = engine.measure(boss, tier)
            assertEquals(timed.detail, 200, timed.runs[0].status)
            assertTrue(timed.party.isNotEmpty())
            say("one boss of tier $tier: ${timed.runs[0].seconds.two} s, a party of ${timed.party.size}")
        }

        // On a phone one Python does both: how long does another screen wait meanwhile?
        val calculation = thread { engine.measure(boss, tier) }
        val waits = mutableListOf<Double>()
        while (calculation.isAlive) {
            waits += timed { assertEquals(200, engine.request("GET", box).status) }.second
            Thread.sleep(50)
        }
        say("the box during a calculation, ${waits.size} times: longest ${waits.max().two} s, ${waits.map { it.two }}")
    }

    /** The mega level's icon is looked for in a picture that Android's own functions open (boxscan/platforms/android). */
    @Test
    fun aPictureIsOpenedAsRedGreenAndBlue() {
        engine.started.getOrThrow()
        val picture = Bitmap.createBitmap(1080, 2411, Bitmap.Config.ARGB_8888)
        Canvas(picture).apply {
            drawColor(Color.rgb(20, 60, 200))
            drawRect(0f, 0f, 540f, 2411f, Paint().apply { color = Color.rgb(220, 120, 30) })
        }
        val file = File(app.cacheDir, "picture.png")
        file.outputStream().use { picture.compress(Bitmap.CompressFormat.PNG, 100, it) }
        val python = Python.getInstance()
        val path = python.getModule("pathlib").callAttr("Path", file.path)
        val opened = python.getModule("boxscan.platforms.android").callAttr("open_picture", path, 720, 400).asList()
        file.delete()
        val (width, height) = opened.take(2).map { it.toInt() }
        assertEquals(400 to 1608, width to height)  // 2411 of 1080 are 1607.3 of 720, and an even number
        val pixels = opened[2].toJava(ByteArray::class.java)
        assertEquals(400 * 1608 * 3, pixels.size)
        fun at(x: Int, y: Int) = List(3) { pixels[(y * 400 + x) * 3 + it].toInt() and 0xFF }
        assertEquals(listOf(220, 120, 30), at(10, 10))
        assertEquals(listOf(20, 60, 200), at(390, 1600))
    }
}
