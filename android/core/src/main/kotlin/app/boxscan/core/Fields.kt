package app.boxscan.core

import kotlinx.serialization.Serializable
import kotlin.math.abs
import kotlin.math.max

/**
 * One line of text on a saved screen. The box is in pixels from the top left: x, y, width, height (the same as
 * boxscan/platforms/mac/vision_ocr.swift writes).
 */
@Serializable
data class TextLine(val text: String, val confidence: Double, val box: List<Int>) {
    val left get() = box[0].toDouble()
    val top get() = box[1].toDouble()
    val width get() = box[2].toDouble()
    val height get() = box[3].toDouble()
    val right get() = left + width
    val centreX get() = left + width / 2
    val centreY get() = top + height / 2
}

/**
 * What one saved screen shows, as far as the phone needs it to say which screens of a Pokémon have been read.
 * The computer reads the values again from the same lines when the scan is brought over.
 */
data class ScreenReading(
    val frame: Int,  // 1 is the first second of the scan
    val cp: Int? = null,
    val maxHP: Int? = null,
    val species: String? = null,
    val nickname: String? = null,
    val code: String? = null,
    val moves: List<Move> = emptyList(),
    val maxState: String? = null,
    val maxMoves: List<String> = emptyList(),
    /** Moves whose name was read but not the power at the right of it. */
    val moveNames: List<Move> = emptyList(),
) {
    enum class Role(val raw: String) { Fast("fast"), Charged("charged"), Unknown("unknown"), MegaPlus("mega_plus") }

    data class Move(val name: String, val role: Role)

    val seconds get() = (frame - 1).toDouble()
    val fast get() = moves.firstOrNull { it.role == Role.Fast }?.name
}

/**
 * The rules of boxscan/scan/fields.py that the checklist needs. They are kept in step by made-up screens read by
 * both: harness/phone_cases.py writes phone/cases.json with Python's answers and RulesTest compares, on a computer
 * and again on a phone, whose patterns are read by another engine. The iPhone app has the same file in Swift
 * (ios/ScanCore/Sources/ScanCore/Fields.swift).
 */
object Fields {
    private val cp = Pattern("""[cC][pP]\s*(\d{3,4})\b""")
    private val hp = Pattern("""(\d{1,3})\s*/\s*(\d{1,3})\s*[Hh][Pp]""")
    private val species = Pattern(
        """(?:이\s+|^이)(\S.*?)\s*\((?:(?:을|를)\)(?:를|을)?\s*잡은|(?:은|는)\)(?:는|은)?\s*\d{4}\s*[-•.]\s*\d)""",
    )
    private val lucky = Pattern("""반짝반짝\s*포""")
    private val dynamax = Pattern("""^다이맥스$""")
    private val gigantamax = Pattern("""^거다이맥""")
    private val code = Pattern("""(?<![A-Za-z0-9])[Pp][Kk]\s?(\d{1,4})(?!\d)""")
    private val nicknameCode = Pattern("""(?<![0-9])(\d{2,3})$""")
    private val nicknameEdge = Pattern("""^[^가-힣A-Za-z0-9]*R?(?=[가-힣])""")
    private val letter = Pattern("""[가-힣A-Za-z]""")

    private val maxHeader = Pattern("""^[^가-힣]{0,2}[맥닉]스기[술숙][^가-힣]{0,2}$""")
    private val maxMove = Pattern("""^(?:(?:거다이|다이)[가-힣]{1,8}|거수[참탄])$""")
    private val maxLevel = Pattern("""레벨\s*(\d)""")
    private val maxTop = Pattern("""^MAX""", ignoringCase = true)
    private val maxFixed = mapOf(2 to "다이월", 3 to "다이리커버리")
    private const val MAX_SPACING = 0.265

    private val power = Pattern("""^(\d{1,3})(?:\s*\+\s*(\d{1,3}))?$""")
    private val nameEdges = Pattern("""^[^가-힣]+|[^가-힣]+$""")
    private val moveName = Pattern("""^(?:10)?[가-힣]{2,12}$""")
    private val plusName = Pattern("""[가-힣]\s*\+""")
    private val spaces = Pattern("""\s+""")
    private val cost = Pattern("""\d{1,3}(?:,\d{3})+""")
    private val middleCost = Pattern("""^[^가-힣]{0,3}\d{1,3}$""")
    private val moveHeader = Pattern("""체육관|채육관|제육|레이드|레미드""")
    private const val STATUS_BAR = 0.1

    // The words of the app's own window, which is in the iPhone's pictures: side by side with the Pokémon's name above
    // them or to their right, or one above the other in a column at the edge of the screen and nothing else.
    private val windowMarks = setOf("상세", "기술", "조사", "맥스")
    private val windowFirstMark = Pattern("""^상세(?:\s|$)""")
    private const val WINDOW_COLUMN = 0.13
    private const val HEAD = 0.9
    private val buttons = setOf(
        "해방", "해빙", "해벙", "애방", "해바", "해밤", "강화", "강차", "감화", "교환", "교한", "교체", "합체", "진화",
        "사용한다", "사용하다",
    )

