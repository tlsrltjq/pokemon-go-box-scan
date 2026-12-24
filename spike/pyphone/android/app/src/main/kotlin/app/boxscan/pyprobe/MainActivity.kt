package app.boxscan.pyprobe

import android.app.Activity
import android.os.Bundle
import android.os.SystemClock
import android.system.Os
import android.util.Log
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.TextView
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import org.json.JSONTokener
import java.io.ByteArrayInputStream
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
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
 *         --es mode page              instead of the probe: a page of the app asks Python through the app
 */
class MainActivity : Activity() {
    private val answers = Executors.newSingleThreadExecutor()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The probe takes minutes. With the screen off, the system may stop an app that only shows a screen.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val status = TextView(this)
        status.text = "PyProbe: running. The results are in the system's log."
        setContentView(status)
        if (started.compareAndSet(false, true)) {
            val skip = intent.getStringExtra("skip") ?: ""
            val megabytes = intent.getIntExtra("stack_mb", 8)
            val mode = intent.getStringExtra("mode") ?: "probe"
            val work = Runnable { run(skip, megabytes, mode) }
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

    /** Starts Python on this thread, which is then Python's main thread, and runs the probe or the page with it. */
    private fun run(skip: String, megabytes: Int, mode: String) {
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

            if (mode == "page") {
                code = if (askFromPage(archive)) 0 else 1
                memory("after the page")
            } else {
                code = Python.getInstance().getModule("boot").callAttr("main", archive.path).toInt()
                memory("after the probe")
            }
        } catch (error: Throwable) {
            Log.e(TAG, "the run broke", error)
            say("app error", "error" to error.toString().take(300))
        } finally {
            // The workflow waits for this line: it is written however the run ended.
            say("app end", "code" to code, "seconds" to since(began))
        }
    }

    /**
     * Opens the app's own page (assets/web/index.html) in a WebView and waits for it. The page asks Python through
     * the app in several ways, none of them a socket (bridge.py answers). When the page is done, its results are
     * read out of it and written to the log. Says whether the page reached Python and got its answer back.
     */
    private fun askFromPage(archive: File): Boolean {
        val mark = SystemClock.elapsedRealtimeNanos()
        python("prepare", archive.path)
        say("repository unpacked", "seconds" to since(mark))
        // The same short pieces of work as on the build machine, to tell where the app loses time.
        say("calibration", JSONObject(python("calibrate")))
        // What a web server inside the app would need first. The app may not use the internet, so Android is
        // expected to refuse it.
        say("inet socket", JSONObject(python("inet_socket")))

        val read = CountDownLatch(1)
        val reached = AtomicBoolean(false)
        runOnUiThread {
            try {
                open(read, reached)
            } catch (error: Throwable) {
                Log.e(TAG, "the page did not open", error)
                say("webview bridge", "ok" to false, "error" to error.toString().take(300))
                read.countDown()
            }
        }
        if (!read.await(120, TimeUnit.SECONDS)) {
            say("webview bridge", "ok" to false, "error" to "the page's results were not read in 120 s")
        }
        return reached.get()
    }

    /** On the main thread, where Android wants every call of a WebView. */
    private fun open(read: CountDownLatch, reached: AtomicBoolean) {
        val began = SystemClock.elapsedRealtimeNanos()
        val web = WebView(this)
        web.settings.javaScriptEnabled = true
        val files = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()
        web.webViewClient = object : WebViewClient() {
            // Every request of the page comes here first, on a thread of the WebView, and none goes on to a
            // network: the page's files come out of the app's own file, and /api/ is answered by Python.
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                val path = request.url.path ?: ""
                if (path.startsWith("/api/")) {
                    return fromPython(request)
                }
                return files.shouldInterceptRequest(request.url) ?: answer(404, "text/plain", "")
            }
        }

