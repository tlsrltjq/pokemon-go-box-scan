package app.boxscan.phone

import android.content.ClipData
import android.content.Intent
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.ActivityResultLauncher
import androidx.activity.result.contract.ActivityResultContracts
import app.boxscan.core.Checklist
import app.boxscan.core.Manifest
import app.boxscan.core.Measurements
import app.boxscan.core.ScreenReading
import app.boxscan.core.described
import app.boxscan.core.quietly
import java.io.File
import java.time.Instant
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

/** The app's one screen: home, the running scan, or a saved scan. What happens in a scan is in ScanModel. */
class MainActivity : ComponentActivity() {
    private val model get() = (application as BoxScanApp).model
    private lateinit var share: ActivityResultLauncher<Intent>
    private lateinit var notices: ActivityResultLauncher<String>

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        // Not tied to this screen being in front: when the user shares one app, the system opens the game over this
        // app at once, and an answer that waited for this screen to come back would never start the scan.
        share = activityResultRegistry.register("share", ActivityResultContracts.StartActivityForResult()) {
            model.shared(it.resultCode, it.data)
        }
        notices = registerForActivityResult(ActivityResultContracts.RequestPermission()) { askToShare() }
        if (BuildConfig.DEBUG) Pretend.show(intent, model)
        setContent {
            BoxScanTheme {
                val opened = model.opened
                BackHandler(enabled = opened != null) { model.opened = null }
                when {
                    opened != null -> SavedScanScreen(model, opened, { send(opened) }, { model.opened = null })
                    model.phase == ScanModel.Phase.Scanning -> ScanningScreen(model)
                    else -> HomeScreen(model, ::start, ::allowWindow)
                }
            }
        }
    }

    override fun onDestroy() {
        share.unregister()
        super.onDestroy()
    }

    private fun start() {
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
        if (!model.start()) return
        try {
            share.launch(getSystemService(MediaProjectionManager::class.java).createScreenCaptureIntent())
        } catch (error: Exception) {
            model.fail("이 휴대폰에서는 화면을 읽을 수 없습니다: ${error.described}")
        }
    }

    /** The phone's settings for "다른 앱 위에 표시", which the window over the game needs. */
    private fun allowWindow() {
        quietly {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
        }
    }

    /** The share sheet: Quick Share, a messenger, a cloud folder of the user's choice. That app may read this file. */
    private fun send(scan: SavedScan) {
        val uri = ScanFiles.uri(scan.file)
        val send = Intent(Intent.ACTION_SEND).setType(ScanFiles.MIME).putExtra(Intent.EXTRA_STREAM, uri)
        send.clipData = ClipData.newRawUri(scan.file.name, uri)
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        quietly { startActivity(Intent.createChooser(send, "컴퓨터로 보내기")) }
    }
}

/**
 * Made-up content for looking at the screens without a game, in debug builds only:
 * `adb shell am start -n app.boxscan.phone/.MainActivity --es pretend scanning` (or missed, saved).
 */
private object Pretend {
    fun show(intent: Intent?, model: ScanModel) {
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
            "saved" -> model.opened = SavedScan(File("/박스 스캔.boxscan"), saved(all))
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
