package app.boxscan.phone

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.boxscan.core.Manifest
import app.boxscan.core.Measurements
import java.util.Locale
import kotlin.math.roundToInt

/** A scan's file: what is in it, how to bring it to a computer, and how the phone held up. */
@Composable
fun SavedScanScreen(program: Program, name: String, doors: Doors) {
    val model = program.model
    val scan = model.saved.firstOrNull { it.id == name }
    // The message says how this scan ended. Once the screen is left it has been read.
    DisposableEffect(name) { onDispose { model.message = null } }

    Column(Modifier.fillMaxSize()) {
        ScreenBar(program.rows.firstOrNull { it.id == name }?.title ?: "스캔", program::back)
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            if (scan != null) PageContent { Record(program, scan, doors) }
        }
    }
}

@Composable
private fun Record(program: Program, scan: SavedScan, doors: Doors) {
    val report = remember(scan.id) { Report(scan.manifest) }
    var deleting by remember { mutableStateOf(false) }
    program.model.message?.let { Notice(it) }
    if (scan.manifest.pokemon.isEmpty()) {
        Notice(
            if (scan.manifest.measured.recording == null) {
                "포켓몬 화면을 하나도 읽지 못했습니다. ‘앱 하나’를 공유했다면 포켓몬 GO를 골랐는지, " +
                    "포켓몬마다 상세 화면을 1~2초 보여 주었는지 보고 다시 스캔해 주세요."
            } else {
                "이 영상에서 포켓몬 화면을 하나도 읽지 못했습니다. 포켓몬 GO를 찍은 화면 녹화인지, " +
                    "포켓몬마다 상세 화면을 1~2초 보여 주었는지 봐 주세요."
            },
        )
    }
    Card(title = scan.summary) {
        PokemonList(scan.manifest.pokemon)
        MainButton("컴퓨터로 보내기", onClick = { doors.send(scan.file) })
        Text(
            "컴퓨터의 박스에도 넣을 때만 보내면 됩니다. 이 휴대폰의 박스와 컴퓨터의 박스는 따로입니다. " +
                "같은 Wi-Fi에서 이 휴대폰의 브라우저로 박스 스캔 웹을 열고 ‘녹화 영상 올리기’에서 이 파일을 고르면 됩니다. " +
                "파일 고르는 창의 메뉴에 ‘박스 스캔’이 있습니다. 퀵 쉐어나 메신저로 보내도 됩니다.",
            color = colours.quiet,
            style = Type.footnote,
        )
    }
    Card(title = "시험 기록") {
        report.items.forEach { ReportRow(it) }
        CopyButton("기록 복사", report.text)
    }
    QuietButton(
        "이 스캔 지우기", onClick = { deleting = true }, colour = colours.danger, alignment = Alignment.Center,
    )
    if (deleting) {
        val row = program.rows.firstOrNull { it.id == scan.id } ?: ScanRow(scan, null, done = false)
        DeleteScan({ program.delete(listOf(row)) }) { deleting = false }
    }
}

/** One question of the report with its answer; a screen reader hears the mark, the question and the answer as one. */
@Composable
private fun ReportRow(item: Report.Item) {
    Column(Modifier.semantics(mergeDescendants = true) {}, verticalArrangement = Arrangement.spacedBy(3.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            item.good?.let { Verdict(it) }
            Text(item.question, Modifier.weight(1f), style = Type.body, fontWeight = FontWeight.SemiBold)
        }
        Text(item.answer, color = colours.quiet, style = Type.subheadline)
    }
}

/** A tick on a disc for "good", an exclamation mark on a triangle for "have a look". Drawn: there is no icon set. */
@Composable
private fun Verdict(good: Boolean) {
    val colour = if (good) colours.doneText else colours.warnText
    val ink = colours.surface
    // As tall as one line of the question and as wide as its letters, so it sits beside the first line and grows
    // with the text.
    val (width, height) = with(LocalDensity.current) { Type.body.fontSize.toDp() to Type.body.lineHeight.toDp() }
    Canvas(Modifier.size(width, height).semantics { contentDescription = if (good) "좋음" else "확인 필요" }) {
        val side = size.minDimension
        val left = (size.width - side) / 2
        val top = (size.height - side) / 2
        val line = side * 0.11f
        if (good) {
            drawCircle(colour, side / 2, Offset(left + side / 2, top + side / 2))
            val tick = Path().apply {
                moveTo(left + side * 0.27f, top + side * 0.52f)
                lineTo(left + side * 0.43f, top + side * 0.68f)
                lineTo(left + side * 0.73f, top + side * 0.35f)
            }
            drawPath(tick, ink, style = Stroke(line, cap = StrokeCap.Round, join = StrokeJoin.Round))
        } else {
            val triangle = Path().apply {
                moveTo(left + side * 0.5f, top + side * 0.1f)
                lineTo(left + side * 0.95f, top + side * 0.9f)
                lineTo(left + side * 0.05f, top + side * 0.9f)
                close()
            }
            drawPath(triangle, colour)
            drawPath(triangle, colour, style = Stroke(line, join = StrokeJoin.Round))  // rounds the three corners
            val middle = left + side / 2
            drawLine(ink, Offset(middle, top + side * 0.4f), Offset(middle, top + side * 0.62f), line, StrokeCap.Round)
            drawCircle(ink, line * 0.6f, Offset(middle, top + side * 0.77f))
        }
    }
}

/** The measurements as answers to the four things the first version has to find out. Of a recording there are others. */
class Report(private val manifest: Manifest) {
    /** `good` is null when there was nothing to judge. */
    data class Item(val question: String, val answer: String, val good: Boolean?)

