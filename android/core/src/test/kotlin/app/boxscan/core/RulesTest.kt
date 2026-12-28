package app.boxscan.core

import app.boxscan.fixtures.Cases
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.File

/**
 * The rules answer the made-up cases of phone/cases.json as Python does (harness/phone_cases.py wrote the answers).
 * The iPhone app's copy of the rules answers the same file (ios/ScanCore).
 */
class RulesTest {
    private val cases = Cases(File(System.getProperty("boxscan.cases")).readText())

    @Test
    fun screens() {
        assertTrue(cases.items("screens").size > 100)
        assertEquals(emptyList<String>(), cases.wrongScreens())
    }

    @Test
    fun scans() {
        val scans = cases.items("scans")
        assertTrue(scans.isNotEmpty())
        for ((index, item) in scans.withIndex()) {
            val groups = item.getValue("answer").jsonObject.getValue("groups").jsonArray.map { it.jsonPrimitive.int }
            assertEquals("scan $index", groups, Grouping.groups(cases.frames(item)).map { it[0].frame })
        }
        assertEquals(emptyList<String>(), cases.wrongScans())
    }

    @Test
    fun bars() {
        val images = cases.items("bars")
        assertTrue(images.isNotEmpty())
        for ((index, item) in images.withIndex()) {
            val bytes = ByteArrayOutputStream()
            for (rows in item.getValue("rows").jsonArray.map { it.jsonArray }) {
                val row = ByteArrayOutputStream()
                for (run in rows.drop(1).map { it.jsonArray }) {
                    val colour = run[1].jsonPrimitive.content.toInt(16)
                    repeat(run[0].jsonPrimitive.int) {
                        row.write(colour shr 16 and 255)
                        row.write(colour shr 8 and 255)
                        row.write(colour and 255)
                        row.write(255)
                    }
                }
                repeat(rows[0].jsonPrimitive.int) { bytes.write(row.toByteArray()) }
            }
            val height = bytes.size() / 4 / Bars.REFERENCE_WIDTH
            val found = if (height == 0) null else {
                val picture = bytes.toByteArray().copyOf(Bars.REFERENCE_WIDTH * height * 4)
                Bars.read(Pixels(Bars.REFERENCE_WIDTH, height, picture))
            }
            val answer = item["answer"]?.takeIf { it !is JsonNull }?.jsonArray
                ?.map { bar -> bar.jsonArray.map { it.jsonPrimitive.int } }
            assertEquals("image $index", answer, found?.map { listOf(it.iv, it.fillEnd) })
        }
    }

    @Test
    fun appraisals() {
        val all = cases.items("readings")
        assertTrue(all.isNotEmpty())
        for ((index, item) in all.withIndex()) {
            val readings = item.getValue("readings").jsonArray.map { it.jsonArray }.map { row ->
                val iv = row[1].jsonArray.map { it.jsonPrimitive.int }
                BarReading(row[0].jsonPrimitive.int, iv, listOf(0.0, 0.0, 0.0))
            }
            val found = Appraisal.group(readings, item.getValue("fps").jsonPrimitive.double)
            val answer = item.getValue("answer").jsonArray.map { cases.window(it.jsonArray) }
            assertEquals("readings $index", answer.size, found.size)
            for ((window, expected) in found.zip(answer)) {
                assertEquals("readings $index", expected.start, window.start, 0.001)
                assertEquals("readings $index", expected.end, window.end, 0.001)
                assertEquals("readings $index", expected.iv, window.iv)
            }
        }
    }

    @Test
    fun alike() {
        fun check(kind: String, measure: (String, String) -> Double) {
            val all = cases.items(kind)
            assertTrue(all.isNotEmpty())
            for (item in all) {
                val (first, second) = item.getValue("names").jsonArray.map { it.jsonPrimitive.content }
                val answer = item.getValue("answer").jsonPrimitive.double
                assertEquals("$kind: $first, $second", answer, measure(first, second), 0.00001)
            }
        }
        check("alike", ::similarity)
        check("letters") { first, second -> similarity(letters(first), letters(second)) }
        assertTrue(sameName("테오키스", "테호키스"))
        assertFalse(sameName("이상해풀", "이상해꽃"))
    }
}

class SignalsTest {
    private fun pokemon(number: Int, cp: Int?, read: Set<Checklist.Screen>): Checklist {
        val frame = ScreenReading(number * 10, cp = cp, maxHP = 100, species = "하나몬$number")
        return Checklist.all(listOf(frame), emptyList())[0].copy(number = number, read = read)
    }

