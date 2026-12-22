package app.couchtv.capture

import org.junit.Assert.*
import org.junit.Test

class CaptureGestureTest {
    private val a = CaptureKey(183, 200)
    private val b = CaptureKey(184, 201)
    private fun d(k: CaptureKey = a, t: Long = 0) = CapturePress(k, true, t)
    private fun u(k: CaptureKey = a, t: Long = 50) = CapturePress(k, false, t)
    private fun recognizer(kind: String, keys: List<CaptureKey> = listOf(a)) = CaptureRecognizer(CaptureGesture(kind, keys))

    @Test fun singleOnlyFiresOnReleaseAndOnlyWhenActive() {
        val r = recognizer("single")
        assertFalse(r.offer(d(), false).consume)
        assertFalse(r.offer(u(), false).fire)
        assertTrue(r.offer(d(t = 100), true).consume)
        assertTrue(r.offer(u(t = 150), true).fire)
        assertFalse(r.tick(1000).fire)
    }
    @Test fun incompleteDoubleReplaysBothEventsOnce() {
        val r = recognizer("double")
        r.offer(d(), true); r.offer(u(), true)
        assertEquals(listOf(d(), u()), r.tick(501).replay)
        assertTrue(r.tick(900).replay.isEmpty())
    }
    @Test fun completedDoubleConsumesWithoutReplay() {
        val r = recognizer("double")
        r.offer(d(), true); r.offer(u(), true); r.offer(d(t = 150), true)
        val result = r.offer(u(t = 200), true)
        assertTrue(result.fire); assertTrue(result.consume); assertTrue(result.replay.isEmpty())
    }
    @Test fun longFiresFromNativeTimerAndSuppressesBalancedRelease() {
        val r = recognizer("long")
        r.offer(d(), true)
        assertFalse(r.tick(649).fire)
        assertTrue(r.tick(650).fire)
        assertTrue(r.offer(u(t = 900), false).consume)
        assertFalse(r.offer(u(t = 950), false).consume)
    }
    @Test fun shortLongPressReplaysOriginalPress() {
        val r = recognizer("long")
        r.offer(d(), true)
        val result = r.offer(u(t = 500), true)
        assertFalse(result.fire); assertEquals(2, result.replay.size); assertTrue(result.consume)
    }
    @Test fun sequenceConsumesOnlySelectedPrefix() {
        val r = recognizer("sequence", listOf(a, b))
        r.offer(d(), true); r.offer(u(), true); r.offer(d(b, 100), true)
        assertTrue(r.offer(u(b, 150), true).fire)
        val other = CaptureKey(185, 202)
        r.offer(d(t = 300), true); r.offer(u(t = 350), true)
        val fail = r.offer(d(other, 400), true)
        assertFalse(fail.consume); assertEquals(2, fail.replay.size)
    }
    @Test fun chordRequiresSimultaneousReportedDownsAndSwallowsTheirUps() {
        val r = recognizer("chord", listOf(a, b))
        r.offer(d(), true)
        assertTrue(r.offer(d(b, 100), true).fire)
        assertTrue(r.offer(u(t = 150), false).consume)
        assertTrue(r.offer(u(b, 200), false).consume)
    }
    @Test fun nonOverlappingChordReplaysRatherThanCaptures() {
        val r = recognizer("chord", listOf(a, b))
        r.offer(d(), true)
        val fail = r.offer(u(), true)
        assertFalse(fail.fire); assertEquals(2, fail.replay.size)
    }
    @Test fun escapesFlushWithoutBeingConsumedAndCannotBeConfigured() {
        val r = recognizer("double")
        r.offer(d(), true); r.offer(u(), true)
        val result = r.offer(d(CaptureKey(4, 10), 100), true)
        assertFalse(result.consume); assertEquals(2, result.replay.size)
        CaptureGesture.ESCAPE.forEach { assertFalse(CaptureGesture("single", listOf(CaptureKey(it, 1))).valid()) }
    }
    @Test fun deactivationReplaysHeldPressButConsumesPhysicalRelease() {
        val r = recognizer("long")
        r.offer(d(), true)
        assertEquals(1, r.offer(d(b, 100), false).replay.size)
        assertTrue(r.offer(u(t = 200), false).consume)
    }
    @Test fun learningRequiresActuallyObservedHoldDoubleAndChord() {
        assertNotNull(CaptureLearning.observed("double", listOf(d(), u(), d(t = 100), u(t = 150))))
        assertNull(CaptureLearning.observed("double", listOf(d(), u())))
        assertNotNull(CaptureLearning.observed("long", listOf(d(), u(t = 700))))
        assertNull(CaptureLearning.observed("long", listOf(d(), u(t = 300))))
        assertNotNull(CaptureLearning.observed("chord", listOf(d(), d(b, 100), u(t = 150), u(b, 200))))
        assertNull(CaptureLearning.observed("chord", listOf(d(), u(), d(b, 100), u(b, 150))))
    }
    @Test fun lateReleaseAfterTimeoutStaysConsumed() {
        val r = recognizer("double")
        r.offer(d(), true)
        val result = r.offer(u(t = 600), true)
        assertTrue(result.consume)
        assertEquals(1, result.replay.size)
    }
    @Test fun cancelledReleaseDoesNotTurnCancelledPressIntoANormalTap() {
        val long = recognizer("long")
        long.offer(d(), true)
        val cancelled = long.offer(u().copy(cancelled = true), true)
        assertTrue(cancelled.consume); assertFalse(cancelled.fire); assertTrue(cancelled.replay.isEmpty())
        val double = recognizer("double")
        double.offer(d(), true); double.offer(u(), true); double.offer(d(t = 100), true)
        assertEquals(listOf(d(), u()), double.offer(u(t = 150).copy(cancelled = true), true).replay)
    }
}
