package app.boxscan.phone

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjection
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import app.boxscan.core.Checklist
import app.boxscan.core.Manifest
import app.boxscan.core.RecordingReader
import app.boxscan.core.ScanFile
import app.boxscan.core.ScanLimits
import app.boxscan.core.ScanProgress
import app.boxscan.core.ScanRunner
import app.boxscan.core.ScanState
import app.boxscan.core.ScanWriter
import app.boxscan.core.Signals
import app.boxscan.core.described
import app.boxscan.core.quietly
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json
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
    val created: Instant = runCatching { Instant.parse(manifest.created) }.getOrDefault(Instant.EPOCH)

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
}

/**
 * Runs a scan from the start button to the saved file. Everything here happens on the main thread; the values that
 * the screens show are Compose state.
 */
class ScanModel(private val context: Context) {
    /** `Recording`: a recording is read in place of the screen. */
    enum class Phase { Home, Starting, Scanning, Saving, Recording }

    /** What the app remembers of a scan beside its file, by the file's name. */
    @Serializable
    data class Note(
        /** Whose box it is for: the profile that was shown when the scan began. */
        val profile: String? = null,
        /** The user has looked at it and is done with it. */
        val done: Boolean = false,
    )

    var phase by mutableStateOf(Phase.Home)
        private set
    var pokemon by mutableStateOf<List<Checklist>>(emptyList())
        private set
    var missed by mutableStateOf<Checklist?>(null)
        private set

    /** Pictures whose text is still to be read: a slow phone gets behind, and reads the rest when the scan is over. */
    var unread by mutableIntStateOf(0)
        private set

    /** While saving or reading a recording: it is one from before, which the app was ended in the middle of. */
    var leftOver by mutableStateOf(false)
        private set

    /** How far a recording was read. */
    var progress by mutableStateOf(RecordingReader.Progress())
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

    /** Called when a scan has become a file, and whenever the files were read again. */
    var ended: (SavedScan) -> Unit = { }
    var loaded: () -> Unit = { }

    /** Not remembered: it is about this one scan. */
    var allShiny by mutableStateOf(false)

    /** The user has turned off "다른 앱 위에 표시" in the phone's settings, which the window over the game needs. */
    var windowRefused by mutableStateOf(false)
        private set

    private val settings = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
    var notes by mutableStateOf(keptNotes())
        private set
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
    private var recording: RecordingReader? = null
    private var reader: TextReader? = null
    private var device: DeviceWatch? = null
    private var file: File? = null
    private var service: ScanService? = null

    /** One of the app's own screens can be seen. */
    var front by mutableStateOf(false)
        private set

    /** How often the app has gone behind another one since it was started. */
    var timesBehind = 0
        private set

    /** What was shared can be seen. With one app shared, it cannot while the user is somewhere else. */
    private var contentVisible = true

    /** The profile whose box the scan is for that was asked for last. */
    private var whose: String? = null