    @Test
    fun oneSoundPerUpdateTheMostImportantFirst() {
        val signals = Signals()
        fun sound(vararg all: Checklist) = signals.next(ScanProgress.of(all.toList())!!).sound
        val detail = setOf(Checklist.Screen.Detail)
        val both = setOf(Checklist.Screen.Detail, Checklist.Screen.Appraisal)
        assertNull(sound(pokemon(1, null, emptySet())))
        assertEquals(Signals.Sound.Tick, sound(pokemon(1, 10, detail)))
        assertNull(sound(pokemon(1, 10, detail)))
        assertEquals(Signals.Sound.Chime, sound(pokemon(1, 10, both)))
        assertNull(sound(pokemon(1, 10, both)))
        val done = pokemon(1, 10, both)
        val half = pokemon(2, 20, detail)
        assertEquals(Signals.Sound.Tick, sound(done, half))
        // Moved on before the second was complete: said once, not before the third's CP is read.
        assertNull(sound(half, pokemon(3, null, emptySet())))
        assertEquals(Signals.Sound.Missed, sound(half, pokemon(3, 30, detail)))
        assertNull(sound(half, pokemon(3, 30, detail)))
        // Back to the one that was missed: the third is now the one before it, on purpose.
        val back = pokemon(4, 20, detail).copy(species = half.species)
        assertEquals(Signals.Sound.Tick, sound(pokemon(3, 30, detail), back))
    }

    /** On a slow phone the newest picture is read first, and what lies before it later. */
    @Test
    fun picturesReadLaterMakeNoSoundTwiceAndNoFalseWarning() {
        val signals = Signals()
        fun next(vararg all: Checklist) = signals.next(ScanProgress.of(all.toList())!!)
        val detail = setOf(Checklist.Screen.Detail)
        val both = setOf(Checklist.Screen.Detail, Checklist.Screen.Appraisal)
        // Pictures of the first one are still waiting when the second is on the screen: nothing is said about it.
        val waiting = pokemon(1, 10, detail).copy(unread = true)
        assertEquals(Signals.Signal(Signals.Sound.Chime, null), next(waiting, pokemon(2, 20, both)))
        // One more turns up between the two, so the second is the third now, and an earlier picture of it is read.
        val later = pokemon(2, 20, both).copy(number = 3, start = 17.0)
        assertEquals(Signals.Signal(null, null), next(waiting, pokemon(2, 15, both).copy(start = 14.0), later))
        // All are read, and the one before still lacks a screen: now it is said, once.
        val between = pokemon(2, 15, detail).copy(start = 14.0)
        assertEquals(Signals.Signal(Signals.Sound.Missed, between), next(waiting, between, later))
        val earlier = between.copy(start = 13.0)
        assertEquals(Signals.Signal(null, earlier), next(waiting, earlier, later))
    }

    @Test
    fun lateIsMeasuredByTheUsersPace() {
        fun said(stay: Double, vararg newer: Int): List<Boolean> {
            var late = false
            return newer.map { count -> ScanState.late(List(count) { 100 + it }, stay, late).also { late = it } }
        }
        assertEquals(listOf(false, false, false, true, true, true, false, false, true, false),
            said(8.0, 0, 1, 3, 4, 3, 2, 1, 3, 4, 0))
        assertEquals(listOf(false, false, true, true, false), said(16.0, 4, 7, 8, 4, 3))  // slower: more may wait
        assertFalse(ScanState.late(listOf(90), 8.0, false))  // the screen stood still for long, then it changed
        assertTrue(ScanState.late(listOf(90, 93), 8.0, false))
        // The first one was swiped past in two seconds. A phone that keeps up always has one picture that is just taken.
        assertEquals(listOf(false, false, false, true, true, false, false), said(2.0, 1, 0, 1, 2, 1, 0, 1))
        assertFalse(ScanState.late(emptyList(), 0.0, true))

        fun shown(vararg starts: Int) = starts.mapIndexed { index, start ->
            pokemon(index + 1, 10, emptySet()).copy(start = start.toDouble())
        }
        assertEquals(8.0, ScanState.stay(emptyList()), 0.0)
        assertEquals(8.0, ScanState.stay(shown(5)), 0.0)
        assertEquals(12.0, ScanState.stay(shown(5, 17)), 0.0)
        assertEquals(6.0, ScanState.stay(shown(0, 100, 105, 111, 171, 176, 182)), 0.0)  // one long look changes little
    }

