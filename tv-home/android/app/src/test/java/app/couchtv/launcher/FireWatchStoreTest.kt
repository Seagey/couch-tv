package app.couchtv.launcher

import android.app.Application
import android.content.ComponentName
import android.content.Context
import android.content.IntentFilter
import android.content.pm.PackageInfo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Amazon's Appstore page opened from couch-tv (#300): how it is opened, and how long the watch leaves it alone. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class FireWatchStoreTest {
    private val ctx: Context = RuntimeEnvironment.getApplication()
    private val home = ComponentName(FireWatch.AMAZON_HOME, "${FireWatch.AMAZON_HOME}.ui.HomeActivity_vNext")

    private fun amazonHome(takesNavigateNode: Boolean) {
        val pm = shadowOf(ctx.packageManager)
        pm.installPackage(PackageInfo().apply { packageName = FireWatch.AMAZON_HOME })
        pm.addActivityIfNotPresent(home)
        if (takesNavigateNode) pm.addIntentFilterForActivity(home, IntentFilter(FireWatch.AMAZON_NAVIGATE_NODE))
    }

    // The names Amazon's home reads, as seen in its code and on an AFTNE4E43F (Fire OS 8.1.8.6).
    @Test fun pageIdAndExtraAreAmazons() {
        assertEquals("amazon.intent.action.NAVIGATE_NODE", FireWatch.AMAZON_NAVIGATE_NODE)
        assertEquals("locationID", FireWatch.AMAZON_NODE_EXTRA)
        assertEquals("apps_destination", FireWatch.AMAZON_APPS_NODE)
        assertEquals("com.amazon.tv.launcher.HOME_PRESSED", FireWatch.AMAZON_HOME_PRESSED)
    }

    @Test fun fireOs8OpensTheAppstorePageInAmazonsHome() {
        amazonHome(takesNavigateNode = true)
        val i = FireWatch.amazonAppstore(ctx.packageManager)
        assertNotNull(i)
        i!!
        assertEquals(FireWatch.AMAZON_NAVIGATE_NODE, i.action)
        assertEquals(home, i.component)
        assertEquals(FireWatch.AMAZON_APPS_NODE, i.getStringExtra(FireWatch.AMAZON_NODE_EXTRA))
    }

    // Older Fire OS: no HomeActivity_vNext, or one that does not take the intent. Null keeps the Appstore's own start.
    @Test fun noAmazonHomeKeepsTheStoresOwnStart() {
        assertNull(FireWatch.amazonAppstore(ctx.packageManager))
    }

    @Test fun amazonHomeWithoutTheIntentKeepsTheStoresOwnStart() {
        amazonHome(takesNavigateNode = false)
        assertNull(FireWatch.amazonAppstore(ctx.packageManager))
    }

    @Test fun amazonsHomeStaysOnlyWhileThePageIsOpenOnPurpose() {
        assertTrue(FireWatch.storeStays(FireWatch.AMAZON_HOME, storeOpen = true))
        assertFalse(FireWatch.storeStays(FireWatch.AMAZON_HOME, storeOpen = false))
        assertFalse(FireWatch.storeStays(FireWatch.GOOGLE_TV_HOME, storeOpen = true))
        assertFalse(FireWatch.storeStays(null, storeOpen = true))
    }

    // A Home press over the page sends no window event: the broadcast brings couch-tv back.
    @Test fun homePressOverThePageBringsCouchTvBack() {
        assertTrue(FireWatch.homePressedBringsBack(storeWasOpen = true, lastPkg = FireWatch.AMAZON_HOME))
    }

    // In an app opened from the page, the press ends the stay; the home's window that follows is a Home press as before.
    @Test fun homePressInAnAppLeavesItToTheWindowEvent() {
        assertFalse(FireWatch.homePressedBringsBack(storeWasOpen = true, lastPkg = "in.startv.hotstar"))
    }

    // Without the page open, the broadcast changes nothing: every other Home press works as before.
    @Test fun homePressWithoutThePageChangesNothing() {
        assertFalse(FireWatch.homePressedBringsBack(storeWasOpen = false, lastPkg = FireWatch.AMAZON_HOME))
        assertFalse(FireWatch.homePressedBringsBack(storeWasOpen = false, lastPkg = null))
    }
}
