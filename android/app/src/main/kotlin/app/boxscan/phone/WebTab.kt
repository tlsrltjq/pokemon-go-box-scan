package app.boxscan.phone

import android.annotation.SuppressLint
import android.app.Activity
import android.graphics.Bitmap
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.View
import android.view.ViewGroup
import android.webkit.ConsoleMessage
import android.webkit.JsPromptResult
import android.webkit.JsResult
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import app.boxscan.core.Part
import app.boxscan.core.Place
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.io.ByteArrayInputStream
import java.net.URI
import java.util.concurrent.Executors
import kotlin.math.roundToInt

/**
 * One web view with a page of the program in it. It stays, so a tab is where the user left it when another one was
 * open. Its links may lead to another tab, to the phone's browser or to a file; what a page asks the user is asked by
 * the app. On the main thread.
 */
class WebTab(val part: Part, private val program: Program) {
    /** The recommendations that the page waits for. */
    val calculations = Calculations(program.engine, program.scope)

    /** The page that is shown, as in Part.pages: a link on a page leads to its neighbour too. */
    var page by mutableStateOf("")
        private set

    /** The page's own heading is out of sight, so the bar above has to say what this is. */
    var scrolled by mutableStateOf(false)
        private set

    /** There is no page to see yet: it is on its way. */
    var empty by mutableStateOf(true)

    /** Something was changed elsewhere since this page was read. */
    var stale = false

    /** Where the page is; null until the tab was opened. A view that was taken away begins there again. */
    var address by mutableStateOf<String?>(null)
        private set

    /** What the user had on the screen when they left the page, in its own words (bridge.js). */
    private var left: String? = null

    /** The page that is on its way is the one that was there, read again. */
    private var again = false

    /** The page that the tab begins with. */
    private var first = part.pages[0].path

    /** Compose state too: when Android has taken the pages' process away, the screen asks for a new view. */
    private var view by mutableStateOf<WebView?>(null)
    private var here: Activity? = null

    /** What the scripts of the page did not manage, for the app's tests. */
    internal val problems = mutableListOf<String>()

    /** Opens the page to begin with, unless the tab was opened for another one. */
    fun begin() {
        if (address == null) go(first)
    }

    /** Opens the tab's first page, of the profile that is shown now. */
    fun home() = go(part.pages[0].path)

    /** One of the tab's pages. While the program is starting there is none yet: the tab begins with this one then. */
    fun go(path: String) {
        if (program.started != null) return load(Engine.ORIGIN + program.home + path)
        first = path
        page = path
    }

    fun load(url: String) {
        val before = address
        address = url
        stale = false
        left = null
        problems.clear()
        val view = view ?: return
        // Another place on the page that is open already is no new page for a web view, but the box opens the Pokémon
        // that its address names when it is read.
        val place = url.substringAfter('#', "")
        if (before != null && place.isNotEmpty() && Place.target(before) == Place.target(url)) {
            view.evaluateJavascript("location.hash = ${JsonPrimitive(place)}; location.reload()", null)
        } else {
            view.loadUrl(url)
        }
    }

    /**
     * The first press goes up to the top of the page, one there goes to the tab's first page. After the user has
     * stopped today's bosses it goes on with them instead (freshen).
     */
    fun backToTheStart() {
        val view = view ?: return
        left = null
        if (view.scrollY > 0) {
            view.evaluateJavascript("boxscanStay(null); scrollTo({ top: 0, behavior: 'smooth' })", null)
        } else if (page != part.pages[0].path && !calculations.halted) {
            home()
        }
    }

    /**
     * Reads the page again when something was changed elsewhere meanwhile. The user finds it where they left it. For the
     * rest of a list that was stopped the page that is there asks: a new one would not know the weather and the other
     * things that the user has chosen for it.
     */
    fun freshen() {
        if (stale) {
            stale = false
            again = true
            view?.reload()
        } else if (calculations.halted) {
            val ask = "document.querySelector('#raids-form').requestSubmit()"
            view?.evaluateJavascript("boxscanStay($left); $ask", null)
        }
    }

