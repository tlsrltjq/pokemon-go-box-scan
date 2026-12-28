package app.boxscan.fixtures

import app.boxscan.core.Appraisal
import app.boxscan.core.Checklist
import app.boxscan.core.Fields
import app.boxscan.core.ScreenReading
import app.boxscan.core.TextLine
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * phone/cases.json: made-up cases with the answers of the computer's rules (harness/phone_cases.py). The core's tests
 * go through all of them on a computer. The screens and the scans depend on how the system reads a pattern, which a
 * phone does with an engine of its own, so the app's tests go through these two kinds on a phone as well.
 */
class Cases(text: String) {
    private val cases = Json.parseToJsonElement(text).jsonObject

    fun items(kind: String): List<JsonObject> = cases.getValue(kind).jsonArray.map { it.jsonObject }

    /** The screens whose text is not parsed as the computer parses it. */
    fun wrongScreens(): List<String> = items("screens").mapIndexedNotNull { index, item ->
        val lines = item.getValue("lines").jsonArray.map { row ->
            val values = row.jsonArray
            TextLine(values[0].jsonPrimitive.content, 1.0, values.drop(1).map { it.jsonPrimitive.int })
        }
        val found = Fields.read(lines, 1, item.getValue("width").jsonPrimitive.int)
        val expected = reading(item.getValue("answer").jsonObject, 1)
        if (found == expected) null else "screen $index: $found, not $expected"
    }

    /** The scans whose Pokémon and their checklists are not the computer's (live._checklist). */
    fun wrongScans(): List<String> = items("scans").mapIndexedNotNull { index, item ->
        val answer = item.getValue("answer").jsonObject.getValue("pokemon").jsonArray.map { it.jsonObject }
        val expected = answer.map { one ->
            Pokemon(
                one.text("species"), one.text("nickname"), one.whole("cp"),
                one.getValue("start_seconds").jsonPrimitive.double,
                one.getValue("has").jsonObject.mapValues { it.value.jsonPrimitive.boolean },
                one.getValue("complete").jsonPrimitive.boolean,
            )
        }
        val found = Checklist.all(frames(item), windows(item)).map { one ->
            Pokemon(
                one.species, one.nickname, one.cp, one.start, one.wanted.associate { it.raw to (it in one.read) },
                one.complete,
            )
        }
        if (found == expected) null else "scan $index: $found, not $expected"
    }

    /** The parsed screens of a scan. */
    fun frames(scan: JsonObject): List<ScreenReading> = scan.getValue("frames").jsonArray.map { it.jsonObject }
        .map { reading(it, it.getValue("frame").jsonPrimitive.int) }

    /** The appraisals of a scan. */
    fun windows(scan: JsonObject): List<Appraisal> = scan.getValue("appraisals").jsonArray.map { window(it.jsonArray) }

    /** [start, end, [attack, defense, HP] or null] */
    fun window(row: JsonArray) = Appraisal(
        row[0].jsonPrimitive.double, row[1].jsonPrimitive.double,
        row[2].takeIf { it !is JsonNull }?.jsonArray?.map { it.jsonPrimitive.int },
    )

    /** One Pokémon of a scan as live._checklist gives it. */
    private data class Pokemon(
        val species: String?,
        val nickname: String?,
        val cp: Int?,
        val start: Double,
        val has: Map<String, Boolean>,
        val complete: Boolean,
    )

    private fun JsonObject.text(key: String) = this[key]?.takeIf { it !is JsonNull }?.jsonPrimitive?.content
    private fun JsonObject.whole(key: String) = this[key]?.takeIf { it !is JsonNull }?.jsonPrimitive?.int

    /** A parsed screen as harness/phone_cases.py writes it. */
    private fun reading(item: JsonObject, frame: Int) = ScreenReading(
        frame, item.whole("cp"), item.whole("max_hp"), item.text("species"), item.text("nickname"), item.text("code"),
        item.moves("moves"), item.text("max_state"),
        item["max_moves"]?.jsonArray?.map { it.jsonPrimitive.content } ?: emptyList(), item.moves("move_names"),
    )

    private fun JsonObject.moves(key: String) = this[key]?.jsonArray?.map { it.jsonArray }?.map { move ->
        ScreenReading.Move(
            move[0].jsonPrimitive.content,
            ScreenReading.Role.entries.first { it.raw == move[1].jsonPrimitive.content },
        )
    } ?: emptyList()
}
