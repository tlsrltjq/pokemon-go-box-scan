package app.boxscan.phone

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import app.boxscan.core.quietly
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The recommendations that a page waits for. One boss in every weather takes half a minute on a slow phone, and all of
 * today's bosses a minute after the box was changed: the user sees that something is going on and can stop it. Python
 * ends it then, instead of holding up what is asked for next. On the main thread.
 */
class Calculations(private val engine: Engine, private val scope: CoroutineScope) {
    private class One(target: String, val answer: (Engine.Answer) -> Unit) {
        /** One of today's bosses. The page asks for the next one when it has this one (raids.js, recommendAll). */
        val ofList = isOfList(target)
    }

    /** How far the one is that the user waits for, once that has taken a while. Null when there is nothing to see. */
    var seen by mutableStateOf<Engine.Progress?>(null)
        private set

    /** The user has stopped the list, and the page has not begun with it again. */
    var halted = false
        private set

    /** By the names of their requests. */
    private val running = linkedMapOf<String, One>()
    private var watching: Job? = null
    private var listStopped = false

    /**
     * What the app answers itself, without Python: the user has stopped the list, and the page asks for the rest of it.
     * That is over when the page asks for anything else, as it does before it begins with the list again.
     */
    fun refusal(target: String): Engine.Answer? {
        if (!isOfList(target)) listStopped = false
        if (beginsList(target)) halted = false
        return if (listStopped) Engine.refused(STOPPED, LIST_STOPPED) else null
    }

    /** The page waits for this request from now on. `answer` is for the case that it is stopped. */
    fun begin(id: String, target: String, answer: (Engine.Answer) -> Unit) {
        running[id] = One(target, answer)
        if (watching?.isActive != true) watching = scope.launch { watch() }
    }

    /** It is answered. False when the page has been told already that it was stopped. */
    fun end(id: String): Boolean = running.remove(id) != null

    private suspend fun watch() {
        delay(SOON)
        var idle = 0
        while (idle < 2) {  // the list has a moment between two of its bosses
            val id = first()
            if (id == null) {
                idle += 1
            } else {
                idle = 0
                val progress = withContext(Dispatchers.IO) { engine.progress(id) }
                if (id in running) seen = progress
            }
            delay(LOOK)
        }
        seen = null
    }

    /** The one that the user has asked for comes before the list behind it, which is calculated by itself. */
    private fun first(): String? =
        running.keys.firstOrNull { !running.getValue(it).ofList } ?: running.keys.firstOrNull()

    /** The user does not want to wait. When it was the list, that has bosses without a recommendation then. */
    fun stop() {
        val own = running.filterValues { !it.ofList }
        listStopped = own.isEmpty()
        for ((id, one) in own.ifEmpty { running.toMap() }) {
            running -= id
            one.answer(Engine.refused(STOPPED, if (one.ofList) LIST_STOPPED else ONE_STOPPED))
            giveUp(id)
        }
        if (running.isEmpty()) seen = null
        if (listStopped) halted = true
    }

    /** The page is gone, and nobody waits for its answers. */
    fun leave() {
        running.keys.forEach(::giveUp)
        running.clear()
        listStopped = false
        halted = false
        seen = null
    }

    private fun giveUp(id: String) {
        scope.launch(Dispatchers.IO) { quietly { engine.giveUp(id) } }
    }

    companion object {
        /** What is there sooner needs no word, in milliseconds. */
        private const val SOON = 1_500L
        private const val LOOK = 400L

        /** As when the program refuses to calculate something: the page shows why. */
        private const val STOPPED = 422
        private const val ONE_STOPPED = "계산을 멈췄습니다."
        private const val LIST_STOPPED = "추천 계산을 멈췄습니다. 아래 ‘배틀’을 한 번 더 누르면 이어서 계산합니다."

        private fun isOfList(target: String) = "/raids/current/recommend" in target

        /** The page asks first for what there is already of the list. */
        private fun beginsList(target: String) = "/raids/current/cached" in target
    }
}
