package app.boxscan.phone

import android.os.Build
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/** The scan tab's first screen: what waits to be looked at, how to scan, and the button that begins. */
@Composable
fun HomeScreen(program: Program, doors: Doors) {
    val model = program.model
    val scroll = rememberScrollState()
    val scope = rememberCoroutineScope()
    val rows = program.rows
    val (waiting, past) = rows.partition { it.waits }
    var everything by rememberSaveable { mutableStateOf(false) }

    // Why a scan did not start or ended is said at the top, and the start button works wherever the page stands.
    fun showMessage() {
        if (model.message != null) scope.launch { scroll.animateScrollTo(0) }
    }
    LaunchedEffect(model.message) { showMessage() }
    Column(Modifier.fillMaxSize().background(colours.ground)) {
        TopBar(colours.sky) {
            CommonBar(program, more = {
                SignButton(R.drawable.sign_settings, "설정", { program.way = listOf(Program.Screen.Settings) })
            }) {}
        }
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Header()
            PageContent(toBottom = false, padding = PaddingValues(horizontal = 16.dp, vertical = 14.dp)) {
                model.message?.let { Notice(it) }
                (program.state as? Program.State.Failed)?.let { Failed(it.why) }
                if (model.phase == ScanModel.Phase.Saving) Saving(model)
                if (waiting.isNotEmpty()) Scans("확인할 스캔", waiting, program, doors)
                NewScan(model, first = rows.isEmpty(), doors)
                if (past.isNotEmpty()) {
                    val shown = if (everything) past else past.take(FEW)
                    Scans("지난 스캔", shown, program, doors, past.size) { everything = true }
                }
                Text(
                    "로그인이 없고, 인터넷 권한도 없어 읽은 것이 밖으로 나가지 않습니다.",
                    Modifier.padding(horizontal = 4.dp),
                    color = colours.quiet,
                    style = Type.footnote,
                )
            }
        }
        StartBar(model) {
            doors.startScan()
            showMessage()  // it may be the same one again
        }
    }
}

/** Of the scans that are done with, so many are listed at first. */
private const val FEW = 3

/** The app's name over the pixel landscape, under the bar that has the colour of its sky. */
@Composable
private fun Header() {
    val sides = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.TopCenter) {
        Landscape(Modifier.matchParentSize())
        Column(
            // Low: what is under it is what this screen is opened for.
            Modifier.windowInsetsPadding(sides).pageWidth().padding(start = 20.dp, end = 20.dp, bottom = 26.dp),
        ) {
            Text("박스 스캔", Modifier.semantics { heading() }, color = colours.words, style = Type.title)
            Text("포켓몬 GO 화면을 이 휴대폰 안에서만 읽습니다", color = colours.words, style = Type.subheadline)
        }
    }
}

/** The way to start a scan, and what to choose in the window that the phone opens then. */
@Composable
private fun StartBar(model: ScanModel, onStart: () -> Unit) {
    BottomBar {
        if (model.phase == ScanModel.Phase.Home) {
            Text(
                // One app alone can be shared from Android 14 on, but not on every phone with 14; older ones only ask.
                when {
                    Build.VERSION.SDK_INT > Build.VERSION_CODES.UPSIDE_DOWN_CAKE ->
                        "나오는 창에서 ‘앱 하나’를 고르고 포켓몬 GO를 선택하세요"
                    Build.VERSION.SDK_INT == Build.VERSION_CODES.UPSIDE_DOWN_CAKE ->
                        "나오는 창에 ‘앱 하나’가 있으면 고르고, 없으면 허용해 주세요"
                    else -> "나오는 창에서 화면 읽기를 허용해 주세요"
                },
                Modifier.fillMaxWidth(),
                color = colours.quiet,
                style = Type.footnote,
                textAlign = TextAlign.Center,
            )
        }
        MainButton(
            when (model.phase) {
                ScanModel.Phase.Saving -> if (model.unread > 0) "저장하는 중 · 남은 화면 ${model.unread}장" else "저장하는 중"
                ScanModel.Phase.Starting -> "화면 공유를 기다리는 중"
                else -> "스캔 시작"
            },
            onClick = onStart,
            enabled = model.phase == ScanModel.Phase.Home,
        )
    }
}

/** The scan is over but not in a file yet: how much is left, and that nothing has to be done. */
@Composable
private fun Saving(model: ScanModel) {
    Card(title = if (model.leftOver) "지난 스캔을 저장하는 중" else "스캔을 저장하는 중") {
        Text(
            if (model.unread > 0) "남은 화면 ${model.unread}장을 읽고 있습니다" else "곧 끝납니다",
            style = Type.body,
            fontWeight = FontWeight.SemiBold,
        )
        Text(
            if (model.leftOver) {
                "지난 스캔이 끝나기 전에 앱이 꺼져서, 그때 찍어 둔 화면을 마저 읽습니다. 이 앱을 열어 두면 끝까지 읽습니다."
            } else {
                "넘기는 속도를 휴대폰이 따라가지 못한 만큼은 이렇게 끝난 뒤에 읽습니다. 다 읽으면 확인 화면이 열립니다."
            },
            color = colours.quiet,
            style = Type.footnote,
        )
    }
}

