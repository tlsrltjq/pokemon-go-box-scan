package app.boxscan.pyprobe

import android.app.Activity
import android.os.Bundle
import android.os.SystemClock
import android.system.Os
import android.util.Log
import android.view.WindowManager
import android.widget.TextView
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.round

/**
 * Runs this repository's Python probe (spike/pyphone/probe.py) inside an Android app, with Chaquopy's Python.
 *
 * The probe's own lines leave Python through its standard output, which Chaquopy sends to the system's log. What
 * the app measures around it (starting Python, memory) is written here in the same form, as lines of kind "host"
 * that spike/pyphone/read_log.py reads. Only made-up data.
 *
 *     adb shell am start -n app.boxscan.pyprobe/.MainActivity
 *         --es skip tests,abilities   leaves parts of the probe out (PYPROBE_SKIP)
 *         --ei stack_mb 0             runs Python on a thread with Java's own stack size instead of 8 MB
 */
class MainActivity : Activity() {
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The probe takes minutes. With the screen off, the system may stop an app that only shows a screen.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        status = TextView(this)
        status.text = "PyProbe: running. The results are in the system's log."
        setContentView(status)
        if (started.compareAndSet(false, true)) {
            val skip = intent.getStringExtra("skip") ?: ""
            val megabytes = intent.getIntExtra("stack_mb", 8)
            val work = Runnable { probe(skip, megabytes) }
            // A thread that Java makes has a stack of about 1 MB. A computer's main thread, where the probe ran
            // before, has 8 MB, so that is asked for here unless the caller wants Java's own size.
            val thread = if (megabytes > 0) {
                Thread(null, work, "pyprobe", megabytes * 1024L * 1024L)
            } else {
                Thread(work, "pyprobe")
            }
            thread.start()
        }
    }

    /** Starts Python on this thread, which is then Python's main thread, and runs the probe in it. */
    private fun probe(skip: String, megabytes: Int) {
        val began = SystemClock.elapsedRealtimeNanos()
        var code = -1
        try {
            // On its first start in an app, Chaquopy unpacks Python's own files; later starts find them there.
            val first = !File(filesDir, "chaquopy").exists()
            if (skip.isNotEmpty()) {
                Os.setenv("PYPROBE_SKIP", skip, true)
            }
            memory("before python")
            var mark = SystemClock.elapsedRealtimeNanos()
            val platform = AndroidPlatform(this)  // loads Python's libraries
            val libraries = since(mark)
            // What Python's own code or a library writes to the system's error stream (a crash, the place where a
            // test hangs) would be lost; this sends it to the log. It is not counted as part of starting Python.
            platform.redirectStdioToLogcat()
            mark = SystemClock.elapsedRealtimeNanos()
            Python.start(platform)
            val interpreter = since(mark)
            say(
                "python start", "seconds" to thousandths(libraries + interpreter), "libraries" to libraries,
                "interpreter" to interpreter, "first_run" to first, "stack_mb" to megabytes,
            )
            memory("after python start")

            mark = SystemClock.elapsedRealtimeNanos()
            val archive = File(cacheDir, "repo.zip")
            assets.open("repo.zip").use { packed -> archive.outputStream().use { packed.copyTo(it) } }
            say("archive copied", "seconds" to since(mark), "bytes" to archive.length())

            code = Python.getInstance().getModule("boot").callAttr("main", archive.path).toInt()
            memory("after the probe")
        } catch (error: Throwable) {
            Log.e(TAG, "the probe broke", error)
            say("app error", "error" to error.toString().take(300))
        } finally {
            // The workflow waits for this line: it is written however the probe ended.
            say("app end", "code" to code, "seconds" to since(began))
            runOnUiThread { status.text = "PyProbe: ended with $code." }
        }
    }

    /** The memory of the whole app, Java's part included, as the system counts it. */
    private fun memory(at: String) {
        val lines = File("/proc/self/status").readLines()
        fun megabytes(name: String): Double {
            val line = lines.firstOrNull { it.startsWith("$name:") } ?: return -1.0
            val kilobytes = line.substringAfter(":").trim().substringBefore(" ").toDoubleOrNull() ?: return -1.0
            return round(kilobytes / 102.4) / 10
        }
        say("memory", "when" to at, "now_mb" to megabytes("VmRSS"), "peak_mb" to megabytes("VmHWM"))
    }

    private fun say(what: String, vararg values: Pair<String, Any>) {
        val line = JSONObject().put("kind", "host").put("what", what)
        for ((name, value) in values) {
            line.put(name, value)
        }
        Log.i(TAG, "PYPROBE $line")
    }

    private fun since(mark: Long) = thousandths((SystemClock.elapsedRealtimeNanos() - mark) / 1e9)

    private fun thousandths(seconds: Double) = round(seconds * 1000) / 1000

    companion object {
        private const val TAG = "PyProbe"

        // One run in a process, also when the system makes the screen anew.
        private val started = AtomicBoolean(false)
    }
}
