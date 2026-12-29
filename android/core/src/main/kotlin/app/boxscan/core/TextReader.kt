package app.boxscan.core

import kotlinx.serialization.Serializable
import java.io.File
import kotlin.math.max
import kotlin.math.min

/** The lines on one saved screen, a line of ocr.jsonl. */
@Serializable
data class TextFrame(val frame: Int, val width: Int, val height: Int, val lines: List<TextLine>)

/** What reads the text of a saved screen: the phone's own engine in the app, a stand-in in the tests. */
interface ScreenReader {
    /** Goes into the scan file, so that the computer can tell which engine read it: "mlkit-ko/16.0.1". */
    val version: String

    fun read(picture: File, frame: Int): TextFrame
}

/** Saves a screen as a JPEG picture, which only the phone (or a test's computer) knows how to do. */
fun interface PictureWriter {
    fun write(pixels: Pixels, file: File)
}

/** A word as an engine that reads word by word gives it; the box is x, y, width, height. */
data class Word(val text: String, val confidence: Double, val box: List<Int>)

/**
 * Lines as the reading rules expect them. The rules were written for Apple Vision, which ends a line where the words
 * are far apart: a move's name at the left and its power at the right are two lines. ML Kit can keep such a row in
 * one line, so each of its lines is cut where the gap between two words is wider than the letters are high.
 */
object Lines {
    /** Words of a sentence are less than half a letter apart; the columns of the game's screens several letters. */
    private const val GAP = 1.5

    /** What goes into a scan file at most (boxscan/scan/phone.py refuses a file with more). */
    private const val MAX_LINES = 400
    private const val MAX_LETTERS = 500

    fun from(engineLines: List<List<Word>>): List<TextLine> {
        val lines = mutableListOf<TextLine>()
        for (words in engineLines) {
            var part = mutableListOf<Word>()
            for (word in words.filter { it.text.isNotBlank() && it.box.size == 4 }) {
                val last = part.lastOrNull()
                if (last != null && word.box[0] - (last.box[0] + last.box[2]) > GAP * max(last.box[3], word.box[3])) {
                    lines.add(line(part))
                    part = mutableListOf()
                }
                part.add(word)
            }
            if (part.isNotEmpty()) lines.add(line(part))
        }
        return lines.sortedBy { it.box[1] }.take(MAX_LINES)
    }

    private fun line(words: List<Word>): TextLine {
        val left = words.minOf { it.box[0] }
        val top = words.minOf { it.box[1] }
        val right = words.maxOf { it.box[0] + it.box[2] }
        val bottom = words.maxOf { it.box[1] + it.box[3] }
        val confidence = words.minOf { if (it.confidence.isNaN()) 0.0 else min(1.0, max(0.0, it.confidence)) }
        return TextLine(
            words.joinToString(" ") { it.text.trim() }.take(MAX_LETTERS), confidence,
            listOf(left, top, right - left, bottom - top),
        )
    }
}

/** What went wrong: a full phone in words, as its user can mend that, else with the name that a search needs. */
val Throwable.described: String
    get() = if ("No space left" in message.orEmpty()) "저장 공간이 모자랍니다"
    else "${message ?: "까닭 없음"} (${javaClass.simpleName})"

/** For what may fail without anyone having to know: closing, tidying up. */
inline fun quietly(work: () -> Unit) {
    try {
        work()
    } catch (_: Exception) {
    }
}
