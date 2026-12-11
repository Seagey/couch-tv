package dev.couchtv.ontv

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * #264: several quick Home presses around wake left Amazon's home in front for good. The screen that
 * counts as in front has to survive a hint window between two presses, and never survive an app.
 */
class QuickHomeTest {
    @Test fun aSecondQuickHomePressStillCounts() {
        // Amazon's home came forward, then a CEC hint window, not an app: it is still the one in front
        assertTrue(FireHomeWindow.amazonHomeInFrontNow(amazonHomeNow = true, ownWindow = false, otherApp = false, sinceSeenMs = 0))
        assertTrue(FireHomeWindow.amazonHomeInFrontNow(false, ownWindow = false, otherApp = false, sinceSeenMs = 1_500))
    }

    @Test fun neverHeldOnceCouchTvOrAnAppIsInFront() {
        // couch-tv's own window event: in front, whatever HomeActivity.isInFront() still says
        assertFalse(FireHomeWindow.amazonHomeInFrontNow(true, ownWindow = true, otherApp = false, sinceSeenMs = 0))
        // somebody opened an app: the look after the jump must leave them in it
        assertFalse(FireHomeWindow.amazonHomeInFrontNow(true, ownWindow = false, otherApp = true, sinceSeenMs = 0))
    }

    @Test fun notHeldLongerThanTheLooksAfterAJump() {
        assertTrue(FireHomeWindow.amazonHomeInFrontNow(false, ownWindow = false, otherApp = false, sinceSeenMs = FireHomeWindow.AMAZON_HOME_HOLD_MS))
        assertFalse(FireHomeWindow.amazonHomeInFrontNow(false, ownWindow = false, otherApp = false, sinceSeenMs = FireHomeWindow.AMAZON_HOME_HOLD_MS + 1))
    }

    @Test fun noHomeEverSeenIsNoHomeInFront() {
        // elapsedRealtime since a restart, nothing seen yet: amazonHomeAt 0 must not count as a Home
        assertFalse(FireHomeWindow.amazonHomeInFrontNow(false, ownWindow = false, otherApp = false, sinceSeenMs = 1_000_000))
    }
}
