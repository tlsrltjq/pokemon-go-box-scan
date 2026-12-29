package app.boxscan.phone

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Build
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import app.boxscan.core.Part
import app.boxscan.core.ScanFile
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.regex.Pattern
import java.util.zip.ZipFile
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * On an emulator: whole scans of what is on its own screen, from the start button through the system's window for
 * sharing the screen to the saved file. They find no Pokémon. They show that the screen is captured while another app
 * is in front, read by the text engine and saved in a file, and what becomes of the window over the other app in the
 * captured pictures. emulator-test.sh allows the notice first. Nobody allows the window: Android does that by itself
 * while the screen is captured.
 *
 * The system's own window differs between Android versions and between makers, so its buttons are pressed here only
 * on the emulators that the build check uses. On a real phone a person does it (docs/android-app.md).
 */
@RunWith(AndroidJUnit4::class)
class CaptureTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val device = UiDevice.getInstance(instrumentation)
    private val model get() = (context.applicationContext as BoxScanApp).model
    private val program get() = (context.applicationContext as BoxScanApp).program

    /** The whole screen is shared: the window over the other app is in the pictures, as a black box. */
    @Test
    fun aScanOfWhateverIsOnTheScreen() {
        val saved = scan(null) ?: return fail("the whole screen could not be shared")
        // For the build check, which opens it with the computer's program.
        saved.file.copyTo(File(context.filesDir, "test/captured.boxscan").apply { parentFile?.mkdirs() }, true)
        Log.i("BoxScan", Report(saved.manifest).text)
        common(saved)
        val boxes = blackBoxes(saved)
        Log.i("BoxScan", "black through the window's middle, and the window's width: $boxes")
        // The first picture may be from the moment the other app slid in, before the window was drawn.
        val (black, wide) = boxes.last()
        assertTrue("the window's middle is not black", black > 0)
        assertTrue("black for $black, window $wide", abs(black - wide) <= 10)
    }

    /**
     * One app is shared, where the system's window offers that (Android 14 and newer, not on every phone). The system
     * opens that app over this one at once, so the scan starts while none of this app's screens is in front. The
     * window over the other app is no part of that app, so it is not in the pictures at all.
     */
    @Test
    fun aScanOfOneApp() {
        assumeTrue("one app can be shared from Android 14", Build.VERSION.SDK_INT >= 34)
        device.executeShellCommand("am start -a android.settings.SETTINGS")
        device.wait(Until.hasObject(By.pkg("com.android.settings")), 10_000)
        val saved = scan("Settings")
        if (saved == null) {
            Log.i("BoxScan", "one app: this system's window does not offer it")
            return
        }
        Log.i("BoxScan", "one app: " + Report(saved.manifest).text)
        common(saved)
        val text = ZipFile(saved.file).use { zip -> zip.getInputStream(zip.getEntry("ocr.jsonl")).reader().readText() }
        assertTrue("the chosen app's words: $text", Regex("(?i)settings|network|battery|storage").containsMatchIn(text))
        val boxes = blackBoxes(saved)
        Log.i("BoxScan", "one app: black through the window's middle, and the window's width: $boxes")
        assertTrue("the window is in a picture: $boxes", boxes.none { (black, wide) -> abs(black - wide) <= 10 })
    }

    /** Without the window a scan goes on. The app asks for it after that, and only as long as it is turned off. */
    @Test
    fun aScanWhoseWindowTheUserTurnedOff() {
        val asked = By.text("켜러 가기")
        try {
            window("deny")
            val saved = scan(null) ?: return fail("the whole screen could not be shared")
            assertTrue("${saved.manifest.measured.window}", "안 열림" in saved.manifest.measured.window.orEmpty())
            instrumentation.runOnMainSync { program.way = emptyList() }
            assertTrue("nothing asks for it: ${seen()}", device.wait(Until.hasObject(asked), 5000) == true)
            window("allow")
            assertTrue("it still asks: ${seen()}", device.wait(Until.gone(asked), 5000) == true)
        } finally {
            window("default")
        }
    }

    /** What the phone's settings say about the window: what the user has chosen there, or "default". */
    private fun window(setting: String) {
        device.executeShellCommand("appops set ${context.packageName} SYSTEM_ALERT_WINDOW $setting")
        instrumentation.runOnMainSync { model.refresh() }
    }

    /** A scan from the start button to the saved file. Null when the system's window has no such choice. */
    private fun scan(app: String?): SavedScan? {
        open()
        instrumentation.runOnMainSync {
            program.choose(Part.Scan)
            program.way = emptyList()
            model.message = null
        }
        tapStart()
        if (!share(app)) return null
        waitFor("the scan to start") { model.phase == ScanModel.Phase.Scanning }
        if (app == null) device.pressHome()  // with one app shared, the system has opened that app already
        waitFor("the screen to be read behind another app") { model.reading }
        Thread.sleep(6000)
        open()
        found("중지하고 저장").click()
        waitFor("the file", seconds = 180) { model.phase == ScanModel.Phase.Home }
        // Nothing was read, so what is open now is the record of how it went.
        var saved: SavedScan? = null
        instrumentation.runOnMainSync {
            val open = program.way.lastOrNull() as? Program.Screen.Record
            saved = model.saved.firstOrNull { it.id == open?.name }
        }
        return saved ?: throw AssertionError("no file: ${model.message}, ${program.way}")
    }

    private fun common(saved: SavedScan) {
        val measured = saved.manifest.measured
        assertEquals(saved.manifest, ScanFile.manifest(saved.file))
        assertEquals(BuildConfig.RECOGNIZER, saved.manifest.recognizer)
        assertTrue("screens ${measured.screens}", measured.screens > 0)
        // Behind the other app; what was still waiting then is read after the stop.
        assertTrue("text ${measured.textRunsBehind}", measured.textRunsBehind in 1..measured.textRuns)
        assertEquals(measured.textError.orEmpty(), 0, measured.textFailures)
        assertEquals("사용자가 중지", measured.stopped)
        assertTrue("${measured.screenFormat}", Regex("""720×\d+ RGBA_8888""").matches(measured.screenFormat.orEmpty()))
        assertTrue("${saved.manifest.seconds} seconds", saved.manifest.seconds >= 3)
        assertEquals("작은 창 열림", measured.window)
    }

    /** For every picture: how far black goes through the window's middle, and how wide the window is there. */
    private fun blackBoxes(saved: SavedScan): List<Pair<Int, Double>> {
        val (width, height) = saved.manifest.measured.windowSize.orEmpty().split("×").map { it.toInt() }
        return pictures(saved.file).map { picture ->
            val (x, y) = middle(picture, width, height)
            var first = x
            var last = x
            while (first > 0 && black(picture, first - 1, y)) first -= 1
            while (last < picture.width - 1 && black(picture, last + 1, y)) last += 1
            val run = if (black(picture, x, y)) last - first + 1 else 0
            run to width.toDouble() * picture.width / device.displayWidth
        }
    }

    private fun pictures(file: File): List<Bitmap> = ZipFile(file).use { zip ->
        zip.entries().asSequence().filter { it.name.startsWith("frame-") }.sortedBy { it.name }
            .map { entry -> zip.getInputStream(entry).use { BitmapFactory.decodeStream(it) } }.toList()
    }

    /** The middle of the window in a picture, where StatusWindow puts it at first. */
    private fun middle(picture: Bitmap, width: Int, height: Int): Pair<Int, Int> {
        val scale = picture.width.toDouble() / device.displayWidth
        val left = 0.04 * (device.displayWidth - width)
        val top = 0.14 * (device.displayHeight - height)
        // It is counted from below the status bar or from the very top: half of the bar is inside it either way.
        val bar = context.resources.getDimensionPixelSize(
            context.resources.getIdentifier("status_bar_height", "dimen", "android"),
        )
        return ((left + width / 2.0) * scale).roundToInt() to ((top + height / 2.0 + bar / 2.0) * scale).roundToInt()
    }

    private fun black(picture: Bitmap, x: Int, y: Int): Boolean {
        val colour = picture.getPixel(x, y)
        return (colour shr 16 and 255) < 24 && (colour shr 8 and 255) < 24 && (colour and 255) < 24
    }

    /** As the launcher opens the app: the screen that is already there comes to the front. */
    private fun open() {
        val name = "${context.packageName}/${MainActivity::class.java.name}"
        val launcher = "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
        device.executeShellCommand("am start $launcher -n $name")
    }

    /** The start button stays at the bottom of the screen: on a small one too it is there without scrolling. */
    private fun tapStart() {
        repeat(5) {
            // A slow emulator's own apps sometimes do not answer in time, and the system asks about it over everything.
            device.findObject(By.res("android", "aerr_wait"))?.click()
            val button = device.wait(Until.findObject(By.text("스캔 시작")), 5000)
            if (button != null) {
                button.click()
                return
            }
        }
        fail("no start button: ${seen()}")
    }

    /**
     * The system's window: the whole screen or one app, then its go-ahead button, then the app. False when one app is
     * wanted and the window has no such choice.
     */
    private fun share(app: String?): Boolean {
        val system = "com.android.systemui"
        // Android 14 and newer ask what to share; older ones only whether.
        val choice = device.wait(Until.findObject(By.res(system, "screen_share_mode_spinner")), 8000)
            ?: device.findObject(By.res(system, "screen_share_mode_options"))
        if (choice == null && app != null) {
            device.pressBack()
            instrumentation.runOnMainSync { model.fail(null) }
            return false
        }
        if (choice != null) {
            val wanted = Pattern.compile(if (app == null) ".*entire screen.*" else ".*(single|one) app.*", IGNORE_CASE)
            if (!choice.hasObject(By.text(wanted))) {  // not the one that is chosen already
                choice.click()
                val option = device.wait(Until.findObject(By.text(wanted)), 5000)
                    ?: throw AssertionError("no choice: ${seen()}")
                option.click()
            }
        }
        val start = device.wait(Until.findObject(By.res("android", "button1")), 5000)
            ?: throw AssertionError("no button: ${seen()}")
        start.click()
        if (app != null) {
            // The system lists the apps; the one wanted may be further down.
            val middle = device.displayWidth / 2
            var entry = device.wait(Until.findObject(By.text(app)), 8000)
            var tries = 0
            while (entry == null && tries < 8) {
                device.swipe(middle, device.displayHeight * 3 / 4, middle, device.displayHeight / 3, 30)
                entry = device.wait(Until.findObject(By.text(app)), 1500)
                tries += 1
            }
            (entry ?: throw AssertionError("no $app: ${seen()}")).click()
        }
        return true
    }

    private fun found(text: String): UiObject2 =
        device.wait(Until.findObject(By.text(text)), 15_000) ?: throw AssertionError("no “$text”: ${seen()}")

    private fun waitFor(what: String, seconds: Int = 30, done: () -> Boolean) {
        val end = System.nanoTime() + seconds * 1_000_000_000L
        while (System.nanoTime() < end) {
            var now = false
            instrumentation.runOnMainSync { now = done() }
            if (now) return
            Thread.sleep(200)
        }
        fail("waited $seconds seconds for $what (${model.phase}, ${model.message}): ${seen()}")
    }

    /** What is on the screen, for finding out why a button was not there. */
    private fun seen(): String {
        val out = ByteArrayOutputStream()
        device.dumpWindowHierarchy(out)
        val words = Regex("""(?:text|resource-id|content-desc)="([^"]+)"""").findAll(out.toString())
        return words.map { it.groupValues[1] }.distinct().take(120).joinToString(" | ")
    }

    private companion object {
        const val IGNORE_CASE = Pattern.CASE_INSENSITIVE
    }
}
