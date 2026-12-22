package app.couchtv.capture

import java.security.MessageDigest
import java.security.SecureRandom
import java.util.zip.CRC32
import java.util.zip.Inflater

class CaptureFailure(val status: Int, val key: String, message: String) : IllegalStateException(message)

/** One RAM-only image. The wall clock labels it; only the monotonic clock decides when it expires. */
class CaptureLifecycle(
    private val clock: () -> Long,
    private val wall: () -> Long = System::currentTimeMillis,
    private val random: () -> String = { ByteArray(24).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) } },
) {
    data class Image(val id: String, val nonce: String, val bytes: ByteArray, val width: Int, val height: Int,
                     val createdAt: Long, val expiresAt: Long, internal val until: Long)
    data class Armed(val id: String, val expiresAt: Long, val dueAt: Long?, internal val until: Long, internal val due: Long?,
                     internal val replace: String?, val preview: Boolean)
    class Ticket internal constructor(internal val serial: Long, internal val replace: String?, val preview: Boolean)
    private var image: Image? = null
    private var armed: Armed? = null
    private var serial = 0L
    private var busy: Ticket? = null
    private var closed = false

    @Synchronized fun current(): Image? { expire(); return image }
    @Synchronized fun armed(): Armed? { expire(); return armed }
    @Synchronized fun isBusy() = busy != null
    @Synchronized fun active(ticket: Ticket) = !closed && busy === ticket && ticket.serial == serial

    private fun expire() {
        val now = clock()
        if (image?.let { now >= it.until } == true) {
            image = null
            // A replacement may not outlive the image whose replacement was authorized.
            if (armed?.replace != null) armed = null
            if (busy?.replace != null) serial++
        }
        if (armed?.let { now >= it.until } == true) armed = null
    }

    private fun checkReplace(replace: String?) {
        val old = image
        if (old != null && replace != old.id) throw CaptureFailure(409, "capture_replace", "Confirm replacing the pending picture first.")
        if (old == null && replace != null) throw CaptureFailure(409, "capture_changed", "That picture is no longer pending. Refresh and try again.")
    }

    @Synchronized fun begin(replace: String?, preview: Boolean, armId: String? = null): Ticket {
        expire()
        if (closed) throw CaptureFailure(503, "capture_stopped", "The capture host has stopped.")
        if (armId != null && (armId.isEmpty() || armed?.id != armId))
            throw CaptureFailure(409, CANCELLED, "The armed capture was cancelled or changed.")
        if (busy != null) throw CaptureFailure(409, "capture_busy", "A picture is already being taken.")
        checkReplace(replace)
        armed = null
        return Ticket(++serial, replace, preview).also { busy = it }
    }

    @Synchronized fun arm(countdown: Int, replace: String?, preview: Boolean): Armed {
        expire()
        if (closed) throw CaptureFailure(503, "capture_stopped", "The capture host has stopped.")
        if (countdown != 0 && countdown != 10) throw CaptureFailure(400, "capture_countdown", "Choose no countdown or 10 seconds.")
        if (busy != null) throw CaptureFailure(409, "capture_busy", "A picture is already being taken.")
        checkReplace(replace)
        val now = clock(); val at = wall()
        return Armed(random(), at + ARM_MS, if (countdown == 10) at + 10_000 else null, now + ARM_MS,
            if (countdown == 10) now + 10_000 else null, replace, preview).also { armed = it }
    }

    @Synchronized fun trigger(dueOnly: Boolean = false, global: Boolean = false): Ticket? {
        expire()
        val a = armed ?: return if (global && !dueOnly) begin(null, true) else null
        if (dueOnly && (a.due == null || clock() < a.due)) return null
        return begin(a.replace, a.preview, a.id)
    }

    fun complete(ticket: Ticket, bytes: ByteArray): Image {
        val (w, h) = Png.check(bytes)
        synchronized(this) {
            expire()
            if (closed || ticket !== busy || ticket.serial != serial)
                throw CaptureFailure(409, CANCELLED, "The capture was cancelled.")
            val now = clock(); val at = wall()
            return Image(random(), random(), bytes, w, h, at, at + TTL_MS, now + TTL_MS).also { image = it; busy = null }
        }
    }

    @Synchronized fun failed(ticket: Ticket) { if (busy === ticket) busy = null }
    @Synchronized fun cancel() { serial++; armed = null }

    @Synchronized fun get(id: String): Image {
        expire()
        return image?.takeIf { it.id == id } ?: throw CaptureFailure(404, "capture_missing", "That picture was deleted or has expired.")
    }

    @Synchronized fun scoped(id: String, nonce: String): Boolean {
        expire()
        val i = image ?: return false
        return i.id == id && nonce.isNotEmpty() && MessageDigest.isEqual(i.nonce.toByteArray(), nonce.toByteArray())
    }

    @Synchronized fun finish(id: String) {
        get(id)
        image = null
        cancel()
    }

    @Synchronized fun close() { closed = true; image = null; cancel() }

    companion object {
        const val CANCELLED = "err_capture_cancelled"
        const val TTL_MS = 15 * 60_000L
        const val ARM_MS = 120_000L
    }
}

