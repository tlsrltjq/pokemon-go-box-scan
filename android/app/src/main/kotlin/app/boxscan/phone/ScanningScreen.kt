package app.boxscan.phone

import android.os.SystemClock
import android.view.WindowInsetsController
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import app.boxscan.core.Checklist
import kotlinx.coroutines.delay
import java.util.Locale

/** While a scan runs: what has been read so far, and the button that ends it. */
@Composable
fun ScanningScreen(model: ScanModel) {
    val below = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
    LightStatusIcons()
    Column(Modifier.fillMaxSize().background(colours.ground)) {
        TopBar(colours.bar) {
            Text(
                "스캔 중",
                Modifier.weight(1f).padding(start = 8.dp).semantics { heading() },
                color = Color.White,
                style = Type.headline,
            )
            model.started?.let { RunningTime(it) }
        }
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            PageContent(toBottom = false) {
                if (splitScreen()) {
                    Notice(
                        "화면을 나눠 쓰는 동안에는 읽지 않습니다. 이 앱이 보이지 않게 포켓몬 GO를 전체 화면으로 열어 주세요.",
                    )
                } else {
                    Notice(
                        "이제 포켓몬 GO로 가세요. 이 앱이 앞에 있는 동안은 읽지 않고 기다립니다. " +
                            "전체 화면을 공유했다면 다른 앱을 열 때 그 화면도 사진으로 남으니, 끝나면 중지해 주세요.",
                        good = true,
                    )
                }
                if (model.unread > 3) {
                    Notice(
                        "넘기는 속도를 휴대폰이 따라가지 못해 화면 ${model.unread}장이 밀려 있습니다. 스캔이 끝난 뒤에 다 읽으니 " +
                            "그대로 계속해도 됩니다. 천천히 넘기면 작은 창과 소리가 지금 보는 포켓몬을 따라갑니다.",
                        good = true,
                    )
                }
                model.missed?.let { missed ->
                    val screens = missed.missing.joinToString("·") { it.title }
                    Notice(
                        "${missed.number}번째 ${missed.name ?: "포켓몬"}의 $screens 화면을 못 읽었습니다. " +
                            "돌아가서 보여 주세요.",
                    )
                }
                if (model.shape != StatusWindow.Shape.None) WindowCard(model)
                val count = model.pokemon.size
                Card(title = if (count == 0) "아직 읽은 포켓몬이 없습니다" else "읽은 포켓몬 ${count}마리") {
                    PokemonList(model.pokemon.asReversed())  // the newest first: it is the one being shown
                }
            }
        }
        // Not part of what scrolls, so the way to end a scan is in reach however long the list is.
        Box(Modifier.fillMaxWidth().windowInsetsPadding(below), contentAlignment = Alignment.Center) {
            MainButton(
                "중지하고 저장",
                onClick = { model.stop() },
                modifier = Modifier.pageWidth().padding(start = 16.dp, top = 10.dp, end = 16.dp, bottom = 8.dp),
                colour = colours.danger,
                ink = colours.surface,
            )
        }
    }
}

/** Whether this app shares the screen with another one. */
@Composable
private fun splitScreen(): Boolean {
    LocalConfiguration.current  // it changes with the split
    return LocalActivity.current?.isInMultiWindowMode == true
}

/** What the window over the game looks like now, and what to do when it is in the way. */
@Composable
private fun WindowCard(model: ScanModel) {
    Card(title = "게임 위에 뜨는 창") {
        val shape = model.shape
        AndroidView(
            factory = { StatusView(it) },
            // Its own size over the game. In a card narrower than the strip it is as wide as the card.
            modifier = Modifier.size(shape.width.dp, shape.height.dp),
            update = {
                it.shape = model.shape
                it.state = model.window.state
            },
        )
        Text(
            if (model.windowAllowed) {
                "이름과 CP를 가리면 끌어서 옮기세요. 옮긴 자리는 다음에도 그대로입니다. " +
                    "전체 화면을 공유했다면 저장되는 화면에 창이 있던 자리가 검게 나옵니다."
            } else {
                "‘다른 앱 위에 표시’가 꺼져 있어 창은 뜨지 않습니다. 소리로는 알려 줍니다."
            },
            color = colours.quiet,
            style = Type.footnote,
        )
    }
}

/** The time since the scan began, as m:ss. */
@Composable
private fun RunningTime(started: Long) {
    var seconds by remember(started) { mutableLongStateOf(passed(started) / 1000) }
    LaunchedEffect(started) {
        while (true) {
            withFrameNanos { }  // waits while the app is behind the game: nobody sees the time there
            val now = passed(started)
            seconds = now / 1000
            delay(1000 - now % 1000)  // until the next whole second, so none is left out or shown twice
        }
    }
    Text(
        String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60),
        Modifier.padding(end = 8.dp),
        color = Color.White,
        // Digits of one width, so the time does not shake as it counts.
        style = Type.subheadline.copy(fontFeatureSettings = "tnum"),
    )
}

/** Milliseconds since `started`, by the clock that also counts while the phone sleeps (ScanModel.started). */
private fun passed(started: Long): Long = (SystemClock.elapsedRealtime() - started).coerceAtLeast(0L)

/**
 * The bar at the top is dark by day as well, so the clock and the icons over it are light while this screen shows;
 * afterwards they are as the activity had them.
 */
@Composable
private fun LightStatusIcons() {
    val view = LocalView.current
    DisposableEffect(view) {
        val controller = view.windowInsetsController
        val darkIcons = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS  // named after the bar, not the icons
        val before = (controller?.systemBarsAppearance ?: 0) and darkIcons
        controller?.setSystemBarsAppearance(0, darkIcons)
        onDispose { controller?.setSystemBarsAppearance(before, darkIcons) }
    }
}

/** One row per Pokémon: name, CP and which screens were read. */
@Composable
fun PokemonList(pokemon: List<Checklist>, modifier: Modifier = Modifier) {
    // Large text or a narrow window leaves no room for the labels beside a name, so they go below it.
    val window = LocalWindowInfo.current.containerSize
    val beside = with(LocalDensity.current) { window.width.toDp().value >= 340 * fontScale }
    Column(modifier.fillMaxWidth()) {
        pokemon.forEachIndexed { index, item ->
            if (index > 0) Rule()
            Row(
                Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}.padding(vertical = 9.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    "${item.number}",
                    Modifier.widthIn(min = 18.dp),
                    color = colours.quiet,
                    style = Type.footnote.copy(fontFeatureSettings = "tnum"),
                    textAlign = TextAlign.End,
                )
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
                    Text(item.name ?: "이름 못 읽음", style = Type.body, fontWeight = FontWeight.SemiBold)
                    item.cp?.let { Text("CP $it", color = colours.quiet, style = Type.footnote) }
                    if (!beside) ScreenMarks(item, Modifier.padding(top = 4.dp))
                }
                if (beside) ScreenMarks(item)
            }
        }
    }
}
