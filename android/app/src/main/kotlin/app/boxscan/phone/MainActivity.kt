package app.boxscan.phone

import android.content.ClipData
import android.content.Intent
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.webkit.MimeTypeMap
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.ActivityResultLauncher
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import androidx.lifecycle.lifecycleScope
import app.boxscan.core.Checklist
import app.boxscan.core.Manifest
import app.boxscan.core.Measurements
import app.boxscan.core.Part
import app.boxscan.core.ScanFile
import app.boxscan.core.ScreenReading
import app.boxscan.core.described
import app.boxscan.core.quietly
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.time.Instant
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

/**
 * The app's one window. Its screens are in AppScreen; what they show is in Program and ScanModel, which stay when this
 * one goes. Here is what needs an activity: the phone's own windows for choosing, sharing and saving.
 */
class MainActivity : ComponentActivity(), Doors {
    private val model get() = (application as BoxScanApp).model
    private val program get() = (application as BoxScanApp).program
    private lateinit var share: ActivityResultLauncher<Intent>
    private lateinit var notices: ActivityResultLauncher<String>
    private lateinit var recordings: ActivityResultLauncher<PickVisualMediaRequest>
    private lateinit var files: ActivityResultLauncher<Array<String>>
    private lateinit var places: ActivityResultLauncher<Intent>

    /** Who waits for the file that is being chosen, and the file that waits for its place. */
    private var chosen: ((Uri?) -> Unit)? = null
    private var leaving: File? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        // Not tied to this screen being in front: when the user shares one app, the system opens the game over this
        // app at once, and an answer that waited for this screen to come back would never start the scan.
        share = activityResultRegistry.register("share", ActivityResultContracts.StartActivityForResult()) {
            model.shared(it.resultCode, it.data)
        }
        notices = registerForActivityResult(ActivityResultContracts.RequestPermission()) { askToShare() }
        recordings = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { recording ->
            if (recording != null) model.read(recording, program.profile.ifEmpty { null })
        }
        files = registerForActivityResult(ActivityResultContracts.OpenDocument()) { file ->
            chosen?.invoke(file)
            chosen = null
        }
        places = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { answer ->
            val place = answer.data?.data
            if (answer.resultCode == RESULT_OK && place != null) write(place)
        }
        leaving = savedInstanceState?.getString(LEAVING)?.let(::File)
        program.doors = this
        // The system may end the app while it is behind another one. The user then finds the tab that was open.
        program.start(Part.entries.firstOrNull { it.name == savedInstanceState?.getString(PART) } ?: Part.Scan)
        if (BuildConfig.DEBUG) Pretend.show(intent, model, program)
        setContent { BoxScanTheme { AppScreen(program, this) } }
    }

    override fun onSaveInstanceState(state: Bundle) {
        super.onSaveInstanceState(state)
        state.putString(PART, program.part.name)
        state.putString(LEAVING, leaving?.path)
    }

    override fun onDestroy() {
        share.unregister()
        if (program.doors === this) program.leave()
        super.onDestroy()
    }

    // A scan

    override fun startScan() {
        if (model.phase != ScanModel.Phase.Home) return
        // The scan's notice with its stop button. Android 13 and newer ask for it; older ones show it anyway.
        // Asked once: the scan runs without it too.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !model.askedForNotices &&
            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            model.askedForNotices = true
            notices.launch(android.Manifest.permission.POST_NOTIFICATIONS)
        } else {
            askToShare()
        }
    }

    /** Opens the system's own window, where the user chooses one app or the whole screen, or closes it. */
    private fun askToShare() {
        if (!model.start(program.profile.ifEmpty { null })) return
        try {
            share.launch(getSystemService(MediaProjectionManager::class.java).createScreenCaptureIntent())
        } catch (error: Exception) {
            model.fail("이 휴대폰에서는 화면을 읽을 수 없습니다: ${error.described}")
        }
    }

    override fun allowWindow() {
        quietly {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
        }
    }

    /** The system's own window for pictures and films: the app gets the one that is chosen, and needs no permission. */
    override fun chooseRecording() {
        opened { recordings.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.VideoOnly)) }
    }

    // Files

    override fun chooseFile(chosen: (Uri?) -> Unit) {
        this.chosen?.invoke(null)
        this.chosen = chosen
        if (!opened { files.launch(arrayOf("*/*")) }) {
            this.chosen = null
            chosen(null)
        }
    }

    /** The share sheet: Quick Share, a messenger, a cloud folder of the user's choice. That app may read this file. */
    override fun send(file: File) {
        val uri = if (file.name.endsWith(ScanFile.SUFFIX)) {
            ScanFiles.uri(file)
        } else {
            FileProvider.getUriForFile(this, "$packageName.${Program.SHARED}", file)
        }
        val send = Intent(Intent.ACTION_SEND).setType(kind(file)).putExtra(Intent.EXTRA_STREAM, uri)
        send.clipData = ClipData.newRawUri(file.name, uri)
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        opened { startActivity(Intent.createChooser(send, "보낼 곳")) }
    }

    /** The phone's file picker asks for the place and a name. */
    override fun save(file: File) {
        leaving = file
        val ask = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(kind(file))
            .putExtra(Intent.EXTRA_TITLE, file.name)
        opened { places.launch(ask) }
    }

    private fun write(place: Uri) {
        val file = leaving ?: return
        leaving = null
        lifecycleScope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val out = contentResolver.openOutputStream(place, "wt") ?: throw IOException("쓸 수 없는 곳")
                    out.use { to -> file.inputStream().use { it.copyTo(to) } }
                }
                program.told = "저장했습니다."
            } catch (error: Exception) {
                program.problem = "저장하지 못했습니다: ${error.described}"
            }
        }
    }

    private fun kind(file: File): String =
        MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: ScanFiles.MIME

    override fun openOutside(address: Uri) {
        opened { startActivity(Intent(Intent.ACTION_VIEW, address).addCategory(Intent.CATEGORY_BROWSABLE)) }
    }

    /** A phone may have no app for something. */
    private fun opened(open: () -> Unit): Boolean = try {
        open()
        true
    } catch (error: Exception) {
        program.problem = "이 휴대폰에서 열 수 있는 앱이 없습니다: ${error.described}"
        false
    }

    private companion object {
        const val PART = "part"
        const val LEAVING = "leaving"
    }
}

