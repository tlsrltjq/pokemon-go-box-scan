package app.boxscan.phone

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.LruCache
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import app.boxscan.core.NameSearch
import app.boxscan.core.Part
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable

/** A Pokémon of the box, as far as the search shows it (api/pokemon). */
@Serializable
private data class Entry(
    val id: String,
    val code: String? = null,
    val species: String? = null,
    val nickname: String? = null,
    val cp: Int? = null,
    val iv: IV? = null,
    val dex: Int? = null,
    val form: String? = null,
    val shiny: Boolean? = null,
) {
    @Serializable
    data class IV(val attack: Int, val defense: Int, val stamina: Int)

    val note: String
        get() {
            val read = iv?.let { "${it.attack}/${it.defense}/${it.stamina}" } ?: "IV -"
            return "CP ${cp ?: "-"} · $read" + (nickname?.let { " · $it" } ?: "")
        }

    /** Every word has to be in the name or the nickname, or be the number that the box gave. */
    fun fits(words: List<String>): Boolean = words.all { word ->
        NameSearch.matches(species, word) || NameSearch.matches(nickname, word) ||
            word.toIntOrNull().let { it != null && it == code?.toIntOrNull() }
    }
}

@Serializable
private class Mine(val pokemon: List<Entry>)

@Serializable
private class Bosses(val species: List<String>)

/** A page of the program, to go to by its name or by what it is for. */
private class Going(val part: Part, val page: Part.Page, val note: String)

private val NOTES = mapOf(
    "" to "화면을 읽어 박스에 넣기", "box" to "저장한 포켓몬 목록", "raid" to "보스별 혼자 최단 처치 파티",
    "max" to "다이맥스·거다이맥스 파티", "events" to "이벤트 달력·레이드 일정", "research" to "필드 리서치 보상과 100% CP",
    "growth" to "키울 순서 뽑기, 저장한 목표", "rankings" to "타입별 어태커·탱커 순위",
)
private val SCREENS = Part.entries.flatMap { part -> part.pages.map { Going(part, it, NOTES[it.path].orEmpty()) } }

/**
 * Finds a Pokémon of the box, a raid boss or a screen by a part of its name, as the web app's quick search does
 * (common.js, paletteResults): "마기", "ㅁㄱㄹ", or the number that the box gave.
 */
@Composable
fun SearchScreen(program: Program) {
    var query by rememberSaveable { mutableStateOf("") }
    val box by produceState(emptyList<Entry>(), program.profile) {
        value = runCatching { program.ask(Mine.serializer(), program.home + "api/pokemon").pokemon }.getOrDefault(value)
    }
    val bosses by produceState(emptyList<String>(), program.profile) {
        val asked = runCatching { program.ask(Bosses.serializer(), program.home + "api/raid/options").species }
        value = asked.getOrDefault(value)
    }
    val words = remember(query) { query.split(Regex("\\s+")).filter { it.isNotEmpty() } }
    val mine = remember(words, box) {
        if (words.isEmpty()) emptyList() else box.asSequence().filter { it.fits(words) }.take(8).toList()
    }
    val raids = remember(words, bosses) {
        if (words.isEmpty()) {
            emptyList()
        } else {
            bosses.asSequence().filter { NameSearch.matches(it, query) }.take(5).toList()
        }
    }
    val screens = remember(query) {
        SCREENS.filter { NameSearch.matches(it.page.name, query) || NameSearch.matches(it.note, query) }
    }

    fun close() {
        program.searching = false
    }

    fun go(address: String) {
        close()
        program.open(address)
    }

    BackHandler(onBack = ::close)
    Column(Modifier.fillMaxSize().background(colours.ground), horizontalAlignment = Alignment.CenterHorizontally) {
        TopBar(colours.sky) {
            Field(query, Modifier.weight(1f)) { query = it }
            SignButton(R.drawable.sign_close, "닫기", ::close)
        }
        val rest = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
        LazyColumn(Modifier.weight(1f).windowInsetsPadding(rest).pageWidth().padding(horizontal = 16.dp)) {
            if (mine.isNotEmpty()) {
                item { Heading("내 박스") }
                items(mine, key = { it.id }) { entry ->
                    val name = entry.species ?: "종 미확인"
                    Found(name, entry.note, entry.code, { Sprite(program, entry) }) { go("box#" + entry.id) }
                }
            }
            if (raids.isNotEmpty()) {
                item { Heading("레이드 추천 열기") }
                items(raids, key = { "raid $it" }) { name ->
                    Found(name, "이 보스로 파티 계산", null, { Round(R.drawable.sign_battle) }) {
                        go("raid?species=${Uri.encode(name)}&tier=5")
                    }
                }
            }
            if (screens.isNotEmpty()) {
                item { Heading("화면") }
                items(screens, key = { "page ${it.page.path}" }) { screen ->
                    Found(screen.page.name, screen.note, null, { Round(screen.part.sign) }) { go(screen.page.path) }
                }
            }
            if (mine.isEmpty() && raids.isEmpty() && screens.isEmpty()) item { Nothing() }
        }
    }
}