    @Test
    fun aNewPokemonIsShownAtOnceAndCountsWithItsSecondScreen() {
        var frame = 0
        fun screen(cp: Int?, name: String?) = ScreenReading(++frame, cp = cp, maxHP = cp?.div(10), species = name)
        fun blank() = ScreenReading(++frame)
        val one = List(3) { screen(500, "하나몬") }
        fun check(frames: List<ScreenReading>, names: List<String>, newcomer: String?) {
            assertEquals(names, Checklist.all(frames, emptyList()).map { it.name })
            assertEquals(newcomer, Checklist.newcomer(frames, names.size + 1)?.name)
        }
        check(emptyList(), emptyList(), null)
        check(one.take(1), listOf("하나몬"), null)
        check(one, listOf("하나몬"), null)
        val two = one + screen(700, "두몬")
        check(two, listOf("하나몬"), "두몬")
        val newcomer = Checklist.newcomer(two, 2)!!
        assertEquals(setOf(Checklist.Screen.Detail), newcomer.read)
        assertFalse(newcomer.complete)
        check(two + blank(), listOf("하나몬"), "두몬")  // says nothing: still open
        check(two + blank() + screen(700, "두몬"), listOf("하나몬", "두몬"), null)
        check(two + screen(500, "하나몬"), listOf("하나몬"), null)  // it was only misread
        check(two + screen(900, "세몬"), listOf("하나몬", "두몬"), "세몬")
    }

    @Test
    fun aPokemonWithPicturesStillWaitingIsMarked() {
        fun screen(frame: Int, cp: Int, name: String) = ScreenReading(frame, cp = cp, maxHP = cp / 10, species = name)
        val frames = listOf(
            screen(3, 500, "하나몬"), screen(4, 500, "하나몬"), screen(9, 700, "두몬"), screen(10, 700, "두몬"),
            screen(20, 900, "세몬"), screen(21, 900, "세몬"),
        )
        fun marks(vararg unread: Int) = Checklist.all(frames, emptyList(), unread.toList()).map { it.unread }
        assertEquals(listOf(false, false, false), marks())
        assertEquals(listOf(true, false, false), marks(1))
        assertEquals(listOf(true, true, false), marks(6))  // before the second one or after the first: not known yet
        assertEquals(listOf(false, true, true), marks(12))
        assertEquals(listOf(false, false, true), marks(22))
    }
}

class LinesTest {
    private fun word(text: String, x: Int, y: Int, width: Int) = Word(text, 0.9, listOf(x, y, width, 32))

    @Test
    fun aRowIsCutWhereItsWordsAreFarApart() {
        val found = Lines.from(
            listOf(
                listOf(word("스톤에지", 90, 724, 120), word("100", 610, 724, 60)),
                listOf(word("이", 60, 1408, 20), word("마기라스(을)를", 90, 1408, 150), word("잡은", 250, 1408, 50)),
                listOf(word("CP3818", 284, 89, 152)),
            ),
        )
        assertEquals(listOf("CP3818", "스톤에지", "100", "이 마기라스(을)를 잡은"), found.map { it.text })
        assertEquals(listOf(60, 1408, 240, 32), found[3].box)
        // As the rules read it: the name at the left with its power at the right.
        val moves = Fields.moves(found + TextLine("체육관 배틀 & 레이드", 1.0, listOf(60, 485, 300, 30)), 720.0)
        assertEquals(listOf(ScreenReading.Move("스톤에지", ScreenReading.Role.Charged)), moves.powered)
        assertEquals(emptyList<ScreenReading.Move>(), moves.names)
    }

    /** The CP leaves the picture first when the user scrolls; only before that a missing one says something. */
    @Test
    fun aScrolledScreenIsToldApart() {
        fun shown(y: Int, width: Int = 720) = Fields.headShown(
            TextFrame(1, width, width * 2, listOf(TextLine("CP500", 1.0, listOf(9, 9, 9, 9)),
                TextLine("90 / 90 HP", 1.0, listOf(300, y, 120, 24)))),
        )
        assertTrue(shown(726))
        assertTrue(shown(335, width = 332))
        assertFalse(shown(500))
        assertFalse(shown(90))
        assertFalse(Fields.headShown(TextFrame(1, 720, 1560, emptyList())))
    }

    @Test
    fun nothingThatTheComputerRefuses() {
        val odd = listOf(
            Word("가", Double.NaN, listOf(0, 0, 10, 10)), Word(" ", 1.0, listOf(1, 2, 3, 4)),
            Word("나", 7.0, listOf(12, 0, 10, 10)), Word("다", 1.0, listOf(1, 2, 3)),
        )
        assertEquals(listOf(TextLine("가 나", 0.0, listOf(0, 0, 22, 10))), Lines.from(listOf(odd)))
        val many = Lines.from(List(500) { listOf(Word("가".repeat(600), 1.0, listOf(0, it, 10, 10))) })
        assertEquals(400, many.size)
        assertEquals(500, many[0].text.length)
    }
}
