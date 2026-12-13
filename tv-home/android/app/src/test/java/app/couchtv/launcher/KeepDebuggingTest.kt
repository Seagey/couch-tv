package app.couchtv.launcher

import app.couchtv.launcher.KeepDebugging.Rules
import app.couchtv.launcher.KeepDebugging.Rules.State
import org.junit.Assert.*
import org.junit.Test

/** Keep debugging on: what is written back, and the back off for Wireless debugging. */
class KeepDebuggingTest {
    private val t = 1_000_000_000L

    @Test fun bothOnWritesNothing() {
        val d = Rules.decide(true, true, State(0, 0), t)
        assertFalse(d.usb); assertFalse(d.wifi)
    }

    @Test fun usbOffIsWrittenBackEveryTime() {
        assertTrue(Rules.decide(false, true, State(0, 0), t).usb)
        assertTrue(Rules.decide(false, null, State(0, 0), t).usb)
        assertTrue(Rules.decide(false, false, State(t - 1000, 5), t).usb)   // even while Wireless debugging waits
    }

    @Test fun belowAndroid11WirelessIsLeftAlone() {
        val d = Rules.decide(true, null, State(0, 0), t)
        assertFalse(d.wifi)
    }

    @Test fun wirelessOffIsWrittenBackTheFirstTime() {
        val d = Rules.decide(true, false, State(0, 0), t)
        assertTrue(d.wifi)
        assertEquals(State(t, 0), d.next)
    }

    @Test fun offAgainAfterOurWriteBacksOff() {
        // written at t, off again a minute later: one refusal, written again (1 minute gap)
        val d1 = Rules.decide(true, false, State(t, 0), t + 60_000)
        assertTrue(d1.wifi); assertEquals(1, d1.next.refused)
        // off again: second refusal waits 2 minutes from the last write
        val d2 = Rules.decide(true, false, d1.next, d1.next.last + 60_000)
        assertFalse(d2.wifi)
        val d3 = Rules.decide(true, false, d1.next, d1.next.last + 120_000)
        assertTrue(d3.wifi); assertEquals(2, d3.next.refused)
    }

    @Test fun gapDoublesAndStopsAtSixHours() {
        assertEquals(60_000L, Rules.gap(0))
        assertEquals(120_000L, Rules.gap(1))
        assertEquals(240_000L, Rules.gap(2))
        assertEquals(Rules.MAX_GAP_MS, Rules.gap(30))
        assertEquals(Rules.MAX_GAP_MS, Rules.gap(9))
    }

    @Test fun stayingOnForgetsRefusals() {
        val d = Rules.decide(true, true, State(t, 7), t + 10)
        assertEquals(0, d.next.refused); assertFalse(d.wifi)
    }

    @Test fun port5555IsReopenedOnlyWhereItWasOpenBefore() {
        assertFalse(Rules.reopen5555(false, 9, 0, t))            // never seen open: this TV does not open it, leave it
        assertFalse(Rules.reopen5555(true, 1, 0, t))             // one closed check is not enough
        assertTrue(Rules.reopen5555(true, 2, 0, t))
        assertFalse(Rules.reopen5555(true, 5, t - 60_000, t))    // toggled a minute ago: wait
        assertTrue(Rules.reopen5555(true, 5, t - Rules.REOPEN_GAP_MS, t))
        assertFalse(Rules.reopen5555(true, 5, t - Rules.REOPEN_GAP_MS, t, Rules.MAX_TRIES))   // gave up until seen open again
    }

    @Test fun wirelessIsOnlyKeptWhereItWasOnAndPlain5555IsClosed() {
        assertNull(Rules.wifiToKeep(null, true, false))      // below Android 11
        assertEquals(true, Rules.wifiToKeep(true, false, true))
        assertNull(Rules.wifiToKeep(false, false, false))    // never switched on here: no popup on screen
        assertNull(Rules.wifiToKeep(false, true, true))      // 5555 works: not needed
        assertEquals(false, Rules.wifiToKeep(false, true, false))
    }

    @Test fun aClockGoingBackwardsDoesNotStopIt() {
        assertTrue(Rules.decide(true, false, State(t, 9), t - 5_000).wifi)
    }
}
