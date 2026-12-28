package app.boxscan.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient
import kotlin.math.max
import kotlin.math.min

/** Which screens of one Pokémon have been read (boxscan/scan/live.py _checklist). */
@Serializable
data class Checklist(
    val number: Int,
    val species: String? = null,
    val nickname: String? = null,
    val cp: Int? = null,
    val start: Double,
    val read: Set<Screen>,
    val wanted: Set<Screen>,
    /** Pictures from its time are still to be read, so what is missing here may be on them. */
    @Transient val unread: Boolean = false,
) {
    @Serializable
    enum class Screen(val raw: String) {
        @SerialName("detail") Detail("detail"),
        @SerialName("moves") Moves("moves"),
        @SerialName("appraisal") Appraisal("appraisal"),
        @SerialName("max_moves") MaxMoves("max_moves"),
    }

    val complete get() = read == wanted
    val missing get() = Screen.entries.filter { it in wanted && it !in read }

    /** The appraisal's line names the species; the detail screen only shows the nickname. */
    val name get() = species ?: nickname

    companion object {
        /**
         * Every Pokémon of the scan so far, in the order it was shown. `unread` are the numbers of the pictures whose
         * text is still to be read.
         */
        fun all(
            frames: List<ScreenReading>,
            appraisals: List<Appraisal>,
            unread: Collection<Int> = emptyList(),
        ): List<Checklist> {
            // A stretch without a max HP or a species is no Pokémon of its own: a transition, the box list.
            val groups = Grouping.groups(frames).filter { group ->
                group.any { it.maxHP != null } || group.any { it.species != null }
            }
            val ivs = BooleanArray(groups.size)
            for (appraisal in appraisals) {
                var best = -1
                var longest = 0.0
                for ((index, group) in groups.withIndex()) {
                    val overlap = min(group.last().seconds + 1, appraisal.end) - max(group[0].seconds, appraisal.start)
                    if (overlap > longest) {
                        best = index
                        longest = overlap
                    }
                }
                if (best >= 0 && appraisal.iv != null) ivs[best] = true
            }
            return groups.mapIndexed { index, group ->
                val after = groups.getOrNull(index - 1)?.last()?.frame ?: 0
                val before = groups.getOrNull(index + 1)?.first()?.frame ?: Int.MAX_VALUE
                of(group, index + 1, ivs[index], unread.any { it in after + 1 until before })
            }
        }

        /**
         * The Pokémon that the newest screen seems to show after the ones in `all`. It gets its place there when one
         * more screen says so, because a single one may be misread.
         */
        fun newcomer(frames: List<ScreenReading>, number: Int): Checklist? {
            val screens = Grouping.undecided(frames)
            return if (screens.isEmpty()) null else of(screens, number, iv = false, unread = true)
        }

        private fun of(group: List<ScreenReading>, number: Int, iv: Boolean, unread: Boolean): Checklist {
            fun fast(moves: List<ScreenReading.Move>) =
                vote(moves.filter { it.role == ScreenReading.Role.Fast }.map { it.name })?.first
            fun charged(moves: List<ScreenReading.Move>, fast: String?) = moves.any {
                it.name != fast && (it.role == ScreenReading.Role.Charged || it.role == ScreenReading.Role.Unknown)
            }
            val moves = group.flatMap { it.moves }
            // A name read without its power fills an empty place, as on the computer (analysis.fill_from_names).
            val names = group.flatMap { it.moveNames }
            val fast = fast(moves) ?: fast(names)
            val charged = charged(moves, fast(moves)) || charged(names, fast)
            val cp = Grouping.cp(group)
            val read = mutableSetOf<Screen>()
            val wanted = mutableSetOf(Screen.Detail, Screen.Appraisal)
            if (cp != null && group.any { it.maxHP != null }) read.add(Screen.Detail)
            if (iv) read.add(Screen.Appraisal)
            // Not scrolled down to the moves: looked at for its CP and IV only, which is complete without them.
            if (fast != null || charged) {
                wanted.add(Screen.Moves)
                if (fast != null && charged) read.add(Screen.Moves)
                val maxMoves = group.any { it.maxMoves.isNotEmpty() }
                if (maxMoves || group.any { it.maxState != null }) {
                    wanted.add(Screen.MaxMoves)
                    if (maxMoves) read.add(Screen.MaxMoves)
                }
            }
            return Checklist(
                number, vote(group.mapNotNull { it.species })?.first, vote(group.mapNotNull { it.nickname })?.first,
                cp, group[0].seconds, read, wanted, unread,
            )
        }
    }
}

/** The Pokémon on screen now and the one just before it. */
class ScanProgress private constructor(val current: Checklist, val previous: Checklist?) {
    companion object {
        fun of(all: List<Checklist>): ScanProgress? =
            all.lastOrNull()?.let { ScanProgress(it, all.dropLast(1).lastOrNull()) }
    }
}

/**
 * Which sound an update deserves, one at a time and the most important first (web/scan.js showProgress): a low tone
 * when the user moved on before the previous Pokémon was complete, a chime when one is complete, a tick when one more
 * screen was read.
 *
 * On a slow phone older pictures are read after newer ones. They can put another Pokémon in between, which gives the
 * later ones new numbers, or show that one began earlier. So a Pokémon is known here by a second at which it was seen.
 */
class Signals {
    enum class Sound { Tick, Chime, Missed }

    /** The sound, and the previous Pokémon while it still lacks a screen. */
    data class Signal(val sound: Sound?, val missed: Checklist?)

    private val heard = mutableListOf<Pair<Double, Checklist.Screen>>()
    private val announced = mutableListOf<Double>()
    private val warned = mutableListOf<Checklist>()

    fun next(progress: ScanProgress): Signal {
        val current = progress.current
        val missed = missedPrevious(progress)
        // Whatever was heard since the Pokémon on the screen began was about it.
        val fresh = current.read - heard.filter { it.first >= current.start }.map { it.second }.toSet()
        fresh.forEach { heard.add(current.start to it) }
        if (missed != null && warned.none { it.start >= missed.start && it.start < current.start }) {
            warned.add(missed)
            return Signal(Sound.Missed, missed)
        }
        if (current.complete && announced.none { it >= current.start }) {
            announced.add(current.start)
            return Signal(Sound.Chime, missed)
        }
        return Signal(if (fresh.isEmpty()) null else Sound.Tick, missed)
    }

    /**
     * Only once the new one's CP is read (a stray screen is not a new Pokémon) and all pictures of the one before it
     * are, and not when the user went back to one already warned about.
     */
    private fun missedPrevious(progress: ScanProgress): Checklist? {
        val previous = progress.previous ?: return null
        val cp = progress.current.cp
        if (previous.complete || previous.unread || cp == null) return null
        val name = progress.current.name
        return if (warned.any { it.cp == cp && it.name == name }) null else previous
    }
}
