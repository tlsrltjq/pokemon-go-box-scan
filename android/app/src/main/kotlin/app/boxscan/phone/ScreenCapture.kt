package app.boxscan.phone

import android.content.Context
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.Image
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Handler
import android.os.HandlerThread
import android.view.WindowManager
import app.boxscan.core.Frame
import app.boxscan.core.Pixels
import app.boxscan.core.ScanLimits
import app.boxscan.core.quietly
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Why a capture ended, in words for the user. */
class CaptureEnd(val message: String, val byUser: Boolean = false)

/**
 * What the user chose to share in the system's own window, one app or the whole screen, as pictures 720 wide. It only
 * receives pictures: nothing is sent and the game is not touched. The callbacks come on the capture's own thread.
 */
class ScreenCapture(private val context: Context, private val projection: MediaProjection) {
    var screen: ((Frame) -> Unit)? = null
    var ended: ((CaptureEnd) -> Unit)? = null

    /** With one app shared: whether that app can be seen (Android 14 and newer). */
    var visible: ((Boolean) -> Unit)? = null

    /** What is captured and how large it is, for the measurements. */
    var source: ((String) -> Unit)? = null

    private val thread = HandlerThread("boxscan.screen").apply { start() }
    private val handler = Handler(thread.looper)
    private val density = context.resources.displayMetrics.densityDpi

    // With `this` as the lock: the system calls on the capture's thread, the app starts and stops on its own.
    private var display: VirtualDisplay? = null
    private var pictures: Source? = null
    private var finished = false

    private val callback = object : MediaProjection.Callback() {
        /** The user ended the sharing in the system's own controls or closed the shared app, or the phone was locked. */
        override fun onStop() = end(
            CaptureEnd("화면 공유가 끝났습니다(공유를 멈췄거나, 공유한 앱을 닫았거나, 화면이 잠겼습니다).", byUser = true),
        )

        /** The size of what the user chose, also when it turns or changes its size. */
        override fun onCapturedContentResize(width: Int, height: Int) = resize(width, height)

        override fun onCapturedContentVisibilityChanged(isVisible: Boolean) {
            visible?.invoke(isVisible)
        }
    }

    /** Throws when the system does not let the capture start. */
    fun start() {
        val bounds = context.getSystemService(WindowManager::class.java).maximumWindowMetrics.bounds
        // The game is played upright, whichever way the phone is held at this moment.
        val width = min(bounds.width(), bounds.height())
        val height = max(bounds.width(), bounds.height())
        source?.invoke("기기 화면 ${width}×$height")
        synchronized(this) {
            projection.registerCallback(callback, handler)
            val size = size(width, height)
            val pictures = open(size.first, size.second)
            this.pictures = pictures
            display = projection.createVirtualDisplay(
                "boxscan", size.first, size.second, density, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                pictures.reader.surface, null, handler,
            )
        }
    }

    fun stop() {
        synchronized(this) {
            if (finished) return
            finished = true
            release()
        }
        quietly { projection.stop() }
        thread.quitSafely()
    }

    private fun end(reason: CaptureEnd) {
        synchronized(this) {
            if (finished) return
            finished = true
            release()
        }
        thread.quitSafely()
        ended?.invoke(reason)
    }

    /** With the lock. */
    private fun release() {
        quietly { projection.unregisterCallback(callback) }
        display?.release()
        display = null
        pictures?.close()
        pictures = null
    }

    /** As wide as the rules want a screen, with the height in proportion. */
    private fun size(width: Int, height: Int): Pair<Int, Int> {
        val scaled = (ScanLimits.FRAME_WIDTH.toDouble() * height / width / 2).roundToInt() * 2
        return ScanLimits.FRAME_WIDTH to min(MAX_HEIGHT, max(2, scaled))
    }

    private fun open(width: Int, height: Int): Source {
        val reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, IMAGES)
        val pictures = Source(reader)
        reader.setOnImageAvailableListener({
            // Up to 60 pictures come in a second while something moves. All but the newest are let go here.
            val image = pictures.read { runCatching { reader.acquireLatestImage() }.getOrNull() }
            val taker = screen
            if (image != null) {
                if (taker != null) taker(Shot(image, pictures)) else pictures.read { image.close() }
            }
        }, handler)
        return pictures
    }

    private fun resize(width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        source?.invoke("공유한 내용 ${width}×$height")
        synchronized(this) {
            val display = display ?: return
            val old = pictures ?: return
            val size = size(width, height)
            if (old.reader.width == size.first && old.reader.height == size.second) return
            val new = open(size.first, size.second)
            display.resize(size.first, size.second, density)
            display.surface = new.reader.surface
            pictures = new
            old.close()
        }
    }

    /** One reader and its pictures. A picture's memory goes when its reader is closed, so each waits for the other. */
    private class Source(val reader: ImageReader) {
        private var open = true

        @Synchronized
        fun <T> read(work: () -> T): T? = if (open) work() else null

        @Synchronized
        fun close() {
            open = false
            reader.close()
        }
    }

    private class Shot(private val image: Image, private val source: Source) : Frame {
        override val format = "${image.width}×${image.height} RGBA_8888"

        override fun pixels(): Pixels? = source.read {
            val plane = image.planes.firstOrNull()
            if (plane == null || plane.pixelStride != 4) {
                null
            } else {
                Pixels.copy(plane.buffer, image.width, image.height, plane.rowStride)
            }
        }

        override fun close() {
            source.read { image.close() }
        }
    }

    private companion object {
        /**
         * The scan holds the newest picture and the one it is looking at; taking the newest out of the reader needs
         * room for two more.
         */
        const val IMAGES = 4

        /** Nothing that is shared is this tall; the computer refuses a file with taller pictures. */
        const val MAX_HEIGHT = 3200
    }
}
