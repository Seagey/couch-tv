package app.couchtv.capture

import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.util.zip.CRC32
import java.util.zip.DeflaterOutputStream

object CapturePng {
    fun image(width: Int = 1, height: Int = 1): ByteArray {
        val out = ByteArrayOutputStream()
        out.write(byteArrayOf(137.toByte(), 80, 78, 71, 13, 10, 26, 10))
        fun chunk(type: String, data: ByteArray) {
            val stream = DataOutputStream(out)
            stream.writeInt(data.size)
            val contents = type.toByteArray() + data
            stream.write(contents)
            stream.writeInt(CRC32().apply { update(contents) }.value.toInt())
        }
        val head = ByteArrayOutputStream()
        DataOutputStream(head).apply { writeInt(width); writeInt(height); write(byteArrayOf(8, 6, 0, 0, 0)) }
        chunk("IHDR", head.toByteArray())
        val data = ByteArrayOutputStream()
        DeflaterOutputStream(data).use { it.write(byteArrayOf(0, 0, 0, 0, 255.toByte())) }
        chunk("IDAT", data.toByteArray())
        chunk("IEND", ByteArray(0))
        return out.toByteArray()
    }
}

class CaptureLifecycleTest {
    private var now = 0L
    private var wall = 1_000_000L
    private var serial = 0
    private fun store() = CaptureLifecycle({ now }, { wall }, { (++serial).toString().padStart(48, '0') })
    private fun take(s: CaptureLifecycle, replace: String? = null) = s.complete(s.begin(replace, false), CapturePng.image())
    private fun failure(status: Int, block: () -> Unit) {
        try { block(); fail("Expected capture failure") } catch (e: CaptureFailure) { assertEquals(status, e.status) }
    }

    @Test fun replacementRequiresExactIdAndOldFinishCannotDeleteNewImage() {
        val s = store(); val a = take(s)
        failure(409) { s.begin(null, false) }
        failure(409) { s.begin("different", false) }
        val b = take(s, a.id)
        failure(404) { s.finish(a.id) }
        assertEquals(b.id, s.current()!!.id)
        assertFalse(s.scoped(a.id, a.nonce))
        assertTrue(s.scoped(b.id, b.nonce))
    }
    @Test fun imageExpiresMonotonicallyAndReadingDoesNotExtendIt() {
        val s = store(); val a = take(s)
        wall -= 999_999
        now = CaptureLifecycle.TTL_MS - 1
        assertEquals(a.id, s.get(a.id).id)
        now++
        failure(404) { s.get(a.id) }
        assertFalse(s.scoped(a.id, a.nonce))
    }
    @Test fun serializesCaptureAndKeepsOldImageAfterFailure() {
        val s = store(); val a = take(s); val t = s.begin(a.id, false)
        failure(409) { s.begin(a.id, false) }
        failure(502) { s.complete(t, byteArrayOf(1, 2)) }
        s.failed(t)
        assertEquals(a.id, s.current()!!.id)
        take(s, a.id)
    }
    @Test fun cancelInvalidatesInFlightResultAndClearsArm() {
        val s = store()
        s.arm(10, null, true)
        now = 10_000
        val t = s.trigger(true)!!
        s.cancel()
        failure(409) { s.complete(t, CapturePng.image()) }
        s.failed(t)
        assertNull(s.armed()); assertNull(s.current()); assertNull(s.trigger(true))
    }
    @Test fun finishDuringReplacementCancelsIt() {
        val s = store(); val a = take(s); val t = s.begin(a.id, false)
        s.finish(a.id)
        failure(409) { s.complete(t, CapturePng.image()) }
        assertNull(s.current())
    }
    @Test fun countdownRunsOnceAndArmedSessionHasBoundedLifetime() {
        val s = store()
        s.arm(10, null, true)
        now = 9999; assertNull(s.trigger(true))
        now++; val t = s.trigger(true)!!; assertTrue(t.preview); assertNull(s.trigger(true))
        s.failed(t); s.arm(0, null, true)
        now += 119_999; assertNotNull(s.armed()); assertNull(s.trigger(true))
        now++; assertNull(s.trigger())
    }
    @Test fun expiryCancelsAuthorizedReplacement() {
        val s = store(); val a = take(s)
        now = CaptureLifecycle.TTL_MS - 100
        s.arm(10, a.id, true)
        now += 100
        assertNull(s.trigger())
    }
    @Test fun shutdownRevokesImageAndPendingWork() {
        val s = store(); val a = take(s); val t = s.begin(a.id, false)
        s.close()
        assertNull(s.current()); assertFalse(s.scoped(a.id, a.nonce))
        failure(409) { s.complete(t, CapturePng.image()) }
        failure(503) { s.begin(null, false) }
    }
    @Test fun rejectsCorruptTruncatedOversizeAndHugeDimensions() {
        val bytes = CapturePng.image()
        assertEquals(1 to 1, Png.check(bytes))
        failure(502) { Png.check(bytes.copyOf(bytes.size - 1)) }
        failure(502) { Png.check(bytes.copyOf().apply { this[45] = (this[45].toInt() xor 1).toByte() }) }
        failure(502) { Png.check(CapturePng.image(8193, 1)) }
        failure(502) { Png.check(ByteArray(Png.MAX_BYTES + 1)) }
    }
    @Test fun scopeIsExactAndNoImageIsRecapturedByReading() {
        val s = store(); val a = take(s)
        assertFalse(s.scoped(a.id, "wrong")); assertFalse(s.scoped("wrong", a.nonce))
        repeat(5) { assertSame(a, s.get(a.id)) }
        s.finish(a.id)
        failure(404) { s.get(a.id) }
    }
    @Test fun cancelAndRearmRejectOldArmIdWithoutConsumingTheNewArm() {
        val s = store()
        val first = s.arm(0, null, true)
        s.cancel()
        val second = s.arm(0, null, true)
        assertNotEquals(first.id, second.id)
        try {
            s.begin(null, false, first.id)
            fail("A cancelled arm must not authorize a new capture")
        } catch (e: CaptureFailure) {
            assertEquals(409, e.status)
            assertEquals(CaptureLifecycle.CANCELLED, e.key)
        }
        assertEquals(second.id, s.armed()!!.id)
        assertFalse(s.isBusy())
        val ticket = s.begin(null, false, second.id)
        assertTrue(s.active(ticket))
        assertNull(s.armed())
        failure(409) { s.begin(null, false, second.id) }
        s.failed(ticket)
    }
    @Test fun cancelledArmedOnlyTriggerCannotStartFreshCaptureButGlobalCan() {
        val s = store()
        s.arm(0, null, true)
        s.cancel()
        assertNull(s.trigger())
        assertFalse(s.isBusy())
        assertNull(s.trigger(dueOnly = true, global = true))
        val ticket = s.trigger(global = true)
        assertNotNull(ticket)
        assertTrue(s.active(ticket!!))
        assertTrue(ticket.preview)
        s.failed(ticket)
    }
    @Test fun expiredOrEmptyArmGuardNeverStartsCapture() {
        val s = store()
        val arm = s.arm(0, null, false)
        now += CaptureLifecycle.ARM_MS
        for (id in listOf(arm.id, "")) {
            try {
                s.begin(null, false, id)
                fail("An invalid arm must not authorize a new capture")
            } catch (e: CaptureFailure) {
                assertEquals(409, e.status)
                assertEquals(CaptureLifecycle.CANCELLED, e.key)
            }
        }
        assertFalse(s.isBusy())
        assertNull(s.current())
    }
}