    /** What goes on once the scans from before are saved. */
    private var next: (() -> Unit)? = null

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
    fun start(profile: String?): Boolean {
        if (phase != Phase.Home) return false
        whose = profile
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
            val new = newScan(whose)
            val reader = TextReader()
            this.reader = reader
            val runner = ScanRunner(new.folder, new.manifest, reader, Pictures) { Process.getElapsedCpuTime() / 1000.0 }
            runner.changed = { state -> main.post { update(state) } }
            runner.limit = {
                main.post { finish("10분이 다 되어 스캔을 끝냈습니다.", "이어서 하려면 다시 시작해 주세요.") }
            }
            runner.broken = {
                main.post { finish("화면을 저장하지 못해 스캔을 끝냈습니다.", "휴대폰의 저장 공간을 확인해 주세요.") }
            }
            this.runner = runner
            file = new.file
            window.prepare(shape)
            runner.measure { it.device = DEVICE }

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
            device = DeviceWatch(context, runner::measure)
            show(StatusWindow.State())
            lookAgain()
        } catch (error: Exception) {
            fail("스캔을 준비하지 못했습니다: ${error.described}")
        }
    }

    fun stop() = finish(null)

    /** Where a new scan is made and where its file goes. */
    private class New(val folder: File, val file: File, val manifest: Manifest)

    /** Remembers whose box it is for. */
    private fun newScan(profile: String?): New {
        val created = Instant.now().truncatedTo(ChronoUnit.SECONDS)
        val name = "박스 스캔 " + STAMP.format(created.atZone(ZoneId.systemDefault()))
        note(name + ScanFile.SUFFIX) { it.copy(profile = profile) }
        return New(
            File(ScanFiles.working(context), name),
            File(ScanFiles.folder(context).apply { mkdirs() }, name + ScanFile.SUFFIX),
            Manifest(
                app = VERSION, system = "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
                recognizer = "", created = DateTimeFormatter.ISO_INSTANT.format(created), allShiny = allShiny,
            ),
        )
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
        service?.release()
        service = null
    }

    /** From the app: one of its screens came in front or the last one left. */
    fun appIsInFront(front: Boolean) {
        this.front = front
        if (front) refresh() else timesBehind += 1
        recording?.rest(!front)
        lookAgain()
    }

    private fun captureEnded(end: CaptureEnd) {
        when (phase) {
            Phase.Starting -> fail(if (end.byUser) null else end.message)
            Phase.Scanning -> finish(end.message)
            Phase.Home, Phase.Saving, Phase.Recording -> Unit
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
                    saved.firstOrNull { it.id == file.name }?.let(ended)
                } else {
                    message = "저장하지 못했습니다: ${error.described}. $KEPT"
                }
                service?.release()
                service = null
            }
        }
    }

    // A recording

    /** Reads a recording that the user chose, in place of the screen. It stays where it is: nothing is copied. */
    fun read(chosen: Uri, profile: String?) {
        if (phase != Phase.Home) return
        message = null
        // So that the next start may go on with it, when the app is ended in the middle.
        quietly { context.contentResolver.takePersistableUriPermission(chosen, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
        val new = newScan(profile)
        val reader = TextReader()
        try {
            val address = chosen.toString()
            new.folder.mkdirs()
            run(RecordingReader(new.folder, address, ::film, new.manifest, reader, Pictures), new.file, reader)
        } catch (error: Exception) {
            reader.close()
            new.folder.deleteRecursively()
            message = "영상을 읽을 준비를 하지 못했습니다: ${error.described}"
        }
    }

    private fun film(address: String) = Movie(context, Uri.parse(address))

    private fun run(recording: RecordingReader, file: File, reader: TextReader) {
        pokemon = emptyList()
        unread = 0
        progress = RecordingReader.Progress()
        phase = Phase.Recording
        this.recording = recording
        val device = DeviceWatch(context, recording::measure)
        this.device = device
        recording.measure { it.device = DEVICE }
        recording.changed = { state, progress ->
            main.post {
                if (this.recording === recording) {
                    pokemon = state.pokemon
                    unread = state.unread
                    this.progress = progress
                }
            }
        }
        recording.rest(!front)
        recording.read(file) { result ->
            main.post {
                device.stop()
                reader.close()
                recordingEnded(recording.broken, result, file)
            }
        }
    }

    /** Ends the reading of a recording: what was read so far becomes the scan, or nothing is kept. */
    fun stopRecording(keeping: Boolean) {
        recording?.stop(keeping)
    }

    /** No recording is in the middle, so the app needs none of the user's any more. */
    private fun letGo() = quietly {
        val files = context.contentResolver
        for (kept in files.persistedUriPermissions) {
            files.releasePersistableUriPermission(kept.uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }

    /** `broken`: why it is not all that the recording holds. */
    private fun recordingEnded(broken: RecordingReader.Refusal?, result: Result<Manifest>, file: File) {
        recording = null
        device = null
        phase = Phase.Home
        leftOver = false
        letGo()
        refresh()
        ScanFiles.changed(context)
        result.onSuccess { manifest ->
            if (broken != null) {
                message = "${broken.message} 그때까지 읽은 것은 저장했습니다."
            } else if ((manifest.measured.recording?.length ?: 0.0) > ScanLimits.MAX_SECONDS + 1) {
                val most = ScanLimits.MAX_SECONDS / 60
                message = "영상이 ${most}분보다 길어 앞의 ${most}분만 읽었습니다. 뒷부분은 갤러리에서 잘라 따로 골라 주세요."
            }
            saved.firstOrNull { it.id == file.name }?.let(ended)
        }.onFailure { error ->
            if (error !is RecordingReader.Refusal) {
                message = "저장하지 못했습니다: ${error.described}. $KEPT"
            } else if (!error.dropped) {
                message = error.message
            }
        }
    }

    // Saved files

    /** Looks again at what the user may have changed outside the app: the files and the window's permission. */
    fun refresh() {
        windowRefused = window.refused
        val files = ScanFiles.folder(context).listFiles { file -> file.name.endsWith(ScanFile.SUFFIX) } ?: emptyArray()
        val known = saved.associateBy { it.file }  // a file does not change once it is there
        saved = files.mapNotNull { file ->
            known[file] ?: runCatching { SavedScan(file, ScanFile.manifest(file)) }.getOrNull()
        }.sortedByDescending { it.created }
        loaded()
    }

    fun delete(scan: SavedScan) {
        scan.file.delete()
        notes = notes - scan.id
        keepNotes()
        refresh()
        ScanFiles.changed(context)
    }

    fun note(name: String, change: (Note) -> Note) {
        val before = notes[name]
        val now = change(before ?: Note())
        if (now == before) return
        notes = notes + (name to now)
        keepNotes()
    }

    private fun keptNotes(): Map<String, Note> =
        runCatching { Json.decodeFromString(NOTES, settings.getString("scans", null).orEmpty()) }
            .getOrDefault(emptyMap())

    private fun keepNotes() = settings.edit().putString("scans", Json.encodeToString(NOTES, notes)).apply()

    /**
     * Scans that the app was ended in the middle of. Their pictures that were still waiting are read now, and then
     * each becomes a file. When the app is ended in this too, the next start goes on where it was.
     */
    private fun takeUp() {
        val folders = ScanFiles.working(context).listFiles()?.sorted().orEmpty()
        if (folders.isEmpty()) return
        phase = Phase.Saving
        leftOver = true
        // A recording goes on after the others. One that cannot is a scan that was cut off, like them.
        val left = folders.firstOrNull(RecordingReader::isIn)
        val reader = TextReader()
        val recording = left?.let { runCatching { RecordingReader.takeUp(it, ::film, reader, Pictures) }.getOrNull() }
        if (recording == null) reader.close() else next = { run(recording, fileOf(left), reader) }
        takeUp(
            if (recording == null) folders else folders - left,
            Executors.newSingleThreadExecutor { Thread(it, "boxscan.left") }, TextReader(), 0, null,
        )
    }

    private fun fileOf(folder: File) =
        File(ScanFiles.folder(context).apply { mkdirs() }, folder.name + ScanFile.SUFFIX)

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
        ScanWriter.takeUp(folder, fileOf(folder), queue, reader, { state -> main.post { update(state) } }) { result ->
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
        if (count > 0) {
            message = "지난 스캔이 끝나기 전에 앱이 꺼졌습니다. 그때까지 찍은 화면을 읽어 아래 ‘확인할 스캔’에 두었습니다."
        }
        if (problem != null) message = "지난 스캔을 저장하지 못했습니다: ${problem.described}. $KEPT"
        refresh()
        ScanFiles.changed(context)
        next?.let { go ->
            leftOver = true
            go()
        }
        next = null
    }

    /** A made-up scan, for looking at its screen without a game (debug builds only, see Pretend). */
    fun pretend(pokemon: List<Checklist>, missed: Checklist? = null) {
        this.pokemon = pokemon
        this.missed = missed
        phase = Phase.Scanning
        started = SystemClock.elapsedRealtime() - 72_000
        window.prepare(shape)
        pokemon.lastOrNull()?.let { show(it.state(missed)) }
    }

    companion object {
        const val VERSION = "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})"

        /** The phone's maker and model. */
        val DEVICE = "${Build.MANUFACTURER} ${Build.MODEL}"
        private val STAMP: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HHmmss", Locale.ROOT)
        private const val KEPT = "찍은 화면은 지우지 않았으니, 저장 공간을 확인하고 앱을 껐다가 다시 열어 주세요."
        private val NOTES = MapSerializer(String.serializer(), Note.serializer())
    }
}

/** "12월 23일 (화) 오후 2:05" */
val Instant.asTitle: String get() = atZone(ZoneId.systemDefault()).format(DAY)

/** "12월 23일 오후 2:05": beside the buttons of a bar there is no room for the day of the week in large letters. */
val Instant.asShortTitle: String get() = atZone(ZoneId.systemDefault()).format(SHORT_DAY)

private val DAY: DateTimeFormatter = DateTimeFormatter.ofPattern("M월 d일 (E) a h:mm", Locale.KOREAN)
private val SHORT_DAY: DateTimeFormatter = DateTimeFormatter.ofPattern("M월 d일 a h:mm", Locale.KOREAN)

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
