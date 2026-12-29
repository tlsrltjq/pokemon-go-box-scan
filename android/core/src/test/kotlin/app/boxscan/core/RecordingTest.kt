package app.boxscan.core

import app.boxscan.fixtures.Made
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.zip.ZipFile
import kotlin.math.max

/**
 * The made-up screens of ScanTest as a recording. A stand-in plays them; the app's tests make a real film of them and
 * read it with the phone's own decoder. The iPhone app's tests say the same (RecordingTests.swift), but for what
 * happens to the part that was read when the rest cannot be: there it is still given up.
 */
class RecordingTest {
    private lateinit var folder: File
    private val working get() = File(folder, "scan")
    private val file get() = File(folder, "scan.boxscan")

    @Before
    fun makeFolder() {
        folder = Files.createTempDirectory("boxscan").toFile()
    }

    @After
    fun removeFolder() {
        folder.deleteRecursively()
    }

    /** The second screen comes just before a second is full and the third one just after it. */
    private val starts = listOf(0.0, 2.95, 6.05, 9.0, 12.0, 15.0)
    private val numbers = listOf(1, 4, 8, 10, 13, 16)
    private val shown = starts.zip(Made.all.flatMap { it.screens }.map { Plain().also(it) })

    private fun manifest() = Manifest(app = "test", system = "test", recognizer = "", created = "2027-01-15T08:00:00Z")

    private fun recording(
        reader: ScreenReader, film: Film = Played(shown), pictures: PictureWriter = Jpeg,
        open: (String) -> Film = { film },
    ) = RecordingReader(working, "film", open, manifest(), reader, pictures)

    private fun read(recording: RecordingReader): Result<Manifest> {
        val done = CompletableFuture<Result<Manifest>>()
        recording.read(file) { done.complete(it) }
        return done.get(120, TimeUnit.SECONDS)
    }

    private fun refusal(result: Result<Manifest>) = result.exceptionOrNull() as RecordingReader.Refusal

    private fun everythingWasRead(saved: Manifest) {
        assertEquals(saved.measured.textError, 0, saved.measured.textFailures)
        assertEquals(18.0, saved.seconds, 0.0)
        assertEquals(Made.all.map { it.cp }, saved.pokemon.map { it.cp })
        assertEquals(Made.all.map { it.name }, saved.pokemon.map { it.species })
        assertTrue(saved.pokemon.all { it.missing.isEmpty() })
    }

    private fun bars(): List<BarReading> = ZipFile(file).use { zip ->
        zip.getInputStream(zip.getEntry(ScanFile.BARS)).reader().readLines()
            .map { json.decodeFromString(BarReading.serializer(), it) }
    }

    @Test
    fun aRecordingGivesTheSameScanAsTheScreen() {
        val reader = Read()
        val recording = recording(reader)
        val told = CopyOnWriteArrayList<RecordingReader.Progress>()
        recording.changed = { _, progress -> told.add(progress) }
        val saved = read(recording).getOrThrow()
        assertEquals(numbers, reader.order)
        everythingWasRead(saved)
        assertEquals("720×1560", saved.measured.recording?.size)
        assertEquals(18.0, saved.measured.recording!!.length, 0.1)
        assertTrue(saved.measured.recording!!.took!! > 0)
        assertEquals("영상이 끝남", saved.measured.stopped)
        assertTrue(saved.measured.screens > 40)
        assertEquals(saved, ScanFile.manifest(file))
        assertFalse(working.exists())
        assertEquals(RecordingReader.Progress(18.0, 18.0), told.last())
        assertEquals(told.map { it.seconds }.sorted(), told.map { it.seconds })
        // The bars were on the screen from 6.05 to 9 and from 15 to 18 seconds.
        val ticks = bars()
        assertEquals((61 until 90) + (150 until 180), ticks.map { it.tick })
        assertEquals(Made.all[0].iv, ticks.first().iv)
        assertEquals(Made.all[1].iv, ticks.last().iv)
    }

