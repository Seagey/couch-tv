package dev.couchtv.ontv

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.LinearLayout

/**
 * The "Fix it" card (AUTOSTART-1204 fix 3): Couch TV does not yet open every time the TV is switched on. The steps for this
 * TV's brand, one per line, big enough for the couch, with Done and Do not show again. Shown by WakeReturn.
 * A step is listed only where this TV has its Settings screen (WakeReturn.means), and each has a button that opens
 * that screen. Never asks for anything the Play build lacks (WakeRules.fixPlan).
 */
class FixItActivity : Activity() {
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val look = SetupLook(this)
        val m = WakeReturn.means(this)
        val plan = WakeRules.fixPlan(WakeReturn.brand(this), m)
        val card = look.card(width = 900, padV = 30, capToScreen = true)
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
        if (WakeRules.powerOnPath(WakeReturn.brand(this)) != null && m.settingsScreen) fixes.add(look.pill("Open Settings", SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.settingsIntent()) }))
        if (!m.play && !m.overlay && m.sdk > 28 && m.overlayScreen) fixes.add(look.pill("Open Display over other apps", SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.overlayIntent(this)) }))
        if (!m.play && !m.usage && m.usageScreen) fixes.add(look.pill("Open Usage access", SetupLook.Kind.GHOST, couch = true, on = { open(WakeReturn.usageIntent()) }))
        // one per row: 24 sp words such as "Open Display over other apps" need the card's full width
        fixes.forEach { f -> steps.addView(look.actions(f), LinearLayout.LayoutParams(-2, -2).apply { topMargin = look.px(8) }) }

        val scroll = android.widget.ScrollView(this).apply {
            isVerticalScrollBarEnabled = true; clipChildren = false; clipToPadding = false
            addView(steps, android.widget.FrameLayout.LayoutParams(-1, -2))
        }
        card.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))

        val done = look.pill("Done", SetupLook.Kind.INK, couch = true, on = { finish() })
        val never = look.pill("Do not show again", SetupLook.Kind.GHOST, couch = true, on = { WakeReturn.neverAgain(this); finish() })
        card.addView(look.actions(done, never), LinearLayout.LayoutParams(-2, -2).apply { topMargin = look.px(12) })   // the bottom bar: fixed, always its full height
        setContentView(look.screen(card, null))
        // the first button on the card gets focus (the first fix, else Done)
        (fixes.firstOrNull() ?: done).requestFocus()
        scroll.post { scroll.scrollTo(0, 0) }   // focus on the first button must not hide the first steps
    }

    private fun open(i: Intent) { runCatching { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } }
}
