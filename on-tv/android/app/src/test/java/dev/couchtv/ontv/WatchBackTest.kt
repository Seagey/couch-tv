package dev.couchtv.ontv

import android.app.Application
import android.content.Context
import android.content.Intent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** The Helper's watch messages (SetupLink: watch_back, watch_own_change), the person's own off, and the switch the computer reads. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class WatchBackTest {
    private val ctx: Context get() = RuntimeEnvironment.getApplication()

    private fun answer(i: Intent): String {
        val got = arrayOfNulls<String>(1); val done = CountDownLatch(1)
        SetupLink.watchMessage(ctx, i) { got[0] = it; done.countDown() }
        assertTrue("an answer came", done.await(12, TimeUnit.SECONDS))
        return got[0]!!
    }

    @Test fun answersSayWhatHappenedAndOnMeansBound() {
        assertEquals("declined", SelfRepair.watchBackAnswer(declined = true, listedAfter = false, connected = false))
        assertEquals("declined", SelfRepair.watchBackAnswer(declined = true, listedAfter = true, connected = true))
        assertEquals("on", SelfRepair.watchBackAnswer(declined = false, listedAfter = true, connected = true))
        assertEquals("listed but not bound is not on", "off", SelfRepair.watchBackAnswer(declined = false, listedAfter = true, connected = false))
        assertEquals("off", SelfRepair.watchBackAnswer(declined = false, listedAfter = false, connected = false))
    }

    // row 2 of the review: a watch we have just listed binds by itself; only one that was listed before and is not bound is rebound
    @Test fun aWatchJustSwitchedOnIsNeverRebound() {
        assertFalse("just listed, not bound yet", SelfRepair.shouldRebind(wasListed = false, hasWatch = true, bound = false))
        assertTrue("was listed, not bound", SelfRepair.shouldRebind(wasListed = true, hasWatch = true, bound = false))
        assertFalse("bound", SelfRepair.shouldRebind(wasListed = true, hasWatch = true, bound = true))
        assertFalse("this APK has no watch", SelfRepair.shouldRebind(wasListed = true, hasWatch = false, bound = false))
    }

    @Test fun aWatchBackMessageIsAWatchMessageAndAnAccountLinkKeepsPriority() {
        assertTrue(SetupLink.isWatchMessage(Intent().putExtra("watch_back", true)))
        assertTrue(SetupLink.isWatchMessage(Intent().putExtra("watch_own_change", true)))
        assertFalse(SetupLink.isWatchMessage(Intent().putExtra("watch_back", false)))
        assertFalse("an account link goes the old way", SetupLink.isWatchMessage(Intent().putExtra("watch_back", true).putExtra("account_link", "x")))
        assertFalse(SetupLink.isWatchMessage(Intent().putExtra("design_code", "x")))
    }

    @Test fun watchOwnChangeIsAnsweredAndMarksTheNextUnbindAsOurs() {
        WatchService.ownChangeAt = -1_000_000L
        assertEquals("couchtv-watch own", answer(Intent().putExtra("watch_own_change", true)))
        assertTrue(android.os.SystemClock.elapsedRealtime() - WatchService.ownChangeAt < 5_000)
    }

    @Test fun aPersonWhoTurnedTheWatchOffGetsNothingSwitchedBackOn() {
        SelfRepair.markDeclined(ctx)
        assertTrue(SelfRepair.declined(ctx))
        assertEquals("couchtv-watch declined", answer(Intent().putExtra("watch_back", true)))
        assertFalse("nothing was written to the accessibility list", SelfRepair.watchListed(ctx))
    }

    @Test fun switchingItOnAgainInCouchTvClearsTheNo() {
        SelfRepair.markDeclined(ctx)
        SelfRepair.clearDeclined(ctx)
        assertFalse(SelfRepair.declined(ctx))
    }

    // the new rule: only the Accessibility settings screen seen just before the unbind, and still missing five seconds later
    @Test fun onlyTheAccessibilityScreenSeenJustBeforeTheUnbindIsThePersonsNo() {
        assertTrue(FireHomeWindow.unbindMayBeChoice(true, 60_000, true, 2_000))
        assertFalse("another app's window was last", FireHomeWindow.unbindMayBeChoice(true, 60_000, false, 2_000))
        assertFalse("the settings screen was a minute ago", FireHomeWindow.unbindMayBeChoice(true, 60_000, true, 61_000))
        assertFalse("our own rebind", FireHomeWindow.unbindMayBeChoice(true, 2_000, true, 2_000))
        assertFalse("screen off", FireHomeWindow.unbindMayBeChoice(false, 60_000, true, 2_000))
        assertTrue(FireHomeWindow.confirmChoice(listedAgain = false))
        assertFalse("put back by somebody else", FireHomeWindow.confirmChoice(listedAgain = true))
    }

    @Test fun theAccessibilitySettingsPackageIsFoundAtRunTimeOrNull() {
        assertNull(WatchService.accessibilitySettingsPackage(ctx))
    }

    // the switch the computer reads (Settings.Global couchtv_open_on_switch_on)
    @Test fun theSwitchOnKeyFollowsTheSwitchAndNeedsTheGrant() {
        org.junit.Assume.assumeFalse("the Play build never opens at switch on", Variant.play)
        val cr = ctx.contentResolver
        android.provider.Settings.Global.putString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY, "x")
        WakeReturn.publishSwitchOn(ctx)
        assertEquals("no grant: nothing written, nothing breaks", "x", android.provider.Settings.Global.getString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY))
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        WakeReturn.setEnabled(ctx, false)
        assertEquals("0", android.provider.Settings.Global.getString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY))
        WakeReturn.setEnabled(ctx, true)
        assertEquals("1", android.provider.Settings.Global.getString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY))
    }

    // Fix it for me: pressing it is the person asking for the watch, so an old "off" is cleared before the request goes to the Helper
    @Test fun fixItForMeClearsTheNoBeforeTheRequestIsSent() {
        org.junit.Assume.assumeFalse("the Play build has no Fix it for me", Variant.play)
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        android.provider.Settings.Global.putString(ctx.contentResolver, WakeRules.HELPER_KEY, (System.currentTimeMillis() / 1000).toString())
        WakeReturn.setEnabled(ctx, true)
        SelfRepair.markDeclined(ctx)
        val id = WakeReturn.requestFix(ctx)
        assertTrue("the request was written", id != null)
        assertFalse("the no is cleared", SelfRepair.declined(ctx))
    }
}
