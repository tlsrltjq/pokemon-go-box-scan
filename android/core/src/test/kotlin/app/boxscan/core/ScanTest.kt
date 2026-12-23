package app.boxscan.core

import app.boxscan.fixtures.Made
import app.boxscan.fixtures.Sheet
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.awt.image.BufferedImage
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.file.Files
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import javax.imageio.ImageIO
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Made-up screens, laid out like the game's, go the whole way: bars, text, checklist, file. Nothing of a real scan is
 * used. A stand-in gives the text; the phone's own engine reads the same screens in the app's tests.
 */
class ScanTest {
    private lateinit var folder: File

    @Before
    fun makeFolder() {
        folder = Files.createTempDirectory("boxscan").toFile()
    }

    @After
    fun removeFolder() {
        folder.deleteRecursively()
    }

    private fun manifest() = Manifest(app = "test", system = "test", recognizer = "", created = "2027-01-15T08:00:00Z")

    private fun finished(finish: ((Result<Manifest>) -> Unit) -> Unit): Manifest {
        val done = CompletableFuture<Result<Manifest>>()
        finish { done.complete(it) }
        return done.get(120, TimeUnit.SECONDS).getOrThrow()
    }

    /** The file is left at BOXSCAN_PHONE_FILE for tests/test_phone.py, which brings it into the computer's program. */
    @Test
    fun aScanOfTwoPokemonBecomesAFile() {
        val file = System.getenv("BOXSCAN_PHONE_FILE")?.takeIf { it.isNotEmpty() }?.let(::File)
            ?: File(folder, "scan.boxscan")
        val pictures = Made.all.flatMap { it.screens }.map { Plain().also(it) }
        val queue = Executors.newSingleThreadExecutor()
        val working = File(folder, "scan")
        val writer = ScanWriter(working, manifest(), queue, Drawn(pictures), Jpeg)
        var tick = 0
        for (picture in pictures) {
            val screen = Screen(picture.pixels())
            queue.submit(
                Runnable {
                    // A phone sends no new frame while nothing moves.
                    for (n in 0 until 3 * ScanLimits.TICKS_PER_SECOND) {
                        writer.tick(tick, if (n == 0) screen else null)
                        tick += 1
                    }
                },
            ).get()
        }
        val saved = finished { completion -> queue.execute { writer.finish(file, completion) } }
        queue.shutdown()
        assertEquals(saved.measured.textError.orEmpty(), 0, saved.measured.textFailures)
        assertEquals("drawn", saved.recognizer)
        assertEquals(18.0, saved.seconds, 0.0)
        assertEquals(6, saved.measured.textRuns)
        assertEquals(Made.all.map { it.cp }, saved.pokemon.map { it.cp })
        assertEquals(Made.all.map { it.name }, saved.pokemon.map { it.species })
        assertEquals(listOf(emptyList<Checklist.Screen>(), emptyList()), saved.pokemon.map { it.missing })
        assertEquals(listOf(3, 3), saved.pokemon.map { it.wanted.size })
        assertEquals(saved, ScanFile.manifest(file))
        assertFalse(working.exists())
    }

