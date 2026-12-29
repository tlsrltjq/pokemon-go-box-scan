package app.boxscan.phone

import android.app.Activity
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Bundle

/** One scan for the screens and the service, and whether one of the app's own screens can be seen. */
class BoxScanApp : Application() {
    val model by lazy { ScanModel(this) }
    val engine by lazy { Engine(this) }
    val program by lazy { Program(this, engine, model) }

    private var seen = 0  // the app's screens that can be seen

    override fun onCreate() {
        super.onCreate()
        // Quiet: the scan has its own sounds, and the notice is only there for its stop button.
        val channel = NotificationChannel(ScanService.CHANNEL, "스캔 중", NotificationManager.IMPORTANCE_LOW)
        channel.description = "화면을 읽는 동안 떠 있는 알림입니다. 여기서 스캔을 중지할 수 있습니다."
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)

        // Nothing is read while a screen of this app can be seen: it names the same values as the game's.
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            override fun onActivityStarted(activity: Activity) {
                seen += 1
                model.appIsInFront(true)
            }

            override fun onActivityStopped(activity: Activity) {
                seen -= 1
                if (seen <= 0) model.appIsInFront(false)
            }

            override fun onActivityCreated(activity: Activity, state: Bundle?) = Unit
            override fun onActivityResumed(activity: Activity) = Unit
            override fun onActivityPaused(activity: Activity) = Unit
            override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit
            override fun onActivityDestroyed(activity: Activity) = Unit
        })
    }
}
