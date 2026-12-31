package app.boxscan.phone

import androidx.test.uiautomator.UiDevice
import java.io.ByteArrayOutputStream

/** What the tools see on the screen, for finding out why something was not there. */
internal val UiDevice.words: String
    get() {
        val out = ByteArrayOutputStream()
        dumpWindowHierarchy(out)
        val words = Regex("""(?:text|resource-id|content-desc)="([^"]+)"""").findAll(out.toString())
        return words.map { it.groupValues[1] }.distinct().take(120).joinToString(" | ")
    }
