package app.boxscan.phone

import android.os.Build
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.windowInsetsTopHeight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/** Where a scan starts: the order to show a Pokémon in, what the scan should do, and the scans kept on the phone. */
@Composable
fun HomeScreen(model: ScanModel, onStart: () -> Unit, onAllowWindow: () -> Unit) {
    val scroll = rememberScrollState()
    val scrolled by remember { derivedStateOf { scroll.value > 0 } }
    val scope = rememberCoroutineScope()

    // Why a scan did not start or ended is said at the top, and the start button works wherever the page stands.
    fun showMessage() {
        if (model.message != null) scope.launch { scroll.animateScrollTo(0) }
    }
    LaunchedEffect(model.message) { showMessage() }
    Column(Modifier.fillMaxSize().background(colours.ground)) {
        Box(Modifier.weight(1f)) {
            Column(Modifier.fillMaxSize().verticalScroll(scroll), horizontalAlignment = Alignment.CenterHorizontally) {
                Header()
                PageContent(toBottom = false, padding = PaddingValues(horizontal = 16.dp, vertical = 14.dp)) {
                    model.message?.let { Notice(it) }
                    if (model.phase == ScanModel.Phase.Saving) Saving(model)
                    NewScan(model, onAllowWindow)
                    if (model.saved.isNotEmpty()) SavedScans(model)
                    Text(
                        "로그인이 없고, 인터넷 권한도 없어 읽은 것이 밖으로 나가지 않습니다.",
                        Modifier.padding(horizontal = 4.dp),
                        color = colours.quiet,
                        style = Type.footnote,
                    )
                }
            }
            // The sky runs up under the status bar. Once the page has moved, its words must not show through the clock.
            if (scrolled) {
                Box(Modifier.fillMaxWidth().windowInsetsTopHeight(WindowInsets.statusBars).background(colours.sky))
            }
        }
        StartBar(model) {
            onStart()
            showMessage()  // it may be the same one again
        }
    }
}

/** The app's name over the pixel landscape. The picture goes up under the status bar; the words stay below it. */
@Composable
private fun Header() {
    val above = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top)
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.TopCenter) {
        Landscape(Modifier.matchParentSize())
        Column(
            // Low: the steps, and on a small phone the button too, are what this screen is opened for.
            Modifier.windowInsetsPadding(above).pageWidth()
                .padding(start = 20.dp, top = 6.dp, end = 20.dp, bottom = 26.dp),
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
                // One app alone can be shared from Android 14 on, but not on every phone with 14; older ones only ask whether.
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
                "넘기는 속도를 휴대폰이 따라가지 못한 만큼은 이렇게 끝난 뒤에 읽습니다. 다 읽으면 저장한 스캔이 열립니다."
            },
            color = colours.quiet,
            style = Type.footnote,
        )
    }
}

@Composable
private fun NewScan(model: ScanModel, onAllowWindow: () -> Unit) {
    Card(title = "포켓몬마다 이 순서로 보여 주세요") {
        Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Step(1, "상세 화면", "CP·HP·이름이 보이게 1~2초")
            Step(2, "기술", "아래로 스크롤해 기술 줄까지")
            Step(3, "조사 화면", "IV 막대가 다 찰 때까지")
            Step(4, "다음 포켓몬", "옆으로 넘겨 같은 순서로")
        }
        Rule()
        SwitchRow("소리로 알리기", model.sound) { model.sound = it }
        ShapeChooser(model.shape) { model.shape = it }
        if (model.shape != StatusWindow.Shape.None && !model.windowAllowed) {
            Notice(
                "게임 위에 창을 띄우려면 ‘다른 앱 위에 표시’를 허용해야 합니다. 아래 버튼을 누르면 나오는 목록에서 " +
                    "‘박스 스캔’을 찾아 켜 주세요. 허용하지 않아도 소리로 알려 줍니다.",
            )
            QuietButton("허용하러 가기", onClick = onAllowWindow)
        }
        SwitchRow("모두 이로치", model.allShiny, caption = "게임에서 ‘이로치’로 검색한 상태로 찍을 때만") { model.allShiny = it }
        Text(
            "‘스캔 시작’을 누르면 무엇을 공유할지 묻는 창이 나옵니다. ‘앱 하나’를 고르면 다른 앱과 알림은 찍히지 않습니다" +
                "(안드로이드 14부터). ‘전체 화면’을 고르면 화면에 보이는 것이 모두 사진으로 남습니다. 한 번에 10분까지 읽습니다.",
            color = colours.quiet,
            style = Type.footnote,
        )
    }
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

/** A setting with a switch. The whole row takes the tap, and a screen reader hears one thing, not two. */
@Composable
private fun SwitchRow(title: String, checked: Boolean, caption: String? = null, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().toggleable(value = checked, role = Role.Switch, onValueChange = onChange)
            .heightIn(min = 48.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = Type.body)
            if (caption != null) Text(caption, color = colours.quiet, style = Type.caption)
        }
        Switch(
            checked = checked,
            onCheckedChange = null,
            colors = SwitchDefaults.colors(
                checkedThumbColor = colours.onAccent,
                checkedTrackColor = colours.accent,
                checkedBorderColor = colours.accent,
                uncheckedThumbColor = colours.quiet,
                uncheckedTrackColor = colours.ground,
                uncheckedBorderColor = colours.edge,
            ),
        )
    }
}

/** Which window shows over the game: three parts side by side, the chosen one filled in. */
@Composable
private fun ShapeChooser(chosen: StatusWindow.Shape, onChoose: (StatusWindow.Shape) -> Unit) {
    val outline = RoundedCornerShape(8.dp)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("게임 위 작은 창", style = Type.body)
        Row(
            // As tall as the tallest part: with large text a name may take two lines and another one.
            Modifier.fillMaxWidth().height(IntrinsicSize.Min).clip(outline).background(colours.ground)
                .border(1.dp, colours.edge, outline).selectableGroup(),
        ) {
            StatusWindow.Shape.entries.forEach { shape ->
                val selected = shape == chosen
                Box(
                    Modifier.weight(1f).fillMaxHeight().background(if (selected) colours.accent else Color.Transparent)
                        .selectable(selected = selected, role = Role.RadioButton) { onChoose(shape) }
                        .heightIn(min = 48.dp).padding(horizontal = 6.dp, vertical = 8.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        shape.title,
                        color = if (selected) colours.onAccent else colours.words,
                        style = Type.subheadline,
                        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                        textAlign = TextAlign.Center,
                    )
                }
            }
        }
    }
}

/** The scans kept on this phone; a row opens one. */
@Composable
private fun SavedScans(model: ScanModel) {
    Card(title = "저장한 스캔") {
        Column {
            model.saved.forEachIndexed { index, scan ->
                if (index > 0) Rule()
                Row(
                    Modifier.fillMaxWidth().clickable(onClickLabel = "열기", role = Role.Button) { model.opened = scan }
                        .padding(vertical = 10.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(scan.title, style = Type.body, fontWeight = FontWeight.SemiBold)
                        Text(scan.summary, color = colours.quiet, style = Type.footnote)
                    }
                    Chevron(colours.quiet)
                }
            }
        }
    }
}
