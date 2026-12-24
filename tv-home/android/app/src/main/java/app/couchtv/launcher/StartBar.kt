package app.couchtv.launcher

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.Process
import android.os.SystemClock
import android.view.View

/**
 * The thin progress bar on the black screen while couch-tv starts, so a slow TV does not look stuck. It has no ground
 * of its own: it lies over the page, and can never hide the home. [step] moves it on as each part of the start is really
 * done; between steps it creeps towards the next one, ever slower, so it never stands still and never says more than is
 * true. It works from the clock, not an animator, so it runs the same on a TV with Android's animations off.
 *
 * It must not slow the start it shows: drawn over the whole screen at every frame it made a Haier's start 1.2 s longer
 * (3.1 s of black became 4.3). So the view is only as big as the bar, and it draws [FRAME_MS] apart.
 */
class StartBar(context: Context) : View(context) {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val born = SystemClock.uptimeMillis()
    // counted from the app's own start, which is what the person has been waiting for
    private val since = minOf(born, runCatching { if (android.os.Build.VERSION.SDK_INT >= 24) Process.getStartUptimeMillis() else born }
        .getOrDefault(born).let { if (born - it > 10_000L) born else it })
    private var last = born
    private var at = 0f
    private var goal = GOALS[0]
    private var step = 0
    private var gone: (() -> Unit)? = null
    private var fullAt = 0L

    init {
        isFocusable = false
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    /** 1 the page is there, 2 its dock has its apps, 3 the scene has its photo. Never goes back. */
    fun step(n: Int) {
        if (n <= step) return
        step = n
        goal = GOALS[n.coerceAtMost(GOALS.size - 1)]
    }

    /** The home is showing: the bar fills, fades, and [then] takes it away. */
    fun finish(then: () -> Unit) {
        if (gone != null) return
        gone = then
        goal = 1f
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        val now = SystemClock.uptimeMillis()
        val dt = (now - last).coerceIn(0L, 200L)
        last = now
        val end = gone
        // full at once at the end, for the page needs the TV to itself to draw the home; else most of the way to the
        // next step in a second or two
        if (end == null) at += (goal - at) * (1f - Math.exp(-dt / 900.0).toFloat())
        else if (fullAt == 0L) { at = 1f; fullAt = now }
        val fadeIn = ((now - since - SHOW_AFTER_MS) / 200f).coerceIn(0f, 1f)
        val fadeOut = if (fullAt == 0L) 1f else 1f - ((now - fullAt) / 250f).coerceIn(0f, 1f)
        val a = fadeIn * fadeOut
        // a start quicker than the bar shows nothing at all, not a flash of a full bar
        if (end != null && (fadeOut <= 0f || fadeIn <= 0f)) { gone = null; post(end); return }
        if (a > 0f) {
            val w = width.toFloat()
            val h = height.toFloat()
            paint.color = Color.argb((a * 255).toInt(), 0x4A, 0x4A, 0x4C)
            canvas.drawRoundRect(0f, 0f, w, h, h / 2f, h / 2f, paint)
            paint.color = Color.argb((a * 255).toInt(), 255, 255, 255)
            canvas.drawRoundRect(0f, 0f, (w * at).coerceAtLeast(h), h, h / 2f, h / 2f, paint)
        }
        postInvalidateDelayed(FRAME_MS)
    }

    companion object {
        const val SHOW_AFTER_MS = 500L
        const val FRAME_MS = 50L
        private val GOALS = floatArrayOf(0.45f, 0.7f, 0.85f, 0.95f)
        /** How far the page is (home-in.js holds html.home-wait until the home can be looked at): 0 to 3, 4 showing. */
        const val HOW_FAR = "(function(){var d=document,g=d.getElementById('grid');if(!g||d.readyState==='loading')return 0;" +
            "if(!d.documentElement.classList.contains('home-wait'))return 4;if(!g.querySelector('.app'))return 1;" +
            "var i=d.querySelector('#scenes .scene.on img.sbg');return i&&!(i.complete&&i.naturalWidth)?2:3})()"
    }
}