/** How to show a Pokémon, for whoever has not scanned yet or asks for it, and what else begins a scan. */
@Composable
private fun NewScan(model: ScanModel, first: Boolean, doors: Doors) {
    var asked by rememberSaveable { mutableStateOf<Boolean?>(null) }  // what the user has said about the steps
    val open = asked ?: first
    val turned by animateFloatAsState(if (open) 180f else 0f, label = "steps")
    Card {
        Row(
            Modifier.fillMaxWidth()
                .clickable(onClickLabel = if (open) "순서 접기" else "순서 펼치기", role = Role.Button) { asked = !open }
                .heightIn(min = 36.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("포켓몬마다 이 순서로 보여 주세요", Modifier.weight(1f).semantics { heading() }, style = Type.headline)
            Sign(R.drawable.sign_down, Modifier.rotate(turned), colours.quiet, 20.dp)
        }
        AnimatedVisibility(open) {
            Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                Step(1, "상세 화면", "CP·HP·이름이 보이게 1~2초")
                Step(2, "기술", "아래로 스크롤해 기술 줄까지")
                Step(3, "조사 화면", "IV 막대가 다 찰 때까지")
                Step(4, "다음 포켓몬", "옆으로 넘겨 같은 순서로")
                Text(
                    "‘스캔 시작’을 누르면 무엇을 공유할지 묻는 창이 나옵니다. ‘앱 하나’를 고르면 다른 앱과 알림은 찍히지 않습니다" +
                        "(안드로이드 14부터). ‘전체 화면’을 고르면 화면에 보이는 것이 모두 사진으로 남습니다. 한 번에 10분까지 읽습니다.",
                    color = colours.quiet,
                    style = Type.footnote,
                )
            }
        }
        if (model.shape != StatusWindow.Shape.None && model.windowRefused) {
            Rule()
            AllowWindow(doors)
        }
        Rule()
        SwitchRow("모두 이로치", model.allShiny, caption = "게임에서 ‘이로치’로 검색한 상태로 찍을 때만") { model.allShiny = it }
        Rule()
        GoingRow(
            "녹화한 영상에서 읽기", "휴대폰의 화면 녹화로 찍어 둔 영상을 고릅니다",
            enabled = model.phase == ScanModel.Phase.Home, onClick = doors::chooseRecording,
        )
    }
}

/** The window over the game was turned off in the phone's settings, and only there it can be turned on again. */
@Composable
fun AllowWindow(doors: Doors) {
    Notice(
        "휴대폰 설정에서 ‘다른 앱 위에 표시’가 꺼져 있어 게임 위에 창을 띄우지 못했습니다. 아래 버튼을 누르면 " +
            "나오는 목록에서 ‘박스 스캔’을 찾아 켜 주세요. 켜지 않아도 소리로 알려 줍니다.",
    )
    QuietButton("켜러 가기", onClick = doors::allowWindow)
}

@Composable
private fun Step(number: Int, title: String, detail: String) {
    Row(Modifier.semantics(mergeDescendants = true) {}, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(
            "$number",
            Modifier.widthIn(min = 14.dp).alignByBaseline(),
            color = colours.accent,
            style = Type.subheadline,
            fontWeight = FontWeight.ExtraBold,
            textAlign = TextAlign.Center,
        )
        Column(Modifier.weight(1f).alignByBaseline(), verticalArrangement = Arrangement.spacedBy(1.dp)) {
            Text(title, style = Type.body, fontWeight = FontWeight.SemiBold)
            Text(detail, color = colours.quiet, style = Type.subheadline)
        }
    }
}

/** Some of the scans on this phone; a row opens one, and its dots or a long press what else can be done with it. */
@Composable
private fun Scans(
    title: String, rows: List<ScanRow>, program: Program, doors: Doors, all: Int = rows.size, onAll: () -> Unit = {},
) {
    var deleting by remember { mutableStateOf<ScanRow?>(null) }
    Card(title = title) {
        Column {
            rows.forEachIndexed { index, row ->
                if (index > 0) Rule()
                ScanPlace(row, program, doors) { deleting = row }
            }
        }
        if (rows.size < all) QuietButton("모두 보기 ($all)", onClick = onAll)
    }
    deleting?.let { row -> DeleteScan({ program.delete(listOf(row)) }) { deleting = null } }
}

@Composable
private fun ScanPlace(row: ScanRow, program: Program, doors: Doors, onDelete: () -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Row(
            Modifier.weight(1f)
                .combinedClickable(
                    onClickLabel = "열기", role = Role.Button, onLongClick = { open = true }, onLongClickLabel = "더 보기",
                ) { program.open(row) }
                .padding(vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(row.title, style = Type.body, fontWeight = FontWeight.SemiBold)
                Text(
                    row.summary, color = if (row.read?.failed == true) colours.warnText else colours.quiet,
                    style = Type.footnote,
                )
            }
            if (row.read?.busy == true) Waiting(18.dp)
        }
        Box {
            SignButton(R.drawable.sign_more, "${row.title} 더 보기", { open = true }, colour = colours.quiet)
            Choices(open, listOfNotNull(
                row.file?.let { file -> Choice("컴퓨터로 보내기") { doors.send(file.file) } },
                row.file?.let { Choice("시험 기록") { program.way = listOf(Program.Screen.Record(row.id)) } },
                Choice("지우기", danger = true, go = onDelete),
            )) { open = false }
        }
    }
}
