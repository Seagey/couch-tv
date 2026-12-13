package app.couchtv.launcher

import app.couchtv.launcher.WakeEvent.*
import app.couchtv.launcher.WakePhase.*
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeMaskTest {
    private val home = "app.couchtv.launcher"

    @Test fun screenOffArmsAndIgnoresRevealRequests() {
        assertEquals(ARMED, decideWakeMask(IDLE, SCREEN_OFF))
        assertEquals(ARMED, decideWakeMask(ARMED, CHECK, sinceWake = 6_000, ready = true))
        assertEquals(ARMED, decideWakeMask(ARMED, DOORBELL))
    }

    @Test fun drawnHomeRevealsAtSettle() {
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 1_499, ready = true))
        assertEquals(FADING, decideWakeMask(AWAKE, CHECK, sinceWake = 1_500, ready = true))
    }

    @Test fun homeStillWaitingCanRevealAfterSettle() {
        assertFalse(isOtherWakeApp(home, home))
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 1_500))
        assertEquals(FADING, decideWakeMask(AWAKE, CHECK, sinceWake = 2_100, ready = true))
    }

    @Test fun liveTvQualifiesOnceSettled() {
        val liveTv = isOtherWakeApp("com.tcl.tv", home)
        assertTrue(liveTv)
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 1_499, ready = liveTv))
        assertEquals(FADING, decideWakeMask(AWAKE, CHECK, sinceWake = 1_500, ready = liveTv))
    }

    @Test fun launcherAndSystemUiDoNotQualifyAndTimeoutClearsMask() {
        val launcher = isOtherWakeApp(FireWatch.GOOGLE_TV_HOME, home)
        assertFalse(launcher)
        assertFalse(isOtherWakeApp("com.android.systemui", home))
        assertFalse(isOtherWakeApp(null, home))
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 5_999, ready = launcher))
        assertEquals(IDLE, decideWakeMask(AWAKE, CHECK, sinceWake = 6_000, ready = launcher))
        assertEquals(IDLE, decideWakeMask(FADING, CHECK, sinceWake = 6_000))
    }

    @Test fun doorbellRevealsImmediatelyWhenAwake() {
        assertEquals(IDLE, decideWakeMask(AWAKE, DOORBELL))
        assertEquals(IDLE, decideWakeMask(FADING, DOORBELL))
    }

    @Test fun secondWakeEventDoesNotStartAnotherWakeOrInterruptFade() {
        val wake = decideWakeMask(ARMED, SCREEN_ON)
        assertEquals(AWAKE, wake)
        assertEquals(wake, decideWakeMask(wake, SCREEN_ON))
        assertEquals(FADING, decideWakeMask(FADING, SCREEN_ON))
        assertEquals(IDLE, decideWakeMask(IDLE, SCREEN_ON))
    }

    @Test fun screenOffDuringFadeRearmsAndIgnoresTheOldFadeEnd() {
        assertEquals(IDLE, decideWakeMask(FADING, FADE_ENDED))
        val off = decideWakeMask(FADING, SCREEN_OFF)
        assertEquals(ARMED, off)
        assertEquals(ARMED, decideWakeMask(off, FADE_ENDED))
        assertEquals(AWAKE, decideWakeMask(off, SCREEN_ON))
    }

    // #370, a TCL C805 after a night in standby (times in ms after the wake at 10:04:03.36):
    // couch-tv came forward at 3_160 and drew by 3_630, the Google TV home came back at 3_790,
    // and couch-tv came back for good at 5_640.
    @Test fun maskWaitsForCouchTvToStayInFront() {
        // drawn, past the settle, but in front for only 470 ms: still covered
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 3_630, ready = true, frontFor = 470))
        // the Google home came forward again: not ready, so still covered whatever the time
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 4_790, ready = false, frontFor = 1_000))
        // couch-tv back at 5_640: under the stable time when the 6 s cap arrives, which lifts the mask over it
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 5_900, ready = true, frontFor = 260))
        assertEquals(IDLE, decideWakeMask(AWAKE, CHECK, sinceWake = 6_000, ready = true, frontFor = 360))
    }

    @Test fun couchTvThatStaysInFrontRevealsAfterStableTime() {
        assertEquals(AWAKE, decideWakeMask(AWAKE, CHECK, sinceWake = 2_000, ready = true, frontFor = WAKE_STABLE_MS - 1))
        assertEquals(FADING, decideWakeMask(AWAKE, CHECK, sinceWake = 2_000, ready = true, frontFor = WAKE_STABLE_MS))
        // in front from the wake: the settle time is the later of the two
        assertEquals(FADING, decideWakeMask(AWAKE, CHECK, sinceWake = 1_500, ready = true, frontFor = 1_500))
    }

    @Test
    fun armsOnlyOverCouchTvOrGoogleTvHome() {
        val home = "app.couchtv.launcher"
        assertTrue(shouldArmWakeMask(home, home))
        assertTrue(shouldArmWakeMask(FireWatch.GOOGLE_TV_HOME, home))
        assertFalse(shouldArmWakeMask("com.tcl.tv", home))
        assertFalse(shouldArmWakeMask("com.google.android.youtube.tv", home))
        assertFalse(shouldArmWakeMask(null, home))
    }
}
