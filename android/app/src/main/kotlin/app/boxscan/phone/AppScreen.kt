package app.boxscan.phone

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.progressSemantics
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.inset
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import app.boxscan.core.Part
import app.boxscan.core.quietly
import kotlinx.coroutines.delay

/**
 * The whole app: the screen of the open tab, the tab bar, and what lies over both. The tabs with pages of the program
 * are web views, which stay under the app's own screens, so that a page is where it was left.
 */
@Composable
fun AppScreen(program: Program, doors: Doors) {
    var bar by remember { mutableStateOf(0.dp) }
    val density = LocalDensity.current
    BackHandler(enabled = program.inside, onBack = program::back)
    // Also while another tab is looked at.
    if (program.model.phase == ScanModel.Phase.Recording || program.trial.timing) KeepScreenOn()
    Column(Modifier.fillMaxSize().background(colours.ground)) {
        // The keyboard comes up over the tab bar: the screen above it loses what is higher than that.
        Box(Modifier.weight(1f).consumeWindowInsets(PaddingValues(bottom = bar))) {
            Column(Modifier.fillMaxSize()) {
                val screen = program.way.lastOrNull()
                if (program.part == Part.Scan && screen is Program.Screen.Review) {
                    ReviewBar(program, screen.name, doors)
                } else {
                    WebBar(program)
                }
                Pages(program, Modifier.weight(1f).imePadding())
            }
            OverPages(program, doors)
        }
        Column(Modifier.onSizeChanged { bar = with(density) { it.height.toDp() } }) {
            Working(program)
            TabBar(program)
        }
    }
    if (program.searching) SearchScreen(program)
    program.picture?.let { picture -> PictureScreen(picture) { program.picture = null } }
    Windows(program, doors)
}

/** What lies over the web views: a screen that the app draws itself, or a word as long as there is no page yet. */
@Composable
private fun OverPages(program: Program, doors: Doors) {
    val kept = rememberSaveableStateHolder()  // how far a screen was scrolled
    val screen = program.way.lastOrNull()
    if (program.part == Part.Scan && screen !is Program.Screen.Review) {
        kept.SaveableStateProvider(screen?.toString() ?: "first") {
            Box(Modifier.fillMaxSize().background(colours.ground)) { OwnScreen(program, screen, doors) }
        }
        return
    }
    val refused = program.part == Part.Scan && program.refused
    if (!refused && program.started != null && !program.tab(program.part).empty) return
    Column(Modifier.fillMaxSize()) {
        // The bar stays, to go somewhere else.
        Spacer(Modifier.windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top)).height(BAR))
        if (refused && screen is Program.Screen.Review) Refused(program, screen.name) else Opening(program)
    }
}

@Composable
private fun OwnScreen(program: Program, screen: Program.Screen?, doors: Doors) {
    when (screen) {
        is Program.Screen.Record -> SavedScanScreen(program, screen.name, doors)
        Program.Screen.Settings -> SettingsScreen(program, doors)
        Program.Screen.Trial -> TrialScreen(program)
        Program.Screen.Licences -> LicencesScreen(program)
        Program.Screen.Privacy -> PrivacyScreen(program)
        is Program.Screen.Review -> Unit
        null -> when (program.model.phase) {
            ScanModel.Phase.Scanning -> ScanningScreen(program.model)
            ScanModel.Phase.Recording -> RecordingScreen(program.model)
            else -> HomeScreen(program, doors)
        }
    }
}

/** How tall the bar over a page is, as TopBar makes it. */
private val BAR = 52.dp

// A tab with pages of the program

/** The web views, all in one place on the screen; one of them is seen, or none. */
@Composable
private fun Pages(program: Program, modifier: Modifier = Modifier) {
    val activity = LocalActivity.current ?: return
    val sides = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)
    val letters = LocalDensity.current.fontScale
    AndroidView(
        factory = { FrameLayout(it) },
        modifier = modifier.fillMaxWidth().windowInsetsPadding(sides),
        update = { place ->
            for (part in Part.entries) program.tab(part).let { it.show(place, activity, letters, it === program.shown) }
        },
    )
}

/** The bar over a page, in the colour of the sky in the page's heading. */
@Composable
private fun WebBar(program: Program) {
    val tab = program.tab(program.part)
    TopBar(colours.sky) {
        if (program.part == Part.Scan) return@TopBar  // a screen of the app lies over it
        CommonBar(program) {
            if (tab.part.pages.size > 1) {
                Segments(
                    tab.part.pages.toList(), tab.part.pages.firstOrNull { it.path == tab.page }, { it.name },
                    Modifier.widthIn(max = 220.dp).fillMaxWidth(),
                ) { tab.go(it.path) }
            } else {
                // The page's own heading says it as long as it can be seen.
                AnimatedVisibility(tab.scrolled) { Text(tab.part.pages[0].name, style = Type.headline) }
            }
        }
    }
}