/** Validate structure and checksums before decoding an untrusted ADB response on a small TV. */
object Png {
    const val MAX_BYTES = 16 * 1024 * 1024
    const val MAX_EDGE = 8192
    const val MAX_PIXELS = 33_177_600L
    private val signature = byteArrayOf(137.toByte(), 80, 78, 71, 13, 10, 26, 10)
    fun check(bytes: ByteArray): Pair<Int, Int> {
        fun bad(): Nothing = throw CaptureFailure(502, "capture_invalid", "The TV did not return a valid, bounded PNG picture.")
        if (bytes.size !in 57..MAX_BYTES || !bytes.copyOfRange(0, 8).contentEquals(signature)) bad()
        fun num(p: Int): Long = (0..3).fold(0L) { n, i -> (n shl 8) or (bytes[p + i].toLong() and 255) }
        var pos = 8; var width = 0; var height = 0; var data = false; var ended = false
        var expected = 0L; var closedData = false; var palette = false; var color = 0
        val chunks = mutableListOf<Pair<Int, Int>>()
        while (pos + 12 <= bytes.size) {
            val len = num(pos)
            if (len > MAX_BYTES || pos.toLong() + 12 + len > bytes.size) bad()
            val size = len.toInt(); val type = String(bytes, pos + 4, 4, Charsets.US_ASCII)
            if (!type.all { it in 'a'..'z' || it in 'A'..'Z' } || !type[2].isUpperCase()) bad()
            val crc = CRC32().apply { update(bytes, pos + 4, size + 4) }.value
            if (crc != num(pos + 8 + size)) bad()
            if (pos == 8) {
                if (type != "IHDR" || size != 13) bad()
                val w = num(pos + 8); val h = num(pos + 12)
                if (w !in 1..MAX_EDGE.toLong() || h !in 1..MAX_EDGE.toLong() || w * h > MAX_PIXELS) bad()
                width = w.toInt(); height = h.toInt()
                val depth = bytes[pos + 16].toInt() and 255
                color = bytes[pos + 17].toInt() and 255
                val channels = when (color) { 0, 3 -> 1; 2 -> 3; 4 -> 2; 6 -> 4; else -> bad() }
                val depths = when (color) { 0 -> setOf(1, 2, 4, 8, 16); 3 -> setOf(1, 2, 4, 8); else -> setOf(8, 16) }
                if (depth !in depths || bytes[pos + 18].toInt() != 0 || bytes[pos + 19].toInt() != 0) bad()
                fun rows(pw: Long, ph: Long): Long = if (pw <= 0 || ph <= 0) 0 else (1 + (pw * depth * channels + 7) / 8) * ph
                expected = when (bytes[pos + 20].toInt()) {
                    0 -> rows(w, h)
                    1 -> {
                        val xs = intArrayOf(0, 4, 0, 2, 0, 1, 0); val ys = intArrayOf(0, 0, 4, 0, 2, 0, 1)
                        val dx = intArrayOf(8, 8, 4, 4, 2, 2, 1); val dy = intArrayOf(8, 8, 8, 4, 4, 2, 2)
                        (0..6).sumOf { rows(maxOf(0, (w - xs[it] + dx[it] - 1) / dx[it]), maxOf(0, (h - ys[it] + dy[it] - 1) / dy[it])) }
                    }
                    else -> bad()
                }
            } else if (type == "IHDR") bad()
            if (type == "PLTE") {
                if (data || palette || size !in 3..768 || size % 3 != 0) bad()
                palette = true
            }
            if (type == "IDAT") {
                if (closedData) bad()
                if (size > 0) { data = true; chunks.add(pos + 8 to size) }
            } else if (data) closedData = true
            if (type !in setOf("IHDR", "PLTE", "IDAT", "IEND") && type[0].isUpperCase()) bad()
            pos += size + 12
            if (type == "IEND") { if (size != 0) bad(); ended = true; break }
        }
        if (!data || !ended || pos != bytes.size || (color == 3 && !palette)) bad()
        val inflater = Inflater()
        try {
            val buf = ByteArray(16384); var count = 0L
            for ((at, size) in chunks) {
                if (inflater.finished()) bad()
                inflater.setInput(bytes, at, size)
                while (!inflater.needsInput() && !inflater.finished()) {
                    val n = inflater.inflate(buf)
                    count += n
                    if (count > expected || (n == 0 && !inflater.needsInput() && !inflater.finished())) bad()
                }
                if (inflater.finished() && inflater.remaining != 0) bad()
            }
            if (!inflater.finished() || count != expected) bad()
        } catch (e: java.util.zip.DataFormatException) { bad() }
        finally { inflater.end() }
        return width to height
    }
}
