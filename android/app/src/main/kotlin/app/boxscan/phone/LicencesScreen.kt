package app.boxscan.phone

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Whose work the app is built on, and under which terms (assets/licences.txt). */
@Composable
fun LicencesScreen(program: Program) {
    val context = LocalContext.current
    val parts by produceState(emptyList<String>()) {
        value = withContext(Dispatchers.IO) {
            context.assets.open("licences.txt").use { String(it.readBytes()) }.split("\n\n").map { it.trim() }
        }
    }
    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        ScreenBar("오픈소스 사용권", program::back)
        val rest = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
        LazyColumn(Modifier.weight(1f).windowInsetsPadding(rest).pageWidth().padding(horizontal = 16.dp)) {
            items(parts) { part ->
                // A heading begins with "# ", as in the project's documents.
                if (part.startsWith("# ")) {
                    Text(
                        part.drop(2), Modifier.padding(top = 20.dp, bottom = 4.dp).semantics { heading() },
                        style = Type.headline,
                    )
                } else {
                    Text(part, Modifier.padding(vertical = 5.dp), color = colours.quiet, style = Type.footnote)
                }
            }
        }
    }
}