    /** Another app is in front for a while: nothing is read meanwhile, and nothing is lost. */
    @Test
    fun itRestsWhileTheAppIsNotInFront() {
        var recording: RecordingReader? = null
        val reader = Read { if (it == 8) recording?.rest(true) }
        val film = Played(shown)
        recording = recording(reader, film).apply { ahead = 0 }
        var last = RecordingReader.Progress()
        recording.changed = { _, progress -> last = progress }
        val done = CompletableFuture<Result<Manifest>>()
        recording.read(file) { done.complete(it) }
        while (reader.order.size < 3) Thread.sleep(10)
        Thread.sleep(600)
        assertEquals(listOf(1, 4, 8), reader.order)
        assertTrue(last.seconds < 9)
        assertEquals("the decoder is left to the others", 0, film.playing)
        recording.rest(false)
        val saved = done.get(60, TimeUnit.SECONDS).getOrThrow()
        assertEquals(numbers, reader.order)
        everythingWasRead(saved)
    }

    @Test
    fun theUserCanEndItAndKeepWhatWasRead() {
        var recording: RecordingReader? = null
        val reader = Read { if (it == 10) recording?.stop(keeping = true) }
        recording = recording(reader).apply { ahead = 0 }
        val saved = read(recording).getOrThrow()
        assertEquals(listOf(1, 4, 8, 10), reader.order)
        assertEquals(listOf(Made.all[0].cp), saved.pokemon.map { it.cp })  // one picture alone is no Pokémon yet
        assertEquals("사용자가 중지", saved.measured.stopped)
        assertTrue(saved.seconds < 12)
    }

    @Test
    fun theUserCanGiveItUp() {
        var recording: RecordingReader? = null
        val reader = Read { if (it == 8) recording?.stop(keeping = false) }
        recording = recording(reader)
        assertTrue(refusal(read(recording)).dropped)
        assertFalse(working.exists())
        assertFalse(file.exists())
    }

    /** The app is ended in the middle. The next start goes on at the same place of the recording. */
    @Test
    fun aRecordingThatWasCutOffIsReadToTheEnd() {
        val left = cutOff()
        val reader = Read()
        val asked = CopyOnWriteArrayList<String>()
        val recording = RecordingReader.takeUp(left, { asked.add(it); Played(shown) }, reader, Jpeg)!!
        var first: RecordingReader.Progress? = null
        recording.changed = { _, progress -> first = first ?: progress }
        val saved = read(recording).getOrThrow()
        assertEquals(listOf("film"), asked)
        assertTrue("began at ${first?.seconds}", first!!.seconds >= 9)  // all before the tenth picture was read
        assertEquals(listOf(10, 13, 14, 16), reader.order)  // the screen of 14 is the one of 13, seen anew
        everythingWasRead(saved)
        assertEquals("영상이 끝남", saved.measured.stopped)
        assertNull(saved.measured.recording?.took)
        assertFalse(left.exists())
    }

    /** A recording that ends the app must not end it at every start. What was read before that place is kept. */
    @Test
    fun aRecordingThatEndsTheAppTwiceIsLeftOut() {
        val left = cutOff()
        val begun = File(left, "recording-begun")
        assertEquals("0\n", begun.readText())
        begun.writeText("0\n130\n130\n")
        assertNull(RecordingReader.takeUp(left, { Played(shown) }, Read(), Jpeg))
        assertFalse(RecordingReader.isIn(left))
        val done = CompletableFuture<Result<Manifest?>>()
        val queue = Executors.newSingleThreadExecutor()
        ScanWriter.takeUp(left, file, queue, Read(), { }) { done.complete(it) }
        val saved = done.get(60, TimeUnit.SECONDS).getOrThrow()!!
        queue.shutdown()
        assertEquals(listOf(Made.all[0].cp), saved.pokemon.map { it.cp })
        assertEquals(13.0, saved.seconds, 0.0)
    }

