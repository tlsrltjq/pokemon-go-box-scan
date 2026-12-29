package app.boxscan.phone

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

/** While a recording is read: how far, what was found, and the button that ends it. */
@Composable
fun RecordingScreen(model: ScanModel) {
    var asking by remember { mutableStateOf(false) }
    LightStatusIcons()
    Column(Modifier.fillMaxSize()) {
        TopBar(colours.bar) {
            Text(
                "영상 읽는 중", Modifier.weight(1f).padding(start = 8.dp).semantics { heading() }, color = Color.White,
                style = Type.headline,
            )
        }
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            PageContent(toBottom = false) {
                HowFar(model)
                val count = model.pokemon.size
                Card(title = if (count == 0) "아직 읽은 포켓몬이 없습니다" else "읽은 포켓몬 ${count}마리") {
                    if (count > 0) PokemonList(model.pokemon.asReversed())
                }
            }
        }
        BottomBar {
            MainButton("그만두기", onClick = { asking = true }, colour = colours.danger, ink = colours.surface)
        }
    }
    if (asking) GiveUp(model) { asking = false }
}

@Composable
private fun HowFar(model: ScanModel) {
    val progress = model.progress
    Card(title = if (model.leftOver) "지난번에 읽던 영상을 이어서 읽습니다" else "영상을 읽습니다") {
        if (progress.all > 0) {
            LinearProgressIndicator(
                progress = { (progress.seconds / progress.all).toFloat().coerceIn(0f, 1f) },
                modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)),
                color = colours.accent,
                trackColor = colours.rule,
                drawStopIndicator = {},
            )
            Text(
                "${progress.all.spelled} 가운데 ${progress.seconds.spelled}까지 읽음",
                style = Type.subheadline.copy(fontFeatureSettings = "tnum"), fontWeight = FontWeight.SemiBold,
            )
        } else {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                Waiting()
                Text("영상을 여는 중입니다", style = Type.subheadline, fontWeight = FontWeight.SemiBold)
            }
        }
        Text(
            "다른 앱으로 가면 쉬었다가 돌아왔을 때 이어서 읽습니다. 이 화면을 보는 동안 휴대폰 화면은 저절로 꺼지지 않습니다. " +
                "다 읽으면 확인 화면이 열립니다.",
            color = colours.quiet,
            style = Type.footnote,
        )
    }
}

/** Whether what was read so far is worth keeping is for the user to say. */
@Composable
private fun GiveUp(model: ScanModel, onClose: () -> Unit) {
    val count = model.pokemon.size
    if (count == 0) {
        Asking(
            "영상 읽기를 그만둘까요? 영상은 휴대폰에 그대로 있습니다.", "그만두기", { model.stopRecording(keeping = false) },
            onClose, danger = true, no = "계속 읽기",
        )
        return
    }
    Asking(
        "여기까지 읽은 ${count}마리를 저장할까요? 영상은 휴대폰에 그대로 있습니다.", "여기까지 저장",
        { model.stopRecording(keeping = true) }, onClose, no = "계속 읽기",
    ) {
        QuietButton("저장하지 않고 그만두기", colour = colours.danger, onClick = {
            onClose()
            model.stopRecording(keeping = false)
        })
    }
}

/** A phone that switches its screen off goes to sleep, and the reading with it. */
@Composable
fun KeepScreenOn() {
    val view = LocalView.current
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
}
