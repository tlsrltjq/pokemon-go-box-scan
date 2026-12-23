package app.boxscan.core

import kotlinx.serialization.Serializable
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** The three bars of an appraisal on one frame, a line of bars.jsonl. */
@Serializable
data class BarReading(
    val tick: Int,  // tenths of a second from the start of the scan
    val iv: List<Int>,  // attack, defense, stamina
    val distance: List<Double>,  // how far each bar's end is from the place of that value, in pixels
)

/**
 * Reads the appraisal's IV bars, the same way and with the same numbers as boxscan/scan/ivbars.py. The computer
 * groups the readings again, so only the bars themselves have to agree (RulesTest, phone/cases.json).
 */
object Bars {
    const val REFERENCE_WIDTH = 332
    const val SEARCH_TOP = 0.62  // the part of the screen's height that holds the bars
    const val SEARCH_BOTTOM = 0.92
    private val barLeft = 34 until 44
    private val barRight = 150 until 161
    private val probes = intArrayOf(60, 96, 136)  // one place inside each of the three segments

    data class Bar(val iv: Int, val distance: Double, val fillEnd: Int)

    /** The three bars, or null when no appraisal is on this image (the bar part of a screen, REFERENCE_WIDTH wide). */
    fun read(image: Pixels): List<Bar>? {
        if (image.width != REFERENCE_WIDTH || image.height <= 0) return null
        val bands = mutableListOf<MutableList<Pair<Int, IntRange>>>()
        for (y in 0 until image.height) {
            if (!probes.all { coloured(image.colour(it, y)) }) continue
            val span = barSpan(image, y) ?: continue
            val last = bands.lastOrNull()?.last()?.first
            if (last != null && y - last <= 1) bands.last().add(y to span) else bands.add(mutableListOf(y to span))
        }
        val whole = bands.filter { it.size >= 2 }
        if (whole.size != 3) return null
        return whole.map { band ->
            val (row, span) = band[band.size / 2]
            readRow(image, row, span)
        }
    }

    private fun high(colour: Int) = max(colour shr 16 and 255, max(colour shr 8 and 255, colour and 255))
    private fun low(colour: Int) = min(colour shr 16 and 255, min(colour shr 8 and 255, colour and 255))
    private fun light(colour: Int) = (colour shr 16 and 255) + (colour shr 8 and 255) + (colour and 255)

    private fun isFill(colour: Int): Boolean {
        val high = high(colour)
        return high - low(colour) > 70 && high > 150
    }

    private fun isTrack(colour: Int): Boolean {
        val low = low(colour)
        return high(colour) - low < 20 && low in 195..232
    }

    private fun coloured(colour: Int) = isFill(colour) || isTrack(colour)

    private fun barSpan(image: Pixels, y: Int): IntRange? {
        val runs = mutableListOf<IntRange>()
        var start = -1
        for (x in 0..image.width) {
            val dark = x < image.width && low(image.colour(x, y)) < 236
            if (dark && start < 0) {
                start = x
            } else if (!dark && start >= 0) {
                var from = start
                // Dividers on the empty track can be nearly white; bridge gaps of up to 2 px.
                val last = runs.lastOrNull()
                if (last != null && from - (last.last + 1) <= 2) from = runs.removeAt(runs.size - 1).first
                runs.add(from until x)
                start = -1
            }
        }
        // The trainer figure and screen edges form other runs; keep the one in the bar's place.
        val spans = runs.filter { it.first in barLeft && it.last + 1 in barRight }
        if (spans.size != 1) return null
        val span = spans[0]
        return if (span.count { coloured(image.colour(it, y)) } >= 0.8 * span.count()) span else null
    }

    private fun readRow(image: Pixels, y: Int, span: IntRange): Bar {
        val left = span.first
        val right = span.last + 1
        val third = (right - left) / 3.0

        fun divider(near: Double): Int {
            var best = near.toInt() - 4
            var brightest = -1
            for (x in (near.toInt() - 4) until (near.toInt() + 5)) {
                val light = light(image.colour(x, y))
                if (light > brightest) {
                    best = x
                    brightest = light
                }
            }
            return best
        }

        val first = divider(left + third)
        val second = divider(left + 2 * third)
        val segments = listOf(left to first, first + 1 to second, second + 1 to right)
        val fillEnd = span.lastOrNull { isFill(image.colour(it, y)) }?.plus(1) ?: left
        val places = DoubleArray(16)
        places[0] = left.toDouble()
        for (value in 1..15) {
            val (start, end) = segments[(value - 1) / 5]
            places[value] = start + ((value - 1) % 5 + 1) / 5.0 * (end - start)
        }
        var iv = 0
        for (value in 1..15) {
            if (abs(places[value] - fillEnd) < abs(places[iv] - fillEnd)) iv = value
        }
        return Bar(iv, Math.round(abs(places[iv] - fillEnd) * 10) / 10.0, fillEnd)
    }
}

/** One stretch of an open appraisal with its settled values (boxscan/scan/ivbars.py group_windows). */
data class Appraisal(val start: Double, val end: Double, val iv: List<Int>?) {
    companion object {
        private const val MIN_STABLE_SECONDS = 0.5
        private const val MAX_GAP_SECONDS = 0.5

        fun group(
            readings: List<BarReading>,
            ticksPerSecond: Double = ScanLimits.TICKS_PER_SECOND.toDouble(),
        ): List<Appraisal> {
            val windows = mutableListOf<MutableList<BarReading>>()
            for (reading in readings) {
                val last = windows.lastOrNull()?.last()
                if (last != null && (reading.tick - last.tick) / ticksPerSecond <= MAX_GAP_SECONDS) {
                    windows.last().add(reading)
                } else {
                    windows.add(mutableListOf(reading))
                }
            }
            return windows.flatMap { split(it, ticksPerSecond) }.map { settle(it, ticksPerSecond) }
        }

        /**
         * Swiping to the next Pokémon with the appraisal open changes the bars without closing them: every value
         * that stays long enough is its own stretch.
         */
        private fun split(window: List<BarReading>, ticks: Double): List<List<BarReading>> {
            val runs = mutableListOf<IntRange>()
            var start = 0
            for (i in 1..window.size) {
                if (i == window.size || window[i].iv != window[i - 1].iv || window[i].tick - window[i - 1].tick != 1) {
                    runs.add(start until i)
                    start = i
                }
            }
            val stable = runs.filter { it.count() >= MIN_STABLE_SECONDS * ticks }
            val cuts = stable.zipWithNext().filter { (a, b) -> window[a.first].iv != window[b.first].iv }
                .map { it.first.last + 1 }
            return (listOf(0) + cuts).zip(cuts + window.size).map { (from, to) -> window.subList(from, to) }
        }

        private fun settle(window: List<BarReading>, ticks: Double): Appraisal {
            var bestStart = 0
            var bestCount = 0
            var start = 0
            for (i in window.indices) {
                if (i > start && (window[i].tick - window[i - 1].tick != 1 || window[i].iv != window[i - 1].iv)) {
                    start = i
                }
                if (i + 1 - start > bestCount) {
                    bestStart = start
                    bestCount = i + 1 - start
                }
            }
            val settled = bestCount / ticks >= MIN_STABLE_SECONDS
            return Appraisal(
                window[0].tick / ticks, (window.last().tick + 1) / ticks, if (settled) window[bestStart].iv else null,
            )
        }
    }
}

/** The same sampling as the Mac's live capture (boxscan/scan/live.py). */
object ScanLimits {
    const val TICKS_PER_SECOND = 10
    const val MAX_SECONDS = 600
    const val FRAME_WIDTH = 720
}
