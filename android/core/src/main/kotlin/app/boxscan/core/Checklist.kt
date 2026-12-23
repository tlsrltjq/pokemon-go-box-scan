package app.boxscan.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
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
        /** Every Pokémon of the scan so far, in the order it was shown. */
        fun all(frames: List<ScreenReading>, appraisals: List<Appraisal>): List<Checklist> {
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
            return groups.mapIndexed { index, group -> of(group, index + 1, ivs[index]) }
        }

        private fun of(group: List<ScreenReading>, number: Int, iv: Boolean): Checklist {
            val moves = group.flatMap { it.moves }
            val fast = vote(moves.filter { it.role == ScreenReading.Role.Fast }.map { it.name })?.first
            val charged = moves.any {
                it.name != fast && (it.role == ScreenReading.Role.Charged || it.role == ScreenReading.Role.Unknown)
            }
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
                cp, group[0].seconds, read, wanted,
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
 */
class Signals {
    enum class Sound { Tick, Chime, Missed }

    /** The sound, and the previous Pokémon while it still lacks a screen. */
    data class Signal(val sound: Sound?, val missed: Checklist?)

    private val heard = HashMap<String, MutableSet<Checklist.Screen>>()
    private val announced = HashSet<String>()
    private val warned = mutableListOf<Checklist>()

    fun next(progress: ScanProgress): Signal {
        val current = progress.current
        val key = key(current)
        val missed = missedPrevious(progress)
        val known = heard.getOrPut(key) { mutableSetOf() }
        val fresh = current.read - known
        known.addAll(fresh)
        if (missed != null && warned.none { key(it) == key(missed) }) {
            warned.add(missed)
            return Signal(Sound.Missed, missed)
        }
        if (current.complete && announced.add(key)) return Signal(Sound.Chime, missed)
        return Signal(if (fresh.isEmpty()) null else Sound.Tick, missed)
    }

    /**
     * Only once the new one's CP is read (a stray screen is not a new Pokémon), and not when the user went back to
     * one already warned about.
     */
    private fun missedPrevious(progress: ScanProgress): Checklist? {
        val previous = progress.previous ?: return null
        val cp = progress.current.cp
        if (previous.complete || cp == null) return null
        val name = progress.current.name
        return if (warned.any { it.cp == cp && it.name == name }) null else previous
    }

    private fun key(pokemon: Checklist) = "${pokemon.number}:${pokemon.start}"
}
