package app.boxscan.phone

import android.system.Os
import android.text.format.Formatter
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.boxscan.core.DataFolder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** How a scan tells the user what it has read, whose boxes there are, and what of them is on this phone. */
@Composable
fun SettingsScreen(program: Program, doors: Doors) {
    Column(Modifier.fillMaxSize()) {
        ScreenBar("설정", program::back)
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            PageContent {
                WhileScanning(program.model, doors)
                program.started?.let { started ->
                    Profiles(program)
                    OnThisPhone(program, started.seed)
                }
                Card {
                    GoingRow("추천 계산 시험") { program.way += Program.Screen.Trial }
                    Rule()
                    GoingRow("개인정보처리방침") { program.way += Program.Screen.Privacy }
                    Rule()
                    GoingRow("오픈소스와 데이터 출처") { program.way += Program.Screen.Licences }
                    Rule()
                    Fact("버전", ScanModel.VERSION)
                    Small(
                        "로그인이 없고, 읽은 것은 밖으로 보내지 않습니다. 인터넷은 보스, 이벤트, 필드 리서치, 출시 목록을 새로 받을 때만 " +
                            "씁니다. 앱을 보고 있는 동안 목록이 오래되면 저절로 받으며, 보통 하루에 1 MB가 되지 않습니다.",
                    )
                    Small(
                        "박스 스캔은 개인이 만든 비공식 앱입니다. 포켓몬 GO를 운영하는 Scopely, 포켓몬컴퍼니, 닌텐도와 관계가 없고 " +
                            "이들이 승인한 앱이 아닙니다. 포켓몬과 포켓몬 GO는 각 권리자의 상표입니다.",
                    )
                }
            }
        }
    }
}

@Composable
private fun Small(text: String) = Text(text, color = colours.quiet, style = Type.footnote)

@Composable
private fun WhileScanning(model: ScanModel, doors: Doors) {
    Card(title = "스캔하는 동안") {
        SwitchRow("소리로 알리기", model.sound) { model.sound = it }
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("게임 위 작은 창", style = Type.body)
            Segments(StatusWindow.Shape.entries, model.shape, { it.title }, Modifier.fillMaxWidth()) {
                model.shape = it
            }
        }
        if (model.shape != StatusWindow.Shape.None && model.windowRefused) AllowWindow(doors)
    }
}

@Composable
private fun Profiles(program: Program) {
    var naming by remember { mutableStateOf<Naming?>(null) }
    var removing by remember { mutableStateOf<Program.Profile?>(null) }
    Card(title = "프로필") {
        Column {
            program.profiles.forEachIndexed { index, profile ->
                if (index > 0) Rule()
                ProfileRow(program, profile, { naming = Naming(profile) }) { removing = profile }
            }
        }
        QuietButton("새 프로필", onClick = { naming = Naming(null) })
        Small("게임 계정마다 박스를 따로 둡니다. 이 휴대폰에만 있는 이름표이며 로그인이 아닙니다.")
    }
    naming?.let { asked -> NameProfile(program, asked.profile) { naming = null } }
    removing?.let { profile ->
        Asking(
            "‘${profile.name}’ 프로필과 그 박스를 지울까요? 앱에서 되돌릴 수 없습니다. 먼저 백업해 두면 다시 가져올 수 있습니다.",
            "지우기", { program.remove(profile) }, { removing = null }, danger = true,
        )
    }
}

/** The window that asks for a profile's name: for a new one, or for one that there is. */
private class Naming(val profile: Program.Profile?)