    @Test
    fun onlyTheGameIsRead() {
        val closed = AtomicInteger()
        val reader = Drawn(listOf(Plain().also(Made.all[0]::detail)))
        val runner = ScanRunner(File(folder, "scan"), manifest(), reader, Jpeg)
        fun shot(draw: (Sheet) -> Unit) = Shot(Plain().also(draw), closed)
        runner.offer(shot(Made.all[1]::detail))  // this app in front: left alone
        Thread.sleep(600)
        runner.offer(shot(Made.all[0]::detail))  // the game's last frame before the app knows that it is behind
        runner.read(true)
        Thread.sleep(1800)
        runner.read(false)
        runner.offer(shot(Made.all[1]::appraisal))
        Thread.sleep(600)
        val saved = finished { runner.finish(File(folder, "scan.boxscan"), it) }
        assertEquals(listOf<Int?>(Made.all[0].cp), saved.pokemon.map { it.cp })
        assertEquals(3, saved.measured.screens)
        assertEquals(3, closed.get())
        assertEquals(1, saved.measured.textRuns)
        assertEquals(1, saved.measured.textRunsBehind)
        assertEquals("720×1560 made-up", saved.measured.screenFormat)
        assertNull(saved.measured.textError)
        assertTrue("${saved.seconds}", saved.seconds > 0.9 && saved.seconds < 2.5)
        // Over: a frame that still comes is let go, and a second end is told that there was one.
        runner.offer(shot(Made.all[1]::detail))
        assertEquals(4, closed.get())
        var again: Result<Manifest>? = null
        runner.finish(File(folder, "again.boxscan")) { again = it }
        assertTrue(again?.isFailure == true)
        assertFalse(File(folder, "again.boxscan").exists())
    }

    /** The game needs the processor too, and on an iPhone the system ends an app that keeps it busy behind the game. */
    @Test
    fun textThatTakesMuchOfTheProcessorIsSpreadOut() {
        val queue = Executors.newSingleThreadExecutor()
        var spent = 0.0  // only the text thread looks at it
        val started = mutableListOf<Long>()
        val reader = object : ScreenReader {
            override val version = "busy"

            /** As if a fifth of a second of the processor went into every picture. */
            override fun read(picture: File, frame: Int): TextFrame {
                started.add(System.nanoTime())
                spent += 0.2
                return TextFrame(frame, Made.WIDTH, Made.HEIGHT, emptyList())
            }
        }
        val writer = ScanWriter(File(folder, "scan"), manifest(), queue, reader, Jpeg) { spent }
        queue.submit(
            Runnable {
                writer.behind = true
                for ((second, draw) in Made.all.flatMap { it.screens }.withIndex()) {
                    writer.tick(second * ScanLimits.TICKS_PER_SECOND, Screen(Plain().also(draw).pixels()))
                }
            },
        ).get()
        Thread.sleep(900)
        finished { completion -> queue.execute { writer.finish(File(folder, "scan.boxscan"), completion) } }
        queue.shutdown()
        assertEquals(6, started.size)
        assertTrue(started[1] - started[0] > 450_000_000)  // 0.2 seconds of work are 0.4 of a core
        assertTrue(started[5] - started[4] < 450_000_000)  // the scan is over: no more waiting
    }

    /** A phone of another size, whose capture pads every row: 1080 × 2340 in rows of 1088 pixels. */
    @Test
    fun coloursAndBarsOfALargerScreen() {
        for (made in Made.all) {
            val drawn = Plain().also(made::appraisal)
            val plain = Screen(drawn.pixels())
            assertEquals(made.iv, plain.bars?.map { it.iv })
            assertNull(Screen(Plain().also(made::detail).pixels()).bars)

            val width = Made.WIDTH * 3 / 2
            val height = Made.HEIGHT * 3 / 2
            val rowBytes = (width + 8) * 4
            val buffer = ByteBuffer.allocate(64 + height * rowBytes)
            val small = drawn.pixels()
            for (y in 0 until height) {
                for (x in 0 until width) {
                    val colour = small.colour(x * 2 / 3, y * 2 / 3)
                    val at = 64 + y * rowBytes + x * 4
                    buffer.put(at, (colour shr 16).toByte())
                    buffer.put(at + 1, (colour shr 8).toByte())
                    buffer.put(at + 2, colour.toByte())
                    buffer.put(at + 3, -1)
                }
            }
            buffer.position(64)
            val large = Pixels.copy(buffer, width, height, rowBytes)
            assertNotNull(large)
            assertEquals(64, buffer.position())  // the capture's buffer is left as it was
            val screen = Screen(large!!)
            assertEquals(Made.WIDTH, screen.pixels.width)
            assertEquals(Made.HEIGHT, screen.pixels.height)
            assertEquals(made.iv, screen.bars?.map { it.iv })
            for (patch in drawn.patches) {
                val found = screen.pixels.colour(patch.x, patch.y)
                for (shift in listOf(16, 8, 0)) {
                    val difference = abs((found shr shift and 255) - (patch.colour shr shift and 255))
                    assertTrue("${patch.x} ${patch.y}: ${found.toString(16)}", difference <= 6)
                }
            }
            assertTrue(Screen.same(screen.thumbnail, plain.thumbnail))
            assertFalse(Screen.same(screen.thumbnail, Screen(Plain().also(made::detail).pixels()).thumbnail))
        }
    }

