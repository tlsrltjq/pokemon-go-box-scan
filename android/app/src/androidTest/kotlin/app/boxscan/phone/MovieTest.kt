package app.boxscan.phone

import android.net.Uri
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.boxscan.core.Film
import app.boxscan.core.Pixels
import app.boxscan.core.Screen
import app.boxscan.fixtures.Made
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs

/**
 * The phone's own decoder gives back what a recording of made-up screens shows: when, how large, which way up, and in
 * which colours.
 */
@RunWith(AndroidJUnit4::class)
class MovieTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val folder = File(context.cacheDir, "films").apply {
        deleteRecursively()
        mkdirs()
    }

    @Test
    fun aRecordingShowsWhatWasOnTheScreen() {
        val file = File(folder, "upright.mp4")
        MadeFilm.write(file)
        look(Movie(context, Uri.fromFile(file)), "upright")
    }

    @Test
    fun oneThatLiesOnItsSideIsSeenUpright() {
        val file = File(folder, "lying.mp4")
        MadeFilm.write(file, turn = 90)
        look(Movie(context, Uri.fromFile(file)), "lying")
    }

    private fun look(film: Film, what: String) {
        val screens = Made.all.flatMap { it.screens }
        val sheets = screens.map { draw -> Painted().also(draw) }
        assertEquals("$what: size", 1080 to 2340, film.width to film.height)
        assertEquals("$what: length", (screens.size * MadeFilm.SECONDS).toDouble(), film.length, 0.2)
        val began = System.nanoTime()
        val times = pictures(film, 0.0) { time, picture ->
            val number = (time / MadeFilm.SECONDS).toInt()
            assertEquals(720 to 1560, picture.width to picture.height)
            for (patch in sheets[number].patches) {
                val colour = picture.colour(patch.x, patch.y)
                val off = listOf(16, 8, 0).maxOf { abs((colour shr it and 255) - (patch.colour shr it and 255)) }
                assertTrue("$what at $time: $patch is ${colour.toString(16)}", off <= 14)
            }
            // The rules for the bars of an appraisal read them from the decoded pictures too.
            if (number % 3 == 2) assertEquals(Made.all[number / 3].iv, Screen(picture).bars?.map { it.iv })
        }
        val seconds = (System.nanoTime() - began) / 1e9
        Log.i("BoxScan", "MovieTest: ${times.size} pictures ($what) of 1080×2340 in $seconds s")
        assertEquals("$what: $times", screens.size * 4, times.size)
        // From the middle on: nothing after that is missing, however much of what is before it comes along.
        val late = pictures(film, 10.0) { _, _ -> }.filter { it >= 10.0 }
        assertEquals("$what: from the middle", times.filter { it >= 10.0 }, late)
    }

    /** One picture after the other, as the app reads them: all at once would be more than an app may have in memory. */
    private fun pictures(film: Film, from: Double, look: (Double, Pixels) -> Unit): List<Double> {
        val times = mutableListOf<Double>()
        film.play(from).use { play ->
            while (true) {
                val shown = play.next() ?: break
                shown.use { look(it.time, it.pixels()!!) }
                times += shown.time
            }
        }
        return times
    }
}