    /** The user has deleted the recording since the app was ended, say. What was read of it is all there is now. */
    @Test
    fun whatWasReadOfARecordingThatIsGoneIsKept() {
        val left = cutOff()
        val reader = Read()
        val recording = RecordingReader.takeUp(left, { throw IOException("no film") }, reader, Jpeg)!!
        val saved = read(recording).getOrThrow()
        assertTrue(recording.broken!!.message!!.startsWith("영상을 열 수 없습니다"))
        assertEquals(recording.broken!!.message, saved.measured.stopped)
        assertEquals(listOf(10, 13), reader.order)  // the pictures that still waited for their text
        assertEquals(listOf(Made.all[0].cp), saved.pokemon.map { it.cp })
        assertEquals(saved, ScanFile.manifest(file))
        assertFalse(left.exists())
    }

    /** One that is only in a cloud can take minutes to come. Nobody who does not want to waits for that. */
    @Test
    fun theUserNeedNotWaitForARecording() {
        for (keeping in listOf(true, false)) {
            val here = CountDownLatch(1)
            val late = CompletableFuture<Unit>()
            val slow = object : Film by Played(shown) {
                override fun close() {
                    late.complete(Unit)
                }
            }
            val recording = RecordingReader.takeUp(cutOff(), { here.await(); slow }, Read(), Jpeg)!!
            val known = CompletableFuture<Int>()
            recording.changed = { state, progress -> if (progress.all == 0.0) known.complete(state.pokemon.size) }
            val done = CompletableFuture<Result<Manifest>>()
            recording.read(file) { done.complete(it) }
            assertTrue(known.get(60, TimeUnit.SECONDS) > 0)  // so that the app can ask whether to keep them
            recording.stop(keeping)
            val result = done.get(60, TimeUnit.SECONDS)
            if (keeping) {
                assertEquals("사용자가 중지", result.getOrThrow().measured.stopped)
                assertEquals(listOf(Made.all[0].cp), result.getOrThrow().pokemon.map { it.cp })
            } else {
                assertTrue(refusal(result).dropped)
            }
            assertEquals(keeping, file.delete())
            here.countDown()
            late.get(60, TimeUnit.SECONDS)  // it is let go when it comes
            working.deleteRecursively()
        }
    }

    /** The phone's storage is full from the fourth picture on. */
    @Test
    fun aFullPhoneEndsTheReading() {
        var written = 0
        val recording = recording(Read(), pictures = { pixels, file ->
            written += 1
            if (written > 3) throw IOException("write failed: ENOSPC (No space left on device)")
            Jpeg.write(pixels, file)
        })
        val saved = read(recording).getOrThrow()
        assertTrue(recording.broken!!.message!!.startsWith("읽은 화면을 저장하지 못했습니다"))
        assertEquals(6, written)
        assertEquals(listOf(Made.all[0].cp), saved.pokemon.map { it.cp })
    }

    @Test
    fun otherFoldersHoldNoRecording() {
        val open = { _: String -> Played(shown) }
        assertNull(RecordingReader.takeUp(File(folder, "nothing"), open, Read(), Jpeg))
        // Ended before the scan began.
        working.mkdirs()
        File(working, "recording").writeText("film")
        assertNull(RecordingReader.takeUp(working, open, Read(), Jpeg))
        assertFalse(RecordingReader.isIn(working))
    }

    @Test
    fun whatCannotBeRead() {
        val wide = object : Film by Played(shown) {
            override val width = 1560
            override val height = 720
        }
        assertTrue(refusal(read(recording(Read(), wide))).message!!.startsWith("가로로 찍힌 영상"))
        val nothing = refusal(read(recording(Read()) { throw IOException("no film") }))
        assertTrue(nothing.message!!.startsWith("영상을 열 수 없습니다"))
        assertFalse(nothing.dropped)
        assertFalse(working.exists())
        assertFalse(file.exists())
    }

