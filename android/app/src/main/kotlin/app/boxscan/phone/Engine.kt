package app.boxscan.phone

import android.content.Context
import android.os.SystemClock
import android.util.Log
import app.boxscan.core.DataFolder
import app.boxscan.core.Place
import app.boxscan.core.described
import com.chaquo.python.PyException
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream

/**
 * The computer's program (boxscan/, Python) inside the app, and the data folder it works on. No server's socket is
 * opened: a screen's request goes to Python as a function call and the answer comes back the same way
 * (boxscan/server/phone.py). The folder begins as the seed that the app was built with (app/build.gradle.kts), and from
 * then on it is the phone's own (DataFolder). Python alone goes to the internet, for the lists of what goes on in the
 * game.
 */
class Engine(private val context: Context) {
    /** What Python says when it has started (phone.start). */
    @Serializable
    data class Info(
        val python: String,
        /** Where the first profile's pages are: "/p/p-12ab34/". */
        val home: String,
        val profiles: Int,
        val reference: String? = null,
    )

    class Started(
        val info: Info,
        /** What the data was made from. */
        val seed: DataFolder.Seed,
        /** Seconds until the data folder was up to date, until Python ran, until the program was ready after that. */
        val planting: Double,
        val loading: Double,
        val preparing: Double,
        /** Python's own files were unpacked in this start: the first one of an install takes longer. */
        val first: Boolean,
    )

    /** One timed recommendation (phone.measure). */
    @Serializable
    data class Timed(
        val runs: List<Run>,
        /** How many Pokémon the box has. */
        val box: Int,
        val party: List<String>,
        val detail: String? = null,
    ) {
        @Serializable
        data class Run(val seconds: Double, val status: Int)
    }

    class Answer(val status: Int, val headers: List<Pair<String, String>>, val body: ByteArray) {
        val good: Boolean get() = status in 200..299

        fun header(name: String): String? = headers.firstOrNull { it.first.equals(name, ignoreCase = true) }?.second

        /** Why it was refused, in the program's words. */
        val refusal: String
            get() = runCatching {
                Json.parseToJsonElement(String(body)).jsonObject.getValue("detail").jsonPrimitive.content
            }.getOrDefault("앱의 Python이 요청을 받지 못했습니다($status).")

        /** The name of the file that the answer is: attachment; filename*=UTF-8''… */
        val name: String?
            get() {
                val parts = header("content-disposition")?.split(";")?.map { it.trim() } ?: return null
                fun part(begin: String) =
            parts.firstOrNull { it.startsWith(begin, ignoreCase = true) }?.drop(begin.length)
                return part("filename*=utf-8''")?.let { Place.decoded(it) } ?: part("filename=")?.trim('"')
            }
    }

    /** Where the program keeps the boxes and the scans it has read. */
    val data = File(context.filesDir, "data")

    private val folder = DataFolder(data)
    private lateinit var program: PyObject

    /** Starts Python, once; a later call gives the first result. It takes seconds: not on the main thread. */
    val started: Result<Started> by lazy {
        // Python takes the thread that starts it as its main one, and loading modules goes deep: a thread of its own
        // with a stack as large as a computer gives, which stays as long as the app.
        val done = java.util.concurrent.ArrayBlockingQueue<Result<Started>>(1)
        val thread = Thread(null, {
            done.add(runCatching { begin() }.onFailure { Log.e(TAG, "Python did not start", it) })
            while (true) Thread.sleep(3_600_000)
        }, "Python", STACK)
        thread.isDaemon = true
        thread.start()
        done.take()
    }

    private fun begin(): Started {
        var mark = SystemClock.elapsedRealtimeNanos()
        fun passed(): Double {
            val now = SystemClock.elapsedRealtimeNanos()
            return ((now - mark) / 1e9).also { mark = now }
        }
        val planted = folder.plant(Seed(context))
        val planting = passed()
        val first = !File(context.filesDir, "chaquopy").exists()
        if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        program = Python.getInstance().getModule("boxscan.platforms.android")
        val loading = passed()
        val asked = buildJsonObject {
            put("data", data.path)
            put("origin", ORIGIN)
        }
        val info = decode(Info.serializer(), call("start", asked))
        return Started(info, planted.seed, planting, loading, passed(), first)
    }

    /**
     * One of the functions of boxscan/server/phone.py: bytes in, bytes out. From any thread; it waits. An error of
     * Python's comes as one that everybody who asks something here is ready for.
     */
    private fun call(function: String, asked: ByteArray): ByteArray = try {
        program.callAttr("call", function, asked).toJava(ByteArray::class.java)
    } catch (error: PyException) {
        throw IOException("앱의 Python에서 난 오류: ${error.message}", error)
    }

    private fun call(function: String, asked: JsonObject): ByteArray = call(function, asked.toString().toByteArray())

    /**
     * One request of a screen: a line of JSON, a line feed and the body, both ways. It waits while Python works. With
     * an `id` that no other one has, it can be given up meanwhile.
     */
    fun request(
        method: String, target: String, headers: List<Pair<String, String>> = emptyList(), body: ByteArray = NOTHING,
        id: String? = null,
    ): Answer {
        val head = buildJsonObject {
            put("id", id)
            put("method", method)
            put("target", target)
            put("headers", JsonArray(headers.map { (name, value) ->
                JsonArray(listOf(JsonPrimitive(name), JsonPrimitive(value)))
            }))
        }
        return request(method, target, head.toString().toByteArray() + LINE_FEED + body)
    }