    @Test
    fun aBufferThatIsNoPictureIsRefused() {
        val buffer = ByteBuffer.allocate(4 * 4 * 3)
        assertNull(Pixels.copy(buffer, 4, 4, 16))  // a row short
        assertNull(Pixels.copy(buffer, 4, 3, 12))  // rows shorter than the picture is wide
        assertNull(Pixels.copy(buffer, 0, 3, 16))
        assertNotNull(Pixels.copy(buffer, 4, 3, 16))
        assertNotNull(Pixels.copy(buffer, 3, 3, 16))  // the last row needs no padding
    }
}

/** A made-up screen in memory. */
internal class Plain : Sheet() {
    private val bytes = ByteArray(Made.WIDTH * Made.HEIGHT * 4)

    fun pixels() = Pixels(Made.WIDTH, Made.HEIGHT, bytes.copyOf())

    override fun fill(colour: Int, left: Int, top: Int, right: Int, bottom: Int) {
        for (y in max(0, top) until min(Made.HEIGHT, bottom)) {
            for (x in max(0, left) until min(Made.WIDTH, right)) {
                val at = (y * Made.WIDTH + x) * 4
                bytes[at] = (colour shr 16).toByte()
                bytes[at + 1] = (colour shr 8).toByte()
                bytes[at + 2] = colour.toByte()
                bytes[at + 3] = -1
            }
        }
    }

    /** About as wide as the letters of a phone's own font. */
    override fun width(words: String, size: Double): Double = words.sumOf { letter ->
        when {
            letter in '가'..'힣' -> 0.92
            letter == ' ' -> 0.28
            letter.isLetterOrDigit() -> 0.56
            else -> 0.36
        } * size
    }

    /** A stroke where the words would be: a computer without a screen may have no font with Korean letters. */
    override fun draw(words: String, left: Double, middle: Int, size: Double) {
        val half = (size * 0.3).toInt()
        fill(INK, left.toInt(), middle - half, (left + width(words, size)).toInt(), middle + half)
    }
}

/** Stands in for the phone's text engine: gives back the words that were drawn, picture by picture. */
private class Drawn(pictures: List<Plain>) : ScreenReader {
    override val version = "drawn"
    private val waiting = ArrayDeque(pictures)

    override fun read(picture: File, frame: Int): TextFrame {
        val image = ImageIO.read(picture) ?: throw IOException("${picture.name}: no picture")
        val drawn = waiting.removeFirstOrNull() ?: throw IOException("${picture.name}: one picture too many")
        return TextFrame(frame, image.width, image.height, drawn.lines.toList())
    }
}

/** A frame as a capture would hand it over. */
private class Shot(private val picture: Plain, private val closed: AtomicInteger) : Frame {
    override val format = "720×1560 made-up"

    override fun pixels(): Pixels? = picture.pixels()

    override fun close() {
        closed.incrementAndGet()
    }
}

private object Jpeg : PictureWriter {
    override fun write(pixels: Pixels, file: File) {
        val image = BufferedImage(pixels.width, pixels.height, BufferedImage.TYPE_INT_RGB)
        for (y in 0 until pixels.height) {
            for (x in 0 until pixels.width) image.setRGB(x, y, pixels.colour(x, y))
        }
        if (!ImageIO.write(image, "jpg", file)) throw IOException("this computer cannot write JPEG pictures")
    }
}