    /** The decoder gives up now and then, and goes on when asked again. After three times at one place it ends. */
    @Test
    fun aDecoderThatGivesUpIsAskedAgain() {
        val reader = Read()
        everythingWasRead(read(recording(reader, Played(shown, breaks = listOf(7.0, 13.0)))).getOrThrow())
        assertEquals(6, reader.order.toSet().intersect(numbers.toSet()).size)
        val broken = recording(Read(), Played(shown, breaks = listOf(7.0, 7.0, 7.0, 7.0, 7.0)))
        val saved = read(broken).getOrThrow()  // what was read until then
        assertTrue(broken.broken!!.message!!.startsWith("영상을 읽지 못했습니다: 해독기"))
        assertEquals(listOf(Made.all[0].cp), saved.pokemon.map { it.cp })
        assertTrue("read until ${saved.seconds}", saved.seconds > 6 && saved.seconds < 8)
        file.delete()
        val nothing = refusal(read(recording(Read(), Played(shown, breaks = List(5) { 0.0 }))))
        assertTrue(nothing.message!!.startsWith("영상을 읽지 못했습니다: 해독기"))
        assertFalse(file.exists())
    }

    @Test
    fun onlySoMuchOfALongOneIsRead() {
        assertEquals(600, ScanLimits.MAX_SECONDS)  // the computer takes no more either (boxscan/scan/phone.py)
        val made = Made.all[0]
        val film = Played(listOf(0.0 to Plain().also(made::detail), 58.5 to Plain().also(made::appraisal)), 75.0, 20.0)
        val nothing = object : ScreenReader {
            override val version = "empty"
            override fun read(picture: File, frame: Int) = TextFrame(frame, 720, 1560, emptyList())
        }
        val saved = read(recording(nothing, film).apply { longest = 60 }).getOrThrow()
        assertEquals(60.0, saved.seconds, 0.0)
        assertEquals("영상이 길어 앞의 1분만 읽음", saved.measured.stopped)
        assertEquals((585 until 600).toList(), bars().map { it.tick })
        ZipFile(file).use {
            assertNotNull(it.getEntry(ScanFile.picture(60)))
            assertNull(it.getEntry(ScanFile.picture(61)))
        }
    }

    /** The scan's folder as the next start finds it, of an app that ended while the tenth picture was read. */
    private fun cutOff(): File {
        val never = CountDownLatch(1)
        val reader = Read { if (it == 10) never.await() }
        recording(reader).apply { ahead = 1 }.read(file) { }
        while (!File(working, ScanFile.picture(13)).exists() || reader.order.lastOrNull() != 10) Thread.sleep(10)
        Thread.sleep(300)  // the decoder waits there
        val left = File(folder, "left")
        working.copyRecursively(left)  // the first one still holds its files
        return left
    }

    /** Gives the words of the made-up screens, and remembers the order in which it was asked. */
    private class Read(private val first: (Int) -> Unit = { }) : ScreenReader {
        val order = CopyOnWriteArrayList<Int>()
        private val drawn = Drawn()
        override val version = drawn.version

        override fun read(picture: File, frame: Int): TextFrame {
            order.add(frame)
            first(frame)
            return drawn.read(picture, frame)
        }
    }

    /** Each picture from its time on, sent again now and then as a phone does while something moves. */
    private class Played(
        shown: List<Pair<Double, Plain>>, override val length: Double = 18.0, every: Double = 0.37,
        breaks: List<Double> = emptyList(),
    ) : Film {
        override val width = Made.WIDTH
        override val height = Made.HEIGHT
        private val left = breaks.toMutableList()
        @Volatile var playing = 0

        private val all = shown.flatMapIndexed { index, (start, picture) ->
            val end = shown.getOrNull(index + 1)?.first ?: length
            generateSequence(start) { it + every }.takeWhile { it < end }.map { it to picture }.toList()
        }

        override fun play(from: Double): Film.Pictures {
            playing += 1
            // As a decoder does, which begins at a whole picture some time before.
            val pictures = all.filter { it.first >= max(0.0, from - 2) }.iterator()
            return object : Film.Pictures {
                override fun next(): Film.Shown? {
                    if (!pictures.hasNext()) return null
                    val (time, picture) = pictures.next()
                    if (left.isNotEmpty() && time >= left[0]) {
                        left.removeAt(0)
                        throw IllegalStateException("해독기")
                    }
                    return object : Film.Shown {
                        override val time = time
                        override val format = "drawn"
                        override fun pixels() = picture.pixels()
                        override fun close() = Unit
                    }
                }

                override fun close() {
                    playing -= 1
                }
            }
        }

        override fun close() = Unit
    }
}