    /** The phone's way back on this page: closes what lies over it, or else does `otherwise`. */
    fun back(otherwise: () -> Unit) {
        val view = view ?: return otherwise()
        view.evaluateJavascript("window.boxscanBack?.() ?? false") { closed -> if (closed != "true") otherwise() }
    }

    /** For the app's tests: what a script on the page comes to, as JSON; null when there is no page. */
    internal fun evaluate(script: String, seen: (String?) -> Unit) {
        view?.evaluateJavascript(script, seen) ?: seen(null)
    }

    /** For the app's tests: the pages' process ends, as when Android needs its memory. */
    internal fun crash() = view?.loadUrl("chrome://crash")

    // The view

    /** The view in this place on the screen, made anew when there is none; `letters` is how large the user has them. */
    fun show(place: FrameLayout, activity: Activity, letters: Float, visible: Boolean) {
        if (address == null || !ready) return  // AppScreen says what to do about a web view that is too old
        if (here !== activity) leave()
        val view = view ?: make(activity).also { made ->
            here = activity
            view = made
            again = true
            address?.let(made::loadUrl)
        }
        if (view.parent !== place) {
            (view.parent as? ViewGroup)?.removeView(view)
            val whole = ViewGroup.LayoutParams.MATCH_PARENT
            place.addView(view, FrameLayout.LayoutParams(whole, whole))
        }
        view.settings.textZoom = (letters * 100).roundToInt()
        // Not GONE: a page may be read before its tab is opened, and it is laid out for the size that it will have.
        view.visibility = if (visible) View.VISIBLE else View.INVISIBLE
        // For a web view a page is seen as long as the app is, whichever tab is open. Told so, it waits with what can
        // wait (document.hidden): the look for new lists, bosses that are still to be calculated.
        if (visible) view.onResume() else view.onPause()
    }

    /** The activity goes, and a web view belongs to one. The page is read again in the next one. */
    fun leave() {
        val gone = view ?: return
        view = null
        here = null
        calculations.leave()
        empty = true
        scrolled = false
        (gone.parent as? ViewGroup)?.removeView(gone)
        gone.destroy()
    }

