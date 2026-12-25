package dev.couchtv.ontv

import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.io.InputStream

class AdbOutputTest {
    private fun ending(error: IOException) = object : InputStream() {
        var sent = false
        override fun read(): Int = throw UnsupportedOperationException()
        override fun read(b: ByteArray, off: Int, len: Int): Int {
            if (sent) throw error
            sent = true; b[off] = 42; return 1
        }
    }
    @Test fun acceptsLibadbNormalRemoteCloseAfterDrainingBytes() {
        assertArrayEquals(byteArrayOf(42), AdbOutput.read(ending(IOException("Stream closed.")), { true }, 10))
    }
    @Test fun neverTurnsOtherErrorsOrInterruptedReadsIntoSuccess() {
        for ((error, closed) in listOf(IOException("connection lost") to true, IOException("Stream closed.") to false,
                IOException("Stream closed.", InterruptedException()) to true)) {
            try { AdbOutput.read(ending(error), { closed }, 10); fail("Expected the original read error") }
            catch (e: IOException) { assertSame(error, e) }
        }
    }
    @Test fun boundsBytesBeforeAcceptingAnyTerminalClose() {
        try { AdbOutput.read(ByteArray(20).inputStream(), { false }, 10); fail("Expected size limit") }
        catch (e: IOException) { assertTrue(e.message!!.contains("too large")) }
    }
    @Test fun cancellationDoesNotReturnPartialOutput() {
        Thread.currentThread().interrupt()
        try {
            AdbOutput.read(byteArrayOf(1).inputStream(), { false }, 10)
            fail("Expected cancellation")
        } catch (e: InterruptedException) { assertTrue(Thread.currentThread().isInterrupted) }
        finally { Thread.interrupted() }
    }
}
