package app.boxscan.core

import java.io.ByteArrayOutputStream
import java.text.Normalizer
import java.util.Locale

/**
 * A part of the app, one tab each: the five that the computer's web app has, with the same pages in each
 * (boxscan/server/web/common.js, NAV_SECTIONS; tests/test_phone_server.py compares the two).
 */
enum class Part(val title: String, vararg val pages: Page) {
    /** The scan's own page is only shown for a scan (Place.Kind.Scan): the tab begins with a screen of the app. */
    Scan("스캔", Page("", "스캔")),
    Box("박스", Page("box", "내 박스")),
    Battle("배틀", Page("raid", "레이드"), Page("max", "맥스배틀")),
    Schedule("일정", Page("events", "이벤트"), Page("research", "리서치")),
    Growth("육성", Page("growth", "목표"), Page("rankings", "순위"));

    data class Page(val path: String, val name: String)
}

/**
 * What an address of the program's own pages stands for in the app, so that a link leads to the right tab:
 * "https://…/p/p-12ab34/raid?species=…".
 */
data class Place(
    val kind: Kind,
    /** Whose box it is ("p-12ab34"); null when the address leaves it open. */
    val profile: String?,
) {
    sealed interface Kind {
        /** A page of a tab. */
        data class Page(val part: Part, val path: String) : Kind

        /** The page of a scan, where its Pokémon are looked at and saved. */
        data class Scan(val id: String) : Kind

        /** The scan page without a scan; in the app that is the first screen of the tab. */
        data object Start : Kind

        /** A picture that a scan was read from. */
        data object Picture : Kind

        /** Anything else that the program answers. */
        data object Other : Kind
    }

    companion object {
        private val PICTURE = Regex("""api/scans/[^/]+/(frames|evidence)/[0-9]+""")
        private val ONLY_CALCULATES = setOf("recommend", "cached", "preview")

        fun of(address: String): Place {
            var parts = path(address).split("/").drop(1)
            var profile: String? = null
            if (parts.size >= 2 && parts[0] == "p") {
                profile = parts[1]
                parts = parts.drop(2)
            }
            val path = parts.joinToString("/")
            val part = Part.entries.firstOrNull { part -> part.pages.any { it.path == path } }
            val kind = when {
                path.isEmpty() -> asked(address, "scan").let { if (it.isNullOrEmpty()) Kind.Start else Kind.Scan(it) }
                part != null -> Kind.Page(part, path)
                path == "raids" -> Kind.Page(Part.Battle, "raid")  // its address until 2026-12: the program moves it on
                PICTURE.matches(path) -> Kind.Picture
                else -> Kind.Other
            }
            return Place(kind, profile)
        }

        /**
         * Whether a request changes what is saved, so that a page which was read before may be out of date. What only
         * calculates is sent the same way as what saves.
         */
        fun changes(method: String, address: String): Boolean =
            method !in setOf("GET", "HEAD") && lastPart(address) !in ONLY_CALCULATES

        /** Whether a request is for a recommendation, which can take long: the user may not want to wait for it. */
        fun calculates(address: String): Boolean = lastPart(address) == "recommend"

        /** What the program's server is asked for: the path with its query, as it was written. */
        fun target(address: String): String =
            address.substringBefore('#').substringAfter("://").let { rest ->
                val slash = rest.indexOf('/')
                if (slash < 0) "/" else rest.substring(slash)
            }

        internal fun lastPart(address: String): String = path(address).trimEnd('/').substringAfterLast('/')

        private fun path(address: String): String = decoded(target(address).substringBefore('?'))

        private fun asked(address: String, name: String): String? =
            target(address).substringAfter('?', "").split("&").map { it.split("=", limit = 2) }
                .firstOrNull { decoded(it[0]) == name }?.let { decoded(it.getOrElse(1) { "" }) }

        /** Percent signs taken out again. (URLDecoder would make a space of a plus sign, which a path may have.) */
        fun decoded(text: String): String {
            if ('%' !in text) return text
            val bytes = ByteArrayOutputStream()
            var index = 0
            while (index < text.length) {
                val code = if (text[index] == '%' && index + 2 < text.length) {
                    text.substring(index + 1, index + 3).toIntOrNull(16)
                } else {
                    null
                }
                if (code != null) {
                    bytes.write(code)
                    index += 3
                } else {
                    val end = if (text[index].isHighSurrogate() && index + 1 < text.length) index + 2 else index + 1
                    bytes.write(text.substring(index, end).toByteArray())
                    index = end
                }
            }
            return String(bytes.toByteArray())
        }
    }
}

/** Finding a name as the web app's quick search does (common.js, searchMatch): "마기" and "ㅁㄱㄹ" both find 마기라스. */
object NameSearch {
    private const val FIRST = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"

    /** The first consonant of every syllable; what is no Korean syllable stays as it is. */
    fun initials(text: String): String = whole(text).map { letter ->
        val place = letter.code - 0xAC00
        if (place in 0 until 11172) FIRST[place / 588] else letter
    }.joinToString("")

    fun matches(text: String?, query: String): Boolean {
        val wanted = plain(query)
        val given = plain(text ?: "")
        if (wanted.isEmpty() || wanted in given) return true
        return wanted.all { it in 'ㄱ'..'ㅎ' } && wanted in initials(given)
    }

    private fun plain(text: String): String = whole(text).filterNot { it.isWhitespace() }.lowercase(Locale.ROOT)

    /** A name's letters may come in parts (NFD). */
    private fun whole(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFC)
}
