package app.boxscan.phone

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjection
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import app.boxscan.core.Checklist
import app.boxscan.core.Manifest
import app.boxscan.core.ScanFile
import app.boxscan.core.ScanProgress
import app.boxscan.core.ScanRunner
import app.boxscan.core.Signals
import app.boxscan.core.described
import java.io.File
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale

/** A scan file in the app's own folder, which the phone's file picker shows as "박스 스캔". */
data class SavedScan(val file: File, val manifest: Manifest) {
    val id: String get() = file.name

    /** "12월 23일 (화) 오후 2:05" */
    val title: String
        get() = runCatching { Instant.parse(manifest.created).atZone(ZoneId.systemDefault()).format(DAY) }
            .getOrDefault(file.nameWithoutExtension)

    val summary: String
        get() {
            val all = manifest.pokemon.size
            val complete = manifest.pokemon.count { it.complete }
            val count = when {
                all == 0 -> "읽은 포켓몬 없음"
                complete == all -> "${all}마리 다 읽음"
                else -> "${all}마리 중 ${complete}마리 다 읽음"
            }
            return "$count · ${manifest.seconds.spelled}"
        }

    private companion object {
        val DAY: DateTimeFormatter = DateTimeFormatter.ofPattern("M월 d일 (E) a h:mm", Locale.KOREAN)
    }
}

/**
 * Runs a scan from the start button to the saved file. Everything here happens on the main thread; the values that
 * the screens show are Compose state.
 */
class ScanModel(private val context: Context) {
    enum class Phase { Home, Starting, Scanning, Saving }

    var phase by mutableStateOf(Phase.Home)
        private set
    var pokemon by mutableStateOf<List<Checklist>>(emptyList())
        private set
    var missed by mutableStateOf<Checklist?>(null)
        private set

    /** The game is in front, so the screen is being read. */
    var reading by mutableStateOf(false)
        private set

    /** SystemClock.elapsedRealtime() when the scan began. */
    var started by mutableStateOf<Long?>(null)
        private set
    var saved by mutableStateOf<List<SavedScan>>(emptyList())
        private set

    /** Why the last scan did not start or ended by itself. */
    var message by mutableStateOf<String?>(null)
    var opened by mutableStateOf<SavedScan?>(null)

    /** Not remembered: it is about this one scan. */
    var allShiny by mutableStateOf(false)

    /** The user allowed "다른 앱 위에 표시", which the window over the game needs. */
    var windowAllowed by mutableStateOf(false)
        private set

    private val settings = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private var soundOn by mutableStateOf(settings.getBoolean("sound", true))
    private var chosenShape by mutableStateOf(
        StatusWindow.Shape.entries.firstOrNull { it.name == settings.getString("window", null) }
            ?: StatusWindow.Shape.Small,
    )

    var sound: Boolean
        get() = soundOn
        set(value) {
            soundOn = value
            settings.edit().putBoolean("sound", value).apply()
        }

    var shape: StatusWindow.Shape
        get() = chosenShape
        set(value) {
            chosenShape = value
            settings.edit().putString("window", value.name).apply()
        }

    /** The system's question about notices is put once; the scan runs without them too. */
    var askedForNotices: Boolean
        get() = settings.getBoolean("asked_for_notices", false)
        set(value) = settings.edit().putBoolean("asked_for_notices", value).apply()

    val window = StatusWindow(context)

    private val main = Handler(Looper.getMainLooper())
    private val sounds = Sounds()
    private var signals = Signals()
    private var shown: StatusWindow.State? = null
    private var capture: ScreenCapture? = null
    private var runner: ScanRunner? = null
    private var reader: TextReader? = null
    private var device: DeviceWatch? = null
    private var file: File? = null
    private var release: (() -> Unit)? = null  // lets the service go

    /** One of the app's own screens can be seen. */
    private var front = false

    /** What was shared can be seen. With one app shared, it cannot while the user is somewhere else. */
    private var contentVisible = true

    init {
        window.noted = { state, size ->
            runner?.measure {
                it.window = state
                if (size != null) it.windowSize = size
            }
        }
        recover()
        refresh()
    }

    // A scan

    /** The start button. True when the system's window for choosing what to share may open now. */
    fun start(): Boolean {
        if (phase != Phase.Home) return false
        message = null
        pokemon = emptyList()
        missed = null
        signals = Signals()
        shown = null
        contentVisible = true
        phase = Phase.Starting
        return true
    }