    val items: List<Item> = manifest.measured.recording?.let(::ofRecording) ?: ofScan()

    /** How the text was read, after the words that say how often. */
    private fun reading(often: String): List<String> {
        val m = manifest.measured
        val reading = mutableListOf(often)
        if (m.textRuns > 0) {
            reading += "한 번에 평균 ${(m.textSeconds / m.textRuns).short}초, 가장 느릴 때 ${m.textSlowest.short}초"
        }
        reading += "실패 ${m.textFailures}번"
        // A recording waits for the reader.
        if (m.recording == null && m.textWaiting > 2) reading += "가장 밀렸을 때 ${m.textWaiting}장"
        m.textError?.let { reading += "오류: $it" }
        return reading
    }

    private fun heat(): Item {
        val m = manifest.measured
        val heat = mutableListOf(if (m.heat.isEmpty()) "발열 기록 없음" else "발열 " + m.heat.joinToString(" → "))
        val start = m.batteryStart
        val end = m.batteryEnd
        if (start != null && end != null) {
            // The level is a part of one, as in the iPhone app's files.
            heat += "배터리 ${(start * 100).roundToInt()}% → ${(end * 100).roundToInt()}%" +
                (if (m.charging) "(충전 중)" else "") + ", ${manifest.seconds.spelled} 동안"
        }
        heat += "CPU 평균 ${m.processorAverage}%" +
            (if (m.processorBusiest > 0) ", 가장 바쁜 1분 ${m.processorBusiest}%" else "")
        heat += "메모리 최대 ${m.memoryMegabytes}MB"
        // Of the names for heat (보통, 조금 따뜻함, 따뜻함, 뜨거움, 매우 뜨거움) the last two need a look.
        return Item(
            "뜨거워지거나 배터리가 많이 닳았나", heat.joinToString(" · "), m.heat.none { it.endsWith("뜨거움") },
        )
    }

    private fun ofRecording(recording: Measurements.Recording): List<Item> {
        val m = manifest.measured
        val took = recording.took
        val film = listOfNotNull(
            "${recording.size}, ${recording.length.spelled}",
            "${manifest.seconds.spelled}까지 읽음",
            if (took == null) "도중에 앱이 꺼져 걸린 시간은 모름" else "읽는 데 ${took.spelled}",
            "끝난 까닭: ${m.stopped ?: "모름"}",
            m.device,
        )
        return listOf(
            Item(
                "글자를 읽었나", reading("${m.textRuns}번 읽음").joinToString(" · "),
                m.textRuns > 0 && m.textFailures == 0,
            ),
            Item("영상을 얼마나 빨리 읽었나", film.joinToString(" · "), took?.let { it <= manifest.seconds }),
            heat(),
        )
    }

    private fun ofScan(): List<Item> {
        val m = manifest.measured
        val capture = mutableListOf("받은 화면 ${m.screens}장")
        capture += if (m.pauses == 0) "멈춘 적 없음" else "${m.pauses}번 멈춤, 가장 길게 ${m.longestPause.short}초"
        capture += "끝난 까닭: ${m.stopped ?: "모름"}"
        capture += listOfNotNull(m.device, m.source, m.screenFormat)

        // A single picture without the CP is common: the Pokémon moves in front of it. Covered is a CP that was not
        // on any of a Pokémon's pictures.
        val pokemon = manifest.pokemon
        val withoutCP = pokemon.count { it.cp == null }
        val covered = listOf(
            m.window?.let { window -> window + (m.windowSize?.let { " ($it)" } ?: "") } ?: "창 기록 없음",
            "CP를 끝내 못 읽은 포켓몬 ${pokemon.size}마리 중 ${withoutCP}마리(상세 화면 ${m.details}장 중 ${m.detailsUnread}장에서 못 읽음)",
            "조사 화면 ${m.appraised}마리 중 이름을 못 읽은 것 ${m.appraisedUnread}마리",
        )
        // A window that did not open covers nothing, and without a Pokémon there was nothing to cover.
        val judged = m.windowSize != null && pokemon.isNotEmpty()
        return listOf(
            Item(
                "게임 뒤에서 글자를 읽었나", reading("게임 뒤에서 ${m.textRunsBehind}번 읽음").joinToString(" · "),
                m.textRunsBehind > 0 && m.textFailures == 0 && m.textWaiting <= BEHIND,
            ),
            // A screen is on for one or two seconds, so none is lost in a pause shorter than that.
            Item("끊기지 않았나", capture.joinToString(" · "), m.longestPause < 1 && m.screens > 0),
            heat(),
            Item(
                "작은 창이 글자를 가렸나", covered.joinToString(" · "),
                if (judged) withoutCP * 10 <= pokemon.size && m.appraisedUnread * 10 <= m.appraised else null,
            ),
        )
    }

    /** The whole report as lines of text, for sending to whoever looks into how a scan went. */
    val text: String
        get() = (listOf("박스 스캔 ${manifest.app} · ${manifest.system} · ${manifest.recognizer}") +
            items.map { item ->
                val verdict = when (item.good) {
                    true -> "좋음"
                    false -> "확인"
                    null -> "해당 없음"
                }
                "[$verdict] ${item.question}: ${item.answer}"
            }).joinToString("\n")

    private companion object {
        /** With more pictures waiting than this the phone did not keep up, and saving took a while. */
        const val BEHIND = 10
    }
}

/** At most two decimals and no zeros at the end: 3, 0.5, 1.25. */
private val Double.short: String
    get() = String.format(Locale.ROOT, "%.2f", this).trimEnd('0').trimEnd('.')
