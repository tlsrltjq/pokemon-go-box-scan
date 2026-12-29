package app.boxscan.phone

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Typeface
import android.hardware.display.DisplayManager
import android.provider.Settings
import android.text.TextPaint
import android.text.TextUtils
import android.view.Display
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import app.boxscan.core.described
import app.boxscan.core.quietly
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * The small window over the game with what has been read. It is a window of the system's "다른 앱 위에 표시" kind.
 * Android allows an app that captures the screen such a window for as long as it does (from Android 11 on,
 * MediaProjectionManager.getMediaProjection), so nobody has to turn anything on. A user who has turned it off in the
 * phone's settings scans with the sounds alone. The window can be dragged, and its place is remembered.
 *
 * It is marked secure, so a captured screen shows a black box in its place and its words are never read as the game's.
 * They stay away from the game's words all the same: no CP, no HP, no numbers.
 */
class StatusWindow(private val context: Context) {
    /** The sizes are in dp. */
    enum class Shape(val title: String, val width: Int, val height: Int) {
        Small("작은 창", 200, 76),
        Strip("가는 띠", 340, 40),
        None("안 띄움", 0, 0),
    }

    /** One screen of the Pokémon and whether it has been read. */
    data class Mark(val name: String, val read: Boolean)

    data class State(
        val name: String? = null,
        val screens: List<Mark> = listOf("상세", "기술", "조사").map { Mark(it, false) },
        val complete: Boolean = false,
        val missed: String? = null,  // the screens that the Pokémon before this one lacks
        val late: Boolean = false,  // the reading is too far behind to say anything about the Pokémon on the screen
        val count: Int = 0,
    )

    /** What the window shows; the app's own screen shows the same as a preview. */
    var state by mutableStateOf(State())
        private set

    /** How it went, for the measurements: whether it opened and how large it was. */
    var noted: ((state: String, size: String?) -> Unit)? = null

    private val places = context.getSharedPreferences("window", Context.MODE_PRIVATE)
    private var shape = Shape.None
    private var manager: WindowManager? = null
    private var view: StatusView? = null
    private var params: WindowManager.LayoutParams? = null
    private var room = 0 to 0  // how far the window can go to the right and down, in pixels

    /**
     * In the last scan it was not allowed to open, and the user has not turned it on since. Only a scan shows that:
     * outside one the phone says of an app that nobody has decided about that it may not open a window.
     */
    val refused: Boolean get() = places.getBoolean(REFUSED, false) && !Settings.canDrawOverlays(context)

    /** Called when a scan starts. The window opens when the user leaves the app. */
    fun prepare(shape: Shape) {
        close()
        this.shape = shape
        state = State()
        if (shape == Shape.None) noted?.invoke(shape.title, null)
    }

    fun show(state: State) {
        this.state = state
        view?.state = state
    }

    /** Over the game, and away while one of the app's own screens is in front. */
    fun visible(on: Boolean) {
        if (on) open() else hide()
    }

    fun close() {
        hide()
        shape = Shape.None
    }

    @SuppressLint("ClickableViewAccessibility")  // the window is only dragged: nothing happens on a tap
    private fun open() {
        if (shape == Shape.None || view != null) return
        val refused = !Settings.canDrawOverlays(context)
        places.edit().putBoolean(REFUSED, refused).apply()
        if (refused) {
            noted?.invoke("${shape.title} 안 열림(‘다른 앱 위에 표시’가 꺼져 있음)", null)
            return
        }
        try {
            val display = context.getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
            val kind = WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
            // In two steps: Android 11 has no single call that takes the display too.
            val windowContext = context.createDisplayContext(display).createWindowContext(kind, null)
            val manager = windowContext.getSystemService(WindowManager::class.java)
            val screen = manager.maximumWindowMetrics.bounds
            val density = windowContext.resources.displayMetrics.density
            val width = min((shape.width * density).roundToInt(), screen.width() - (16 * density).roundToInt())
            val height = (shape.height * density).roundToInt()
            room = max(0, screen.width() - width) to max(0, screen.height() - height)
            val params = WindowManager.LayoutParams(
                width, height, kind,
                // Touches beside the window go to the game; the window's own picture stays out of the capture.
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_SECURE,
                PixelFormat.TRANSLUCENT,
            )
            params.gravity = Gravity.TOP or Gravity.START
            // At first below the CP and beside the Pokémon's picture, where the game shows nothing to read.
            params.x = (places.getFloat("${shape.name}.x", 0.04f) * room.first).roundToInt()
            params.y = (places.getFloat("${shape.name}.y", 0.14f) * room.second).roundToInt()
            params.title = "박스 스캔"
            val view = StatusView(windowContext)
            view.shape = shape
            view.state = state
            view.setOnTouchListener(Drag())
            manager.addView(view, params)
            this.manager = manager
            this.view = view
            this.params = params
            noted?.invoke("${shape.title} 열림", "${width}×$height")
        } catch (error: Exception) {
            noted?.invoke("${shape.title} 열지 못함: ${error.described}", null)
        }
    }

    private fun hide() {
        val view = view ?: return
        quietly { manager?.removeView(view) }
        this.view = null
        manager = null
        params = null
    }

