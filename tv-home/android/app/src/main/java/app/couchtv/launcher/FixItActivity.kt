package app.couchtv.launcher

import android.app.Activity
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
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

    /** "Get Couch TV Setup" with its QR on white: the code on the left, the two lines beside it. Null if the code cannot be drawn. */
    private fun getSetupSide(): View? {
        val m = runCatching { Qr.matrix(WakeRules.GET_SETUP_URL) }.getOrNull() ?: return null
        val q = 4; val n = m.size + q * 2; val scale = 8
        val bmp = android.graphics.Bitmap.createBitmap(n * scale, n * scale, android.graphics.Bitmap.Config.RGB_565)
        bmp.eraseColor(Color.WHITE)
        val px = IntArray(scale * scale) { Color.BLACK }
        for (y in m.indices) for (x in m.indices) if (m[y][x]) bmp.setPixels(px, 0, scale, (x + q) * scale, (y + q) * scale, scale, scale)
        val box = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = GradientDrawable().apply { setColor(Color.WHITE); cornerRadius = dp(14).toFloat(); setStroke(dp(2), Color.rgb(20, 24, 40)) }
            setPadding(dp(6), dp(6), dp(6), dp(6))
            addView(android.widget.ImageView(this@FixItActivity).apply { setImageBitmap(bmp); scaleType = android.widget.ImageView.ScaleType.FIT_CENTER }, LinearLayout.LayoutParams(dp(84), dp(84)))
        }
        val words = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_VERTICAL }
        words.addView(text(WakeRules.GET_SETUP_TITLE, 20f, bold = true))
        words.addView(text(WakeRules.GET_SETUP_LINE, 16f, colour = Color.rgb(68, 66, 76)), LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(4) })
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; tag = "get-setup"
            addView(box); addView(words, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(14) })
        }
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

    // The bottom bar is outside the scrolling steps, and what is scrolled out of view (steps, or buttons in the steps) is out of reach
    // of the remote's geometric Up and Down. So from the bottom bar: Up goes to the last button in the steps (the list scrolls to show
    // it), or scrolls the steps up when there is no button; Down scrolls the steps down. Down from the last step button scrolls on,
    // then comes back to Done. Between the step buttons, Up and Down are the list's own.
    private var getSetup: View? = null     // the Get Couch TV Setup QR beside Done: only while no computer is looking after this TV
    private var stepButtons: List<View> = emptyList()
    private var bottomButtons: List<View> = emptyList()
    private var stepScroll: android.widget.ScrollView? = null
    private val ui = Handler(Looper.getMainLooper())
    private var asking = false
    override fun onDestroy() { ui.removeCallbacksAndMessages(null); super.onDestroy() }
    private fun scrollSteps(dir: Int): Boolean {
        val sv = stepScroll ?: return false
        if (!sv.canScrollVertically(dir)) return false
        sv.smoothScrollBy(0, dir * sv.height * 2 / 3); return true
    }
    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        if (e.action == KeyEvent.ACTION_DOWN) {
            val f = currentFocus
            val up = e.keyCode == KeyEvent.KEYCODE_DPAD_UP; val down = e.keyCode == KeyEvent.KEYCODE_DPAD_DOWN
            if (f != null && f in bottomButtons && stepScroll?.visibility == View.VISIBLE) {
                // when nothing scrolls, fall through: Up from Done then reaches the buttons above the steps (Fix it for me)
                if (up) { if (stepButtons.isNotEmpty()) { stepButtons.last().requestFocus(); return true } else if (scrollSteps(-1)) return true }
                if (down && scrollSteps(1)) return true
            }
            if (down && f != null && stepButtons.isNotEmpty() && f === stepButtons.last()) {
                if (!scrollSteps(1)) bottomButtons.first().requestFocus()
                return true
            }
        }
        return super.dispatchKeyEvent(e)
    }

    /** A ScrollView that scrolls a focused button in with [pad] to spare, so its focus ring (outside the button's own bounds) is never cut by the edge. */
    private class RingScroll(c: android.content.Context, private val pad: Int) : android.widget.ScrollView(c) {
        override fun computeScrollDeltaToGetChildRectOnScreen(rect: android.graphics.Rect): Int {
            rect.inset(-pad, -pad)
            return super.computeScrollDeltaToGetChildRectOnScreen(rect)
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
            // clipChildren stays on: it is what stops the scrolling steps drawing over the Done row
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
                fixes.add(button("Turn on the watch now", true) { FireWatch.clearDeclined(this); FireWatch.ensure(this); finish() })
            fixes.add(button("Open Accessibility", false) { open(WakeReturn.accessIntent()) })
        }
        if (WakeRules.powerOnPath(WakeReturn.brand(), m.googleTv) != null && m.settingsScreen) fixes.add(button(WakeRules.OPEN_SETTINGS, false) { open(WakeReturn.settingsIntent()) })
        if (!m.overlay && m.sdk > 28 && m.overlayScreen) fixes.add(button("Open Display over other apps", false) { open(WakeReturn.overlayIntent(this)) })
        if (!m.usage && m.usageScreen) fixes.add(button("Open Usage access", false) { open(WakeReturn.usageIntent()) })
        fixes.forEach { f -> steps.addView(f, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(16) }) }
        val scroll = RingScroll(this, dp(14)).apply {
            isVerticalScrollBarEnabled = true; isScrollbarFadingEnabled = false; isFillViewport = false
            setPadding(0, dp(14), 0, dp(14)); clipToPadding = false   // a focused button scrolls to 14 dp inside the edge, so its ring is whole
            addView(steps, android.widget.FrameLayout.LayoutParams(-1, -2))
        }
        card.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        // the bottom bar: fixed, always its full height, whatever the steps need
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(dp(14), dp(14), dp(14), dp(4)); clipChildren = false; clipToPadding = false }
        val done = button("Done", true) { finish() }
        row.addView(done)
        val never = button("Do not show again", false) { WakeReturn.neverAgain(this); finish() }
        row.addView(never, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(16) })
        // The steps that need no computer come with a way to get one: a QR for Couch TV Setup (mockup 6). Gone when the computer is found.
        if (!WakeReturn.canOfferFix(this)) getSetupSide()?.let { q -> row.addView(q, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(28) }); getSetup = q }
        // A computer is looking after this TV (Couch TV Setup's Helper, heartbeat under two minutes old): the big first button asks it to
        // fix this, the steps wait behind "Show me the steps". No fresh heartbeat (or any rule against it): the card is as it was.
        val helper = WakeReturn.canOfferFix(this)
        stepButtons = if (helper) emptyList() else fixes; bottomButtons = listOf(done, never); stepScroll = scroll
        var fixBtn: View? = null
        // The block with the big button. At first, when the computer is already there; or later, when a card that opened before the
        // computer's heartbeat was written finds it (a TV just out of standby): then the steps stay as they are.
        fun addHelper(initial: Boolean) {
            getSetup?.visibility = View.GONE
            if (initial) scroll.visibility = View.GONE
            val lineV = text(WakeRules.FIX_LINE, 24f)
            val status = text("", 24f).apply { visibility = View.GONE }
            val fix = button(WakeRules.FIX_BUTTON, true) {}
            fix.setTextSize(TypedValue.COMPLEX_UNIT_SP, 30f)
            val show = button(WakeRules.SHOW_STEPS, false) {}
            fixBtn = fix
            if (!initial) show.visibility = View.GONE
            fun reveal() {
                if (scroll.visibility == View.VISIBLE) return
                scroll.visibility = View.VISIBLE; stepButtons = fixes; show.visibility = View.GONE
                lineV.visibility = View.GONE          // the steps get the room on a 1080p screen
            }
            fun say(t: String) { status.text = t; status.visibility = View.VISIBLE }
            show.setOnClickListener { reveal(); (fixes.firstOrNull() ?: done).requestFocus() }
            var openMode = false     // after "Nearly fixed": the same button opens the TV's Settings for the one step left
            fix.setOnClickListener {
                if (asking) return@setOnClickListener
                if (openMode) { open(WakeReturn.settingsIntent()); return@setOnClickListener }
                val id = WakeReturn.requestFix(this)
                if (id == null) { say(WakeRules.FIX_SILENT); reveal(); return@setOnClickListener }
                asking = true; say(WakeRules.FIX_WORKING)
                val t0 = SystemClock.elapsedRealtime()
                ui.post(object : Runnable {
                    override fun run() {
                        val a = WakeReturn.fixAnswer(this@FixItActivity, id)
                        val late = SystemClock.elapsedRealtime() - t0 > WakeRules.FIX_WAIT_MS
                        if (a == null && !late) { ui.postDelayed(this, 1000); return }
                        asking = false
                        if (a == null) WakeReturn.withdrawFix(this@FixItActivity)
                        say(WakeRules.fixWords(a, m.googleTv))
                        if (a == WakeRules.FixCode.OK) { fix.visibility = View.GONE; show.visibility = View.GONE; done.requestFocus() }
                        else if (a == WakeRules.FixCode.POWER || a == WakeRules.FixCode.CHECK) {
                            show.visibility = View.GONE
                            if (m.settingsScreen) { openMode = true; (fix as TextView).text = WakeRules.OPEN_SETTINGS; fix.requestFocus() }
                            else { fix.visibility = View.GONE; done.requestFocus() }
                        } else { reveal(); fix.requestFocus() }
                    }
                })
            }
            val block = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; clipChildren = false; clipToPadding = false }
            block.addView(lineV, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12) })
            block.addView(status, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12) })
            val brow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(dp(14), dp(14), dp(14), dp(4)); clipChildren = false; clipToPadding = false }
            brow.addView(fix)
            brow.addView(show, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(16) })
            block.addView(brow)
            card.addView(block, 1)
            // added late, while focus is on Done (or nowhere): the big button takes it
            if (!initial) card.post { if (currentFocus == null || currentFocus in bottomButtons) fix.requestFocus() }
        }
        if (helper) addHelper(true) else {
            val t0 = SystemClock.elapsedRealtime()
            ui.postDelayed(object : Runnable {
                override fun run() {
                    if (WakeReturn.canOfferFix(this@FixItActivity)) addHelper(false)
                    else if (SystemClock.elapsedRealtime() - t0 < WakeRules.HELPER_LOOK_FOR_MS) ui.postDelayed(this, WakeRules.HELPER_LOOK_EVERY_MS)
                }
            }, WakeRules.HELPER_LOOK_EVERY_MS)
        }
        card.addView(row, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(8) })
        val frame = android.widget.FrameLayout(this).apply { setBackgroundColor(Color.rgb(196, 214, 238)); setPadding(0, dp(24), 0, dp(24)); clipChildren = false; clipToPadding = false }
        frame.addView(card, android.widget.FrameLayout.LayoutParams(dp(900), ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        setContentView(frame)
        // Focus: the first fix button when it is on screen at the top of the steps; otherwise Done (it is always on screen), and
        // Up reaches the buttons by scrolling. The steps always start at the top, so the first lines are never hidden.
        if (helper) { card.post { fixBtn?.requestFocus() }; return }
        scroll.post {
            scroll.scrollTo(0, 0)
            val f = fixes.firstOrNull()
            val r = android.graphics.Rect()
            val fits = f != null && run { f.getDrawingRect(r); steps.offsetDescendantRectToMyCoords(f, r); r.bottom <= scroll.height }
            (if (fits) f!! else done).requestFocus()
            scroll.scrollTo(0, 0)
        }
    }
}
