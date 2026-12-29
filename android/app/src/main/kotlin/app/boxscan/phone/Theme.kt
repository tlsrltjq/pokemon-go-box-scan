package app.boxscan.phone

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ProvideTextStyle
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.res.imageResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.boxscan.core.Checklist
import kotlin.math.roundToInt

/** The web app's colours (boxscan/server/web/style.css). Which set is in use follows the phone's day or night. */
@Immutable
class Palette(
    val ground: Color,
    val surface: Color,
    val words: Color,
    val quiet: Color,
    val edge: Color,
    val rule: Color,
    val accent: Color,
    val onAccent: Color,
    val bar: Color,
    val doneSoft: Color,
    val doneText: Color,
    val warnSoft: Color,
    val warnText: Color,
    val danger: Color,
    val sky: Color,
)

/** The same pairs as the iPhone app's (ios/BoxScan/Theme.swift): by day, by night. */
private fun palette(night: Boolean): Palette {
    fun pick(day: Long, dark: Long) = Color(if (night) dark else day)
    return Palette(
        ground = pick(0xFFF1F5F3, 0xFF10191D),
        surface = pick(0xFFFFFFFF, 0xFF18242A),
        words = pick(0xFF172126, 0xFFE9EFF0),
        quiet = pick(0xFF5B6A71, 0xFF9BACB2),
        edge = pick(0xFFC5D1D4, 0xFF3B4D55),
        rule = pick(0xFFDCE5E5, 0xFF283940),
        accent = pick(0xFF17566B, 0xFF86C6D6),
        onAccent = pick(0xFFFFFFFF, 0xFF0D1C22),
        bar = pick(0xFF17566B, 0xFF0E2B36),
        doneSoft = pick(0xFFE1F2E4, 0xFF16361F),
        doneText = pick(0xFF1D7A3F, 0xFF74D492),
        warnSoft = pick(0xFFFFF0CF, 0xFF3B2C12),
        warnText = pick(0xFF8F4D00, 0xFFFFC26B),
        danger = pick(0xFFC23A28, 0xFFFF8A78),
        sky = pick(0xFFCDE6EE, 0xFF13242E),
    )
}

private val Day = palette(night = false)
private val Night = palette(night = true)
private val LocalPalette = staticCompositionLocalOf { Day }

/** The colours of the day or of the night, whichever the phone shows now. */
val colours: Palette
    @Composable @ReadOnlyComposable get() = LocalPalette.current

/** The iPhone app's text styles. The sizes are in sp, so they follow the font size chosen on the phone. */
object Type {
    /** Lines break between words, as the pages' do (style.css), not within one. Before Android 13 this does nothing. */
    private val words = TextStyle(lineBreak = LineBreak.Simple.copy(wordBreak = LineBreak.WordBreak.Phrase))

    val title = words.copy(fontSize = 26.sp, lineHeight = 34.sp, fontWeight = FontWeight.ExtraBold)
    val headline = words.copy(fontSize = 17.sp, lineHeight = 24.sp, fontWeight = FontWeight.SemiBold)
    val body = words.copy(fontSize = 16.sp, lineHeight = 23.sp)
    val subheadline = words.copy(fontSize = 14.sp, lineHeight = 20.sp)
    val footnote = words.copy(fontSize = 13.sp, lineHeight = 19.sp)
    val caption = words.copy(fontSize = 12.sp, lineHeight = 17.sp)
}

/** The app's colours and text around its screens. */
@Composable
fun BoxScanTheme(content: @Composable () -> Unit) {
    val night = isSystemInDarkTheme()
    val palette = if (night) Night else Day
    val scheme = remember(night) { palette.scheme(night) }
    CompositionLocalProvider(LocalPalette provides palette) {
        MaterialTheme(colorScheme = scheme) {
            CompositionLocalProvider(LocalContentColor provides palette.words) {
                ProvideTextStyle(Type.body, content)
            }
        }
    }
}

