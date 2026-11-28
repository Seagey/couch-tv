package app.couchtv.launcher

import android.util.Log
import java.io.BufferedOutputStream
import java.io.File
import java.io.RandomAccessFile
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URLDecoder
import java.security.SecureRandom
import kotlin.concurrent.thread

/**
 * Aerial backgrounds: a small HTTP server on this TV only (127.0.0.1, a port Android picks), so the page's
 * video player can read a clip the way it reads any web video, with as many byte range requests as it
 * likes. (Served through the WebView's own request hook, a 4K clip failed with PIPELINE_ERROR_READ: the
 * media player's range reads do not survive that path.) Every address carries a secret made at start, so
 * another app on the TV cannot list or read the folder through it. Only the clips Aerials lists are served,
 * read only, never anything outside the folder.
 */
internal class AerialServer(private val folder: () -> String?) {
    private val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }
    @Volatile private var socket: ServerSocket? = null

    /** http://127.0.0.1:<port>/<secret>/ for the page, starting the server the first time; null if it cannot run. */
    @Synchronized
    fun base(): String? {
        val s = socket ?: try {
            ServerSocket(0, 16, InetAddress.getByName("127.0.0.1")).also { socket = it; thread(name = "aerial-server", isDaemon = true) { loop(it) } }
        } catch (e: Exception) {
            Log.w("couchtv.aerial", "server did not start: $e")
            return null
        }
        return "http://127.0.0.1:${s.localPort}/$secret/"
    }

    private fun loop(server: ServerSocket) {
        while (!server.isClosed) {
            val c = try { server.accept() } catch (_: Exception) { break }
            thread(name = "aerial-conn", isDaemon = true) { runCatching { serve(c) }; runCatching { c.close() } }
        }
    }

    private fun serve(c: Socket) {
        c.soTimeout = 30_000
        val input = c.getInputStream().bufferedReader(Charsets.ISO_8859_1)
        val request = input.readLine() ?: return
        var range: String? = null
        while (true) {
            val line = input.readLine() ?: break
            if (line.isEmpty()) break
            if (line.startsWith("Range:", ignoreCase = true)) range = line.substringAfter(':').trim()
        }
        val parts = request.split(' ')
        val out = BufferedOutputStream(c.getOutputStream(), 64 * 1024)
        fun status(code: Int, text: String, headers: List<String> = emptyList()) {
            out.write(("HTTP/1.1 $code $text\r\n" + (headers + "Connection: close").joinToString("") { "$it\r\n" } + "\r\n").toByteArray())
        }
        val path = parts.getOrNull(1) ?: return
        val segs = path.substringBefore('?').trim('/').split('/')
        val dir = folder()
        val file = if (parts[0] in setOf("GET", "HEAD") && segs.size == 2 && segs[0] == secret && dir != null)
            Aerials.file(dir, URLDecoder.decode(segs[1], "UTF-8")) else null
        if (file == null) { status(404, "Not Found", listOf("Content-Length: 0")); out.flush(); return }
        send(file, range, parts[0] == "HEAD", out, ::status)
    }

    private fun send(f: File, range: String?, headOnly: Boolean, out: BufferedOutputStream, status: (Int, String, List<String>) -> Unit) {
        val size = f.length()
        val mime = if (f.name.endsWith(".mov", true)) "video/quicktime" else "video/mp4"
        val m = range?.let { Regex("bytes=(\\d*)-(\\d*)").find(it) }
        var start = 0L
        var end = size - 1
        if (m != null) {
            if (m.groupValues[1].isEmpty()) m.groupValues[2].toLongOrNull()?.let { start = maxOf(0, size - it) }
            else {
                start = m.groupValues[1].toLong()
                m.groupValues[2].toLongOrNull()?.let { end = minOf(it, size - 1) }
            }
        }
        if (start > end || start >= size) {
            status(416, "Range Not Satisfiable", listOf("Content-Range: bytes */$size", "Content-Length: 0")); out.flush(); return
        }
        val length = end - start + 1
        val common = listOf("Content-Type: $mime", "Accept-Ranges: bytes", "Content-Length: $length", "Cache-Control: no-store",
            "Access-Control-Allow-Origin: *")
        if (m != null) status(206, "Partial Content", common + "Content-Range: bytes $start-$end/$size") else status(200, "OK", common)
        if (headOnly) { out.flush(); return }
        RandomAccessFile(f, "r").use { raf ->
            raf.seek(start)
            val buf = ByteArray(256 * 1024)
            var left = length
            while (left > 0) {
                val n = raf.read(buf, 0, minOf(buf.size.toLong(), left).toInt())
                if (n <= 0) break
                out.write(buf, 0, n)
                left -= n
            }
        }
        out.flush()
    }
}
