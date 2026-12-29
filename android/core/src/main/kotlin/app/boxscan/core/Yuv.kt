package app.boxscan.core

import java.nio.ByteBuffer
import kotlin.math.max
import kotlin.math.min

/**
 * A picture as a phone's decoder gives it: a value of brightness for every pixel, and one of each of the two colours for
 * every two by two of them.
 */
class Yuv(
    private val brightness: Plane,
    private val blue: Plane,
    private val red: Plane,
    /** The part of the planes that is seen. */
    private val left: Int,
    private val top: Int,
    private val width: Int,
    private val height: Int,
) {
    /** A value every `step` bytes, a line of them every `row` bytes. */
    class Plane(val bytes: ByteBuffer, val row: Int, val step: Int)

    /**
     * How the values stand for red, green and blue: by the older rule for television (`hd` false) or by the one for HD,
     * and between 16 and 235 or over the whole range (`full`).
     */
    class Colours(hd: Boolean, full: Boolean) {
        internal val black = if (full) 0 else 16
        internal val light = if (full) 256 else 298  // of 256, like the others
        private val more = if (full) 224 else 255
        internal val redOfRed = (if (hd) 459 else 409) * more / 255
        internal val greenOfBlue = (if (hd) 55 else 100) * more / 255
        internal val greenOfRed = (if (hd) 136 else 208) * more / 255
        internal val blueOfBlue = (if (hd) 541 else 516) * more / 255
    }

    /**
     * The picture `toWidth` wide with its height in proportion, after it was turned to the right by `turn` degrees (0,
     * 90, 180, 270). Between two pixels their middle is taken, so nothing is lost down to half the size.
     */
    fun pixels(toWidth: Int, turn: Int = 0, colours: Colours = Colours(hd = true, full = false)): Pixels {
        val lying = turn == 90 || turn == 270
        val across = if (lying) max(1, Math.round(width.toDouble() * toWidth / height).toInt()) else toWidth
        val down = if (lying) toWidth else max(1, Math.round(height.toDouble() * toWidth / width).toInt())
        val columns = Places(width, across)
        val rows = Places(height, down)
        var upper = Line(brightness, width, left)
        var lower = Line(brightness, width, left)
        val blues = Line(blue, (width + 1) / 2, left / 2)
        val reds = Line(red, (width + 1) / 2, left / 2)
        val bytes = ByteArray(across * down * 4)
        for (y in 0 until down) {
            val first = rows.first[y]
            if (lower.read == top + first) upper = lower.also { lower = upper }
            upper.read(top + first)
            lower.read(top + min(first + 1, height - 1))
            blues.read((top + rows.nearest[y]) / 2)
            reds.read((top + rows.nearest[y]) / 2)
            val under = rows.second[y]
            for (x in 0 until across) {
                val near = columns.first[x]
                val far = min(near + 1, width - 1)
                val right = columns.second[x]
                val above = upper[near] * (256 - right) + upper[far] * right
                val below = lower[near] * (256 - right) + lower[far] * right
                val light = ((above * (256 - under) + below * under shr 16) - colours.black) * colours.light
                val towardsBlue = blues[columns.nearest[x] / 2] - 128
                val towardsRed = reds[columns.nearest[x] / 2] - 128
                // Where the pixel is after the turn.
                val at = 4 * when (turn) {
                    90 -> x * down + down - 1 - y
                    180 -> (down - 1 - y) * across + across - 1 - x
                    270 -> (across - 1 - x) * down + y
                    else -> y * across + x
                }
                bytes[at] = level(light + colours.redOfRed * towardsRed)
                bytes[at + 1] = level(light - colours.greenOfBlue * towardsBlue - colours.greenOfRed * towardsRed)
                bytes[at + 2] = level(light + colours.blueOfBlue * towardsBlue)
                bytes[at + 3] = -1
            }
        }
        return if (lying) Pixels(down, across, bytes) else Pixels(across, down, bytes)
    }

    private fun level(value: Int): Byte = min(255, max(0, value + 128 shr 8)).toByte()

    /** For each new pixel along one side: the old one before it, how much of the next one it has (of 256), the nearest. */
    private class Places(old: Int, new: Int) {
        val first = IntArray(new)
        val second = IntArray(new)
        val nearest = IntArray(new)

        init {
            val step = old.toDouble() / new
            for (index in 0 until new) {
                val middle = min(old - 1.0, max(0.0, (index + 0.5) * step - 0.5))
                first[index] = middle.toInt()
                second[index] = ((middle - middle.toInt()) * 256).toInt()
                nearest[index] = min(old - 1, ((index + 0.5) * step).toInt())
            }
        }
    }

    /** One line of a plane, copied out of it: asking the plane for every value alone takes many times as long. */
    private class Line(private val plane: Plane, private val count: Int, private val from: Int) {
        private val values = ByteArray((count - 1) * plane.step + 1)
        private val source = plane.bytes.duplicate()
        private val start = plane.bytes.position()
        var read = -1
            private set

        fun read(line: Int) {
            if (line == read) return
            read = line
            source.position(start + line * plane.row + from * plane.step)
            source.get(values)
        }

        operator fun get(index: Int): Int = values[min(index, count - 1) * plane.step].toInt() and 255
    }
}