/** Material's own parts (a switch, a dialog, the ripple of a tap) take their colours from here, so they match. */
private fun Palette.scheme(night: Boolean): ColorScheme =
    (if (night) darkColorScheme() else lightColorScheme()).copy(
        primary = accent,
        onPrimary = onAccent,
        secondary = accent,
        onSecondary = onAccent,
        background = ground,
        onBackground = words,
        surface = surface,
        onSurface = words,
        surfaceVariant = rule,
        onSurfaceVariant = quiet,
        surfaceContainerLowest = surface,
        surfaceContainerLow = surface,
        surfaceContainer = surface,
        surfaceContainerHigh = surface,
        surfaceContainerHighest = rule,
        outline = edge,
        outlineVariant = rule,
        error = danger,
        onError = surface,
    )

/** Lines of text get too long to read on a tablet or an unfolded phone, so a page stops growing at this width. */
fun Modifier.pageWidth(): Modifier = widthIn(max = 640.dp).fillMaxWidth()

/**
 * The cards of a page under each other, clear of a cutout or a bar at the sides and, unless the screen keeps
 * something of its own at the bottom, of the navigation bar. The place it is put in centres it.
 */
@Composable
fun PageContent(
    modifier: Modifier = Modifier,
    toBottom: Boolean = true,
    padding: PaddingValues = PaddingValues(16.dp),
    content: @Composable ColumnScope.() -> Unit,
) {
    val sides = if (toBottom) WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom else WindowInsetsSides.Horizontal
    Column(
        modifier.windowInsetsPadding(WindowInsets.safeDrawing.only(sides)).pageWidth().padding(padding),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        content = content,
    )
}

/** The strip at the top of a screen. Its colour runs up under the status bar; what is in it stays below that. */
@Composable
fun TopBar(colour: Color, modifier: Modifier = Modifier, content: @Composable RowScope.() -> Unit) {
    val above = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top)
    Row(
        // What is in it brings its own 8 dp at the sides, so that a control's touch reaches further out than its mark.
        modifier.fillMaxWidth().background(colour).windowInsetsPadding(above).heightIn(min = 52.dp)
            .padding(horizontal = 8.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        content = content,
    )
}

/** What stays at the bottom of a screen while the rest scrolls, so that it is in reach however long the page is. */
@Composable
fun BottomBar(content: @Composable ColumnScope.() -> Unit) {
    val below = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)
    Rule()  // the page goes on behind this line
    Box(Modifier.fillMaxWidth().windowInsetsPadding(below), contentAlignment = Alignment.Center) {
        Column(
            Modifier.pageWidth().padding(start = 16.dp, top = 10.dp, end = 16.dp, bottom = 8.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            content = content,
        )
    }
}

/** A white sheet with a thin edge, as the web's cards. */
@Composable
fun Card(modifier: Modifier = Modifier, title: String? = null, content: @Composable ColumnScope.() -> Unit) {
    val sheet = RoundedCornerShape(10.dp)
    Column(
        modifier.fillMaxWidth().background(colours.surface, sheet).border(1.dp, colours.edge, sheet).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (title != null) Text(title, Modifier.semantics { heading() }, style = Type.headline)
        content()
    }
}

/** What a screen is there for: as wide as its place, and tall enough for a thumb however small the text is. */
@Composable
fun MainButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    colour: Color = colours.accent,
    ink: Color = colours.onAccent,
) {
    Box(
        modifier.fillMaxWidth().alpha(if (enabled) 1f else 0.5f).clip(RoundedCornerShape(10.dp)).background(colour)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .heightIn(min = 52.dp).padding(horizontal = 16.dp, vertical = 12.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, color = ink, style = Type.headline, textAlign = TextAlign.Center)
    }
}

/** A button of words only, for what a screen offers besides its main thing. The whole line takes the tap. */
@Composable
fun QuietButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    colour: Color = colours.accent,
    alignment: Alignment = Alignment.CenterStart,
) {
    Box(
        modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onClick)
            .heightIn(min = 48.dp),
        contentAlignment = alignment,
    ) {
        Text(text, color = colour, style = Type.body, fontWeight = FontWeight.SemiBold)
    }
}

/** One line that needs attention or says that something is fine. */
@Composable
fun Notice(text: String, modifier: Modifier = Modifier, good: Boolean = false) {
    Text(
        text,
        modifier.fillMaxWidth().background(if (good) colours.doneSoft else colours.warnSoft, RoundedCornerShape(10.dp))
            .padding(12.dp),
        color = if (good) colours.doneText else colours.warnText,
        style = Type.subheadline,
    )
}

