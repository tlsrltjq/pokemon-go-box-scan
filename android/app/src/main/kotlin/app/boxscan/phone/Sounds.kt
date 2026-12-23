package app.boxscan.phone

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper
import app.boxscan.core.quietly
import java.util.EnumMap
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.pow
import kotlin.math.sin

/**
 * The web page's three sounds (web/scan.js) over the game's own, and one for a scan that ended by itself. They are
 * made here, so there are no sound files. They play with the media volume, as the game's sounds do, and do not ask
 * the game to be quiet.
 */
class Sounds {
    enum class Tone { Tick, Chime, Missed, Ended }

    private class Note(
        val frequency: Double,
        val delay: Double,
        val length: Double,
        val volume: Double,
        val soft: Boolean,
    )

    private val main = Handler(Looper.getMainLooper())
    private val tracks = EnumMap<Tone, AudioTrack>(Tone::class.java)
    private val letGo = Runnable {
        tracks.values.forEach { it.release() }
        tracks.clear()
    }

    /** A phone that cannot make them scans without sounds. */
    fun begin() {
        main.removeCallbacks(letGo)
        for (tone in Tone.entries) {
            if (tone !in tracks) quietly { tracks[tone] = track(wave(notes(tone))) }
        }
    }

    fun play(tone: Tone) {
        val track = tracks[tone] ?: return
        quietly {
            if (track.playState != AudioTrack.PLAYSTATE_STOPPED) track.stop()
            track.reloadStaticData()
            track.play()
        }
    }

    /** Lets the sound that is playing finish first. */
    fun end() {
        main.removeCallbacks(letGo)
        main.postDelayed(letGo, 2000)
    }

    private fun notes(tone: Tone) = when (tone) {
        Tone.Tick -> listOf(Note(1760.0, 0.0, 0.06, 0.24, soft = true))
        Tone.Chime -> listOf(Note(880.0, 0.0, 0.25, 0.5, soft = true), Note(1320.0, 0.16, 0.25, 0.5, soft = true))
        Tone.Missed -> listOf(
            Note(440.0, 0.0, 0.3, 0.6, soft = false), Note(330.0, 0.32, 0.3, 0.6, soft = false),
            Note(262.0, 0.64, 0.45, 0.6, soft = false),
        )
        Tone.Ended -> listOf(
            Note(523.0, 0.0, 0.18, 0.6, soft = true), Note(523.0, 0.26, 0.18, 0.6, soft = true),
            Note(392.0, 0.52, 0.5, 0.6, soft = true),
        )
    }

    /** 44,100 samples a second, one channel, 16 bits. */
    private fun wave(notes: List<Note>): ShortArray {
        val rate = RATE.toDouble()
        val samples = DoubleArray(((notes.maxOf { it.delay + it.length } + 0.05) * rate).toInt())
        for (note in notes) {
            val first = (note.delay * rate).toInt()
            for (i in 0 until (note.length * rate).toInt()) {
                val time = i / rate
                val turn = (time * note.frequency) % 1.0
                val wave = if (note.soft) sin(2 * PI * turn) else 4 * abs(turn - 0.5) - 1
                val level = if (time < RISE) {
                    LOW * (note.volume / LOW).pow(time / RISE)
                } else {
                    note.volume * (LOW / note.volume).pow((time - RISE) / (note.length - RISE))
                }
                samples[first + i] += wave * level
            }
        }
        return ShortArray(samples.size) { (samples[it].coerceIn(-1.0, 1.0) * Short.MAX_VALUE).toInt().toShort() }
    }

    private fun track(samples: ShortArray): AudioTrack {
        val track = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build(),
            )
            .setAudioFormat(
                AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(RATE)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build(),
            )
            .setTransferMode(AudioTrack.MODE_STATIC)
            .setBufferSizeInBytes(samples.size * 2)
            .build()
        track.write(samples, 0, samples.size)
        return track
    }

    private companion object {
        const val RATE = 44_100
        const val LOW = 0.0001  // where a note starts and ends, so that it does not click
        const val RISE = 0.02
    }
}
