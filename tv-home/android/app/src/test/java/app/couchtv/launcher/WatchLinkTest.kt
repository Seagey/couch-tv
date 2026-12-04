package app.couchtv.launcher

import android.app.Application
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.provider.Settings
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

/** SetupLink's watch messages (the Helper's watch_back and watch_own_change), the person's own off, and the switch the computer reads. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class WatchLinkTest {
    private val ctx: Context get() = RuntimeEnvironment.getApplication()
    private val me get() = "${ctx.packageName}/${FireWatch::class.java.name}"
    private fun list() = Settings.Secure.getString(ctx.contentResolver, "enabled_accessibility_services")

    private fun withHome() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        shadowOf(ctx.packageManager).installPackage(PackageInfo().apply { packageName = FireWatch.GOOGLE_TV_HOME })
        FireWatch.clearDeclined(ctx)
        Settings.Secure.putString(ctx.contentResolver, "enabled_accessibility_services", "")
    }

    private fun answer(i: Intent): String {
        val got = arrayOfNulls<String>(1); val done = CountDownLatch(1)
        SetupLink.watchMessage(ctx, i) { got[0] = it; done.countDown() }
        assertTrue("an answer came", done.await(12, TimeUnit.SECONDS))
        return got[0]!!
    }

    // ---- the message itself
    @Test fun aWatchBackMessageIsAWatchMessageAndAnAccountLinkKeepsPriority() {
        assertTrue(SetupLink.isWatchMessage(Intent().putExtra("watch_back", true)))
        assertTrue(SetupLink.isWatchMessage(Intent().putExtra("watch_own_change", true)))
        assertFalse("false is not a request", SetupLink.isWatchMessage(Intent().putExtra("watch_back", false)))
        assertFalse("an account link goes the old way", SetupLink.isWatchMessage(Intent().putExtra("watch_back", true).putExtra("account_link", "x")))
        assertFalse(SetupLink.isWatchMessage(Intent().putExtra("check_inbox", true)))
    }

    @Test fun watchOwnChangeIsAnsweredAndMarksTheNextUnbindAsOurs() {
        FireWatch.ownChangeAt = -1_000_000L
        assertEquals("couchtv-watch own", answer(Intent().putExtra("watch_own_change", true)))
        assertTrue("stamped just now", android.os.SystemClock.elapsedRealtime() - FireWatch.ownChangeAt < 5_000)
    }

    @Test fun watchBackAnswersDeclinedAndPutsNothingBackForAPersonWhoTurnedItOff() {
        withHome(); FireWatch.markDeclined(ctx)
        assertEquals("couchtv-watch declined", answer(Intent().putExtra("watch_back", true)))
        assertTrue("nothing written", list().isNullOrEmpty())
    }

    @Test fun watchBackListsTheWatchAndSaysOffWhileItIsNotBound() {
        withHome()
        FireWatch.connected = false
        // a robolectric process never binds the service: listed yes, bound no, so the answer is off (never "on" before it is bound)
        assertEquals("couchtv-watch off", answer(Intent().putExtra("watch_back", true)))
        assertTrue("listed", list().orEmpty().contains(me))
    }

    // ---- the person's own off (ensure, MainActivity, Restore and the Fix it card go through it)
    @Test fun ensureHonoursTheNoAndAClearedNoLetsItBackIn() {
        withHome()
        FireWatch.markDeclined(ctx); FireWatch.ensure(ctx)
        assertTrue("declined: not switched on", list().isNullOrEmpty())
        FireWatch.clearDeclined(ctx)   // the Fix it card's "Turn on the watch now", and Couch TV's own switch
        FireWatch.ensure(ctx)
        assertTrue("cleared: switched on", list().orEmpty().contains(me))
    }

    @Test fun theSwitchTurnedOnInCouchTvClearsTheNo() {
        FireWatch.markDeclined(ctx)
        assertTrue(FireWatch.declined(ctx))
        FireWatch.clearDeclined(ctx)
        assertFalse(FireWatch.declined(ctx))
    }

    // ---- the new rule: only the Accessibility settings screen, and still missing five seconds later
    @Test fun onlyTheAccessibilityScreenSeenJustBeforeTheUnbindIsThePersonsNo() {
        assertTrue(FireWatch.unbindMayBeChoice(true, 60_000, true, 2_000))
        assertFalse("another app's window was last (the Helper, Setup, a boot tool)", FireWatch.unbindMayBeChoice(true, 60_000, false, 2_000))
        assertFalse("the settings screen was a minute ago", FireWatch.unbindMayBeChoice(true, 60_000, true, 61_000))
        assertFalse("our own rebind", FireWatch.unbindMayBeChoice(true, 2_000, true, 2_000))
        assertFalse("screen off", FireWatch.unbindMayBeChoice(false, 60_000, true, 2_000))
        assertTrue("still missing later: the person's no", FireWatch.confirmChoice(listedAgain = false))
        assertFalse("put back by somebody else", FireWatch.confirmChoice(listedAgain = true))
    }

    @Test fun theAccessibilitySettingsPackageIsFoundAtRunTime() {
        // nothing resolves it here: null, never a crash (a TV without the screen has no rule to apply)
        assertNull(FireWatch.accessibilitySettingsPackage(ctx))
    }

    // ---- the switch the computer reads (Settings.Global couchtv_open_on_switch_on)
    @Test fun theSwitchOnKeyFollowsTheSwitchAndNeedsTheGrant() {
        val cr = ctx.contentResolver
        Settings.Global.putString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY, "x")
        WakeReturn.publishSwitchOn(ctx)
        assertEquals("no grant: nothing written, nothing breaks", "x", Settings.Global.getString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY))
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        WakeReturn.setEnabled(ctx, false)
        assertEquals("0", Settings.Global.getString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY))
        WakeReturn.setEnabled(ctx, true)
        assertEquals("1", Settings.Global.getString(cr, WakeRules.OPEN_ON_SWITCH_ON_KEY))
    }

    // Fix it for me: pressing it is the person asking for the watch, so an old "off" is cleared before the request goes to the Helper
    @Test fun fixItForMeClearsTheNoBeforeTheRequestIsSent() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        android.provider.Settings.Global.putString(ctx.contentResolver, WakeRules.HELPER_KEY, (System.currentTimeMillis() / 1000).toString())
        WakeReturn.setEnabled(ctx, true)
        FireWatch.markDeclined(ctx)
        val id = WakeReturn.requestFix(ctx)
        assertTrue("the request was written", id != null)
        assertFalse("the no is cleared", FireWatch.declined(ctx))
    }
}
