package dev.couchtv.ontv

import org.junit.Assert.*
import org.junit.Test

class FireHomeWindowTest {
    private val amazon = "com.amazon.tv.launcher"

    @Test fun actualHomeStillReturnsToCouchTv() {
        assertTrue(FireHomeWindow.isHome(amazon, "$amazon.ui.HomeActivity_vNext"))
        assertTrue(FireHomeWindow.isHome(amazon, "$amazon.ui.HomeActivity"))
        assertTrue(FireHomeWindow.isHome(amazon, "$amazon.FutureHome", setOf("$amazon.FutureHome")))
    }

    // #332: LauncherX restarted itself just after the jump and stayed in front
    @Test fun jumpsAgainOnlyWhileAnotherHomeIsInFront() {
        assertTrue(FireHomeWindow.homeStillInFront(amazonHome = false, otherHome = true, ownHomeShown = false))
        assertTrue(FireHomeWindow.homeStillInFront(amazonHome = true, otherHome = false, ownHomeShown = false))
        assertFalse(FireHomeWindow.homeStillInFront(amazonHome = false, otherHome = true, ownHomeShown = true))
        assertFalse(FireHomeWindow.homeStillInFront(amazonHome = false, otherHome = false, ownHomeShown = false))
    }

    @Test fun searchSettingsAndWindowWidgetsStayOpen() {
        for (cls in listOf("$amazon.ui.SearchActivity", "$amazon.deeplink.activity.SearchResultsDeepLinkActivityDI",
            "$amazon.deeplink.activity.TextSearchDeepLinkActivityDI",
            "$amazon.ui.MainSettingsActivity", "android.widget.FrameLayout", null)) {
            assertFalse(FireHomeWindow.isHome(amazon, cls))
        }
        assertFalse(FireHomeWindow.isHome("com.amazon.venezia", "$amazon.ui.HomeActivity_vNext"))
        assertFalse(FireHomeWindow.isHome(null, null))
    }

    private val me = "dev.couchtv.ontv/dev.couchtv.ontv.WatchService"
    private val other = "com.example.reader/.Reader"

    @Test fun thePlainApkNeverWritesTheWatchItDoesNotHave() {
        // Fable review of 0.13.3: the plain build wrote its absent service into the settings
        assertNull(FireHomeWindow.watchServices("", me, declared = false))
        assertNull(FireHomeWindow.watchServices(null, me, declared = false))
        assertNull(FireHomeWindow.watchServices(other, me, declared = false))
        // and takes out the stale entry an earlier plain build left, keeping everyone else's
        assertEquals(other, FireHomeWindow.watchServices("$other:$me", me, declared = false))
        assertEquals("", FireHomeWindow.watchServices(me, me, declared = false))
    }

    @Test fun theWatchApkAddsItselfOnce() {
        assertEquals(me, FireHomeWindow.watchServices("", me, declared = true))
        assertEquals("$other:$me", FireHomeWindow.watchServices(other, me, declared = true))
        assertNull(FireHomeWindow.watchServices("$other:$me", me, declared = true))
    }

    @Test fun aWatchConnectedAtPowerOnPutsTheHomeInFront() {
        // Fire TV Stick 4K Max powered from the TV's USB port: the watch connected about 15 s after power
        // on, Amazon's home already up and its window event missed
        assertTrue(FireHomeWindow.justRestarted(15_000))
        assertTrue(FireHomeWindow.justRestarted(FireHomeWindow.BOOT_WINDOW_MS - 1))
    }

    @Test fun aWatchConnectedLaterLeavesTheScreenAlone() {
        // switched on in Settings, or bound again long after a restart: whatever is on screen stays
        assertFalse(FireHomeWindow.justRestarted(FireHomeWindow.BOOT_WINDOW_MS))
        assertFalse(FireHomeWindow.justRestarted(3 * 60 * 60_000L))
        assertFalse(FireHomeWindow.justRestarted(-1))
    }

    // the self repair never fights the person (row 4 of the 4 Dec review)
    @Test fun neverSwitchedOnBeforeIsSwitchedOnWhileHomeIsOn() {
        assertTrue(FireHomeWindow.watchChoice(listed = false, wasOn = false, declined = false, homeOn = true).enable)
        assertFalse(FireHomeWindow.watchChoice(listed = false, wasOn = false, declined = false, homeOn = false).enable)
    }
    @Test fun droppedByAndroidAfterItWasOnIsPutBack() {
        // N2: a force stop, a crash or a memory clean takes the watch out of the list: that is not the person's no
        val c = FireHomeWindow.watchChoice(listed = false, wasOn = true, declined = false, homeOn = true)
        assertTrue(c.enable); assertFalse(c.declined)
        // with the home switch off nothing is switched on
        assertFalse(FireHomeWindow.watchChoice(listed = false, wasOn = true, declined = false, homeOn = false).enable)
    }
    @Test fun turnedOffByThePersonStaysOff() {
        val c = FireHomeWindow.watchChoice(listed = false, wasOn = true, declined = true, homeOn = true)
        assertFalse(c.enable); assertTrue(c.declined)
        val later = FireHomeWindow.watchChoice(listed = false, wasOn = c.wasOn, declined = c.declined, homeOn = true)
        assertFalse(later.enable); assertTrue(later.declined)
    }
    @Test fun anUnbindOnTheAccessibilityScreenWithTheScreenOnMayBeThePersonsChoice() {
        assertTrue(FireHomeWindow.unbindMayBeChoice(screenOn = true, sinceOwnChangeMs = 1_000_000L, lastWindowWasAccessibilitySettings = true, sinceLastWindowMs = 1_000L))
        // standby kills, our own rebind, and a rewrite by another app (its window, not the settings screen, was last) are not
        assertFalse(FireHomeWindow.unbindMayBeChoice(false, 1_000_000L, true, 1_000L))
        assertFalse(FireHomeWindow.unbindMayBeChoice(true, 1_500L, true, 1_000L))
        assertFalse(FireHomeWindow.unbindMayBeChoice(true, FireHomeWindow.OWN_CHANGE_MS, true, 1_000L))
        assertFalse(FireHomeWindow.unbindMayBeChoice(true, 1_000_000L, false, 1_000L))
    }
    @Test fun switchedOnAgainByThePersonForgetsTheNo() {
        val c = FireHomeWindow.watchChoice(listed = true, wasOn = false, declined = true, homeOn = true)
        assertTrue(c.wasOn); assertFalse(c.declined); assertFalse(c.enable)
    }
}
