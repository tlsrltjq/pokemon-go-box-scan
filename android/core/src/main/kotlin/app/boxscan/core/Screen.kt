package app.boxscan.core

import java.nio.ByteBuffer
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

/** An image in memory: RGBA, 4 bytes a pixel, rows from the top without padding. */
class Pixels(val width: Int, val height: Int, val bytes: ByteArray) {
    init {
        require(width > 0 && height > 0 && bytes.size == width * height * 4)
    }

    /** Red, green and blue of a pixel as 0xRRGGBB. */
    fun colour(x: Int, y: Int): Int {
        val at = (y * width + x) * 4
        return (bytes[at].toInt() and 255 shl 16) or (bytes[at + 1].toInt() and 255 shl 8) or
            (bytes[at + 2].toInt() and 255)
    }

    /**
     * Some rows of the image, scaled to a width with their height in proportion. Every new pixel is the average of
     * the part of the image that it covers, so a thin line between two bars stays a line of its own.
     */
    fun scaled(rows: IntRange, toWidth: Int): Pixels {
        val count = rows.last - rows.first + 1
        val newHeight = max(1, Math.round(count.toDouble() * toWidth / width).toInt())
        val across = Spans(width, toWidth)
        val down = Spans(count, newHeight)
        val narrow = FloatArray(count * toWidth * 3)  // the rows at their new width
        for (y in 0 until count) {
            val row = (rows.first + y) * width * 4
            for (x in 0 until toWidth) {
                val weights = across.weights[x]
                var at = row + across.first[x] * 4
                var red = 0f
                var green = 0f
                var blue = 0f
                for (weight in weights) {
                    red += weight * (bytes[at].toInt() and 255)
                    green += weight * (bytes[at + 1].toInt() and 255)
                    blue += weight * (bytes[at + 2].toInt() and 255)
                    at += 4
                }
                val to = (y * toWidth + x) * 3
                narrow[to] = red
                narrow[to + 1] = green
                narrow[to + 2] = blue
            }
        }
        val scaled = ByteArray(toWidth * newHeight * 4)
        for (y in 0 until newHeight) {
            val weights = down.weights[y]
            val first = down.first[y]
            for (x in 0 until toWidth) {
                var red = 0f
                var green = 0f
                var blue = 0f
                for (k in weights.indices) {
                    val at = ((first + k) * toWidth + x) * 3
                    red += weights[k] * narrow[at]
                    green += weights[k] * narrow[at + 1]
                    blue += weights[k] * narrow[at + 2]
                }
                val to = (y * toWidth + x) * 4
                scaled[to] = level(red)
                scaled[to + 1] = level(green)
                scaled[to + 2] = level(blue)
                scaled[to + 3] = -1
            }
        }
        return Pixels(toWidth, newHeight, scaled)
    }

    /** For each new pixel along one side: the first old pixel under it and how much of each one it covers. */
    private class Spans(old: Int, new: Int) {
        val first = IntArray(new)
        val weights: Array<FloatArray>

        init {
            val step = old.toDouble() / new
            weights = Array(new) { index ->
                val from = index * step
                val to = min((index + 1) * step, old.toDouble())
                val start = min(from.toInt(), old - 1)
                val end = max(start, min(old - 1, ceil(to).toInt() - 1))
                first[index] = start
                val covered = FloatArray(end - start + 1) { k ->
                    max(0.0, min(to, start + k + 1.0) - max(from, (start + k).toDouble())).toFloat()
                }
                val sum = covered.sum()
                if (sum > 0) for (k in covered.indices) covered[k] /= sum else covered[0] = 1f
                covered
            }
        }
    }

    companion object {
        /** A white image. */
        fun blank(width: Int, height: Int) = Pixels(width, height, ByteArray(width * height * 4).also { it.fill(-1) })

        /**
         * A frame as a phone's capture gives it: red, green, blue and alpha, with rows that may be longer than the
         * picture is wide. Null when the buffer does not hold such a picture.
         */
        fun copy(buffer: ByteBuffer, width: Int, height: Int, rowBytes: Int): Pixels? {
            if (width <= 0 || height <= 0 || rowBytes < width * 4) return null
            val source = buffer.duplicate()
            if (source.remaining() < (height - 1) * rowBytes + width * 4) return null
            val bytes = ByteArray(width * height * 4)
            val start = source.position()
            if (rowBytes == width * 4) {
                source.get(bytes)
            } else {
                for (y in 0 until height) {
                    source.position(start + y * rowBytes)
                    source.get(bytes, y * width * 4, width * 4)
                }
            }
            return Pixels(width, height, bytes)
        }

        private fun level(value: Float): Byte = min(255, max(0, (value + 0.5f).toInt())).toByte()
    }
}

/** A captured screen, ScanLimits.FRAME_WIDTH wide. */
class Screen(pixels: Pixels) {
    val pixels: Pixels =
        if (pixels.width == ScanLimits.FRAME_WIDTH) pixels
        else pixels.scaled(0 until pixels.height, ScanLimits.FRAME_WIDTH)

    val bars: List<Bars.Bar>?
        get() {
            val rows = (pixels.height * Bars.SEARCH_TOP).toInt() until (pixels.height * Bars.SEARCH_BOTTOM).toInt()
            if (rows.isEmpty()) return null
            return Bars.read(pixels.scaled(rows, Bars.REFERENCE_WIDTH))
        }

    /** A small copy in grey, to tell whether the screen changed (platforms/mac/window_capture.swift). */
    val thumbnail: ByteArray
        get() {
            val step = max(1, pixels.width / 90)
            val columns = pixels.width / step
            val rows = pixels.height / step
            val samples = ((step + 1) / 2) * ((step + 1) / 2)
            val bytes = pixels.bytes
            val small = ByteArray(rows * columns)
            for (row in 0 until rows) {
                for (column in 0 until columns) {
                    var sum = 0
                    for (y in row * step until (row + 1) * step step 2) {
                        for (x in column * step until (column + 1) * step step 2) {
                            val at = (y * pixels.width + x) * 4
                            sum += (bytes[at].toInt() and 255) + 2 * (bytes[at + 1].toInt() and 255) +
                                (bytes[at + 2].toInt() and 255)
                        }
                    }
                    small[row * columns + column] = (sum / (4 * samples)).toByte()
                }
            }
            return small
        }

    companion object {
        /** Fewer than 0.2 % of the small copy's pixels moved by more than 24 levels. Bars filling in move about 1 %. */
        fun same(a: ByteArray, b: ByteArray): Boolean {
            if (a.size != b.size || a.isEmpty()) return false
            var moved = 0
            for (i in a.indices) {
                if (abs((a[i].toInt() and 255) - (b[i].toInt() and 255)) > 24) moved += 1
            }
            return moved * 500 < a.size
        }
    }
}

/**
 * A frame as the capture hands it over. Up to 60 of them come in a second; only the newest one is turned into pixels
 * when its tenth of a second comes, and every one is closed.
 */
interface Frame : AutoCloseable {
    /** Size and kind, for the scan's notes: "720×1560 RGBA_8888". */
    val format: String

    /** Null when the frame cannot be read. */
    fun pixels(): Pixels?
}
