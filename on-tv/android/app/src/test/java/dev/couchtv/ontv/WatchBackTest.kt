package dev.couchtv.ontv

import android.app.Application
import android.content.Context
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The Helper's `watch_back` message (SetupLink, row 3 of the 4 Dec review) and the person's own off (row 24). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class WatchBackTest {
    private val ctx: Context get() = org.robolectric.RuntimeEnvironment.getApplication()

    @Test fun answersSayWhatHappened() {
        assertEquals("declined", SelfRepair.watchBackAnswer(declined = true, listedAfter = false))
        assertEquals("declined", SelfRepair.watchBackAnswer(declined = true, listedAfter = true))
        assertEquals("on", SelfRepair.watchBackAnswer(declined = false, listedAfter = true))
        assertEquals("off", SelfRepair.watchBackAnswer(declined = false, listedAfter = false))
    }

    @Test fun aPersonWhoTurnedTheWatchOffGetsNothingSwitchedBackOn() {
        SelfRepair.markDeclined(ctx)
        assertTrue(SelfRepair.declined(ctx))
        assertEquals("declined", SelfRepair.watchBack(ctx))
        assertFalse("nothing was written to the accessibility list", SelfRepair.watchListed(ctx))
    }

    @Test fun switchingItOnAgainInCouchTvClearsTheNo() {
        SelfRepair.markDeclined(ctx)
        SelfRepair.clearDeclined(ctx)
        assertFalse(SelfRepair.declined(ctx))
    }

    @Test fun anUnbindWithTheScreenOnIsThePersonsNoAnOwnRebindOrAStandbyKillIsNot() {
        assertTrue(FireHomeWindow.unbindIsChoice(screenOn = true, sinceOwnChangeMs = 60_000))
        assertFalse("our own rebind", FireHomeWindow.unbindIsChoice(screenOn = true, sinceOwnChangeMs = 2_000))
        assertFalse("standby kill", FireHomeWindow.unbindIsChoice(screenOn = false, sinceOwnChangeMs = 60_000))
    }
}