/** The place to type in; the keyboard comes up with it. */
@Composable
private fun Field(query: String, modifier: Modifier, onChange: (String) -> Unit) {
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    LaunchedEffect(Unit) { focus.requestFocus() }
    val shape = RoundedCornerShape(10.dp)
    BasicTextField(
        query, onChange, modifier.focusRequester(focus).semantics { contentDescription = "찾을 말" },
        singleLine = true,
        textStyle = Type.body.copy(color = colours.words),
        cursorBrush = SolidColor(colours.accent),
        keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions(onSearch = { keyboard?.hide() }),
    ) { field ->
        Row(
            Modifier.fillMaxWidth().background(colours.surface, shape).heightIn(min = 44.dp)
            .padding(horizontal = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Sign(R.drawable.sign_find, colour = colours.quiet, size = 20.dp)
            Box(Modifier.weight(1f)) {
                if (query.isEmpty()) {
                    Text("포켓몬·번호·보스·화면 (초성도 됨)", color = colours.quiet, style = Type.subheadline, maxLines = 1)
                }
                field()
            }
        }
    }
}

@Composable
private fun Heading(text: String) {
    Text(
        text, Modifier.padding(top = 16.dp, bottom = 4.dp).semantics { heading() }, color = colours.quiet,
        style = Type.subheadline, fontWeight = FontWeight.SemiBold,
    )
}

@Composable
private fun Found(title: String, note: String, code: String?, picture: @Composable () -> Unit, onOpen: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 3.dp).background(colours.surface, RoundedCornerShape(10.dp))
            .clickable(role = Role.Button, onClick = onOpen).padding(horizontal = 12.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        picture()
        Column(Modifier.weight(1f)) {
            Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Text(title, Modifier.alignByBaseline(), style = Type.body, fontWeight = FontWeight.SemiBold)
                code?.let { Text(it, Modifier.alignByBaseline(), color = colours.quiet, style = Type.subheadline) }
            }
            Text(note, color = colours.quiet, style = Type.footnote)
        }
    }
}

@Composable
private fun Round(sign: Int) {
    Box(Modifier.size(38.dp).background(colours.ground, CircleShape), contentAlignment = Alignment.Center) {
        Sign(sign, colour = colours.accent, size = 20.dp)
    }
}

@Composable
private fun Nothing() {
    Column(
        Modifier.fillMaxWidth().padding(top = 48.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text("찾는 결과가 없습니다", style = Type.headline)
        Text("초성(ㅁㄱㄹㅅ)이나 관리 번호로도 찾을 수 있습니다.", color = colours.quiet, style = Type.subheadline)
    }
}

/** A Pokémon's picture from the program (api/sprite); the first letter of its name where there is none. */
@Composable
private fun Sprite(program: Program, entry: Entry) {
    val picture by produceState<Bitmap?>(null, entry.id) { value = sprite(program, entry) }
    Box(
        Modifier.size(38.dp).background(colours.ground, CircleShape).clearAndSetSemantics {},
        contentAlignment = Alignment.Center,
    ) {
        picture?.let { Image(it.asImageBitmap(), null, Modifier.padding(2.dp).fillMaxSize()) } ?: Text(
            (entry.species ?: "?").take(1), color = colours.quiet, style = Type.body, fontWeight = FontWeight.Bold,
        )
    }
}

private val SPRITES = LruCache<String, Bitmap>(200)

private suspend fun sprite(program: Program, entry: Entry): Bitmap? {
    if (entry.dex == null) return null
    val form = entry.form?.takeIf { it != "Normal" }?.let { "&form=" + Uri.encode(it) }.orEmpty()
    val target = "/api/sprite?dex=${entry.dex}$form" + if (entry.shiny == true) "&shiny=1" else ""
    SPRITES[target]?.let { return it }
    return withContext(Dispatchers.IO) {
        val answer = program.engine.request("GET", target)
        if (answer.status == 200) BitmapFactory.decodeByteArray(answer.body, 0, answer.body.size) else null
    }?.also { SPRITES.put(target, it) }
}
