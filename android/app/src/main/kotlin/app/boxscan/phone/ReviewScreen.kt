package app.boxscan.phone

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/**
 * Over the page on which a scan is looked at and put into the box: the way back, which scan it is, what else can be
 * done with it, and the button for having done it. The page itself is the web app's.
 */
@Composable
fun ReviewBar(program: Program, name: String, doors: Doors) {
    val model = program.model
    val row = program.rows.firstOrNull { it.id == name }
    val ready = program.started != null
    var deleting by remember { mutableStateOf(false) }
    LaunchedEffect(name, ready) { if (ready) program.openReview(name) }
    // The message says how this scan ended. Once the screen is left it has been read.
    DisposableEffect(name) { onDispose { model.message = null } }

    Column {
        TopBar(colours.ground) {
            BackControl(program::back)
            Column(Modifier.weight(1f).padding(horizontal = 4.dp)) {
                Text(
                    row?.created?.asShortTitle ?: "스캔", Modifier.semantics { heading() }, style = Type.subheadline,
                    fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
                row?.let {
                    Text(
                        it.summary, color = colours.quiet, style = Type.caption, maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            MoreButton("더 보기", listOfNotNull(
                row?.file?.let { file -> Choice("컴퓨터로 보내기") { doors.send(file.file) } },
                row?.file?.let { Choice("시험 기록") { program.way += Program.Screen.Record(name) } },
                Choice("이 스캔 지우기", danger = true) { deleting = true },
            ))
            Box(
                Modifier.clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button) {
                    model.note(name) { it.copy(done = true) }
                    program.way = emptyList()
                }.heightIn(min = 48.dp).padding(horizontal = 12.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text("완료", color = colours.accent, style = Type.body, fontWeight = FontWeight.Bold)
            }
        }
        model.message?.let { Notice(it, Modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp)) }
    }
    if (deleting && row != null) DeleteScan({ program.delete(listOf(row)) }) { deleting = false }
}

/** The program did not take the scan. */
@Composable
fun Refused(program: Program, name: String) {
    val scope = rememberCoroutineScope()
    Column(
        Modifier.fillMaxSize().background(colours.ground).verticalScroll(rememberScrollState()),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Top,
    ) {
        PageContent(toBottom = false) {
            Card(title = "이 스캔을 열지 못했습니다") {
                Text(
                    "스캔 파일은 이 휴대폰에 그대로 있습니다. 오른쪽 위의 점 세 개를 누르면 컴퓨터로 보내거나 시험 기록을 볼 수 있습니다.",
                    style = Type.subheadline,
                )
                QuietButton("다시 열기", onClick = { scope.launch { program.openReview(name, again = true) } })
            }
        }
    }
}

@Composable
fun DeleteScan(onDelete: () -> Unit, onClose: () -> Unit) = Asking(
    "이 스캔을 지울까요? 되돌릴 수 없습니다. 박스에 저장한 포켓몬은 그대로 남습니다.", "지우기", onDelete, onClose, danger = true,
)
