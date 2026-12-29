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
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.zip.ZipFile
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
        val queue = Executors.newSingleThreadExecutor()
        val working = File(folder, "scan")
        val writer = ScanWriter(working, manifest(), queue, Drawn(), Jpeg)
        for (frame in made.keys) show(frame, writer, queue)
        val saved = finished { completion -> queue.execute { writer.finish(file, completion) } }
        queue.shutdown()
        everythingWasRead(saved)
        assertEquals("drawn", saved.recognizer)
        assertEquals(6, saved.measured.textRuns)
        assertEquals(4, saved.measured.details)
        assertEquals(0, saved.measured.detailsUnread)
        assertEquals(2, saved.measured.appraised)
        assertEquals(saved, ScanFile.manifest(file))
        assertFalse(working.exists())
    }

    /** The made-up screens by the number of their picture: each stays for three seconds. */
    private val made = Made.all.flatMap { it.screens }.withIndex().associate { (n, it) -> 3 * n + 1 to Plain().also(it) }

    /** A phone sends no new frame while nothing moves. */
    private fun show(frame: Int, writer: ScanWriter, queue: ExecutorService) {
        val screen = Screen(made.getValue(frame).pixels())
        val first = (frame - 1) * ScanLimits.TICKS_PER_SECOND
        queue.submit(
            Runnable {
                for (n in 0 until 3 * ScanLimits.TICKS_PER_SECOND) writer.tick(first + n, if (n == 0) screen else null)
            },
        ).get()
    }

    private fun everythingWasRead(saved: Manifest) {
        assertEquals(saved.measured.textError.orEmpty(), 0, saved.measured.textFailures)
        assertEquals(18.0, saved.seconds, 0.0)
        assertEquals(Made.all.map { it.cp }, saved.pokemon.map { it.cp })
        assertEquals(Made.all.map { it.name }, saved.pokemon.map { it.species })
        assertEquals(listOf(emptyList<Checklist.Screen>(), emptyList()), saved.pokemon.map { it.missing })
        assertEquals(listOf(3, 3), saved.pokemon.map { it.wanted.size })
    }

    /** Reading takes longer than looking: the newest picture is read next, the older ones after it. */
    @Test
    fun aSlowPhoneReadsTheNewestPictureFirst() {
        val queue = Executors.newSingleThreadExecutor()
        val slow = CountDownLatch(1)
        val reader = Drawn { slow.await() }
        val writer = ScanWriter(File(folder, "scan"), manifest(), queue, reader, Jpeg)
        val states = mutableListOf<ScanState>()
        writer.changed = { states.add(it) }
        for (frame in made.keys) {
            show(frame, writer, queue)
            while (reader.order.isEmpty()) Thread.sleep(5)  // the first is begun before the second comes
        }
        slow.countDown()
        val saved = finished { completion -> queue.execute { writer.finish(File(folder, "a.boxscan"), completion) } }
        queue.shutdown()
        assertEquals(listOf(1, 16, 13, 10, 7, 4), reader.order)
        assertEquals(6, saved.measured.textWaiting)
        everythingWasRead(saved)
        assertEquals((1..6) + (5 downTo 0), states.map { it.unread }.fold(emptyList<Int>()) { all, one ->
            if (all.lastOrNull() == one) all else all + one
        })
        // Late until the newest picture is read. Then the Pokémon on the screen is known, though from one picture.
        val late = states.indexOfFirst { it.late }..states.indexOfLast { it.late }
        assertEquals(listOf(2, 3, 4, 5, 6, 5), states.slice(late).map { it.unread })  // they are three seconds apart
        assertTrue(states.slice(late).all { it.late })
        assertEquals(Made.all.last().name, states[late.last + 1].newcomer?.species)
        assertNull(states.last().newcomer)
        // As long as a Pokémon lacks something it is known that this may still come, and no sound warns about it.
        val signals = Signals()
        for (state in states) {
            for (one in state.pokemon) assertTrue("$one", one.complete || one.unread)
            val progress = ScanProgress.of(state.pokemon) ?: continue
            assertNull(signals.next(progress).missed)
        }
    }

    /** The app is ended in the middle of a scan. What it leaves in the folder is taken up again at the next start. */
    @Test
    fun aScanThatWasCutOffIsReadToTheEnd() {
        val left = cutOff("사용자가 중지")
        val reader = Drawn()
        val states = mutableListOf<ScanState>()
        val saved = takenUp(left, reader) { states.add(it) }!!
        everythingWasRead(saved)
        assertEquals(listOf(16, 13, 10, 7), reader.order)
        assertEquals(listOf(4, 3, 2, 1, 0), states.map { it.unread }.distinct())
        assertEquals("사용자가 중지, 저장하는 도중에 앱이 꺼짐", saved.measured.stopped)
        assertEquals(4, saved.measured.details)
        val file = File(folder, "left.boxscan")
        assertEquals(saved, ScanFile.manifest(file))
        ZipFile(file).use { zip ->
            val names = zip.entries().toList().map { it.name }.drop(3)
            assertEquals(made.keys.map { ScanFile.picture(it) }, names)  // and not the picture that was cut off
            fun lines(name: String) = zip.getInputStream(zip.getEntry(name)).reader().readLines()
            assertEquals(6, lines(ScanFile.TEXT).size)
            assertEquals(2 * 3 * ScanLimits.TICKS_PER_SECOND, lines(ScanFile.BARS).size)
        }
        assertFalse(left.exists())
    }

    /** Every picture that ended the app twice is left out, however many there are, or it would end at every start. */
    @Test
    fun picturesThatEndTheAppAreLeftOut() {
        val bad = listOf(7, 13)
        val file = File(folder, "left.boxscan")
        val ends = mutableListOf(7)
        var left = cutOff(null)
        while (ends.size < 10) {
            val queue = Executors.newSingleThreadExecutor()
            val end = CompletableFuture<Int?>()  // the picture at which the app ends, none when it gets through
            val reader = Drawn { frame -> if (frame in bad && end.complete(frame)) CountDownLatch(1).await() }
            ScanWriter.takeUp(left, file, queue, reader, {}) { end.complete(null) }
            ends.add(end.get(120, TimeUnit.SECONDS) ?: break)
            queue.submit(Runnable { }).get()  // the texts that were read before it are written there
            queue.shutdown()
            val next = File(folder, "left ${ends.size}")
            left.copyRecursively(next)
            left = next
        }
        assertEquals(listOf(7, 13, 13, 7), ends)
        val saved = ScanFile.manifest(file)
        assertEquals(2, saved.measured.textFailures)
        assertEquals("두 번 시도해도 읽지 못한 그림: 7, 13", saved.measured.textError)
        assertEquals("앱이 도중에 꺼짐, 저장하는 도중에 앱이 꺼짐", saved.measured.stopped)
        assertEquals(Made.all.map { it.cp }, saved.pokemon.map { it.cp })
        ZipFile(file).use { zip -> for (frame in bad) assertNotNull(zip.getEntry(ScanFile.picture(frame))) }
    }

    @Test
    fun aFolderWithoutAPictureIsNoScan() {
        val empty = File(folder, "empty")
        assertNull(takenUp(empty, Drawn()))
        val working = File(folder, "scan")
        ScanWriter(working, manifest(), { it.run() }, Drawn(), Jpeg)
        working.copyRecursively(empty)
        assertNull(takenUp(empty, Drawn()))
        assertFalse(empty.exists())
    }

    /** The app ended while the folder of a scan that was already packed was being removed. */
    @Test
    fun whatIsLeftOfARemovedFolderDoesNotReplaceTheFile() {
        val left = cutOff(null)
        val file = File(folder, "left.boxscan").apply { writeText("the whole scan") }
        assertTrue(File(left, ScanFile.MANIFEST).delete())  // goes first
        assertNull(takenUp(left, Drawn()))
        assertEquals("the whole scan", file.readText())
        assertFalse(left.exists())
    }

    /**
     * The folder of a scan whose app ended while the third of six pictures was being read, with the last line of each
     * file and the last picture cut off in the middle.
     */
    private fun cutOff(stopped: String?): File {
        val queue = Executors.newSingleThreadExecutor()
        val never = CountDownLatch(1)
        val reader = Drawn { frame -> if (frame > 4) never.await() }
        val working = File(folder, "scan")
        val writer = ScanWriter(working, manifest(), queue, reader, Jpeg)
        for (frame in made.keys) {
            show(frame, writer, queue)
            if (frame <= 7) while (reader.order.size < (frame + 2) / 3) Thread.sleep(5)
            queue.submit(Runnable { }).get()  // the text is written there
        }
        queue.submit(
            Runnable {
                writer.measure { it.stopped = stopped }
                writer.saveManifest()
            },
        ).get()
        // A copy, as the next start would find it: this process still holds the first folder's files.
        val left = File(folder, "left")
        working.copyRecursively(left)
        File(left, ScanFile.TEXT).appendText("""{"frame":7,"width":720,"hei""")
        File(left, ScanFile.BARS).appendText("""{"tick":180,"iv":[1""")
        File(left, ScanFile.picture(19)).writeBytes(File(left, ScanFile.picture(16)).readBytes().copyOf(900))
        queue.shutdown()
        return left
    }

    private fun takenUp(left: File, reader: ScreenReader, changed: (ScanState) -> Unit = {}): Manifest? {
        val queue = Executors.newSingleThreadExecutor()
        val saved = CompletableFuture<Result<Manifest?>>()
        ScanWriter.takeUp(left, File(folder, "left.boxscan"), queue, reader, changed, saved::complete)
        return saved.get(120, TimeUnit.SECONDS).getOrThrow().also { queue.shutdown() }
    }

    @Test
    fun onlyTheGameIsRead() {
        val closed = AtomicInteger()
        val reader = Drawn()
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

    /**
     * The phone's storage is full from the fourth picture on. The app hears of it, and what was read before is a whole
     * file, though a line of it was cut off in the middle.
     */
    @Test
    fun aFullPhoneIsSaidAndSpoilsNothing() {
        val queue = Executors.newSingleThreadExecutor()
        val working = File(folder, "scan")
        val file = File(folder, "scan.boxscan")
        val writer = ScanWriter(working, manifest(), queue, Drawn(), { pixels, picture ->
            if (picture.name > ScanFile.picture(7)) {
                picture.writeBytes(ByteArray(900))
                File(working, ScanFile.TEXT).appendText("""{"frame":10,"width":720,"hei""")
                throw IOException("write failed: ENOSPC (No space left on device)")
            }
            Jpeg.write(pixels, picture)
        })
        val told = mutableListOf<Int>()
        writer.broken = { told.add(writer.saved) }
        for (frame in made.keys) show(frame, writer, queue)
        val saved = finished { completion -> queue.execute { writer.finish(file, completion) } }
        queue.shutdown()
        assertEquals(listOf(3), told)
        assertEquals("그림 저장: 저장 공간이 모자랍니다", saved.measured.textError)
        assertEquals(listOf(Made.all[0].cp), saved.pokemon.map { it.cp })
        ZipFile(file).use { zip ->
            assertEquals(listOf(1, 4, 7).map(ScanFile::picture), zip.entries().toList().map { it.name }.drop(3))
            val lines = zip.getInputStream(zip.getEntry(ScanFile.TEXT)).reader().readLines()
            assertEquals(listOf(1, 4, 7), lines.map { json.decodeFromString(TextFrame.serializer(), it).frame })
        }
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

/**
 * Stands in for the phone's text engine: gives back the words that were drawn on the picture with this number, after
 * `wait`.
 */
internal class Drawn(private val wait: (Int) -> Unit = {}) : ScreenReader {
    override val version = "drawn"

    /** The pictures in the order in which they were begun. */
    val order: MutableList<Int> = CopyOnWriteArrayList()

    override fun read(picture: File, frame: Int): TextFrame {
        order.add(frame)
        wait(frame)
        val image = ImageIO.read(picture) ?: throw IOException("${picture.name}: no picture")
        val drawn = Plain().also(Made.all.flatMap { it.screens }[(frame - 1) / 3])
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

internal object Jpeg : PictureWriter {
    override fun write(pixels: Pixels, file: File) {
        val image = BufferedImage(pixels.width, pixels.height, BufferedImage.TYPE_INT_RGB)
        for (y in 0 until pixels.height) {
            for (x in 0 until pixels.width) image.setRGB(x, y, pixels.colour(x, y))
        }
        if (!ImageIO.write(image, "jpg", file)) throw IOException("this computer cannot write JPEG pictures")
    }
}