@Composable
private fun ProfileRow(program: Program, profile: Program.Profile, onRename: () -> Unit, onRemove: () -> Unit) {
    val shown = profile.id == program.profile
    Row(verticalAlignment = Alignment.CenterVertically) {
        Row(
            Modifier.weight(1f).clickable(onClickLabel = "이 박스 보기", role = Role.Button) { program.use(profile.id) }
                .semantics { selected = shown }.heightIn(min = 52.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Dot(profile.ink, 12)
            Text(profile.name, Modifier.weight(1f), style = Type.body)
            if (shown) Sign(R.drawable.sign_check, colour = colours.accent, size = 20.dp)
        }
        MoreButton("${profile.name} 더 보기", listOfNotNull(
            Choice("이름 바꾸기", go = onRename),
            // The last one stays: without a profile there is no box to show.
            if (program.profiles.size > 1) Choice("지우기", danger = true, go = onRemove) else null,
        ))
    }
}

@Composable
private fun NameProfile(program: Program, profile: Program.Profile?, onClose: () -> Unit) {
    var name by remember { mutableStateOf(profile?.name.orEmpty()) }
    Asking(
        "1~20자로 정하세요.", if (profile == null) "만들기" else "바꾸기",
        onYes = { if (profile == null) program.add(name) else program.rename(profile, name) },
        onClose = onClose,
        title = if (profile == null) "새 프로필" else "프로필 이름 바꾸기",
    ) {
        OutlinedTextField(
            name, { name = it }, Modifier.fillMaxWidth(), singleLine = true, textStyle = Type.body,
            placeholder = { Text("예: 본계", color = colours.quiet, style = Type.body) },
        )
    }
}

private class Amounts(val box: Int, val bytes: Long)

@Serializable
private class Counted(val pokemon: List<One>) {
    @Serializable
    class One
}

@Composable
private fun OnThisPhone(program: Program, seed: DataFolder.Seed) {
    val context = LocalContext.current
    val past = program.rows.filter { !it.waits }
    var clearing by remember { mutableStateOf(false) }
    val amounts by produceState<Amounts?>(null, program.profile, program.model.saved.size) {
        val counted = runCatching { program.ask(Counted.serializer(), program.home + "api/pokemon").pokemon.size }
            val box = counted.getOrDefault(0)
        value = Amounts(box, withContext(Dispatchers.IO) { size(context.filesDir) })
    }
    Card(title = "이 휴대폰의 데이터") {
        Fact("박스", amounts?.let { "${it.box}마리" }.orEmpty())
        Fact("게임 데이터를 복사한 날", seed.day)
        Fact("저장 공간", amounts?.let { Formatter.formatShortFileSize(context, it.bytes) }.orEmpty())
        Rule()
        GoingRow("백업과 복원") { program.open("box#backup") }
        if (past.isNotEmpty()) {
            QuietButton("확인을 끝낸 스캔 지우기 (${past.size}개)", { clearing = true }, colour = colours.danger)
        }
        Small(
            "이 앱의 박스는 컴퓨터의 박스와 따로입니다. 컴퓨터의 지금 박스를 가져오려면 컴퓨터에서 만든 백업 파일을 휴대폰으로 " +
                "보낸 뒤 ‘백업과 복원’에서 고르세요. 앱을 업데이트하면 게임의 기준 데이터만 새것으로 바뀌고 박스는 그대로 남습니다. " +
                "앱을 지우면 박스도 지워지니 먼저 백업해 두세요.",
        )
    }
    if (clearing) {
        Asking(
            "확인을 끝낸 스캔 ${past.size}개를 지울까요? 되돌릴 수 없습니다. 박스에 저장한 포켓몬은 그대로 남습니다.",
            "지우기", { program.delete(past, staying = true) }, { clearing = false }, danger = true,
        )
    }
}

/** The day that the game data was copied from the computer. The lists in it may be older: their pages say so. */
private val DataFolder.Seed.day: String
    get() {
        if (madeUp) return "지어낸 데이터"
        val made = runCatching { OffsetDateTime.parse(made).atZoneSameInstant(ZoneId.systemDefault()) }.getOrNull()
        return made?.format(DateTimeFormatter.ofPattern("M월 d일 (E)", Locale.KOREAN)) ?: reference
    }

/** What is in the folder takes so many bytes. A file with two names counts once. */
private fun size(folder: File): Long {
    val seen = mutableSetOf<Long>()
    return folder.walkTopDown().filter { it.isFile }.sumOf { file ->
        val about = runCatching { Os.lstat(file.path) }.getOrNull()
        if (about == null || about.st_nlink > 1 && !seen.add(about.st_ino)) 0L else about.st_blocks * 512
    }
}
