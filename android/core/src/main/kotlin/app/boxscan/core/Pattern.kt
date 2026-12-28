package app.boxscan.core

import java.util.regex.Pattern as Compiled

/**
 * A regular expression used the way boxscan/scan/fields.py uses Python's `re`, so that a rule here can be compared
 * with its original line by line. Digits, spaces and word ends are Unicode's, as in Python and on the iPhone.
 */
internal class Pattern(pattern: String, ignoringCase: Boolean = false) {
    private val expression =
        Compiled.compile(pattern, unicode or if (ignoringCase) Compiled.CASE_INSENSITIVE else 0).toRegex()

    /** `re.search`: the groups of the first match (the whole match first), or null. */
    fun search(text: String): List<String?>? = expression.find(text)?.let(::groups)

    /** `re.finditer` */
    fun all(text: String): List<List<String?>> = expression.findAll(text).map(::groups).toList()

    fun matches(text: String): Boolean = expression.containsMatchIn(text)

    /** `re.sub` with nothing. */
    fun removed(from: String): String = expression.replace(from, "")

    private fun groups(match: MatchResult): List<String?> = match.groups.map { it?.value }

    private companion object {
        /**
         * A computer's Java reads \d, \s and \b the Unicode way only when it is told to. Android always does and
         * refuses to be told. Both then answer the cases of phone/cases.json alike, the phone in the app's own tests.
         */
        val unicode: Int = try {
            Compiled.compile("", Compiled.UNICODE_CHARACTER_CLASS)
            Compiled.UNICODE_CHARACTER_CLASS
        } catch (_: IllegalArgumentException) {
            0
        }
    }
}

/** `difflib.SequenceMatcher(None, a, b).ratio()`: how alike two names are, from 0 to 1. */
internal fun similarity(first: String, second: String): Double {
    val a = first.codePoints().toArray()
    val b = second.codePoints().toArray()
    if (a.isEmpty() && b.isEmpty()) return 1.0

    fun matching(aFrom: Int, aTo: Int, bFrom: Int, bTo: Int): Int {
        var bestA = aFrom
        var bestB = bFrom
        var bestSize = 0
        var ending = HashMap<Int, Int>()  // position in b: length of the match that ends there and at the row before
        for (i in aFrom until aTo) {
            val row = HashMap<Int, Int>()
            for (j in bFrom until bTo) {
                if (a[i] != b[j]) continue
                val size = (ending[j - 1] ?: 0) + 1
                row[j] = size
                if (size > bestSize) {
                    bestA = i - size + 1
                    bestB = j - size + 1
                    bestSize = size
                }
            }
            ending = row
        }
        if (bestSize == 0) return 0
        return bestSize + matching(aFrom, bestA, bFrom, bestB) +
            matching(bestA + bestSize, aTo, bestB + bestSize, bTo)
    }
    return 2.0 * matching(0, a.size, 0, b.size) / (a.size + b.size)
}

private const val INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
private const val FINALS = "ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"

/** A name letter by letter (자모), as boxscan/scan/hangul.py takes it apart: 뮤츠 is ㅁㅠㅊㅡ. */
internal fun letters(name: String): String = buildString {
    for (char in name) {
        val code = char.code - 0xAC00
        if (code !in 0 until 11172) {
            append(char)
            continue
        }
        append(INITIALS[code / 588]).append('ㅏ' + code % 588 / 28)
        if (code % 28 > 0) append(FINALS[code % 28 - 1])
    }
}

/** One name read twice, of which one letter in four may be misread (hangul.NAME_SIMILARITY). */
internal fun sameName(first: String, second: String): Boolean =
    first == second || similarity(letters(first), letters(second)) >= 0.75