    fun read(lines: List<TextLine>, frame: Int, width: Int): ScreenReading {
        val nickname = nickname(lines)
        var cp: Int? = null
        var maxHP: Int? = null
        var species: String? = null
        var maxState: String? = null
        for (text in lines.map { it.text.trim() }) {
            if (cp == null) cp = this.cp.search(text)?.get(1)?.toIntOrNull()
            if (maxHP == null) {
                val match = hp.search(text)
                val now = match?.get(1)?.toIntOrNull()
                val most = match?.get(2)?.toIntOrNull()
                if (now != null && most != null && 0 < now && now <= most) maxHP = most
            }
            if (species == null) species = this.species.search(text)?.get(1)
            if (gigantamax.matches(text)) {
                maxState = "gigantamax"
            } else if (dynamax.matches(text) && maxState != "gigantamax") {
                maxState = "dynamax"
            }
        }
        val moves = moves(lines, width.toDouble())
        return ScreenReading(
            frame, cp, maxHP, species, nickname, code(lines, nickname), moves.powered, maxState,
            maxMoves(lines, width.toDouble()), moves.names,
        )
    }

    /**
     * Whether a detail screen stands as it opened. The CP is 0.89 of the width above the HP line, which then lies one
     * width down. Once the user scrolls to the moves the CP is out of the picture first, and nothing covers it.
     */
    fun headShown(text: TextFrame): Boolean {
        val line = text.lines.firstOrNull { hp.matches(it.text) } ?: return false
        return line.top >= HEAD * text.width
    }

    /** The rows with a power at the right, and those whose name alone was read. */
    internal class Moves(val powered: List<ScreenReading.Move>, val names: List<ScreenReading.Move>)

    private class Row(val name: String, val plus: Boolean, val y: Double, val height: Double, val alone: Boolean)

    /**
     * Move rows, top to bottom (fields.parse_moves). The small digits of the power are missed more often than the name.
     * The computer then takes the name when the species can learn the move; the phone has no list of these and counts
     * every name.
     */
    internal fun moves(all: List<TextLine>, width: Double): Moves {
        fun isMark(line: TextLine) =
            line.text.trim() in windowMarks || windowFirstMark.matches(line.text.trim())
        fun onRowOf(line: TextLine, other: TextLine) =
            abs(other.centreY - line.centreY) <= max(8.0, line.height * 0.6)
        val marks = all.filter { isMark(it) }
        val lines = all.filter { !isMark(it) }
        val sideBySide = marks.filterIndexed { index, mark ->
            windowFirstMark.matches(mark.text.trim()) && (
                mark.right > WINDOW_COLUMN * width && mark.left < (1 - WINDOW_COLUMN) * width ||
                    mark.text.trim() !in windowMarks ||
                    marks.withIndex().any { (other, it) -> other != index && onRowOf(mark, it) }
                )
        }
        val maxPart = lines.filter { maxHeader.matches(it.text.trim()) }.minOfOrNull { it.centreY }
        val found = mutableListOf<Row>()
        for ((index, line) in lines.withIndex()) {
            var name = nameEdges.removed(line.text.trim())
            var spaced = false
            if (!moveName.matches(name)) {
                val compact = spaces.removed(name)  // "오버히 트" for 오버히트
                spaced = moveName.matches(compact)
                if (spaced) name = compact
            }
            if (name.startsWith("만")) {
                // "• 10만볼트": the digits are part of the name, not an icon. Also in "10 만 볼 트" and "• 10만볼트 그",
                // where the letters of the name have spaces between them in the line.
                val letters = name.map { Regex.escape(it.toString()) }
                if (Pattern("""(?<!\d)1[0O]\s*""" + letters.joinToString("""\s*""")).matches(line.text)) {
                    name = "10$name"
                }
            }
            if (line.left > 0.3 * width || !moveName.matches(name) || name in buttons ||
                line.centreY < STATUS_BAR * width
            ) continue
            val sameRow = lines.filterIndexed { other, it -> other != index && onRowOf(line, it) }
            if (sameRow.any { cost.matches(it.text) }) continue
            if (sameRow.any { 0.3 * width < it.left && it.right < 0.7 * width && middleCost.matches(it.text.trim()) }) {
                continue
            }
            val atRight = sameRow.filter { it.left > 0.7 * width }
            val powers = atRight.mapNotNull { power.search(it.text.trim()) }
            if (atRight.isEmpty()) {
                // The app's own window has its marks below the name, its flat strip to the left of it.
                val inWindow = sideBySide.any {
                    0 < it.centreY - line.centreY && it.centreY - line.centreY <= 3 * line.height ||
                        onRowOf(line, it) && it.left < line.left
                }
                if (!spaced && !inWindow && !plusName.matches(line.text) && !maxMove.matches(name) &&
                    (maxPart == null || line.centreY < maxPart)
                ) found.add(Row(name, false, line.centreY, line.height, alone = true))
                continue
            }
            if (powers.size != 1) continue
            var mega = false
            if (powers[0][2] != null) {
                mega = lines.any {
                    0 < it.centreY - line.centreY && it.centreY - line.centreY <= max(30.0, line.height * 2.2) &&
                        "메가" in it.text
                }
            }
            found.add(Row(name, plusName.matches(line.text) || mega, line.centreY, line.height, alone = false))
        }
        val rows = found.sortedBy { it.y }  // rows at the same height stay in the order they were read
        val powered = rows.filter { !it.alone }
        val names = rows.filter { it.alone }
        // The tab header is the lowest line with its words that still has move rows below it.
        val headers = lines.filter { moveHeader.matches(it.text) }.map { it.centreY }
        fun header(of: List<Row>) = of.lastOrNull()?.let { last -> headers.filter { it < last.y }.maxOrNull() }
        val overNames = header(names)
        return Moves(
            roles(powered, header(powered), powered),
            // Without the header it is not known which move a name is; other captions look the same.
            if (overNames == null) emptyList() else roles(names, overNames, rows),
        )
    }

