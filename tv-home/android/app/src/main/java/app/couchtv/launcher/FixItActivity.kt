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

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val plan = WakeRules.fixPlan(WakeReturn.brand(), WakeReturn.means(this))
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(44), dp(36), dp(44), dp(36))
            background = GradientDrawable().apply { setColor(Color.WHITE); cornerRadius = dp(32).toFloat() }
        }
        card.addView(text(plan.title, 32f, bold = true))
        for (l in plan.lines) card.addView(text(l, 24f), LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12) })
        // one button per step that has a screen to open on this TV (WakeReturn.means)
        val m = WakeReturn.means(this)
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
        fixes.chunked(1).forEach { r ->
            val fr = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            r.forEachIndexed { i, v -> fr.addView(v, LinearLayout.LayoutParams(-2, -2).apply { if (i > 0) leftMargin = dp(16) }) }
            card.addView(fr, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(16) })
        }
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val done = button("Done", true) { finish() }
        row.addView(done)
        row.addView(button("Do not show again", false) { WakeReturn.neverAgain(this); finish() }, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(16) })
        card.addView(row, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(24) })
        val frame = android.widget.FrameLayout(this).apply { setBackgroundColor(Color.rgb(196, 214, 238)) }
        frame.addView(card, android.widget.FrameLayout.LayoutParams(dp(900), ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        setContentView(frame)
        (fixes.firstOrNull() ?: done).requestFocus()
    }
}
