package app.boxscan.core

/** The value read most often; the one read first wins a tie, as Python's Counter.most_common does. */
internal fun <Value> vote(values: List<Value>): Pair<Value, Int>? {
    val counts = LinkedHashMap<Value, Int>()
    for (value in values) counts[value] = (counts[value] ?: 0) + 1
    var best: Pair<Value, Int>? = null
    for ((value, votes) in counts) {
        if (votes > (best?.second ?: 0)) best = value to votes
    }
    return best
}

/** Saved screens in time order, split into one group per Pokémon (boxscan/scan/grouping.py). */
internal object Grouping {
    fun groups(frames: List<ScreenReading>): List<List<ScreenReading>> {
        val groups = mutableListOf<MutableList<ScreenReading>>()
        for ((index, frame) in frames.withIndex()) {
            val current = groups.lastOrNull()
            if (current != null &&
                !(conflicts(current, frame) && confirmed(current, frames.subList(index + 1, frames.size)))
            ) {
                current.add(frame)
            } else {
                groups.add(mutableListOf(frame))
            }
        }
        return groups
    }

    /** Whether the next screen with a value conflicts with the group too; one stray reading starts no new Pokémon. */
    private fun confirmed(group: List<ScreenReading>, following: List<ScreenReading>): Boolean {
        for (frame in following) {
            if (frame.cp != null || frame.maxHP != null || frame.species != null || frame.code != null) {
                return conflicts(group, frame)
            }
            val fast = frame.fast ?: continue
            if (conflicts(group, frame)) return true
            if (vote(group.mapNotNull { it.fast })?.first == fast) return false
        }
        return false
    }

    private fun conflicts(group: List<ScreenReading>, frame: ScreenReading): Boolean {
        val cp = frame.cp
        val seenCP = vote(group.mapNotNull { it.cp })
        if (cp != null && seenCP != null && seenCP.second >= 2 && cp != seenCP.first && !croppedCP(cp, seenCP.first)) {
            return true
        }
        val hp = frame.maxHP
        val seenHP = vote(group.mapNotNull { it.maxHP })
        if (hp != null && seenHP != null && seenHP.second >= 2 && hp != seenHP.first) return true
        val fast = frame.fast
        val seenFast = vote(group.mapNotNull { it.fast })
        if (fast != null && seenFast != null && seenFast.second >= 2 && fast != seenFast.first &&
            similarity(fast, seenFast.first) < 0.75
        ) return true
        for (key in listOf<(ScreenReading) -> String?>({ it.species }, { it.code })) {
            val seen = group.mapNotNull(key).toSet()
            val value = key(frame)
            if (!value.isNullOrEmpty() && seen.isNotEmpty() && value !in seen) return true
        }
        return false
    }

    /** One CP is the other with its last digit cut off (2787 read as 278 behind the Pokémon). */
    fun croppedCP(a: Int, b: Int): Boolean {
        val first = a.toString()
        val second = b.toString()
        val (short, long) = if (first.length <= second.length) first to second else second to first
        return long.length == short.length + 1 && long.startsWith(short)
    }

    /** The CP vote, leaving out readings that are another reading with its last digit cut off. */
    fun cp(group: List<ScreenReading>): Int? {
        val values = group.mapNotNull { it.cp }
        val whole = values.filter { value ->
            values.none { croppedCP(value, it) && it.toString().length > value.toString().length }
        }
        return vote(whole.ifEmpty { values })?.first
    }
}
