package app.couchtv.launcher

import android.app.Activity
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.util.TypedValue
import android.view.Gravity
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView

/**
 * The "Fix it" card (AUTOSTART-1204 fix 3): couch-tv did not open when the TV was switched on. The steps for this
 * TV's brand, one per line, readable from the couch (24 dp, at least 32 px on a TV), with Done and Do not show again.
 */
class FixItActivity : Activity() {
    private fun open(i: android.content.Intent) { runCatching { startActivity(i.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)) } }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun text(t: String, size: Float, bold: Boolean = false, colour: Int = Color.rgb(20, 24, 40)) = TextView(this).apply {
        text = t; setTextSize(TypedValue.COMPLEX_UNIT_DIP, size); setTextColor(colour)
        typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT; setLineSpacing(0f, 1.15f)
    }

    private fun button(t: String, filled: Boolean, on: () -> Unit) = TextView(this).apply {
        text = t; setTextSize(TypedValue.COMPLEX_UNIT_SP, 26f); gravity = Gravity.CENTER; isFocusable = true; isClickable = true
        setTextColor(if (filled) Color.WHITE else Color.rgb(20, 24, 40)); typeface = Typeface.DEFAULT_BOLD
        setPadding(dp(36), dp(16), dp(36), dp(16)); minHeight = dp(72)
        fun look(focused: Boolean) {
            background = GradientDrawable().apply {
                cornerRadius = dp(40).toFloat()
                setColor(if (filled) Color.rgb(20, 24, 40) else Color.rgb(232, 236, 244))
                if (focused) setStroke(dp(6), Color.rgb(255, 196, 0))
            }
        }
        look(false)
        setOnFocusChangeListener { v, f -> look(f); v.animate().scaleX(if (f) 1.06f else 1f).scaleY(if (f) 1.06f else 1f).setDuration(140).start() }
        setOnClickListener { on() }
    }

    /**
     * The card is never taller than the screen (a 1080p TV shows 540 dp): when the steps and buttons are more than fit,
     * the card is cut to the screen and the steps scroll (the weighted ScrollView gives way), while the title above and
     * the Done row below keep their full height.
     */
    private class CappedColumn(c: android.content.Context, private val maxH: Int) : LinearLayout(c) {
        override fun onMeasure(w: Int, h: Int) {
            super.onMeasure(w, h)
            if (measuredHeight > maxH) super.onMeasure(w, MeasureSpec.makeMeasureSpec(maxH, MeasureSpec.EXACTLY))
        }
    }

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val m = WakeReturn.means(this)
        val plan = WakeRules.fixPlan(WakeReturn.brand(), m)
        val maxH = resources.displayMetrics.heightPixels - dp(48)
        val card = CappedColumn(this, maxH).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(44), dp(28), dp(44), dp(28))
            background = GradientDrawable().apply { setColor(Color.WHITE); cornerRadius = dp(32).toFloat() }
            clipChildren = false; clipToPadding = false
        }
        card.addView(text(plan.title, 32f, bold = true))
        // the steps and one button per step that has a screen to open on this TV (WakeReturn.means): these scroll
        val steps = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(14), dp(4), dp(14), dp(14)); clipChildren = false; clipToPadding = false }
        for (l in plan.lines) steps.addView(text(l, 24f), LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12) })
        val fixes = ArrayList<android.view.View>()
        // Android 13 and newer, installed by hand: Allow restricted settings comes before the accessibility and overlay switches
        if (m.restricted && m.sdk >= 33 && m.appInfoScreen && ((m.watchBuild && !m.watch && m.accessScreen) || (!m.play && !m.overlay && m.overlayScreen)))
            fixes.add(button("Open App info", false) { open(WakeReturn.appInfoIntent(this)) })
        if (m.watchBuild && !m.watch && m.accessScreen) {
            if (checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") == android.content.pm.PackageManager.PERMISSION_GRANTED)
                fixes.add(button("Turn on the watch now", true) { FireWatch.ensure(this); finish() })
            fixes.add(button("Open Accessibility", false) { open(WakeReturn.accessIntent()) })
        }
        if (WakeRules.powerOnPath(WakeReturn.brand()) != null && m.settingsScreen) fixes.add(button("Open Settings", false) { open(WakeReturn.settingsIntent()) })
        if (!m.overlay && m.sdk > 28 && m.overlayScreen) fixes.add(button("Open Display over other apps", false) { open(WakeReturn.overlayIntent(this)) })
        if (!m.usage && m.usageScreen) fixes.add(button("Open Usage access", false) { open(WakeReturn.usageIntent()) })
        fixes.forEach { f -> steps.addView(f, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(16) }) }
        val scroll = android.widget.ScrollView(this).apply {
            isVerticalScrollBarEnabled = true; isFillViewport = false; clipChildren = false; clipToPadding = false
            addView(steps, android.widget.FrameLayout.LayoutParams(-1, -2))
        }
        card.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        // the bottom bar: fixed, always its full height, whatever the steps need
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(dp(14), dp(14), dp(14), dp(4)); clipChildren = false; clipToPadding = false }
        val done = button("Done", true) { finish() }
        row.addView(done)
        row.addView(button("Do not show again", false) { WakeReturn.neverAgain(this); finish() }, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(16) })
        card.addView(row, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(8) })
        val frame = android.widget.FrameLayout(this).apply { setBackgroundColor(Color.rgb(196, 214, 238)); setPadding(0, dp(24), 0, dp(24)); clipChildren = false; clipToPadding = false }
        frame.addView(card, android.widget.FrameLayout.LayoutParams(dp(900), ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        setContentView(frame)
        (fixes.firstOrNull() ?: done).requestFocus()
        scroll.post { scroll.scrollTo(0, 0) }   // focus on the first button must not hide the first steps
    }
}
