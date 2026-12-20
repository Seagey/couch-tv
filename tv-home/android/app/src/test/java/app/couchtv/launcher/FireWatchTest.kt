package app.couchtv.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The re-check after a quick second Home press (#175). Times are in ms; 0 means never. */
class FireWatchTest {
    private fun again(stockInFront: Boolean, stockAt: Long, ownAt: Long, otherAt: Long) =
        FireWatch.shouldRecheckBringBack(stockInFront, stockAt, ownAt, otherAt)

    // Key filtering (Raihan, Sony, 16 Dec 2026): Sony filters only at home; the other Home key TVs always; the rest never.
    @Test fun sonyFiltersKeysOnlyAtHome() {
        assertTrue(FireWatch.keyFilterWanted(catchesHome = true, onlyAtHome = true, ownOrStockHomeInFront = true))
        assertFalse(FireWatch.keyFilterWanted(catchesHome = true, onlyAtHome = true, ownOrStockHomeInFront = false))
    }

    @Test fun otherHomeKeyTvsAlwaysFilterKeys() {
        assertTrue(FireWatch.keyFilterWanted(catchesHome = true, onlyAtHome = false, ownOrStockHomeInFront = false))
        assertTrue(FireWatch.keyFilterWanted(catchesHome = true, onlyAtHome = false, ownOrStockHomeInFront = true))
    }

    @Test fun tvsThatDoNotCatchHomeNeverFilterKeys() {
        assertFalse(FireWatch.keyFilterWanted(catchesHome = false, onlyAtHome = false, ownOrStockHomeInFront = true))
        assertFalse(FireWatch.keyFilterWanted(catchesHome = false, onlyAtHome = true, ownOrStockHomeInFront = true))
    }

    @Test fun volumeKeysAreKnown() {
        assertTrue(FireWatch.isVolumeKey(24)); assertTrue(FireWatch.isVolumeKey(25)); assertTrue(FireWatch.isVolumeKey(164))
        assertFalse(FireWatch.isVolumeKey(3))   // Home
    }

    @Test fun homeStillTheLatestWindowBringsCouchTvBack() {
        assertTrue(again(true, 1000, 0, 0))
    }

    // The Chromecast log: the Google home came forward, then Jellyfin (closing) sent its window event.
    @Test fun closingAppAfterTheHomeStillBringsCouchTvBack() {
        assertTrue(again(false, 46_670, 0, 47_890))
    }

    @Test fun closingAppBeforeTheHomeBringsCouchTvBack() {
        assertTrue(again(false, 46_670, 0, 46_100))
    }

    @Test fun couchTvCameBackAfterTheHomeLeavesItAlone() {
        assertFalse(again(false, 46_670, 47_000, 47_100))
    }

    // An app the user really opened from the home takes longer than the closing app does.
    @Test fun anotherAppOpenedLongAfterTheHomeIsLeftAlone() {
        assertFalse(again(false, 46_670, 0, 50_000))
    }

    @Test fun neverSawTheHomeLeavesItAlone() {
        assertFalse(again(false, 0, 0, 5_000))
    }

    // NetTV (SEI Robotics NETTV, #397): its launcher is a privileged system home; only its HOME activity counts.
    @Test fun netTvLauncherIsAStockHome() {
        val pkg = "np.com.geniussystems.android.atv.launcher"
        assertTrue(FireWatch.isStockHome(pkg, "np.com.geniussystems.android.stb.launcher.MainActivity", emptySet()))
        assertTrue(FireWatch.isStockHome(pkg, "$pkg.OtherHome", setOf("$pkg.OtherHome")))
        assertFalse(FireWatch.isStockHome(pkg, "$pkg.SettingsActivity", emptySet()))
        assertFalse(FireWatch.isStockHome(pkg, null, emptySet()))
    }

    // Google's Leanback launcher (Android TV 7 and 8) is a stock home like tvlauncher.
    @Test fun leanbackLauncherIsAStockHome() {
        val lb = FireWatch.LEANBACK_HOME
        assertTrue(FireWatch.isStockHome(lb, "$lb.MainActivity", emptySet()))
        assertFalse(FireWatch.isStockHome(lb, "$lb.SettingsActivity", emptySet()))
    }
}

/** What the Helper's `watch_back` message is answered with (rows 3 and 24 of the 4 Dec review). */
class WatchBackRulesTest {
    @Test fun answersSayWhatHappenedAndOnMeansBound() {
        assertEquals("declined", FireWatch.watchBackAnswer(declined = true, listedAfter = false, connected = false))
        assertEquals("declined", FireWatch.watchBackAnswer(declined = true, listedAfter = true, connected = true))
        assertEquals("on", FireWatch.watchBackAnswer(declined = false, listedAfter = true, connected = true))
        assertEquals("listed but not bound is not on", "off", FireWatch.watchBackAnswer(declined = false, listedAfter = true, connected = false))
        assertEquals("off", FireWatch.watchBackAnswer(declined = false, listedAfter = false, connected = false))
    }
}
