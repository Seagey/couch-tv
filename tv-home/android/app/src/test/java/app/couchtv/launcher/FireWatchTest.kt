package app.couchtv.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The re-check after a quick second Home press (#175). Times are in ms; 0 means never. */
class FireWatchTest {
    private fun again(stockInFront: Boolean, stockAt: Long, ownAt: Long, otherAt: Long) =
        FireWatch.shouldRecheckBringBack(stockInFront, stockAt, ownAt, otherAt)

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
}

/** The Helper's `watch_back` message (SetupLink) and the person's own off (rows 3 and 24 of the 4 Dec review). */
class WatchBackRulesTest {
    @Test fun answersSayWhatHappened() {
        assertEquals("declined", FireWatch.watchBackAnswer(declined = true, listedAfter = false))
        assertEquals("declined", FireWatch.watchBackAnswer(declined = true, listedAfter = true))
        assertEquals("on", FireWatch.watchBackAnswer(declined = false, listedAfter = true))
        assertEquals("off", FireWatch.watchBackAnswer(declined = false, listedAfter = false))
    }

    // Android drops the watch when the app is force stopped (no unbind, or an unbind with the screen off): never the person's no.
    @Test fun onlyAnUnbindWithTheScreenOnAndNotOurOwnRebindIsThePersonsNo() {
        assertTrue(FireWatch.unbindIsChoice(screenOn = true, sinceOwnChangeMs = 60_000))
        assertFalse("our own rebind", FireWatch.unbindIsChoice(screenOn = true, sinceOwnChangeMs = 2_000))
        assertFalse("a standby kill", FireWatch.unbindIsChoice(screenOn = false, sinceOwnChangeMs = 60_000))
        assertFalse("never set", FireWatch.unbindIsChoice(screenOn = false, sinceOwnChangeMs = 1_000_000_000L))
    }
}
