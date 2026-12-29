package app.boxscan.phone

import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

// Smaller pieces that several screens are made of. The page itself, its cards and buttons are in Theme.kt.

/** One of the app's drawn signs (res/drawable/sign_…). `name` is for a screen reader, where no words say the same. */
@Composable
fun Sign(
    @DrawableRes picture: Int,
    modifier: Modifier = Modifier,
    colour: Color = colours.words,
    size: Dp = 24.dp,
    name: String? = null,
) {
    Image(painterResource(picture), name, modifier.size(size), colorFilter = ColorFilter.tint(colour))
}

/** A sign to press, with room for a thumb around it. */
@Composable
fun SignButton(
    @DrawableRes picture: Int, name: String, onClick: () -> Unit, enabled: Boolean = true,
    colour: Color = colours.words,
) {
    Box(
        Modifier.size(48.dp).clip(CircleShape).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .alpha(if (enabled) 1f else 0.4f),
        contentAlignment = Alignment.Center,
    ) {
        Sign(picture, colour = colour, name = name)
    }
}

/** What a menu offers. */
class Choice(val name: String, val danger: Boolean = false, val chosen: Boolean? = null, val go: () -> Unit)

/** Three dots that open a menu. */
@Composable
fun MoreButton(name: String, choices: List<Choice>) {
    var open by remember { mutableStateOf(false) }
    Box {
        SignButton(R.drawable.sign_more, name, { open = true }, colour = colours.quiet)
        Choices(open, choices) { open = false }
    }
}

/** A menu that hangs where it is put. Where one of the choices is the one in use, a tick stands at it. */
@Composable
fun Choices(open: Boolean, choices: List<Choice>, onClose: () -> Unit) {
    DropdownMenu(expanded = open, onDismissRequest = onClose, containerColor = colours.surface) {
        choices.forEach { choice ->
            DropdownMenuItem(
                text = {
                    Text(choice.name, color = if (choice.danger) colours.danger else colours.words, style = Type.body)
                },
                onClick = {
                    onClose()
                    choice.go()
                },
                trailingIcon = if (choice.chosen == true) {
                    { Sign(R.drawable.sign_check, colour = colours.accent, size = 20.dp, name = "선택됨") }
                } else {
                    null
                },
            )
        }
    }
}

/** The way back to the screen before. The phone's own back button or gesture does the same. */
@Composable
fun BackControl(onBack: () -> Unit) {
    Row(
        Modifier.clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack).heightIn(min = 48.dp)
            .padding(horizontal = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Chevron(colours.accent, back = true)
        Text("뒤로", color = colours.accent, style = Type.body)
    }
}

/** The bar of a screen that lies over another one: the way back, what it is, and what else it offers. */
@Composable
fun ScreenBar(title: String, onBack: () -> Unit, note: String = "", offers: @Composable RowScope.() -> Unit = {}) {
    TopBar(colours.ground) {
        BackControl(onBack)
        Column(Modifier.weight(1f).padding(horizontal = 4.dp)) {
            Text(
                title, Modifier.semantics { heading() }, style = Type.headline, maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (note.isNotEmpty()) {
                Text(note, color = colours.quiet, style = Type.caption, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        offers()
    }
    Rule()
}

/** One of a few, side by side in one frame; the chosen one is filled in. */
@Composable
fun <T> Segments(of: List<T>, chosen: T?, name: (T) -> String, modifier: Modifier = Modifier, onChoose: (T) -> Unit) {
    val outline = RoundedCornerShape(8.dp)
    Row(
        // As tall as the tallest part: with large text a name may take two lines and another one.
        modifier.height(IntrinsicSize.Min).clip(outline).background(colours.ground).border(1.dp, colours.edge, outline)
            .selectableGroup(),
    ) {
        of.forEach { one ->
            val selected = one == chosen
            Box(
                Modifier.weight(1f).fillMaxHeight().background(if (selected) colours.accent else Color.Transparent)
                    .selectable(selected = selected, role = Role.RadioButton) { onChoose(one) }
                    .heightIn(min = 40.dp).padding(horizontal = 6.dp, vertical = 6.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    name(one),
                    color = if (selected) colours.onAccent else colours.words,
                    style = Type.subheadline,
                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

/** A setting with a switch. The whole row takes the tap, and a screen reader hears one thing, not two. */
@Composable
fun SwitchRow(title: String, checked: Boolean, caption: String? = null, onChange: (Boolean) -> Unit) {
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

/** A row of a card that leads somewhere. */
@Composable
fun GoingRow(title: String, caption: String? = null, enabled: Boolean = true, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .heightIn(min = 48.dp).alpha(if (enabled) 1f else 0.5f),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = Type.body)
            if (caption != null) Text(caption, color = colours.quiet, style = Type.caption)
        }
        Chevron(colours.quiet)
    }
}

/** What something is and how much: "박스 936마리". */
@Composable
fun Fact(name: String, value: String) {
    Row(
        Modifier.fillMaxWidth().semantics(mergeDescendants = true) {},
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(name, Modifier.alignByBaseline(), color = colours.quiet, style = Type.subheadline)
        Text(value, Modifier.weight(1f).alignByBaseline(), style = Type.subheadline, textAlign = TextAlign.End)
    }
}

/** Something takes a moment. */
@Composable
fun Waiting(size: Dp = 22.dp, colour: Color = colours.accent) {
    CircularProgressIndicator(Modifier.size(size), color = colour, strokeWidth = 2.5.dp)
}

/**
 * A window with something to say or to ask. `no` is left out where there is nothing to decide. `onClose` comes after
 * `onYes` too.
 */
@Composable
fun Asking(
    text: String,
    yes: String,
    onYes: () -> Unit,
    onClose: () -> Unit,
    title: String? = null,
    danger: Boolean = false,
    no: String? = "취소",
    more: (@Composable () -> Unit)? = null,
) {
    AlertDialog(
        onDismissRequest = onClose,
        confirmButton = {
            TextButton(onClick = {
                onYes()
                onClose()
            }) {
                Text(
                    yes, color = if (danger) colours.danger else colours.accent, style = Type.body,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        },
        dismissButton = no?.let {
            { TextButton(onClick = onClose) { Text(it, color = colours.accent, style = Type.body) } }
        },
        title = title?.let { { Text(it, style = Type.headline) } },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(text, style = Type.body)
                more?.invoke()
            }
        },
        containerColor = colours.surface,
        titleContentColor = colours.words,
        textContentColor = colours.words,
    )
}