    /** The normal attack is the first of `all` rows, right below the header. */
    private fun roles(rows: List<Row>, header: Double?, all: List<Row>): List<ScreenReading.Move> {
        val first = all.firstOrNull { header == null || it.y > header }?.y
        return rows.filter { header == null || it.y > header }.map { row ->
            val role = when {
                row.plus -> ScreenReading.Role.MegaPlus
                header == null -> ScreenReading.Role.Unknown
                row.y == first && row.y - header <= 3 * row.height -> ScreenReading.Role.Fast
                else -> ScreenReading.Role.Charged
            }
            ScreenReading.Move(row.name, role)
        }
    }

    /** The names of the 맥스기술 whose column was read (fields.parse_max_moves). */
    internal fun maxMoves(lines: List<TextLine>, width: Double): List<String> {
        val header = lines.firstOrNull { maxHeader.matches(it.text.trim()) } ?: return emptyList()
        val spacing = width * MAX_SPACING
        val names = HashMap<Int, String>()
        val seen = sortedSetOf<Int>()
        for (line in lines) {
            if (!(line.top > header.top && line.top - header.top <= spacing * 1.6)) continue
            val offset = (line.centreX - header.centreX) / spacing
            val column = Math.rint(offset).toInt() + 2  // a half goes to the even number, as Python's round
            if (column !in 1..3 || abs(offset - (column - 2)) >= 0.45) continue
            val text = line.text.trim()
            val name = nameEdges.removed(text)
            if (maxLevel.matches(text) || "LOCK" in text.uppercase() || maxTop.matches(text)) {
                seen.add(column)
            } else if (maxMove.matches(name) && !gigantamax.matches(text) && name != "다이맥스" ||
                maxFixed[column] != null && name.startsWith("다이") && name.codePointCount(0, name.length) >= 3
            ) {
                seen.add(column)
                names[column] = maxFixed[column] ?: name
            }
        }
        return seen.mapNotNull { names[it] ?: maxFixed[it] }
    }

    /** The name line: centred right above the HP line, skipping "반짝반짝 포켓몬" (fields.parse_nickname). */
    internal fun nickname(lines: List<TextLine>): String? {
        val index = lines.indexOfFirst { hp.matches(it.text) }
        if (index < 0) return null
        val below = lines[index]
        var best: TextLine? = null
        for ((other, line) in lines.withIndex()) {
            if (other == index) continue
            val gap = below.top - (line.top + line.height)
            if (!(-2 <= gap && gap <= 8 * max(below.height, 1.0) &&
                    abs(line.centreX - below.centreX) <= max(40.0, line.width / 2) &&
                    !lucky.matches(line.text) && letter.matches(line.text))
            ) continue
            if (best == null || line.top > best.top) best = line
        }
        return best?.text?.trim()?.ifEmpty { null }
    }

    /** The management number: "PK2" anywhere, or the number at the end of the nickname (fields.parse_code). */
    internal fun code(lines: List<TextLine>, nickname: String?): String? {
        var found = lines.flatMap { code.all(it.text.trim()) }.mapNotNull { it[1]?.toIntOrNull() }.toSet() - 0
        if (found.isEmpty() && nickname != null) {
            val number = nicknameCode.search(nicknameEdge.removed(nickname.trim()))?.get(1)?.toIntOrNull()
            if (number != null && number > 0) found = setOf(number)
        }
        return if (found.size == 1) found.first().toString().padStart(2, '0') else null
    }
}
