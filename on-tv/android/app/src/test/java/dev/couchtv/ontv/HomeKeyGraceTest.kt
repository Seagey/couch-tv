package dev.couchtv.ontv

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * #300: on Fire OS 8 Amazon's search and Appstore share HomeActivity_vNext with its home, so the Home key
 * is what tells them apart. The key has to arrive before the activity starts, which is what this window
 * covers; a key that never arrives leaves the gate open (only WatchService.onKeyEvent turns it on).
 */
class HomeKeyGraceTest {
    @Test fun aHomeKeyCountsForTwoSeconds() {
        assertTrue(FireHomeWindow.homeKeyRecent(homeKeyAt = 10_000, now = 10_000, graceMs = 2_000))
        assertTrue(FireHomeWindow.homeKeyRecent(homeKeyAt = 10_000, now = 12_000, graceMs = 2_000))
        assertFalse(FireHomeWindow.homeKeyRecent(homeKeyAt = 10_000, now = 12_001, graceMs = 2_000))
    }

    @Test fun noKeyEverSeenIsNoGrace() {
        assertFalse(FireHomeWindow.homeKeyRecent(homeKeyAt = 0, now = 5_000, graceMs = 2_000))
    }

    @Test fun aClockThatWentBackwardsIsNotAHomePress() {
        // Fire OS corrects its clock a few seconds after power on; this uses elapsedRealtime, and a key
        // stamped later than now is still not a press within the grace
        assertFalse(FireHomeWindow.homeKeyRecent(homeKeyAt = 10_000, now = 9_000, graceMs = 2_000))
    }

    @Test fun aSentHomePressDoesNotTurnTheGateOn() {
        var t = 1_000L
        val keys = FireHomeWindow.HomeKey({ t }, graceMs = 2_000)
        keys.sent()
        assertTrue("the press couch-tv sent is still recent", keys.recent())
        assertFalse("but it must not turn the gate on", keys.gateOn())
        t += 3_000
        assertFalse(keys.recent())
        assertFalse("a while later too", keys.gateOn())
    }

    @Test fun aKeyTheWatchCaughtTurnsTheGateOn() {
        var t = 5_000L
        val keys = FireHomeWindow.HomeKey({ t }, graceMs = 2_000)
        assertFalse("no key yet: the gate is off", keys.gateOn())
        assertTrue("the first caught key is the one to log", keys.caught())
        assertTrue(keys.gateOn())
        assertTrue(keys.recent())
        t += 5_000
        assertFalse(keys.recent())
        assertTrue("the gate stays on past the grace", keys.gateOn())
        assertFalse("later keys are not logged again", keys.caught())
    }
}
