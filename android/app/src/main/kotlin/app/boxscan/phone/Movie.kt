package app.boxscan.phone

import android.content.Context
import android.media.Image
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import app.boxscan.core.Film
import app.boxscan.core.Pixels
import app.boxscan.core.ScanLimits
import app.boxscan.core.Yuv
import java.io.IOException
import kotlin.math.max

/**
 * A recording that the user chose, read by the phone's own decoder. It stays where it is, and nothing of it is copied.
 * Its pictures come into memory and to no screen, so a phone that lies on the table reads as well.
 */
class Movie(private val context: Context, private val address: Uri) : Film {
    override val width: Int
    override val height: Int
    override val length: Double

    /** How far a picture is to be turned to the right to be seen as it was taken. */
    private val turn: Int

    init {
        val (source, track) = open()
        try {
            val format = source.getTrackFormat(track)
            turn = format.number(MediaFormat.KEY_ROTATION) ?: 0
            val long = format.getInteger(MediaFormat.KEY_WIDTH)
            val high = format.getInteger(MediaFormat.KEY_HEIGHT)
            width = if (turn % 180 == 0) long else high
            height = if (turn % 180 == 0) high else long
            val known = format.containsKey(MediaFormat.KEY_DURATION)
        length = if (known) format.getLong(MediaFormat.KEY_DURATION) / 1e6 else 0.0
        } finally {
            source.release()
        }
    }

    override fun close() = Unit  // each play has a decoder of its own

    override fun play(from: Double): Film.Pictures = Played((from * 1e6).toLong())

    /** The recording's pictures, without its sound. */
    private fun open(): Pair<MediaExtractor, Int> {
        val source = MediaExtractor()
        try {
            source.setDataSource(context, address, null)
            for (track in 0 until source.trackCount) {
                if (source.getTrackFormat(track).kind.startsWith("video/")) {
                    source.selectTrack(track)
                    return source to track
                }
            }
        } catch (error: Exception) {
            source.release()
            throw error
        }
        source.release()
        throw IOException("영상이 들어 있지 않음")
    }

    /** From the last whole picture before `from` on: the ones after it only hold what has changed. */
    private inner class Played(from: Long) : Film.Pictures {
        private val source: MediaExtractor
        private val decoder: MediaCodec
        private val info = MediaCodec.BufferInfo()
        private var format: MediaFormat? = null
        private var given = false  // all of the recording to the decoder
        private var over = false

        init {
            val (source, track) = open()
            this.source = source
            var decoder: MediaCodec? = null
            try {
                source.seekTo(from, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
                val format = source.getTrackFormat(track)
                decoder = MediaCodec.createDecoderByType(format.kind)
                val wanted = MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT, wanted)
                decoder.configure(format, null, null, 0)
                decoder.start()
            } catch (error: Exception) {
                decoder?.release()
                source.release()
                throw error
            }
            this.decoder = decoder
        }

        override fun next(): Film.Shown? {
            var waited = 0
            while (!over) {
                give()
                val index = decoder.dequeueOutputBuffer(info, WAIT)
                when {
                    index >= 0 -> {
                        waited = 0
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) over = true
                        if (info.size > 0) return Shot(index, info.presentationTimeUs / 1e6)
                        decoder.releaseOutputBuffer(index, false)
                    }
                    index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> format = decoder.outputFormat
                    ++waited > PATIENCE -> throw IOException("해독기가 멈춤")
                }
            }
            return null
        }

        /** As much of the recording as the decoder has room for. */
        private fun give() {
            while (!given) {
                val index = decoder.dequeueInputBuffer(0)
                if (index < 0) return
                val room = decoder.getInputBuffer(index) ?: return
                val size = source.readSampleData(room, 0)
                if (size < 0) {
                    given = true
                    decoder.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                } else {
                    decoder.queueInputBuffer(index, 0, size, source.sampleTime, 0)
                    source.advance()
                }
            }
        }

        override fun close() {
            decoder.release()
            source.release()
        }

        private inner class Shot(private val index: Int, override val time: Double) : Film.Shown {
            override val format get() = "${width}×$height YUV_420_888"
            private var open = true

            override fun pixels(): Pixels? = decoder.getOutputImage(index)?.use { image ->
                val all = image.planes.map { Yuv.Plane(it.buffer, it.rowStride, it.pixelStride) }
                val seen = image.cropRect
                Yuv(all[0], all[1], all[2], seen.left, seen.top, seen.width(), seen.height())
                    .pixels(ScanLimits.FRAME_WIDTH, turn, colours(image))
            }

            override fun close() {
                if (open) decoder.releaseOutputBuffer(index, false)
                open = false
            }
        }

        /** What the recording says about its colours. Without a word a picture as large as a phone's is in HD's. */
        private fun colours(image: Image): Yuv.Colours {
            val standard = format?.number(MediaFormat.KEY_COLOR_STANDARD)
            val hd = when (standard) {
                MediaFormat.COLOR_STANDARD_BT601_NTSC, MediaFormat.COLOR_STANDARD_BT601_PAL -> false
                null -> max(image.width, image.height) >= 1280
                else -> true
            }
            return Yuv.Colours(hd, format?.number(MediaFormat.KEY_COLOR_RANGE) == MediaFormat.COLOR_RANGE_FULL)
        }
    }

    private companion object {
        /** So many microseconds the decoder is waited for at a time, and so many times: five seconds in all. */
        const val WAIT = 10_000L
        const val PATIENCE = 500

        val MediaFormat.kind: String get() = getString(MediaFormat.KEY_MIME).orEmpty()

        fun MediaFormat.number(key: String): Int? = if (containsKey(key)) getInteger(key) else null
    }
}
