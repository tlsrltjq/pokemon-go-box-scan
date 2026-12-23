package app.boxscan.phone

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.IBinder
import app.boxscan.core.described

/**
 * What lets the app keep reading while the game is in front: Android captures the screen only for a service that the
 * user can see, with a notice. The notice carries the stop button. The scan itself is in ScanModel.
 */
class ScanService : Service() {
    private val model get() = (application as BoxScanApp).model

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            START -> begin(intent)
            STOP -> {
                model.stop()
                if (model.phase == ScanModel.Phase.Home) stopSelf()  // a notice left over from another time
            }
            else -> stopSelf()
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        // The system took the service away in the middle of a scan: save what was read.
        model.stop()
        super.onDestroy()
    }

    private fun begin(intent: Intent) {
        try {
            // First of all: the system gives the screen only to a service that already shows its notice.
            startForeground(NOTICE, notice(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
            @Suppress("DEPRECATION")  // the newer way needs Android 13
            val answer = intent.getParcelableExtra<Intent>(ANSWER) ?: throw IllegalStateException("화면 공유의 답이 없음")
            val projection = getSystemService(MediaProjectionManager::class.java)
                .getMediaProjection(intent.getIntExtra(RESULT, 0), answer)
                ?: throw IllegalStateException("화면 공유를 받지 못함")
            model.capture(projection) {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
            }
        } catch (error: Exception) {
            model.fail("화면 읽기를 시작하지 못했습니다: ${error.described}")
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    private fun notice(): Notification {
        val immutable = PendingIntent.FLAG_IMMUTABLE
        // As the app's icon does: the screen that is already open comes to the front.
        val open = PendingIntent.getActivity(this, 0, packageManager.getLaunchIntentForPackage(packageName), immutable)
        val stop = PendingIntent.getService(this, 1, Intent(this, ScanService::class.java).setAction(STOP), immutable)
        val builder = Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_scan)
            .setContentTitle("박스 스캔이 화면을 읽는 중")
            .setContentText("포켓몬 GO에서 포켓몬을 넘겨 보세요. 다 봤으면 여기서 중지하세요.")
            .setContentIntent(open)
            .setOngoing(true)
            .setCategory(Notification.CATEGORY_SERVICE)
            .addAction(
                Notification.Action.Builder(Icon.createWithResource(this, R.drawable.ic_scan), "중지하고 저장", stop).build(),
            )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            builder.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
        }
        return builder.build()
    }

    companion object {
        const val CHANNEL = "scan"
        private const val NOTICE = 1
        private const val START = "app.boxscan.phone.START"
        private const val STOP = "app.boxscan.phone.STOP"
        private const val RESULT = "result"
        private const val ANSWER = "answer"

        /** With the answer of the system's window for sharing the screen. */
        fun start(context: Context, result: Int, answer: Intent): Intent =
            Intent(context, ScanService::class.java).setAction(START).putExtra(RESULT, result).putExtra(ANSWER, answer)
    }
}
