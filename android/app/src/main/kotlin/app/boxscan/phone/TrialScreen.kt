package app.boxscan.phone

import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import app.boxscan.core.DataFolder
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale

/**
 * How long this phone takes for a raid recommendation, in the Python inside the app (docs/phone-apps.md 8.7).
 * On the main thread.
 */
class Trial(private val context: Context, private val program: Program) {
    var runs by mutableStateOf<List<Engine.Timed.Run>>(emptyList())
        private set
    var party by mutableStateOf<List<String>>(emptyList())
        private set
    var timing by mutableStateOf(false)
        private set
    var problem by mutableStateOf<String?>(null)
        private set

    /**
     * The app went behind another one while a run was being timed. Android may hold an app there, so that run's time
     * can have the wait in it.
     */
    var behind by mutableStateOf(false)
        private set
    private var box: Int? = null
    private var heat = emptyList<String>()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    /** Calculates the seed's boss a few times, one after another, and keeps how long each took. */
    fun time() {
        val seed = program.started?.seed ?: return
        if (timing) return
        timing = true
        runs = emptyList()
        party = emptyList()
        problem = null
        behind = false
        heat = listOf(context.heat)
        val before = program.model.timesBehind
        scope.launch {
            while (runs.size < ROUNDS && problem == null) {
                val timed = withContext(Dispatchers.IO) { runCatching { program.engine.measure(seed.boss, seed.tier) } }
                timed.onSuccess {
                    runs = runs + it.runs
                    party = it.party
                    box = it.box
                    problem = it.detail
                }.onFailure { problem = it.message ?: it.javaClass.simpleName }
                if (program.model.timesBehind != before) behind = true
                if (heat.last() != context.heat) heat = heat + context.heat
            }
            timing = false
        }
    }

    /** What to send back after a try on a real phone. */
    val record: String
        get() {
            var head = "박스 스캔 ${ScanModel.VERSION} · ${ScanModel.DEVICE} · Android ${Build.VERSION.RELEASE}"
            val lines = mutableListOf<String>()
            when (val state = program.state) {
                is Program.State.On -> {
                    val started = state.started
                    head += " · Python ${started.info.python}"
                    lines += "데이터 준비 ${started.planting.two}초 · Python 켜기 ${started.loading.two}초 · " +
                        "프로그램 준비 ${started.preparing.two}초" + if (started.first) " (새로 깐 뒤 첫 실행)" else ""
                    lines += "데이터: ${started.seed.words}" + (box?.let { " · 잰 박스 ${it}마리" } ?: "")
                    if (runs.isNotEmpty()) {
                        val times = runs.joinToString(" · ") {
            if (it.status == 200) "${it.seconds.two}초" else "실패(${it.status})"
        }
                        lines += "추천 계산(${started.seed.boss} ${started.seed.tier}성): $times" +
                            if (party.isEmpty()) "" else " · 파티 ${party.size}마리"
                    }
                }
                is Program.State.Failed -> lines += "Python을 켜지 못함: ${state.why}"
                else -> lines += "Python을 아직 켜지 않음"
            }
            if (behind) lines += "재는 동안 앱이 뒤로 갔음: 위 시간에 멈춰 있던 시간이 들어 있을 수 있음"
            problem?.let { lines += "오류: $it" }
            if (heat.isNotEmpty()) lines += "발열: " + heat.joinToString(" → ")
            if (context.getSystemService(PowerManager::class.java).isPowerSaveMode) lines += "절전 모드 켜짐"
            lines += "메모리 ${DeviceWatch.memory()}MB"
            return (listOf(head) + lines).joinToString("\n")
        }

    companion object {
        const val ROUNDS = 3
    }
}

private val DataFolder.Seed.words get() = if (madeUp) "지어낸 박스 · 지어낸 기준 자료" else "내 박스 · 기준 자료 $reference"
private val Double.two: String get() = String.format(Locale.ROOT, "%.2f", this)

@Composable
fun TrialScreen(program: Program) {
    val trial = program.trial
    Column(Modifier.fillMaxSize()) {
        ScreenBar("추천 계산 시험", program::back)
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            PageContent {
                About(program.state)
                program.started?.let { Timing(program, trial, it.seed) }
                Card(title = "시험 기록") {
                    val record = trial.record
                    Text(record, color = colours.quiet, style = Type.footnote)
                    CopyButton("기록 복사", record)
                }
            }
        }
    }
}

@Composable
private fun About(state: Program.State) {
    Card(title = "이 휴대폰 안의 Python") {
        when (state) {
            is Program.State.On -> {
                val started = state.started
                Fact("Python", started.info.python)
                Fact("켜는 데", "${(started.planting + started.loading + started.preparing).two}초")
                Fact("데이터", started.seed.words)
            }
            is Program.State.Failed -> {
                Notice("Python을 켜지 못했습니다. 아래 기록을 복사해 보내 주세요.")
                Text(state.why, color = colours.quiet, style = Type.caption, fontFamily = FontFamily.Monospace)
            }
            else -> Row(
                horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically,
            ) {
                Waiting()
                Text("켜는 중입니다. 앱을 새로 깐 뒤 처음에는 더 걸립니다.", style = Type.subheadline)
            }
        }
        Text(
            "컴퓨터에서 쓰는 계산 코드가 이 휴대폰 안에서 그대로 돕니다. 계산에는 인터넷도 컴퓨터도 쓰지 않습니다.",
            color = colours.quiet, style = Type.footnote,
        )
    }
}

@Composable
private fun Timing(program: Program, trial: Trial, seed: DataFolder.Seed) {
    Card(title = "추천 시간") {
        Text(
            "${seed.boss} ${seed.tier}성 레이드 추천을 ${Trial.ROUNDS}번 계산해 걸린 시간을 잽니다. 재는 동안 이 화면을 그대로 두세요.",
            style = Type.subheadline,
        )
        trial.runs.forEachIndexed { index, run ->
            Fact("${index + 1}번째", if (run.status == 200) "${run.seconds.two}초" else "실패(${run.status})")
        }
        trial.problem?.let { Notice(it) }
        if (trial.behind) Notice("재는 동안 앱이 뒤로 갔습니다. 멈춰 있던 시간이 들어갔을 수 있으니 다시 재 주세요.")
        MainButton(
            when {
                trial.timing -> "계산하는 중 (${minOf(trial.runs.size + 1, Trial.ROUNDS)}/${Trial.ROUNDS})"
                trial.runs.isEmpty() -> "시간 재기"
                else -> "다시 재기"
            },
            onClick = trial::time,
            enabled = !trial.timing,
        )
        if (!trial.timing) {
            if (trial.party.isNotEmpty()) {
                Text("추천된 파티: " + trial.party.joinToString(", "), color = colours.quiet, style = Type.footnote)
            }
            // Not while a run is timed: a screen's own calculation would share the processor with it.
            QuietButton("배틀 화면에서 계산하기", onClick = {
                program.open("raid?species=${Uri.encode(seed.boss)}&tier=${seed.tier}")
            })
        }
    }
}
