package app.boxscan.fixtures

import app.boxscan.core.Bars
import app.boxscan.core.TextLine
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

/**
 * Two made-up Pokémon and their screens, laid out like the game's. The core's tests draw them into memory, the app's
 * tests onto a bitmap for the phone's text engine, and tests/test_phone.py expects these values from the scan file
 * that either leaves. The iPhone app's tests draw the same (ios/ScanCore/Tests/ScanCoreTests/ScanTests.swift).
 */
class Made(
    val name: String,
    val cp: Int,
    val hp: Int,
    val fast: Pair<String, Int>,
    val charged: Pair<String, Int>,
    val iv: List<Int>,
    /** How many of its three mega level icons are full; null when the game shows none. */
    val mega: Int? = null,
) {
    /** In the order a user goes through them. */
    val screens: List<(Sheet) -> Unit> get() = listOf(::detail, ::moves, ::appraisal)

    fun detail(sheet: Sheet) {
        sheet.begin()
        sheet.head(this)
        if (mega != null) sheet.megaRow(mega, 1230)
        sheet.text("이 $name(을)를 잡은 날과 장소는 2024-03-02", 360.0, 1420, 24.0, centred = true)
    }

    fun moves(sheet: Sheet) {
        sheet.begin()
        sheet.text("체육관 배틀 & 레이드", 60.0, 500, 30.0)
        for ((y, move) in listOf(570 to fast, 730 to charged)) {
            sheet.text(move.first, 90.0, y, 32.0)
            sheet.text("${move.second}", 610.0, y, 32.0)
        }
    }

    fun appraisal(sheet: Sheet) {
        sheet.begin()
        sheet.head(this)
        sheet.bars(iv)
        sheet.text("이 $name(을)를 잡은 날과 장소는 2024-03-02", 360.0, 1420, 24.0, centred = true)
    }

    companion object {
        const val WIDTH = 720
        const val HEIGHT = 1560

        val all = listOf(
            Made("마기라스", 3818, 187, "물기" to 6, "스톤에지" to 100, listOf(15, 14, 13), mega = 2),
            Made("토게키스", 3104, 158, "애교부리기" to 20, "에어슬래시" to 90, listOf(1, 12, 0)),
        )
    }
}

/** A screen of Made.WIDTH × Made.HEIGHT pixels to draw on, counted from the top left. Colours are 0xRRGGBB. */
abstract class Sheet {
    /** A place whose colour is known. */
    data class Patch(val x: Int, val y: Int, val colour: Int)

    /** The words as an engine that makes no mistake would give them. */
    val lines = mutableListOf<TextLine>()
    val patches = mutableListOf<Patch>()

    abstract fun fill(colour: Int, left: Int, top: Int, right: Int, bottom: Int)

    protected abstract fun width(words: String, size: Double): Double

    /** The words with their left edge at `left` and their middle at the height `middle`. */
    protected abstract fun draw(words: String, left: Double, middle: Int, size: Double)

    fun begin() {
        lines.clear()
        patches.clear()
        fill(GROUND, 0, 0, Made.WIDTH, Made.HEIGHT)
        patches.add(Patch(20, 800, GROUND))
        text("9:41", 60.0, 40, 26.0)
    }

    fun text(words: String, x: Double, y: Int, size: Double, centred: Boolean = false) {
        val width = width(words, size)
        val left = if (centred) x - width / 2 else x
        draw(words, left, y, size)
        lines.add(TextLine(words, 1.0, listOf(left.toInt(), y - (size / 2).toInt(), width.toInt(), size.toInt())))
    }

    fun head(made: Made) {
        fill(PICTURE, 0, 160, Made.WIDTH, 580)
        patches.add(Patch(360, 300, PICTURE))
        text("CP${made.cp}", 360.0, 112, 46.0, centred = true)
        text(made.name, 360.0, 664, 44.0, centred = true)
        text("${made.hp} / ${made.hp} HP", 360.0, 738, 24.0, centred = true)
    }

    /** The row of round icons that boxscan/scan/megaicons.py reads, with the words of the game beside it. */
    fun megaRow(full: Int, y: Int) {
        for (icon in 0 until 3) {
            val middle = 122 + 50 * icon
            for (row in -19..19) {
                val half = sqrt(19.5 * 19.5 - row * row)
                val colour = if (icon < full) MEGA else NO_MEGA
                fill(colour, (middle - half).roundToInt(), y + row, (middle + half).roundToInt(), y + row + 1)
            }
            fill(0xEBEBEB, middle - 4, y - 8, middle + 4, y + 8)
        }
        text("메가진화로 포켓몬의 사탕, CP 증가", 262.0, y, 24.0)
    }

    /** The bars where boxscan/scan/ivbars.py looks for them: 332 dots a row, from 62 % of the height down. */
    fun bars(values: List<Int>) {
        val dot = Made.WIDTH / Bars.REFERENCE_WIDTH.toDouble()
        val top = Made.HEIGHT * Bars.SEARCH_TOP
        val segments = listOf(39 to 77, 78 to 116, 117 to 155)
        for ((index, value) in values.withIndex()) {
            val y = top + (100 + 30 * index) * dot
            text(listOf("공격", "방어", "HP")[index], 86.0, y.toInt() - 26, 22.0)
            for ((number, segment) in segments.withIndex()) {
                val filled = min(5, max(0, value - number * 5))
                val middle = segment.first + filled / 5.0 * (segment.second - segment.first)
                piece(segment.first.toDouble(), middle, if (value == 15) BEST else FILL, y, dot)
                piece(middle, segment.second.toDouble(), TRACK, y, dot)
            }
        }
    }

    private fun piece(from: Double, to: Double, colour: Int, y: Double, dot: Double) {
        if (to <= from) return
        fill(
            colour, (from * dot).roundToInt(), (y - 3 * dot).roundToInt(), (to * dot).roundToInt(),
            (y + 3 * dot).roundToInt(),
        )
        if (to - from > 6) patches.add(Patch(((from + to) / 2 * dot).toInt(), y.toInt(), colour))
    }

    companion object {
        const val GROUND = 0xFCFCFC
        const val PICTURE = 0x78B878
        const val INK = 0x406166
        const val FILL = 0xE59842
        const val BEST = 0xCF6676
        const val TRACK = 0xDADADA
        const val MEGA = 0xDA3071
        const val NO_MEGA = 0xCED2CF
    }
}