    /** The answer of the system's window. */
    fun shared(result: Int, data: Intent?) {
        if (phase != Phase.Starting) return
        if (result != Activity.RESULT_OK || data == null) {  // the user closed it
            phase = Phase.Home
            return
        }
        try {
            context.startForegroundService(ScanService.start(context, result, data))
        } catch (error: Exception) {
            fail("화면 읽기를 시작하지 못했습니다: ${error.described}")
        }
    }

    /** From the service, once the system lets it capture. `release` lets the service go when the scan is over. */
    fun capture(projection: MediaProjection, release: () -> Unit) {
        if (phase != Phase.Starting) {
            projection.stop()
            release()
            return
        }
        this.release = release
        try {
            sounds.begin()
            val created = Instant.now().truncatedTo(ChronoUnit.SECONDS)
            val name = "박스 스캔 " + STAMP.format(created.atZone(ZoneId.systemDefault()))
            val reader = TextReader()
            this.reader = reader
            val runner = ScanRunner(
                File(ScanFiles.working(context), name),
                Manifest(
                    app = "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})",
                    system = "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
                    recognizer = "", created = DateTimeFormatter.ISO_INSTANT.format(created), allShiny = allShiny,
                ),
                reader, Pictures,
            ) { Process.getElapsedCpuTime() / 1000.0 }
            runner.changed = { found -> main.post { update(found) } }
            runner.limit = {
                main.post { finish("10분을 다 읽어서 저장했습니다. 이어서 하려면 다시 시작해 주세요.", alone = true) }
            }
            this.runner = runner
            file = File(ScanFiles.folder(context).apply { mkdirs() }, name + ScanFile.SUFFIX)
            window.prepare(shape)
            runner.measure { it.device = "${Build.MANUFACTURER} ${Build.MODEL}" }

            val capture = ScreenCapture(context, projection)
            capture.screen = runner::offer
            capture.ended = { end -> main.post { captureEnded(end) } }
            capture.visible = { visible ->
                main.post {
                    contentVisible = visible
                    lookAgain()
                }
            }
            capture.source = { source -> runner.measure { it.source = source } }
            this.capture = capture
            capture.start()

            phase = Phase.Scanning
            started = SystemClock.elapsedRealtime()
            device = DeviceWatch(context, runner)
            show(StatusWindow.State())
            lookAgain()
        } catch (error: Exception) {
            fail("스캔을 준비하지 못했습니다: ${error.described}")
        }
    }

    fun stop() {
        if (phase == Phase.Scanning) finish(null, alone = false)
    }

    /** The scan did not get going. What was made for it is taken away again. */
    fun fail(reason: String?) {
        if (phase != Phase.Starting && phase != Phase.Scanning) return
        message = reason
        phase = Phase.Home
        reading = false
        started = null
        capture?.stop()
        capture = null
        device?.stop()
        device = null
        window.close()
        sounds.end()
        val runner = runner
        val file = file
        val reader = reader
        this.runner = null
        this.reader = null
        if (runner != null && file != null) {
            runner.finish(file) {
                file.delete()
                reader?.close()
            }
        } else {
            reader?.close()
        }
        release?.invoke()
        release = null
    }

    /** From the app: one of its screens came in front or the last one left. */
    fun appIsInFront(front: Boolean) {
        this.front = front
        if (front) refresh()
        lookAgain()
    }

    private fun captureEnded(end: CaptureEnd) {
        when (phase) {
            Phase.Starting -> fail(if (end.byUser) null else end.message)
            Phase.Scanning -> finish(end.message + " 읽은 데까지 저장했습니다.", alone = true)
            Phase.Home, Phase.Saving -> Unit
        }
    }

    /** Read only while the game is in front. This app's own screens name the same values as the game's. */
    private fun lookAgain() {
        if (phase != Phase.Scanning) return
        reading = !front && contentVisible
        runner?.read(reading)
        window.visible(!front)
    }

    private fun update(found: List<Checklist>) {
        pokemon = found
        if (phase != Phase.Scanning) return
        val progress = ScanProgress.of(found) ?: return
        val signal = signals.next(progress)
        missed = signal.missed
        val tone = when (signal.sound) {
            Signals.Sound.Tick -> Sounds.Tone.Tick
            Signals.Sound.Chime -> Sounds.Tone.Chime
            Signals.Sound.Missed -> Sounds.Tone.Missed
            null -> null
        }
        if (sound && tone != null) sounds.play(tone)
        show(progress.current.state(missed))
    }

