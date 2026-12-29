package app.boxscan.phone

import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp

/** A picture that a scan was read from, over everything. Two fingers or two taps bring it nearer. */
@Composable
fun PictureScreen(picture: Bitmap, onClose: () -> Unit) {
    var scale by remember(picture) { mutableFloatStateOf(1f) }
    var moved by remember(picture) { mutableStateOf(Offset.Zero) }
    BackHandler(onBack = onClose)
    LightStatusIcons()
    Box(
        Modifier.fillMaxSize().background(Color.Black).clipToBounds()
            .pointerInput(picture) {
                detectTransformGestures { _, pan, zoom, _ ->
                    scale = (scale * zoom).coerceIn(1f, NEAREST)
                    moved = inside(moved + pan, scale, size.width, size.height)
                }
            }
            .pointerInput(picture) {
                detectTapGestures(onDoubleTap = {
                    scale = if (scale > 1f) 1f else 2.5f
                    moved = Offset.Zero
                })
            },
    ) {
        Image(
            picture.asImageBitmap(), "읽은 화면",
            Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).graphicsLayer {
                scaleX = scale
                scaleY = scale
                translationX = moved.x
                translationY = moved.y
            },
            contentScale = ContentScale.Fit,
        )
        Box(
            Modifier.align(Alignment.TopEnd).windowInsetsPadding(WindowInsets.safeDrawing).padding(8.dp)
                .background(Color(0x99000000), CircleShape),
        ) {
            SignButton(R.drawable.sign_close, "닫기", onClose, colour = Color.White)
        }
    }
}

private const val NEAREST = 5f

/** The picture's edge does not come further in than the screen's. */
private fun inside(place: Offset, scale: Float, width: Int, height: Int): Offset {
    val across = width * (scale - 1) / 2
    val down = height * (scale - 1) / 2
    return Offset(place.x.coerceIn(-across, across), place.y.coerceIn(-down, down))
}