    /** The same for a request that is packed already, with `method` and `target` in it. */
    fun request(method: String, target: String, packed: ByteArray): Answer = try {
        val began = SystemClock.elapsedRealtimeNanos()
        val answered = call("request", packed)
        if (BuildConfig.DEBUG) {
            val passed = (SystemClock.elapsedRealtimeNanos() - began) / 1_000_000
            Log.d(TAG, "$method $target: ${answered.size} bytes in $passed ms")
        }
        val cut = answered.indexOf(LINE_FEED)
        if (cut < 0) throw IOException("Python의 답을 읽지 못함")
        val said = Json.parseToJsonElement(String(answered, 0, cut)).jsonObject
        val status = said.getValue("status").jsonPrimitive.content.toInt()
        val pairs = said.getValue("headers").jsonArray.map { pair ->
            pair.jsonArray.let { it[0].jsonPrimitive.content to it[1].jsonPrimitive.content }
        }
        if (status in 200..299 && Place.changes(method, target)) folder.changed(by = target)
        Answer(status, pairs, answered.copyOfRange(cut + 1, answered.size))
    } catch (error: Exception) {
        Log.e(TAG, "no answer to $method $target", error)
        refused(500, error.described)
    }

    /** How far a calculation is: 3 of 8. `of` is 0 as long as that is not known. */
    @Serializable
    data class Progress(val done: Int = 0, val of: Int = 0)

    /** How far the calculation is that this request waits for (phone.progress). */
    fun progress(id: String): Progress = decode(Progress.serializer(), call("progress", named(id)))

    /** Nobody waits for the answer to this request any more: what it calculates ends soon (phone.give_up). */
    fun giveUp(id: String) {
        call("give_up", named(id))
    }

    private fun named(id: String) = buildJsonObject { put("id", id) }

    /**
     * Tells Python whether the user has the app before them and whether it reads screens (phone.attend). True when it
     * may now do by itself what nobody has asked for: fetch new lists, calculate recommendations ahead.
     */
    fun attend(shown: Boolean, scanning: Boolean): Boolean {
        val told = buildJsonObject {
            put("shown", shown)
            put("scanning", scanning)
        }
        return decode(Attending.serializer(), call("attend", told)).atWork
    }

    @Serializable
    private class Attending(@SerialName("at_work") val atWork: Boolean)

    /** One of the program's answers as a value. When it refuses, what it says is the error. */
    fun <T> ask(
        kind: DeserializationStrategy<T>, target: String, method: String = "GET", sending: JsonObject? = null,
    ): T {
        val type = if (sending == null) emptyList() else listOf("Content-Type" to "application/json")
        val answer = request(method, target, type, sending?.toString()?.toByteArray() ?: NOTHING)
        if (!answer.good) throw Refused(answer.refusal)
        return decode(kind, answer.body)
    }

    /**
     * Gives Python a scan file to read for that profile's box (phone.take), and gets the scan's id in the program. It
     * answers at once and reads in the background; asked again for the same file it gives the same scan.
     */
    fun take(file: File, profile: String): String {
        val taken = decode(Taken.serializer(), call("take", buildJsonObject {
            put("path", file.path)
            put("profile", profile)
        }))
        return taken.id ?: throw Refused(taken.detail ?: "스캔 파일을 열지 못했습니다.")
    }

    @Serializable
    private class Taken(
        val id: String? = null,
        val detail: String? = null,
        @SerialName("new") val fresh: Boolean = false,
    )

    /** Times one raid recommendation for the first profile's box, as a screen asks for one. It waits for it. */
    fun measure(species: String, tier: String): Timed = decode(Timed.serializer(), call("measure", buildJsonObject {
        put("species", species)
        put("tier", tier)
        put("runs", 1)
    }))

    /** What the program says when it does not do something, for the user to read. */
    class Refused(message: String) : IOException(message)

    /** The seed that the build has put into the app's own file (app/build.gradle.kts). */
    private class Seed(private val context: Context) : DataFolder.Source {
        override fun children(folder: String): List<String> =
            context.assets.list(if (folder.isEmpty()) ROOT else "$ROOT/$folder").orEmpty().toList()

        override fun open(name: String): InputStream? = try {
            context.assets.open("$ROOT/$name")
        } catch (_: FileNotFoundException) {
            null  // a folder, or nothing
        }

        private companion object {
            const val ROOT = "seed"
        }
    }

    companion object {
        /** The address that Android keeps for an app's own pages. Nothing is asked of a network for it. */
        const val ORIGIN = "https://appassets.androidplatform.net"

        fun refused(status: Int, detail: String) = Answer(
            status, listOf("content-type" to "application/json"),
            buildJsonObject { put("detail", detail) }.toString().toByteArray(),
        )

        private const val TAG = "BoxScan"
        private const val STACK = 16L shl 20
        private const val LINE_FEED = '\n'.code.toByte()
        private val NOTHING = ByteArray(0)
        private val json = Json { ignoreUnknownKeys = true }

        private fun <T> decode(kind: DeserializationStrategy<T>, text: ByteArray): T =
        json.decodeFromString(kind, String(text))
    }
}
