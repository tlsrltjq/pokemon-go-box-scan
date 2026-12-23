package app.boxscan.pyprobe.plain

import android.app.Activity
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.WindowManager
import android.widget.TextView
import org.json.JSONObject
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.round

/**
 * The screen of the probe's app (../app) without Python: the same parts of Kotlin and Android, and nothing to run.
 * The app's file is built to be weighed, not to be started.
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
            val work = Runnable { say("app end", "code" to 0, "seconds" to since(began)) }
            Thread(null, work, "pyprobe", 8 * 1024L * 1024L).start()
        }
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