/** A thin line between rows. */
@Composable
fun Rule(modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().height(1.dp).background(colours.rule))
}

/** Which screens of a Pokémon were read, as small labels. */
@Composable
fun ScreenMarks(pokemon: Checklist, modifier: Modifier = Modifier) {
    Wrapping(5.dp, modifier) {
        Checklist.Screen.entries.filter { it in pokemon.wanted }.forEach { screen ->
            val read = screen in pokemon.read
            // Its pictures are not all read yet, so nothing is known to be missing.
            val waiting = !read && pokemon.unread
            val (ground, ink) = when {
                read -> colours.doneSoft to colours.doneText
                waiting -> colours.ground to colours.quiet
                else -> colours.warnSoft to colours.warnText
            }
            val spoken = if (read) "읽음" else if (waiting) "아직 안 읽음" else "못 읽음"
            Text(
                screen.title,
                Modifier.background(ground, RoundedCornerShape(5.dp))
                    .padding(horizontal = 7.dp, vertical = 3.dp)
                    .clearAndSetSemantics { contentDescription = "${screen.title} $spoken" },
                color = ink,
                style = Type.caption,
                fontWeight = if (read || waiting) FontWeight.SemiBold else FontWeight.Bold,
                softWrap = false,
                maxLines = 1,
            )
        }
    }
}

/** Side by side, going on in a new line where the width ends: with large text four labels may not fit in one. */
@Composable
private fun Wrapping(gap: Dp, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Layout(content, modifier) { measurables, constraints ->
        val space = gap.roundToPx()
        val placeables = measurables.map { it.measure(constraints.copy(minWidth = 0, minHeight = 0)) }
        val spots = ArrayList<IntOffset>(placeables.size)
        var x = 0
        var y = 0
        var line = 0
        var width = 0
        for (placeable in placeables) {
            if (x > 0 && x + placeable.width > constraints.maxWidth) {
                x = 0
                y += line + space
                line = 0
            }
            spots.add(IntOffset(x, y))
            width = maxOf(width, x + placeable.width)
            x += placeable.width + space
            line = maxOf(line, placeable.height)
        }
        val height = (y + line).coerceIn(constraints.minHeight, constraints.maxHeight)
        layout(width.coerceIn(constraints.minWidth, constraints.maxWidth), height) {
            placeables.forEachIndexed { index, placeable -> placeable.placeRelative(spots[index]) }
        }
    }
}

/** The pixel landscape behind a heading; it goes over into the page's colour at the bottom like the web's. */
@Composable
fun Landscape(modifier: Modifier = Modifier) {
    val picture = ImageBitmap.imageResource(R.drawable.landscape)
    Box(
        modifier.clipToBounds().background(colours.sky).drawBehind {
            // As large as on the iPhone, two dp to a dot of the picture, and nothing smoothed: the dots stay squares.
            val piece = IntSize(1280.dp.roundToPx(), 88.dp.roundToPx())
            val top = (size.height - piece.height).roundToInt()
            // In the middle, and again to both sides where a tablet is wider than the picture, as on the web.
            var left = ((size.width - piece.width) / 2).roundToInt()
            while (left > 0) left -= piece.width
            while (left < size.width) {
                drawImage(
                    image = picture,
                    dstOffset = IntOffset(left, top),
                    dstSize = piece,
                    filterQuality = FilterQuality.None,
                )
                left += piece.width
            }
        },
    )
}

/** A small arrowhead for a row that opens something, or for the way back. Drawn: the app carries no icon set. */
@Composable
fun Chevron(colour: Color, modifier: Modifier = Modifier, back: Boolean = false) {
    Canvas(modifier.size(8.dp, 14.dp)) {
        val line = 2.dp.toPx()
        // The round ends reach half a line past a point, so the points stay that far inside.
        val near = if (back) size.width - line / 2 else line / 2
        val far = size.width - near
        drawLine(colour, Offset(near, line / 2), Offset(far, size.height / 2), line, StrokeCap.Round)
        drawLine(colour, Offset(far, size.height / 2), Offset(near, size.height - line / 2), line, StrokeCap.Round)
    }
}
