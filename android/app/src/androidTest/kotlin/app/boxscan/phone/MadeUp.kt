package app.boxscan.phone

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.media.Image
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import app.boxscan.core.Pixels
import app.boxscan.fixtures.Made
import app.boxscan.fixtures.Sheet
import java.io.File
import java.nio.ByteBuffer

/** A made-up screen on a bitmap, with the phone's own font. `size`: so many pixels for one of the sheet's. */
class Painted(private val size: Float = 1f) : Sheet() {
    val bitmap: Bitmap =
        Bitmap.createBitmap((Made.WIDTH * size).toInt(), (Made.HEIGHT * size).toInt(), Bitmap.Config.ARGB_8888)
    private val canvas = Canvas(bitmap).apply { scale(size, size) }
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
    }

    fun pixels(): Pixels {
        val buffer = ByteBuffer.allocate(bitmap.byteCount)
        bitmap.copyPixelsToBuffer(buffer)
        return Pixels(bitmap.width, bitmap.height, buffer.array())
    }

    override fun fill(colour: Int, left: Int, top: Int, right: Int, bottom: Int) {
        paint.color = colour or OPAQUE
        canvas.drawRect(left.toFloat(), top.toFloat(), right.toFloat(), bottom.toFloat(), paint)
    }

    override fun width(words: String, size: Double): Double {
        paint.textSize = size.toFloat()
        return paint.measureText(words).toDouble()
    }

    override fun draw(words: String, left: Double, middle: Int, size: Double) {
        paint.textSize = size.toFloat()
        paint.color = INK or OPAQUE
        canvas.drawText(words, left.toFloat(), middle + size.toFloat() * 0.36f, paint)
    }

    private companion object {
        const val OPAQUE = 0xFF000000.toInt()
    }
}

/**
 * A recording of made-up screens, as a phone's own screen recording makes one: as large as the screen, and with a new
 * picture only when something has changed. Each screen is there for three seconds.
 */
object MadeFilm {
    const val SECONDS = 3
    private const val SECOND = 1_000_000L

    /** `turn` is 90 for one that is stored lying on its side: a player turns it so far to the right. */
    fun write(file: File, screens: List<(Sheet) -> Unit> = Made.all.flatMap { it.screens }, turn: Int = 0) {
        val pictures = screens.map { draw ->
            val upright = Painted(1.5f).also(draw).pixels()
            Coloured(if (turn == 0) upright else lying(upright))
        }
        val (width, height) = pictures[0].width to pictures[0].height
        val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible)
            setInteger(MediaFormat.KEY_BIT_RATE, 12_000_000)
            setInteger(MediaFormat.KEY_FRAME_RATE, 30)
            setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1)
            setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT709)
            setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED)
            setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_SDR_VIDEO)
        }
        val encoder = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        val muxer = MediaMuxer(file.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        muxer.setOrientationHint(turn)
        encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        encoder.start()
        // Four pictures as each screen comes, and nothing more until the next one.
        val times = pictures.flatMapIndexed { index, picture ->
            List(4) { picture to index * SECONDS * SECOND + it * SECOND / 30 }
        }
        try {
            encode(encoder, muxer, times, pictures.size * SECONDS * SECOND)
        } finally {
            encoder.release()
            muxer.release()
        }
    }

    private fun encode(encoder: MediaCodec, muxer: MediaMuxer, all: List<Pair<Coloured, Long>>, end: Long) {
        val info = MediaCodec.BufferInfo()
        val left = ArrayDeque(all)
        var track = -1
        var given = false
        while (true) {
            val room = if (given) -1 else encoder.dequeueInputBuffer(10_000)
            if (room >= 0) {
                val next = left.removeFirstOrNull()
                if (next == null) {
                    encoder.queueInputBuffer(room, 0, 0, end, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                    given = true
                } else {
                    val (picture, time) = next
                    picture.put(encoder.getInputImage(room) ?: error("no room for a picture"))
                    encoder.queueInputBuffer(room, 0, picture.width * picture.height * 3 / 2, time, 0)
                }
            }
            val done = encoder.dequeueOutputBuffer(info, 10_000)
            if (done == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                track = muxer.addTrack(encoder.outputFormat)
                muxer.start()
            }
            if (done < 0) continue
            val bytes = encoder.getOutputBuffer(done)
            if (bytes != null && info.size > 0 && info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0) {
                muxer.writeSampleData(track, bytes, info)
            }
            encoder.releaseOutputBuffer(done, false)
            if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
        }
        // How long the last picture is there.
        info.set(0, 0, end, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
        muxer.writeSampleData(track, ByteBuffer.allocate(0), info)
        muxer.stop()
    }

    /** Turned to the left: seen upright when a player turns it by 90° to the right. */
    private fun lying(picture: Pixels): Pixels {
        val bytes = ByteArray(picture.bytes.size)
        for (y in 0 until picture.height) for (x in 0 until picture.width) {
            val from = (y * picture.width + x) * 4
            picture.bytes.copyInto(bytes, ((picture.width - 1 - x) * picture.height + y) * 4, from, from + 4)
        }
        return Pixels(picture.height, picture.width, bytes)
    }

    /** A picture in the colours of HD television, as films have them. */
    private class Coloured(picture: Pixels) {
        val width = picture.width
        val height = picture.height
        private val light = ByteArray(width * height)
        private val blue = ByteArray(width / 2 * (height / 2))
        private val red = ByteArray(blue.size)

        init {
            for (y in 0 until height) for (x in 0 until width) {
                val colour = picture.colour(x, y)
                val (r, g, b) = Triple(colour shr 16, colour shr 8 and 255, colour and 255)
                light[y * width + x] = (16.5 + 0.1826 * r + 0.6142 * g + 0.0620 * b).toInt().toByte()
                if (x % 2 == 0 && y % 2 == 0) {
                    val at = y / 2 * (width / 2) + x / 2
                    blue[at] = (128.5 - 0.1006 * r - 0.3386 * g + 0.4392 * b).toInt().toByte()
                    red[at] = (128.5 + 0.4392 * r - 0.3989 * g - 0.0403 * b).toInt().toByte()
                }
            }
        }

        fun put(image: Image) {
            put(light, width, image.planes[0])
            put(blue, width / 2, image.planes[1])
            put(red, width / 2, image.planes[2])
        }

        private fun put(values: ByteArray, wide: Int, plane: Image.Plane) {
            for (row in 0 until values.size / wide) {
                val to = row * plane.rowStride
                if (plane.pixelStride == 1) {
                    plane.buffer.position(to)
                    plane.buffer.put(values, row * wide, wide)
                } else {
                    for (x in 0 until wide) plane.buffer.put(to + x * plane.pixelStride, values[row * wide + x])
                }
            }
        }
    }
}