/** What every tab has in its bar: whose box it is when there are several, and the search. */
@Composable
fun CommonBar(program: Program, more: @Composable () -> Unit = {}, middle: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f)) { if (program.profiles.size > 1) ProfileMenu(program) }
        Box(Modifier.weight(1.9f), contentAlignment = Alignment.Center) { middle() }
        Row(Modifier.weight(1f), horizontalArrangement = Arrangement.End) {
            SignButton(R.drawable.sign_find, "찾기", { program.searching = true }, enabled = program.started != null)
            more()
        }
    }
}

@Composable
private fun ProfileMenu(program: Program) {
    val shown = program.profiles.firstOrNull { it.id == program.profile } ?: return
    var open by remember { mutableStateOf(false) }
    Box {
        Row(
            Modifier.clip(RoundedCornerShape(8.dp))
                .clickable(onClickLabel = "프로필 바꾸기", role = Role.Button) { open = true }
                .heightIn(min = 48.dp).padding(horizontal = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Dot(shown.ink, 10)
            Text(
                shown.name, Modifier.weight(1f, fill = false), style = Type.subheadline,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            Sign(R.drawable.sign_down, colour = colours.quiet, size = 16.dp)
        }
        Choices(open, program.profiles.map { one ->
            Choice(one.name, chosen = one.id == program.profile) { program.use(one.id) }
        }) { open = false }
    }
}

@Composable
fun Dot(colour: Color, size: Int) {
    Box(Modifier.size(size.dp).background(colour, CircleShape))
}

/** The colour that the program has given the profile: "#17566b". */
val Program.Profile.ink: Color
    get() = Color(0xFF000000 or (color.removePrefix("#").toLongOrNull(16) ?: 0x6B7280))

/** In place of a page while the program is starting or the page is on its way, and why it did not start. */
@Composable
fun Opening(program: Program) {
    Box(Modifier.fillMaxSize().background(colours.ground), contentAlignment = Alignment.Center) {
        val state = program.state
        when {
            state is Program.State.Failed -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
                PageContent(toBottom = false) { Failed(state.why) }
            }
            state is Program.State.On && !WebTab.ready -> PageContent(toBottom = false) { TooOld() }
            else -> Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Waiting()
                Text("박스를 여는 중입니다", color = colours.quiet, style = Type.subheadline)
            }
        }
    }
}

/** The program did not start: what can be done, and what to send to whoever looks into it. */
@Composable
fun Failed(why: String) {
    Card(title = "박스를 열지 못했습니다") {
        Text(
            "휴대폰의 저장 공간이 모자라지 않은지 확인하고, 앱을 완전히 껐다가 다시 열어 보세요. " +
                "그래도 안 되면 아래 내용을 복사해 두세요. 저장한 박스는 지워지지 않았습니다.",
            style = Type.subheadline,
        )
        Text(why, color = colours.quiet, style = Type.caption, fontFamily = FontFamily.Monospace, maxLines = 14)
        CopyButton("내용 복사", "박스 스캔 ${ScanModel.VERSION}\n$why")
    }
}

/** The pages need a web view that can speak with the app. It is an app of its own, and phones get new ones often. */
@Composable
private fun TooOld() {
    val context = LocalContext.current
    Card(title = "Android System WebView가 오래되었습니다") {
        Text(
            "박스와 추천 화면은 휴대폰에 있는 ‘Android System WebView’로 보여 줍니다. Play 스토어에서 업데이트한 뒤 " +
                "앱을 껐다가 다시 열어 주세요. 스캔은 지금도 됩니다.",
            style = Type.subheadline,
        )
        QuietButton("Play 스토어에서 업데이트", onClick = {
            val page = Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=com.google.android.webview"))
            try {
                context.startActivity(page)
            } catch (_: ActivityNotFoundException) {
            }
        })
    }
}

/** Puts words where the user can paste them from, and says so. */
@Composable
fun CopyButton(name: String, words: String) {
    val context = LocalContext.current
    var copied by remember(words) { mutableStateOf(false) }
    QuietButton(if (copied) "복사했습니다" else name, onClick = {
        context.copy(words)
        copied = true
    })
}

private fun Context.copy(words: String) = quietly {
    getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText("박스 스캔", words))
}

// What lies at the bottom

/** The app's five parts, as the web app has them. */
@Composable
private fun TabBar(program: Program) {
    // Not for the keyboard, which comes up over it.
    val below = WindowInsets.systemBars.union(WindowInsets.displayCutout)
        .only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
    Column(Modifier.fillMaxWidth().background(colours.surface)) {
        Rule()
        Box(Modifier.fillMaxWidth().windowInsetsPadding(below), contentAlignment = Alignment.Center) {
            Row(
                Modifier.widthIn(max = 640.dp).fillMaxWidth().heightIn(min = 56.dp).height(IntrinsicSize.Min)
                    .selectableGroup(),
            ) {
                Part.entries.forEach { part ->
                    val count = if (part == Part.Scan) program.waiting else 0
                    TabPlace(part, part == program.part, count, Modifier.weight(1f)) { program.choose(part) }
                }
            }
        }
    }
}