    /** Moves the window with the finger and remembers where it was left, as a part of the screen. */
    private inner class Drag : View.OnTouchListener {
        private var fingerX = 0f
        private var fingerY = 0f
        private var fromX = 0
        private var fromY = 0

        @SuppressLint("ClickableViewAccessibility")  // nothing happens on a tap
        override fun onTouch(view: View, event: MotionEvent): Boolean {
            val params = params ?: return false
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    fingerX = event.rawX
                    fingerY = event.rawY
                    fromX = params.x
                    fromY = params.y
                }
                MotionEvent.ACTION_MOVE -> {
                    params.x = (fromX + (event.rawX - fingerX).roundToInt()).coerceIn(0, room.first)
                    params.y = (fromY + (event.rawY - fingerY).roundToInt()).coerceIn(0, room.second)
                    quietly { manager?.updateViewLayout(view, params) }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> places.edit()
                    .putFloat("${shape.name}.x", if (room.first > 0) params.x.toFloat() / room.first else 0f)
                    .putFloat("${shape.name}.y", if (room.second > 0) params.y.toFloat() / room.second else 0f)
                    .apply()
            }
            return true
        }
    }

    private companion object {
        const val REFUSED = "refused"  // among the places
    }
}

/**
 * Draws the window: a ground whose colour says how the Pokémon stands, its name, and a mark for every screen. The
 * letters do not grow with the phone's font size, because the window does not either.
 */
class StatusView(context: Context) : View(context) {
    var shape = StatusWindow.Shape.Small
        set(value) {
            if (field == value) return
            field = value
            requestLayout()
            invalidate()
        }

    var state = StatusWindow.State()
        set(value) {
            if (field == value) return
            field = value
            contentDescription = spoken(value)
            invalidate()
        }

    private val density = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val letters = TextPaint(Paint.ANTI_ALIAS_FLAG)
    private val box = RectF()
    private val bold = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)

    init {
        contentDescription = spoken(state)
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        setMeasuredDimension(
            resolveSize((shape.width * density).roundToInt(), widthSpec),
            resolveSize((shape.height * density).roundToInt(), heightSpec),
        )
    }

    override fun onDraw(canvas: Canvas) {
        if (shape == StatusWindow.Shape.None || width == 0 || height == 0) return
        val strip = shape == StatusWindow.Shape.Strip
        paint.style = Paint.Style.FILL
        paint.color = when {
            state.missed != null -> MISSED
            state.complete -> DONE
            else -> TEAL
        }
        box.set(0f, 0f, width.toFloat(), height.toFloat())
        canvas.drawRoundRect(box, 12 * density, 12 * density, paint)

        // The marks: one row in the small window's lower half, the left part of the strip.
        val left = (if (strip) 8 else 10) * density
        val top = (if (strip) 6 else 38) * density
        val bottom = height - (if (strip) 6 else 8) * density
        val right = if (strip) min(left + 186 * density, width * 0.56f) else width - 10 * density
        val gap = 6 * density
        val count = max(1, state.screens.size)
        val piece = (right - left - gap * (count - 1)) / count
        letters.textSize = 14 * density
        letters.textAlign = Paint.Align.CENTER
        for ((index, mark) in state.screens.withIndex()) {
            val from = left + index * (piece + gap)
            box.set(from + density, top + density, from + piece - density, bottom - density)
            if (mark.read) {
                paint.style = Paint.Style.FILL
                paint.color = SUN
            } else {
                paint.style = Paint.Style.STROKE
                paint.strokeWidth = 1.5f * density
                paint.color = FAINT
            }
            canvas.drawRoundRect(box, 6 * density, 6 * density, paint)
            letters.typeface = if (mark.read) bold else Typeface.DEFAULT
            letters.color = if (mark.read) INK else WHITE
            val line = box.centerY() - (letters.ascent() + letters.descent()) / 2
            canvas.drawText(mark.name, box.centerX(), line, letters)
        }

        val title = title(state, strip)
        letters.typeface = bold
        letters.color = WHITE
        letters.textAlign = Paint.Align.LEFT
        letters.textSize = (if (strip) 15 else 16) * density
        val start = if (strip) right + 10 * density else 12 * density
        val middle = if (strip) height / 2f else 21 * density
        val fitting = TextUtils.ellipsize(title, letters, width - start - 10 * density, TextUtils.TruncateAt.END)
        canvas.drawText(fitting, 0, fitting.length, start, middle - (letters.ascent() + letters.descent()) / 2, letters)
    }

    /** The strip has room for some eight letters beside its marks. */
    private fun title(state: StatusWindow.State, strip: Boolean = false): String = when {
        state.late -> if (strip) "나중에 읽음" else "밀린 화면은 나중에 읽음"
        state.missed != null -> if (strip) "앞: ${state.missed} 빠짐" else "앞 포켓몬: ${state.missed} 못 읽음"
        state.name != null -> if (state.complete) "${state.name} 다 읽음" else state.name
        else -> if (strip) "상세 화면 열기" else "상세 화면을 열어 주세요"
    }

    private fun spoken(state: StatusWindow.State): String {
        val marks = state.screens.joinToString(", ") { "${it.name} ${if (it.read) "읽음" else "못 읽음"}" }
        return if (state.late) title(state) else "${title(state)}. $marks"
    }

    private companion object {
        const val TEAL = 0xFF17566B.toInt()
        const val DONE = 0xFF1C7A40.toInt()
        const val MISSED = 0xFF8F4D00.toInt()
        const val SUN = 0xFFF6C945.toInt()
        const val INK = 0xFF172126.toInt()
        const val WHITE = 0xFFFFFFFF.toInt()
        const val FAINT = 0x8CFFFFFF.toInt()
    }
}
