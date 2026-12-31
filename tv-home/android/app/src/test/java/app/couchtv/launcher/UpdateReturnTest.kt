package app.couchtv.launcher

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** After an update from Home settings the home opens by itself, and only then. */
class UpdateReturnTest {
    private val t = 1_800_000_000_000L

    @Test fun opensAfterAnUpdateStartedHere() {
        assertTrue(UpdateReturn.wanted(t, 64, 65, 20_000))
        assertTrue(UpdateReturn.wanted(t, 64, 70, UpdateReturn.WINDOW_MS))
    }

    @Test fun staysAwayWithNoNote() {
        // an update from a computer or the store leaves no note
        assertFalse(UpdateReturn.wanted(0L, Int.MAX_VALUE, 65, t))
    }

    @Test fun staysAwayWhenTheNoteIsOldOrTheVersionDidNotMove() {
        assertFalse(UpdateReturn.wanted(t, 64, 65, UpdateReturn.WINDOW_MS + 1))
        assertFalse(UpdateReturn.wanted(t, 64, 65, -1))   // the TV's clock went back
        assertFalse(UpdateReturn.wanted(t, 65, 65, 20_000))   // the same version installed again
        assertFalse(UpdateReturn.wanted(t, 65, 64, 20_000))
    }

    @Test fun everyTryFitsInTheReceiversTime() {
        assertTrue(UpdateReturn.TRIES_MS.last() < 9_000)
        assertTrue(UpdateReturn.TRIES_MS.toList() == UpdateReturn.TRIES_MS.sorted())
    }
}
