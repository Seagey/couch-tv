package dev.couchtv.ontv

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream

internal object AdbOutput {
    fun read(input: InputStream, closed: () -> Boolean, maxBytes: Int): ByteArray {
        val out = ByteArrayOutputStream()
        val buf = ByteArray(16384)
        while (true) {
            if (Thread.currentThread().isInterrupted) throw InterruptedException("ADB command cancelled")
            val n = try { input.read(buf) } catch (e: IOException) {
                // libadb 3.1.1 drains its read queue, then signals ordinary remote EOF this way.
                // No other I/O error is EOF. Screenshot callers additionally validate the complete PNG.
                if (closed() && e.message == "Stream closed." && e.cause == null) -1 else throw e
            }
            if (n < 0) break
            if (out.size().toLong() + n > maxBytes) throw IOException("ADB response is too large")
            out.write(buf, 0, n)
        }
        return out.toByteArray()
    }
}