    private fun show(state: StatusWindow.State) {
        if (state == shown) return
        shown = state
        window.show(state)
    }

    /** `alone`: the scan ended without the user asking for it in this app, so a sound says so. */
    private fun finish(reason: String?, alone: Boolean) {
        val runner = runner
        val file = file
        if (phase != Phase.Scanning || runner == null || file == null) return
        phase = Phase.Saving
        reading = false
        started = null
        message = reason
        if (alone && sound) sounds.play(Sounds.Tone.Ended)
        device?.stop()
        device = null
        runner.measure { it.stopped = reason ?: "사용자가 중지" }
        capture?.stop()
        capture = null
        window.close()
        // The service stays until the file is written: the screens still waiting are read first, behind the game.
        runner.finish(file) { result ->
            main.post {
                this.runner = null
                reader?.close()
                reader = null
                phase = Phase.Home
                sounds.end()
                refresh()
                ScanFiles.changed(context)
                val error = result.exceptionOrNull()
                if (error == null) {
                    opened = saved.firstOrNull { it.file.name == file.name }
                } else {
                    message = "저장하지 못했습니다: ${error.described}"
                }
                release?.invoke()
                release = null
            }
        }
    }

    // Saved files

    /** Looks again at what the user may have changed outside the app: the files and the window's permission. */
    fun refresh() {
        windowAllowed = Settings.canDrawOverlays(context)
        val files = ScanFiles.folder(context).listFiles { file -> file.name.endsWith(ScanFile.SUFFIX) } ?: emptyArray()
        saved = files.mapNotNull { file -> runCatching { SavedScan(file, ScanFile.manifest(file)) }.getOrNull() }
            .sortedByDescending { it.manifest.created }
    }

    fun delete(scan: SavedScan) {
        scan.file.delete()
        opened = null
        refresh()
        ScanFiles.changed(context)
    }

    /** A scan the app was stopped in the middle of: what was read until then becomes a file. */
    private fun recover() {
        for (folder in ScanFiles.working(context).listFiles() ?: emptyArray()) {
            val manifest = File(folder, ScanFile.MANIFEST)
            val found = runCatching { Manifest.decoded(manifest.readBytes()) }.getOrNull()
            if (found != null && found.seconds > 0) {
                found.measured.stopped = "앱이 도중에 꺼짐"
                val packed = runCatching {
                    manifest.writeBytes(found.encoded())
                    val scans = ScanFiles.folder(context).apply { mkdirs() }
                    ScanFile.pack(folder, File(scans, folder.name + ScanFile.SUFFIX))
                }
                if (packed.isSuccess) message = "지난 스캔 도중에 앱이 꺼졌습니다. 그때까지 읽은 것은 아래에 저장해 두었습니다."
            }
            folder.deleteRecursively()
        }
    }

    /** Made-up scans, for looking at the screens without a game (debug builds only, see Pretend). */
    fun pretend(pokemon: List<Checklist>, missed: Checklist? = null) {
        this.pokemon = pokemon
        this.missed = missed
        phase = Phase.Scanning
        started = SystemClock.elapsedRealtime() - 72_000
        window.prepare(shape)
        pokemon.lastOrNull()?.let { show(it.state(missed)) }
    }

    private companion object {
        val STAMP: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HHmmss", Locale.ROOT)
    }
}

val Checklist.Screen.title: String
    get() = when (this) {
        Checklist.Screen.Detail -> "상세"
        Checklist.Screen.Moves -> "기술"
        Checklist.Screen.Appraisal -> "조사"
        Checklist.Screen.MaxMoves -> "맥스"
    }

/** What the window over the game shows of a Pokémon. */
fun Checklist.state(missed: Checklist?) = StatusWindow.State(
    name = name,
    screens = Checklist.Screen.entries.filter { it in wanted || it == Checklist.Screen.Moves }
        .map { StatusWindow.Mark(it.title, it in read) },
    complete = complete,
    missed = missed?.let { one -> "앞 포켓몬: ${one.missing.joinToString("·") { it.title }} 못 읽음" },
    count = number,
)

/** Seconds as "3분 12초". */
val Double.spelled: String
    get() {
        val seconds = toInt()
        return if (seconds < 60) "${seconds}초" else "${seconds / 60}분 ${seconds % 60}초"
    }
