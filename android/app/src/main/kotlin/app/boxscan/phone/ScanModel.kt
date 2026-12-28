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
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import app.boxscan.core.Checklist
import app.boxscan.core.Manifest
import app.boxscan.core.ScanFile
import app.boxscan.core.ScanProgress
import app.boxscan.core.ScanRunner
import app.boxscan.core.ScanState
import app.boxscan.core.ScanWriter
import app.boxscan.core.Signals
import app.boxscan.core.described
import java.io.File
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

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

    /** Pictures whose text is still to be read: a slow phone gets behind, and reads the rest when the scan is over. */
    var unread by mutableIntStateOf(0)
        private set

    /** While saving: it is a scan from before, which the app was ended in the middle of. */
    var leftOver by mutableStateOf(false)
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
    private var service: ScanService? = null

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
        ScanService.clear(context)  // one may be left from an app that was ended while it saved
        takeUp()
        refresh()
    }

    // A scan

    /** The start button. True when the system's window for choosing what to share may open now. */
    fun start(): Boolean {
        if (phase != Phase.Home) return false
        message = null
        pokemon = emptyList()
        missed = null
        unread = 0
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

    /** From the service, once the system lets it capture. It is let go when the scan is saved. */
    fun capture(projection: MediaProjection, service: ScanService) {
        if (phase != Phase.Starting) {
            projection.stop()
            service.release()
            return
        }
        this.service = service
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
            runner.changed = { state -> main.post { update(state) } }
            runner.limit = {
                main.post { finish("10분이 다 되어 스캔을 끝냈습니다.", "이어서 하려면 다시 시작해 주세요.") }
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

    fun stop() = finish(null)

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
        service?.release()
        service = null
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
            Phase.Scanning -> finish(end.message)
            Phase.Home, Phase.Saving -> Unit
        }
    }

    /** Read only while the game is in front. This app's own screens name the same values as the game's. */
    private fun lookAgain() {
        if (phase != Phase.Scanning) return
        reading = !front && contentVisible
        runner?.read(reading)
        window.visible(reading)
    }

    private fun update(state: ScanState) {
        pokemon = state.pokemon
        unread = state.unread
        if (phase == Phase.Saving) service?.saving(unread)
        if (phase != Phase.Scanning) return
        val progress = ScanProgress.of(state.pokemon)
        if (progress == null || state.late || state.newcomer != null) {
            // No sound as long as it is not certain which Pokémon is on the screen.
            missed = null
            val newcomer = state.newcomer.takeUnless { state.late }
            show(newcomer?.state(missed = null) ?: StatusWindow.State(late = state.late))
            return
        }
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

    /**
     * `reason`: why the scan ended without the user asking for it in this app, which a sound tells too. `advice` goes
     * with it once the scan is saved.
     */
    private fun finish(reason: String?, advice: String? = null) {
        val runner = runner
        val file = file
        if (phase != Phase.Scanning || runner == null || file == null) return
        phase = Phase.Saving
        reading = false
        started = null
        message = reason
        if (reason != null && sound) sounds.play(Sounds.Tone.Ended)
        device?.stop()
        device = null
        runner.measure { it.stopped = reason ?: "사용자가 중지" }
        capture?.stop()
        capture = null
        window.close()
        // The service stays until the file is written: the screens still waiting are read first, behind the game.
        service?.saving(unread)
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
                    message = reason?.let { listOfNotNull(it, "읽은 데까지 저장했습니다.", advice).joinToString(" ") }
                    opened = saved.firstOrNull { it.file.name == file.name }
                } else {
                    message = "저장하지 못했습니다: ${error.described}. $KEPT"
                }
                service?.release()
                service = null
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

    /**
     * Scans that the app was ended in the middle of. Their pictures that were still waiting are read now, and then
     * each becomes a file. When the app is ended in this too, the next start goes on where it was.
     */
    private fun takeUp() {
        val folders = ScanFiles.working(context).listFiles()?.sorted().orEmpty()
        if (folders.isEmpty()) return
        phase = Phase.Saving
        leftOver = true
        takeUp(folders, Executors.newSingleThreadExecutor { Thread(it, "boxscan.left") }, TextReader(), 0, null)
    }

    /** One folder after the other. `count` of them became files; `problem` is why another one did not. */
    private fun takeUp(
        folders: List<File>, queue: ExecutorService, reader: TextReader, count: Int, problem: Throwable?,
    ) {
        val folder = folders.firstOrNull()
        if (folder == null) {
            reader.close()
            queue.shutdown()
            tookUp(count, problem)
            return
        }
        val file = File(ScanFiles.folder(context).apply { mkdirs() }, folder.name + ScanFile.SUFFIX)
        ScanWriter.takeUp(folder, file, queue, reader, { state -> main.post { update(state) } }) { result ->
            main.post {
                val more = if (result.getOrNull() != null) 1 else 0
                takeUp(folders.drop(1), queue, reader, count + more, result.exceptionOrNull() ?: problem)
            }
        }
    }

    private fun tookUp(count: Int, problem: Throwable?) {
        phase = Phase.Home
        leftOver = false
        pokemon = emptyList()
        unread = 0
        if (count > 0) message = "지난 스캔이 끝나기 전에 앱이 꺼졌습니다. 그때까지 찍은 화면을 읽어 아래에 저장해 두었습니다."
        if (problem != null) message = "지난 스캔을 저장하지 못했습니다: ${problem.described}. $KEPT"
        refresh()
        ScanFiles.changed(context)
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
        const val KEPT = "찍은 화면은 지우지 않았으니, 저장 공간을 확인하고 앱을 껐다가 다시 열어 주세요."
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
    missed = missed?.let { one -> one.missing.joinToString("·") { it.title } },
    count = number,
)

/** Seconds as "3분 12초". */
val Double.spelled: String
    get() {
        val seconds = toInt()
        return if (seconds < 60) "${seconds}초" else "${seconds / 60}분 ${seconds % 60}초"
    }