    // The program's own pages, and no others get in. `ready` has asked for the features.
    @SuppressLint("SetJavaScriptEnabled", "RequiresFeature")
    private fun make(activity: Activity): WebView {
        keepOffTheInternet()
        val view = WebView(activity)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true  // the pages remember how a list is sorted and what is folded
            blockNetworkLoads = true  // all that a page has comes from the program (shouldInterceptRequest)
        }
        // The phone's service that fills in names and passwords has nothing to do with a Pokémon's numbers.
        view.importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS
        view.setBackgroundColor(activity.getColor(R.color.ground))
        view.webViewClient = Client()
        view.webChromeClient = Questions()
        // Reached when a page offers a file without saying so in its link (bridge.js).
        view.setDownloadListener { url, _, _, _, _ -> program.offer(url) }
        view.setOnScrollChangeListener { _, _, y, _, _ ->
            scrolled = y > HEADING * activity.resources.displayMetrics.density
        }
        // The bars and the keyboard are cut off around the view (AppScreen); the page need not know of them.
        ViewCompat.setOnApplyWindowInsetsListener(view) { _, _ -> WindowInsetsCompat.CONSUMED }
        WebViewCompat.addWebMessageListener(view, "boxscanApp", setOf(Engine.ORIGIN), ::heard)
        WebViewCompat.addDocumentStartJavaScript(view, bridge(activity), setOf(Engine.ORIGIN))
        return view
    }

    private fun bridge(activity: Activity): String =
        activity.assets.open("bridge.js").use { String(it.readBytes()) }

    // What a page asks the program for

    /** A message of bridge.js: a request with its body, or a word about the page itself. */
    @SuppressLint("RequiresFeature")  // `ready` has asked for them
    private fun heard(
        view: WebView, message: WebMessageCompat, from: Uri, main: Boolean, reply: JavaScriptReplyProxy,
    ) {
        if (message.type != WebMessageCompat.TYPE_ARRAY_BUFFER) {
            val said = Json.parseToJsonElement(message.data ?: "{}").jsonObject
            said["file"]?.let { program.offer(it.jsonPrimitive.content) }
            // A page that is being read again is left too, but not by the user.
            said["left"]?.let { if (!again) left = it.toString() }
            if ("begun" in said) begun()
            return
        }
        val sent = message.arrayBuffer
        val head = Json.parseToJsonElement(String(sent, 0, sent.indexOf('\n'.code.toByte()))).jsonObject
        val (id, method, target) = listOf("id", "method", "target").map { head.getValue(it).jsonPrimitive.content }
        calculations.refusal(target)?.let { return reply.postMessage(packed(id, it)) }
        val long = Place.calculates(target)
        if (long) calculations.begin(id, target) { reply.postMessage(packed(id, it)) }
        ASKED.execute {
            // As it came, without a copy: a backup can be a third of the memory that Android gives an app.
            val answer = program.engine.request(method, target, sent)
            val packed = packed(id, answer)
            MAIN.post {
                if (answer.good && Place.changes(method, target)) program.changed(this)
                if (!long || calculations.end(id)) reply.postMessage(packed)
            }
        }
    }

    /** A page begins: the one that was there where the user left it, another one at its top. */
    private fun begun() {
        if (again) view?.evaluateJavascript("boxscanStay($left)", null) else left = null
        again = false
    }

    /** An answer as bridge.js takes it. */
    private fun packed(id: String, answer: Engine.Answer): ByteArray {
        val said = buildJsonObject {
            put("id", id)
            put("status", answer.status)
            put("headers", JsonArray(answer.headers.map { (name, value) ->
                JsonArray(listOf(JsonPrimitive(name), JsonPrimitive(value)))
            }))
        }
        return said.toString().toByteArray() + '\n'.code.toByte() + answer.body
    }

    private inner class Client : WebViewClient() {
        /** A page, a script, a style sheet or a picture. On a thread of the web view. */
        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
            val url = request.url.toString()
            if (!inside(url)) return response(Engine.refused(404, "앱의 화면은 인터넷에 접속하지 않습니다."))
            val answer = program.engine.request(request.method, Place.target(url), request.requestHeaders.toList())
            // A web view takes no redirect from an app, so a small page goes on to the new address.
            val moved = answer.header("location")
            if (answer.status in 300..399 && moved != null) {
                val next = JsonPrimitive(Engine.ORIGIN + Place.target(URI(url).resolve(moved).toString()))
                val page = "<!doctype html><meta charset=\"utf-8\"><script>location.replace($next)</script>"
                val kind = listOf("content-type" to "text/html; charset=utf-8")
                return response(Engine.Answer(200, kind, page.toByteArray()))
            }
            return response(answer)
        }

        private fun response(answer: Engine.Answer): WebResourceResponse {
            val kind = answer.header("content-type").orEmpty().split(";").map { it.trim() }
            val charset = kind.firstOrNull { it.startsWith("charset=", ignoreCase = true) }?.substringAfter('=')
            val reason = if (answer.good) "OK" else "Refused"
            return WebResourceResponse(
                kind[0].ifEmpty { "application/octet-stream" }, charset, answer.status, reason, answer.headers.toMap(),
                ByteArrayInputStream(answer.body),
            )
        }

        /** Where a link leads. True when it does not stay in this view. */
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val url = request.url.toString()
            if (inside(url)) return request.isForMainFrame && program.follow(url, this@WebTab)
            // A link out to the web (where the game data comes from) opens in the phone's browser, when it was tapped.
            val web = request.url.scheme in setOf("https", "http")
            if (web && request.hasGesture()) program.doors?.openOutside(request.url)
            return true
        }

        override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
            calculations.leave()
        }

        /** The address of the page, also when only what is behind its # has changed. */
        override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
            if (!inside(url)) return
            address = url
            (Place.of(url).kind as? Place.Kind.Page)?.let { page = it.path }
        }

        override fun onPageCommitVisible(view: WebView, url: String) {
            empty = false
        }

        /** A page that is read before its tab is opened is not drawn yet, but it is there. */
        override fun onPageFinished(view: WebView, url: String) {
            if (inside(url)) empty = false
        }

        /** Android takes the memory of the pages when it needs it. They are read again when they are looked at. */
        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            Log.w(TAG, "the pages' process ended${if (detail.didCrash()) ": it crashed" else ""}")
            leave()
            program.lost()
            return true  // the app goes on
        }
    }

    /** What a page asks the user (alert, confirm, prompt, a file). A web view would name an address over it. */
    private inner class Questions : WebChromeClient() {
        override fun onJsAlert(view: WebView, url: String, message: String, result: JsResult): Boolean {
            program.ask(Question(message, cancel = false) { result.confirm() })
            return true
        }

        override fun onJsConfirm(view: WebView, url: String, message: String, result: JsResult): Boolean {
            program.ask(Question(message) { if (it == null) result.cancel() else result.confirm() })
            return true
        }

        override fun onJsPrompt(
            view: WebView, url: String, message: String, value: String?, result: JsPromptResult,
        ): Boolean {
            program.ask(Question(message, value ?: "") { if (it == null) result.cancel() else result.confirm(it) })
            return true
        }

        override fun onShowFileChooser(
            view: WebView, chosen: ValueCallback<Array<Uri>>, wanted: FileChooserParams,
        ): Boolean {
            val doors = program.doors ?: return false
            doors.chooseFile { file -> chosen.onReceiveValue(file?.let { arrayOf(it) }) }
            return true
        }

        override fun onConsoleMessage(message: ConsoleMessage): Boolean {
            if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR) {
                Log.e(TAG, "a page's script, ${message.sourceId()}:${message.lineNumber()}: ${message.message()}")
                problems += message.message()
            }
            return true
        }
    }

    companion object {
        private const val TAG = "BoxScan"

        /** From here on the heading of a page is behind the bar, in dp. */
        private const val HEADING = 56

        private val MAIN = Handler(Looper.getMainLooper())

        /** Python answers several at a time; one that calculates must not hold up the others. */
        private val ASKED = Executors.newCachedThreadPool { Thread(it, "boxscan.page") }

        private fun inside(url: String) = url.startsWith(Engine.ORIGIN + "/")

        /**
         * The engine of a web view asks Google by itself, whatever its settings say: what the fields of a page's forms
         * are for, so that it can fill them in (seen on 2026-12-29, once the app had the permission for its lists). All
         * that it wants from the internet goes to a port of this phone at which no app can listen, and so nowhere.
         */
        @SuppressLint("RequiresFeature")  // `ready` has asked for it
        private fun keepOffTheInternet() {
            val nowhere = ProxyConfig.Builder().addProxyRule("127.0.0.1:9").build()
            ProxyController.getInstance().setProxyOverride(nowhere, Runnable::run) {}
        }

        /** The phone's web view is new enough for the pages. It is an app of its own, which the Play store updates. */
        val ready: Boolean by lazy {
            listOf(
                WebViewFeature.WEB_MESSAGE_LISTENER, WebViewFeature.WEB_MESSAGE_ARRAY_BUFFER,
                WebViewFeature.DOCUMENT_START_SCRIPT, WebViewFeature.PROXY_OVERRIDE,
            ).all(WebViewFeature::isFeatureSupported)
        }
    }
}
