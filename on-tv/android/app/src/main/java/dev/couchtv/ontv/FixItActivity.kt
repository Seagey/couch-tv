package dev.couchtv.ontv

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.view.View
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.TypedValue
import android.widget.TextView
import android.widget.LinearLayout

/**
 * The "Fix it" card (AUTOSTART-1204 fix 3): Couch TV does not yet open every time the TV is switched on. The steps for this
 * TV's brand, one per line, big enough for the couch, with Done and Do not show again. Shown by WakeReturn.
 * A step is listed only where this TV has its Settings screen (WakeReturn.means), and each has a button that opens
 * that screen. Never asks for anything the Play build lacks (WakeRules.fixPlan).
 */
class FixItActivity : Activity() {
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
        val look = SetupLook(this)
        val m = WakeReturn.means(this)
        val plan = WakeRules.fixPlan(WakeReturn.brand(this), m)
        val card = look.card(width = 900, padV = 30, capToScreen = true)
        card.clipChildren = true   // what stops the scrolling steps drawing over the Done row
        card.addView(look.heading(plan.title, 34f))
        // the steps and their buttons scroll (the D-pad moves focus down them); the title above and Done below stay put
        val steps = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(look.px(12), look.px(4), look.px(12), look.px(12)); clipChildren = false; clipToPadding = false }
        for (l in plan.lines) steps.addView(look.line(l, 24f), LinearLayout.LayoutParams(-1, -2).apply { topMargin = look.px(12) })

        // one button per step that has a screen to open on this TV
        val fixes = ArrayList<View>()
        // Android 13 and newer, installed by hand: Allow restricted settings comes before the accessibility and overlay switches
        if (m.restricted && m.sdk >= 33 && m.appInfoScreen && ((m.watchBuild && !m.watch && m.accessScreen) || (!m.play && !m.overlay && m.overlayScreen)))
            fixes.add(look.pill("Open App info", SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.appInfoIntent(this)) }))
        if (m.watchBuild && !m.watch && m.accessScreen) {
            if (checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                fixes.add(look.pill("Turn on the watch now", SetupLook.Kind.INK, couch = true, on = { SelfRepair.clearDeclined(this); FireHome.selfEnableWatchNow(); finish() }))
            }
            fixes.add(look.pill("Open Accessibility", SetupLook.Kind.GHOST, couch = true, on = { DisclosureActivity.openAccessibility(this) }))
        }
        if (WakeRules.powerOnPath(WakeReturn.brand(this), m.googleTv) != null && m.settingsScreen) fixes.add(look.pill(WakeRules.OPEN_SETTINGS, SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.settingsIntent()) }))
        if (!m.play && !m.overlay && m.sdk > 28 && m.overlayScreen) fixes.add(look.pill("Open Display over other apps", SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.overlayIntent(this)) }))
        if (!m.play && !m.usage && m.usageScreen) fixes.add(look.pill("Open Usage access", SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.usageIntent()) }))
        // one per row: 24 sp words such as "Open Display over other apps" need the card's full width
        fixes.forEach { f -> steps.addView(look.actions(f), LinearLayout.LayoutParams(-2, -2).apply { topMargin = look.px(8) }) }

        val scroll = RingScroll(this, look.px(14)).apply {
            isVerticalScrollBarEnabled = true; isScrollbarFadingEnabled = false
            setPadding(0, look.px(14), 0, look.px(14)); clipToPadding = false   // a focused button scrolls to 14 dp inside the edge, so its ring is whole
            addView(steps, android.widget.FrameLayout.LayoutParams(-1, -2))
        }
        card.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))

        val done = look.pill("Done", SetupLook.Kind.INK, couch = true, on = { finish() })
        val never = look.pill("Do not show again", SetupLook.Kind.GHOST, couch = true, on = { WakeReturn.neverAgain(this); finish() })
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
            val lineV = look.line(WakeRules.FIX_LINE, 24f)
            val status = look.line("", 24f).apply { visibility = View.GONE }
            val fix = look.pill(WakeRules.FIX_BUTTON, SetupLook.Kind.INK, couch = true)
            fix.setTextSize(TypedValue.COMPLEX_UNIT_SP, 30f)
            val show = look.pill(WakeRules.SHOW_STEPS, SetupLook.Kind.GHOST, couch = true)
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
            block.addView(lineV, LinearLayout.LayoutParams(-1, -2).apply { topMargin = look.px(12) })
            block.addView(status, LinearLayout.LayoutParams(-1, -2).apply { topMargin = look.px(12) })
            block.addView(look.actions(fix, show).apply { setPadding(look.px(12), look.px(4), look.px(12), look.px(12)) },
                LinearLayout.LayoutParams(-2, -2).apply { leftMargin = -look.px(12); topMargin = 0 })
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
        // room round the bar so the card's clipping (which keeps the steps off it) never cuts a focus ring; the margins keep it lined up
        val bar = look.actions(done, never).apply { setPadding(look.px(12), look.px(12), look.px(12), look.px(12)) }
        // The steps that need no computer come with a way to get one: a QR for Couch TV Setup (mockup 6). Gone when the computer is found.
        if (!helper) SetupScreens(look).getSetupSide()?.let { q ->
            bar.addView(android.view.View(this), LinearLayout.LayoutParams(look.px(28), 1))
            bar.addView(q); getSetup = q
        }
        card.addView(bar, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = -look.px(12); topMargin = 0; bottomMargin = -look.px(8) })   // the bottom bar: fixed, always its full height
        setContentView(look.screen(card, null))
        // the first button on the card gets focus (the first fix, else Done)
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

    private fun open(i: Intent) { runCatching { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } }
}
