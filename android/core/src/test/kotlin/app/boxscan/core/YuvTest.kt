package app.boxscan.core

import app.boxscan.fixtures.Made
import app.boxscan.fixtures.Sheet
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.roundToInt

/** Decoded pictures: what a phone's decoder gives becomes the colours that were on the screen, upright and 720 wide. */
class YuvTest {
    private val sheet = Plain().also(Made.all[0]::appraisal)
    private val screen = sheet.pixels()

    @Test
    fun theColoursComeBack() {
        for (hd in listOf(true, false)) for (full in listOf(true, false)) {
            val seen = yuv(screen, hd, full).pixels(720, 0, Yuv.Colours(hd, full))
            assertEquals(720 to 1560, seen.width to seen.height)
            theSame(seen, "hd $hd, full $full")
            assertEquals(Made.all[0].iv, Screen(seen).bars?.map { it.iv })
        }
    }

    /** A decoder's lines may be longer than the picture, the picture may begin inside them, and two colours take turns. */
    @Test
    fun thePlacesOfTheValuesDoNotMatter() {
        theSame(yuv(screen, padding = 32, left = 16, top = 8, pairs = true).pixels(720), "pairs with a margin")
    }

    /** A film that is stored lying on its side says how far it is to be turned. */
    @Test
    fun aTurnedPictureIsSeenUpright() {
        for (turn in listOf(90, 180, 270)) {
            theSame(yuv(turned(screen, 360 - turn)).pixels(720, turn), "turned by $turn")
        }
    }

    /** Phones' screens are 1080 to 1440 wide. */
    @Test
    fun aLargerPictureBecomesAsWideAsTheRulesWantIt() {
        for (width in listOf(1080, 1440)) {
            val large = enlarged(screen, width)
            val seen = yuv(large).pixels(720)
            assertEquals(720 to 1560, seen.width to seen.height)
            theSame(seen, "$width wide")
            assertEquals(Made.all[0].iv, Screen(seen).bars?.map { it.iv })
        }
    }

    private fun theSame(seen: Pixels, what: String) {
        for (patch in sheet.patches) {
            val colour = seen.colour(patch.x, patch.y)
            val off = listOf(16, 8, 0).maxOf { abs((colour shr it and 255) - (patch.colour shr it and 255)) }
            assertTrue("$what: $patch is ${colour.toString(16)}", off <= 3)
        }
    }

    private fun turned(picture: Pixels, turn: Int): Pixels {
        val lying = turn % 180 != 0
        val width = if (lying) picture.height else picture.width
        val height = if (lying) picture.width else picture.height
        val bytes = ByteArray(picture.bytes.size)
        for (y in 0 until picture.height) for (x in 0 until picture.width) {
            val (column, row) = when (turn) {
                90 -> picture.height - 1 - y to x
                180 -> picture.width - 1 - x to picture.height - 1 - y
                else -> y to picture.width - 1 - x
            }
            picture.bytes.copyInto(bytes, (row * width + column) * 4, (y * picture.width + x) * 4, (y * picture.width + x) * 4 + 4)
        }
        return Pixels(width, height, bytes)
    }

    private fun enlarged(picture: Pixels, width: Int): Pixels {
        val height = picture.height * width / picture.width
        val bytes = ByteArray(width * height * 4)
        for (y in 0 until height) for (x in 0 until width) {
            val from = (y * picture.height / height * picture.width + x * picture.width / width) * 4
            picture.bytes.copyInto(bytes, (y * width + x) * 4, from, from + 4)
        }
        return Pixels(width, height, bytes)
    }
}

/** The picture as a decoder would give it. `pairs`: blue and red take turns in one plane, as phones have them. */
private fun yuv(
    picture: Pixels, hd: Boolean = true, full: Boolean = false, padding: Int = 0, left: Int = 0, top: Int = 0,
    pairs: Boolean = false,
): Yuv {
    val (red, blue) = if (hd) 0.2126 to 0.0722 else 0.299 to 0.114
    val green = 1 - red - blue
    val row = left + picture.width + padding
    val light = ByteArray(row * (top + picture.height))
    val step = if (pairs) 2 else 1
    val colourRow = (row + 1) / 2 * step
    val rows = (top + picture.height + 1) / 2
    val blues = ByteArray(colourRow * rows + 1)
    val reds = if (pairs) blues else ByteArray(colourRow * rows + 1)
    for (y in 0 until picture.height) for (x in 0 until picture.width) {
        val colour = picture.colour(x, y)
        val (r, g, b) = listOf(16, 8, 0).map { (colour shr it and 255) / 255.0 }
        val y1 = red * r + green * g + blue * b
        light[(top + y) * row + left + x] = (if (full) y1 * 255 else 16 + y1 * 219).roundToInt().toByte()
        val at = (top + y) / 2 * colourRow + (left + x) / 2 * step
        val range = if (full) 255 else 224
        blues[at] = (128 + (b - y1) / (2 * (1 - blue)) * range).roundToInt().coerceIn(0, 255).toByte()
        reds[at + if (pairs) 1 else 0] = (128 + (r - y1) / (2 * (1 - red)) * range).roundToInt().coerceIn(0, 255).toByte()
    }
    fun plane(bytes: ByteArray, from: Int, row: Int, step: Int) =
        Yuv.Plane(ByteBuffer.wrap(bytes, from, max(0, bytes.size - from)).slice(), row, step)
    return Yuv(
        plane(light, 0, row, 1), plane(blues, 0, colourRow, step), plane(reds, if (pairs) 1 else 0, colourRow, step),
        left, top, picture.width, picture.height,
    )
}