        val once = AtomicBoolean(false)
        val readResults = Runnable {
            if (once.compareAndSet(false, true)) {
                web.evaluateJavascript("JSON.stringify(window.pyprobe || null)") { value ->
                    reached.set(report(value, since(began)))
                    read.countDown()
                }
            }
        }
        // 1. Calls: the page's JavaScript calls these and waits for what they return.
        val calls = PageCalls({ question -> fromPython(question) }, { runOnUiThread(readResults) })
        web.addJavascriptInterface(calls, "pyprobeInterface")
        // 2. Messages: the page posts a question and is posted the answer. Android calls this on the main thread,
        // so Python answers on another one.
        val messages = WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)
        if (messages) {
            WebViewCompat.addWebMessageListener(web, "pyprobeMessages", setOf(ORIGIN)) { _, message, _, _, reply ->
                val question = message.data ?: ""
                answers.execute {
                    val text = fromPython(question)
                    runOnUiThread { reply.postMessage(text) }
                }
            }
        }
        val version = WebViewCompat.getCurrentWebViewPackage(this)?.versionName ?: "unknown"
        say("webview", "version" to version, "message_port" to messages)

        setContentView(web)
        web.loadUrl("$ORIGIN/assets/web/index.html")
        // If the page never says that it is done, what it has by then is read.
        web.postDelayed(readResults, 60_000)
    }

    /** Python's answer to a question of the page, or what went wrong, as JSON text. */
    private fun fromPython(question: String): String = try {
        python("ask", question)
    } catch (error: Throwable) {
        Log.e(TAG, "no answer from Python", error)
        JSONObject().put("error", error.toString().take(300)).toString()
    }

    /** Python's answer to a request that the page made with fetch(), in the form of a server's answer. */
    private fun fromPython(request: WebResourceRequest): WebResourceResponse = try {
        val url = request.url
        val asked = JSONObject(request.requestHeaders ?: emptyMap<String, String>()).toString()
        val result = JSONObject(python("fetch", request.method, url.path ?: "", url.encodedQuery ?: "", asked))
        answer(result.getInt("status"), result.getString("type"), result.getString("body"))
    } catch (error: Throwable) {
        Log.e(TAG, "no answer from Python", error)
        answer(500, "text/plain", error.toString())
    }

    private fun answer(status: Int, type: String, body: String): WebResourceResponse {
        val phrase = if (status < 400) "OK" else "Error"
        val headers = mapOf("Cache-Control" to "no-store")
        return WebResourceResponse(type, "utf-8", status, phrase, headers, ByteArrayInputStream(body.toByteArray()))
    }

    /**
     * The page's results, read out of the page: a line of the log for each way of asking, and one for all.
     * Says whether the page reached Python and got its answer back, by a call or by a message.
     */
    private fun report(value: String?, seconds: Double): Boolean {
        try {
            val kept = JSONTokener(value ?: "null").nextValue() as? String
                ?: throw IllegalStateException("the page kept no results: $value")
            val results = JSONObject(kept)
            val line = JSONObject().put("ok", false).put("seconds", seconds)
            for (way in WAYS) {
                val result = results.optJSONObject(way)
                line.put(way, result?.optBoolean("ok") ?: false)
                say("webview $way", result ?: JSONObject().put("ok", false).put("error", "not tried"))
            }
            val ok = line.optBoolean("interface") || line.optBoolean("messages")
            line.put("ok", ok)
            line.put("finished", results.optBoolean("done"))
            say("webview bridge", line)
            return ok
        } catch (error: Throwable) {
            Log.e(TAG, "the page's results could not be read", error)
            say("webview bridge", "ok" to false, "error" to error.toString().take(300))
            return false
        }
    }

    /** A function of bridge.py, called from whichever thread asks: Python lets one of them in at a time. */
    private fun python(function: String, vararg values: Any): String =
        Python.getInstance().getModule("bridge").callAttr(function, *values).toString()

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
        val line = JSONObject()
        for ((name, value) in values) {
            line.put(name, value)
        }
        say(what, line)
    }

    private fun say(what: String, values: JSONObject) {
        val line = JSONObject().put("kind", "host").put("what", what)
        for (name in values.keys()) {
            line.put(name, values.get(name))
        }
        Log.i(TAG, "PYPROBE $line")
    }

    private fun since(mark: Long) = thousandths((SystemClock.elapsedRealtimeNanos() - mark) / 1e9)

    private fun thousandths(seconds: Double) = round(seconds * 1000) / 1000

    companion object {
        private const val TAG = "PyProbe"

        // The address that Android keeps for an app's own files. Nothing is asked of a network for it.
        private const val ORIGIN = "https://appassets.androidplatform.net"
        private val WAYS = listOf("interface", "messages", "fetch", "starlette", "post", "missing")

        // One run in a process, also when the system makes the screen anew.
        private val started = AtomicBoolean(false)
    }
}

/** What the page's JavaScript may call. Android runs these on a thread of its own, and the page waits there. */
class PageCalls(private val asked: (String) -> String, private val finished: () -> Unit) {
    @JavascriptInterface
    fun ask(question: String): String = asked(question)

    @JavascriptInterface
    fun done() {
        finished()
    }
}