@Composable
private fun TabPlace(part: Part, chosen: Boolean, count: Int, modifier: Modifier, onChoose: () -> Unit) {
    val ink = if (chosen) colours.accent else colours.quiet
    Column(
        modifier.selectable(selected = chosen, role = Role.Tab, onClick = onChoose).fillMaxHeight()
            .padding(top = 7.dp, bottom = 5.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Box {
            Sign(part.sign, colour = ink)
            if (count > 0) {
                Text(
                    "$count",
                    Modifier.align(Alignment.TopEnd).padding(start = 15.dp)
                        .background(colours.danger, RoundedCornerShape(8.dp)).padding(horizontal = 5.dp)
                        .semantics { contentDescription = "확인할 스캔 ${count}개" },
                    color = colours.surface,
                    style = Type.caption.copy(fontSize = 11.sp, lineHeight = 15.sp),
                    fontWeight = FontWeight.Bold,
                )
            }
        }
        Text(
            part.title, color = ink, style = Type.caption, maxLines = 1,
            fontWeight = if (chosen) FontWeight.Bold else FontWeight.Medium,
        )
    }
}

val Part.sign: Int
    get() = when (this) {
        Part.Scan -> R.drawable.sign_scan
        Part.Box -> R.drawable.sign_box
        Part.Battle -> R.drawable.sign_battle
        Part.Schedule -> R.drawable.sign_schedule
        Part.Growth -> R.drawable.sign_growth
    }

/** Something takes a while: how far it is, and a way out for whoever does not want to wait. */
@Composable
private fun Working(program: Program) {
    program.making?.let { return WorkingBar("파일을 만드는 중입니다", it, program::giveUpFile) }
    val calculations = program.shown?.calculations
    calculations?.seen?.let { WorkingBar("추천을 계산하는 중입니다", it, calculations::stop) }
}

@Composable
private fun WorkingBar(what: String, progress: Engine.Progress, onStop: () -> Unit) {
    Rule()
    Row(
        Modifier.fillMaxWidth().background(colours.surface).padding(start = 18.dp, end = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Ticking()
        val far = if (progress.of > 0) " · ${progress.done}/${progress.of}" else ""
        Text(what + far, Modifier.weight(1f), style = Type.subheadline)
        Box(
            Modifier.clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onStop)
                .heightIn(min = 48.dp).padding(horizontal = 12.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text("취소", color = colours.accent, style = Type.subheadline, fontWeight = FontWeight.SemiBold)
        }
    }
}

/**
 * A ring that moves on once a second, like the hand of a clock. A gliding one (Waiting) is drawn anew all the time, and
 * in the minute that a calculation can last that took as much of the virtual phone's processor as the calculation.
 */
@Composable
private fun Ticking() {
    val colour = colours.accent
    var turn by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(1000)
            turn = (turn + 45f) % 360f
        }
    }
    Canvas(Modifier.size(18.dp).progressSemantics()) {
        val line = 2.5.dp.toPx()
        inset(line / 2) { drawArc(colour, turn, 270f, useCenter = false, style = Stroke(line, cap = StrokeCap.Round)) }
    }
}

// Windows over all of it

@Composable
private fun Windows(program: Program, doors: Doors) {
    program.told?.let { word ->
        val context = LocalContext.current
        LaunchedEffect(word) {
            Toast.makeText(context, word, Toast.LENGTH_SHORT).show()
            program.told = null
        }
    }
    program.problem?.let { problem ->
        Asking(problem, "확인", {}, { program.problem = null }, title = "하지 못했습니다", no = null)
    }
    program.question?.let { question -> PageQuestion(question, program::answer) }
    program.made?.let { file ->
        Asking(
            "‘${file.name}’을(를) 만들었습니다. 어디에 둘까요?", "휴대폰에 저장", { doors.save(file) },
            { program.made = null }, title = "파일이 준비되었습니다", no = "취소",
        ) {
            QuietButton("다른 앱으로 보내기", onClick = {
                program.made = null
                doors.send(file)
            })
        }
    }
}

/** What a page asks, in the words of the page. */
@Composable
private fun PageQuestion(question: Question, onAnswer: (String?) -> Unit) {
    var text by remember(question) { mutableStateOf(question.text.orEmpty()) }
    Asking(
        question.message, "확인",
        onYes = { onAnswer(text) },
        onClose = { onAnswer(null) },  // after a yes there is nothing left to answer
        no = if (question.cancel) "취소" else null,
        more = question.text?.let {
            {
                OutlinedTextField(
                    text, { text = it }, Modifier.fillMaxWidth(), singleLine = true, textStyle = Type.body,
                )
            }
        },
    )
}
