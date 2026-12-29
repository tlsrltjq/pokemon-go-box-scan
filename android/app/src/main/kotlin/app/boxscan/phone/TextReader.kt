package app.boxscan.phone

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import app.boxscan.core.Lines
import app.boxscan.core.PictureWriter
import app.boxscan.core.Pixels
import app.boxscan.core.ScreenReader
import app.boxscan.core.TextFrame
import app.boxscan.core.Word
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.korean.KoreanTextRecognizerOptions
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.util.concurrent.TimeUnit

/**
 * Reads the text of a saved screen with Google's ML Kit and its Korean model. The model is inside the app: it reads on
 * the phone, and the library is kept off the internet (network_security_config.xml, AndroidManifest.xml).
 *
 * ML Kit gives its lines word by word. Lines.from puts them together the way the reading rules expect.
 */
class TextReader : ScreenReader, AutoCloseable {
    override val version: String = BuildConfig.RECOGNIZER

    private val recognizer = TextRecognition.getClient(KoreanTextRecognizerOptions.Builder().build())

    /** Not on the main thread: it waits for the engine. */
    override fun read(picture: File, frame: Int): TextFrame {
        val bitmap = BitmapFactory.decodeFile(picture.path) ?: throw IOException("${picture.name}: 그림을 열 수 없음")
        try {
            val text = Tasks.await(recognizer.process(InputImage.fromBitmap(bitmap, 0)), 60, TimeUnit.SECONDS)
            val lines = text.textBlocks.flatMap { it.lines }.map { line ->
                line.elements.mapNotNull { element ->
                    element.boundingBox?.let { box ->
                        val place = listOf(box.left, box.top, box.width(), box.height())
                        Word(element.text, element.confidence.toDouble(), place)
                    }
                }
            }
            return TextFrame(frame, bitmap.width, bitmap.height, Lines.from(lines))
        } finally {
            bitmap.recycle()
        }
    }

    override fun close() = recognizer.close()
}

/** Saves a screen as a JPEG picture. */
object Pictures : PictureWriter {
    private const val QUALITY = 75

    override fun write(pixels: Pixels, file: File) {
        val bitmap = Bitmap.createBitmap(pixels.width, pixels.height, Bitmap.Config.ARGB_8888)
        try {
            bitmap.copyPixelsFromBuffer(ByteBuffer.wrap(pixels.bytes))  // red, green, blue, alpha: the bitmap's order
            val written = file.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, QUALITY, it) }
            if (!written) throw IOException("${file.name}: 그림으로 쓰지 못함")
        } finally {
            bitmap.recycle()
        }
    }
}