/**
 * Made-up content for looking at the screens without a game, in debug builds only:
 * `adb shell am start -n app.boxscan.phone/.MainActivity --es pretend scanning` (or missed, saved).
 */
private object Pretend {
    fun show(intent: Intent?, model: ScanModel, program: Program) {
        val what = intent?.getStringExtra("pretend") ?: return
        if (model.phase != ScanModel.Phase.Home) return
        val three = setOf(Checklist.Screen.Detail, Checklist.Screen.Moves, Checklist.Screen.Appraisal)
        val two = setOf(Checklist.Screen.Detail, Checklist.Screen.Appraisal)
        val all = listOf(
            pokemon(1, "마기라스", 3818, three, three),
            pokemon(2, "토게키스", 3332, two, two),
            pokemon(3, "맘모꾸리", 2790, setOf(Checklist.Screen.Detail, Checklist.Screen.Moves), three),
            pokemon(4, "한카리아스", 3962, setOf(Checklist.Screen.Detail, Checklist.Screen.Moves), three),
        )
        when (what) {
            "scanning" -> model.pretend(all.take(2) + all[3])
            "missed" -> model.pretend(all, missed = all[2])
            "saved" -> {
                val scan = SavedScan(File("/박스 스캔.boxscan"), saved(all))
                model.pretend(scan)
                program.way = listOf(Program.Screen.Record(scan.id))
            }
        }
    }

    private fun pokemon(
        number: Int, name: String, cp: Int, read: Set<Checklist.Screen>, wanted: Set<Checklist.Screen>,
    ): Checklist {
        val screen = ScreenReading(number * 20, cp = cp, maxHP = 100, species = name, nickname = name)
        return Checklist.all(listOf(screen), emptyList())[0].copy(number = number, read = read, wanted = wanted)
    }

    private fun saved(pokemon: List<Checklist>) = Manifest(
        app = "0.1.0 (1)", system = "Android 16 (API 36)", recognizer = BuildConfig.RECOGNIZER,
        created = DateTimeFormatter.ISO_INSTANT.format(Instant.now().truncatedTo(ChronoUnit.SECONDS)), seconds = 192.0,
        pokemon = pokemon,
        measured = Measurements(
            textRuns = 148, textRunsBehind = 148, textSeconds = 41.4, textSlowest = 0.6, textWaiting = 2,
            screens = 9120,
            device = "made-up phone", source = "공유한 내용 1080×2340", screenFormat = "720×1560 RGBA_8888",
            stopped = "사용자가 중지", heat = listOf("0초 보통", "140초 조금 따뜻함"), batteryStart = 0.82, batteryEnd = 0.79,
            processorAverage = 31, processorBusiest = 44, memoryMegabytes = 212, window = "작은 창 열림",
            windowSize = "600×228", details = 40, detailsUnread = 2, appraised = 3, appraisedUnread = 0,
        ),
    )
}
