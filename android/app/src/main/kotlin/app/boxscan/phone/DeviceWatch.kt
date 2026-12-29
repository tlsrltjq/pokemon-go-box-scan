package app.boxscan.phone

import android.content.Context
import android.os.BatteryManager
import android.os.Debug
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.Process
import android.os.SystemClock
import app.boxscan.core.Measurements
import kotlin.math.max

/** Heat, battery, processor and memory while a scan runs, every five seconds. On the main thread. */
class DeviceWatch(private val context: Context, private val measure: ((Measurements) -> Unit) -> Unit) {
    private class Spent(val at: Long, val seconds: Double)

    private val main = Handler(Looper.getMainLooper())
    private val start = SystemClock.elapsedRealtime()
    private val spent = mutableListOf<Spent>()
    private val again = object : Runnable {
        override fun run() {
            look()
            main.postDelayed(this, 5000)
        }
    }

    init {
        again.run()
    }

    fun stop() {
        main.removeCallbacks(again)
        look()
    }

    private fun look() {
        val battery = context.getSystemService(BatteryManager::class.java)
        val level = battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)  // percent; below 0 when unknown
        val charging = battery.isCharging
        val heat = context.heat
        val now = SystemClock.elapsedRealtime()
        val seconds = (now - start) / 1000
        val memory = memory()
        spent.add(Spent(now, Process.getElapsedCpuTime() / 1000.0))
        val average = share(spent[0])
        val long = now - spent[0].at >= 30_000  // the first seconds alone say little
        val minute = if (long) share(spent.lastOrNull { now - it.at >= 60_000 } ?: spent[0]) else 0
        measure {
            if (level in 0..100) {
                if (it.batteryStart == null) it.batteryStart = level / 100.0
                it.batteryEnd = level / 100.0
            }
            it.charging = it.charging || charging
            if (it.heat.lastOrNull()?.endsWith("초 $heat") != true) it.heat = it.heat + "${seconds}초 $heat"
            it.processorAverage = average
            it.processorBusiest = max(it.processorBusiest, minute)
            it.memoryMegabytes = max(it.memoryMegabytes, memory)
        }
    }

    /** Percent of one processor core from then until the last look. */
    private fun share(then: Spent): Int {
        val last = spent.last()
        val time = (last.at - then.at) / 1000.0
        return if (time > 4) ((last.seconds - then.seconds) / time * 100).toInt() else 0
    }

    companion object {
        /** What the system counts against this app, in MB. */
        fun memory(): Int = (Debug.getPss() / 1024).toInt()
    }
}

/** How warm the phone is, in a word. */
val Context.heat: String
    get() = when (getSystemService(PowerManager::class.java).currentThermalStatus) {
        PowerManager.THERMAL_STATUS_NONE -> "보통"
        PowerManager.THERMAL_STATUS_LIGHT -> "조금 따뜻함"
        PowerManager.THERMAL_STATUS_MODERATE -> "따뜻함"
        PowerManager.THERMAL_STATUS_SEVERE -> "뜨거움"
        else -> "매우 뜨거움"
    }
