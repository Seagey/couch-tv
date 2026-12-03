package dev.couchtv.ontv

import android.app.Activity
import android.os.Bundle
import android.widget.LinearLayout

/**
 * The "Fix it" card (AUTOSTART-1204 fix 3): Couch TV did not open when the TV was switched on. The steps for this
 * TV's brand, one per line, big enough for the couch, with Done and Do not show again. Shown by WakeReturn.
 */
class FixItActivity : Activity() {
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val look = SetupLook(this)
        val plan = WakeRules.fixPlan(WakeReturn.brand(this), WakeReturn.means(this))
        val card = look.card(width = 900)
        card.addView(look.heading(plan.title, 34f))
        for (l in plan.lines) card.addView(look.line(l, 24f), LinearLayout.LayoutParams(-1, -2).apply { topMargin = look.px(12) })
        val done = look.pill("Done", SetupLook.Kind.INK, on = { finish() })
        val never = look.pill("Do not show again", SetupLook.Kind.GHOST, on = { WakeReturn.neverAgain(this); finish() })
        card.addView(look.actions(done, never), LinearLayout.LayoutParams(-2, -2).apply { topMargin = look.px(24) })
        setContentView(look.screen(card, null))
        done.requestFocus()
    }
}
