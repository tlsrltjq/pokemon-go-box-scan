package app.boxscan.phone

import android.content.res.AssetManager
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

/** A part of a text that comes with the app: a title with its paragraphs. */
private class Licence(val title: String, val paragraphs: List<String>) {
    /** What Google's libraries are built from (app/build.gradle.kts, CollectLicences): a text, what is under it. */
    @Serializable
    class Google(val names: List<String>, val text: String)

    companion object {
        /** One of the app's own texts, in which a title begins with "# " or "## " as in the project's documents. */
        fun own(files: AssetManager, name: String): List<Licence> =
            read(files, name).split(Regex("(?m)^##? ")).drop(1).map {
                Licence(it.substringBefore('\n').trim(), paragraphs(it.substringAfter('\n')))
            }

        /** Some of them come with more than one text: those stand under one title. */
        fun google(files: AssetManager): List<Licence> =
            Json.decodeFromString(ListSerializer(Google.serializer()), read(files, "licences-google.json"))
                .groupBy { it.names.joinToString(", ") }
                .map { (title, texts) -> Licence(title, texts.flatMap { paragraphs(it.text) }) }

        private fun read(files: AssetManager, name: String): String = files.open(name).use { String(it.readBytes()) }

        /** The texts break their lines for a wide page; a phone breaks them where its own page ends. */
        private fun paragraphs(text: String): List<String> =
            text.split(Regex("\\R\\s*\\R")).map { it.trim().replace(Regex("\\s*\\R\\s*"), " ") }
                .filter { it.isNotEmpty() }
    }
}

/** Whose work the app is built on, and under which terms. A title opens its text. */
@Composable
fun LicencesScreen(program: Program) {
    val files = LocalContext.current.assets
    val (own, google) = produceState(emptyList<Licence>() to emptyList()) {
        value = withContext(Dispatchers.IO) { Licence.own(files, "licences.txt") to Licence.google(files) }
    }.value
    val open = remember { mutableStateListOf<Licence>() }
    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        ScreenBar("오픈소스와 데이터 출처", program::back)
        val rest = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
        LazyColumn(Modifier.weight(1f).windowInsetsPadding(rest).pageWidth().padding(horizontal = 16.dp)) {
            // The first part says in short what there is.
            own.firstOrNull()?.let { list ->
                item { Heading(list.title) }
                items(list.paragraphs) { Paragraph(it) }
                item { Heading("사용권 원문") }
            }
            val withGoogle = listOf(own.drop(1) to null, google to "구글 라이브러리 안에 든 오픈소스")
            for ((licences, title) in withGoogle) {
                if (title != null && licences.isNotEmpty()) item { Heading(title) }
                for (licence in licences) {
                    item {
                        Folded(licence.title, licence in open) { if (!open.remove(licence)) open += licence }
                    }
                    if (licence in open) items(licence.paragraphs) { Paragraph(it) }
                }
            }
        }
    }
}

/**
 * What the app does with what it sees. assets/privacy.md is also the page that a store links to: both have to say the
 * same, and what the app does (docs/android-release.md).
 */
@Composable
fun PrivacyScreen(program: Program) {
    val files = LocalContext.current.assets
    val parts by produceState(emptyList<Licence>()) {
        value = withContext(Dispatchers.IO) { Licence.own(files, "privacy.md") }
    }
    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        ScreenBar("개인정보처리방침", program::back)
        val rest = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
        LazyColumn(Modifier.weight(1f).windowInsetsPadding(rest).pageWidth().padding(horizontal = 16.dp)) {
            for (part in parts) {
                item { Heading(part.title) }
                items(part.paragraphs) { Paragraph(it) }
            }
        }
    }
}

@Composable
private fun Heading(title: String) = Text(
    title, Modifier.padding(top = 20.dp, bottom = 4.dp).semantics { heading() }, style = Type.headline,
)

/** A title that opens and closes the text under it. */
@Composable
private fun Folded(title: String, open: Boolean, onClick: () -> Unit) = Row(
    Modifier.fillMaxWidth()
        .clickable(onClickLabel = if (open) "접기" else "펼치기", role = Role.Button, onClick = onClick)
        .heightIn(min = 48.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    Text(title, Modifier.weight(1f).padding(vertical = 6.dp), style = Type.body)
    Sign(R.drawable.sign_down, Modifier.rotate(if (open) 180f else 0f), colours.quiet, 20.dp)
}

@Composable
private fun Paragraph(text: String) =
    Text(text, Modifier.padding(vertical = 5.dp), color = colours.quiet, style = Type.footnote)
