package app.boxscan.pyprobe.plain

import android.app.Activity
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.WindowManager
import android.widget.TextView
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.round

/**
 * The screen of the probe's app (../app) without Python: the same parts of Kotlin and Android, and nothing to run.
 * The app's file is built to be weighed. Started, it says how much memory an app has before any Python.
 */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val began = SystemClock.elapsedRealtimeNanos()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val status = TextView(this)
        status.text = "PyProbe without Python."
        setContentView(status)
        if (started.compareAndSet(false, true)) {
            val work = Runnable {
                memory("without python")
                say("app end", "code" to 0, "seconds" to since(began))
            }
            Thread(null, work, "pyprobe", 8 * 1024L * 1024L).start()
        }
    }

    /** The memory of the whole app as the system counts it: the same reading as in :app. */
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

    private fun since(mark: Long) = round((SystemClock.elapsedRealtimeNanos() - mark) / 1e6) / 1000

    companion object {
        private const val TAG = "PyProbe"
        private val started = AtomicBoolean(false)
    }
}
