package app.couchtv.launcher

import android.webkit.WebResourceResponse
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FilterInputStream
import java.io.InputStream
import java.io.RandomAccessFile

/**
 * Aerial backgrounds (home.aerials): the household's own video files, kept in one folder on the TV
 * (Apple's aerial screen savers, say), played by the page as the home's background in place of the
 * photos. Read only: the folder is listed, and a file in that list is served to the page at
 * http://tvos.invalid/aerial/<file name>, with byte ranges, so the page's video player can start and
 * seek a 500 MB clip without reading it whole. Nothing outside the folder, and no sub folder, is ever
 * served. Needs storage read access (READ_EXTERNAL_STORAGE up to Android 12, READ_MEDIA_VIDEO from 13),
 * granted by the computer only for this feature.
 */
internal object Aerials {
    private val VIDEO = Regex("(?i).+\\.(mov|mp4|m4v)")
    private val NIGHT = Regex("(?i)night|aurora")

    /** The folder's clips as JSON: [{"name","title","night"}], sorted by name; [] when unreadable. */
    fun list(folder: String): String {
        val out = JSONArray()
        files(folder).forEach { f ->
            out.put(JSONObject()
                .put("name", f.name)
                .put("title", titleOf(f.name))
                .put("night", NIGHT.containsMatchIn(f.name))
                .put("bytes", f.length()))
        }
        return out.toString()
    }

    /** "New York Night_SDR_4K_HEVC.mov" -> "New York Night". */
    fun titleOf(name: String): String =
        name.substringBeforeLast('.').replace(Regex("(?i)[_ ](SDR|HDR|4K|1080p?|HEVC|H264|AVC)(?=[_ ]|$)"), "")
            .replace('_', ' ').replace(Regex("\\s+"), " ").trim().replace(Regex("(?<=[A-Za-z])(\\d+)$"), " $1")

    private fun files(folder: String): List<File> {
        val dir = File(folder)
        if (!folder.startsWith("/") || folder.contains("..")) return emptyList()
        return (dir.listFiles() ?: return emptyList())
            .filter { it.isFile && VIDEO.matches(it.name) && it.canRead() }
            .sortedBy { it.name.lowercase() }
    }

    /** The file named, only if it is one of the folder's clips. */
    fun file(folder: String, name: String): File? = files(folder).firstOrNull { it.name == name }
    private fun find(folder: String, name: String): File? = file(folder, name)

    /** The answer for http://tvos.invalid/aerial/<name>: the whole file, or the byte range asked for. */
    fun serve(folder: String, name: String, range: String?): WebResourceResponse? {
        val f = find(folder, name) ?: return null
        val size = f.length()
        val mime = if (f.name.endsWith(".mov", true)) "video/quicktime" else "video/mp4"
        val m = range?.let { Regex("bytes=(\\d*)-(\\d*)").find(it) }
        var start = 0L
        var end = size - 1
        if (m != null) {
            m.groupValues[1].toLongOrNull()?.let { start = it }
            m.groupValues[2].toLongOrNull()?.let { end = minOf(it, size - 1) }
            if (m.groupValues[1].isEmpty()) m.groupValues[2].toLongOrNull()?.let { start = maxOf(0, size - it); end = size - 1 }
        }
        if (start > end || start >= size) {
            return WebResourceResponse(mime, null, 416, "Range Not Satisfiable",
                mapOf("Content-Range" to "bytes */$size"), "".byteInputStream())
        }
        val length = end - start + 1
        val raf = RandomAccessFile(f, "r").apply { seek(start) }
        val body: InputStream = Bounded(java.io.FileInputStream(raf.fd), length, raf)
        val headers = mapOf(
            "Accept-Ranges" to "bytes",
            "Content-Length" to length.toString(),
            "Cache-Control" to "no-store",
        ) + (if (m != null) mapOf("Content-Range" to "bytes $start-$end/$size") else emptyMap())
        return WebResourceResponse(mime, null, if (m != null) 206 else 200, if (m != null) "Partial Content" else "OK", headers, body)
    }

    /** Reads at most [left] bytes, then reports the end; closes the file with the stream. */
    private class Bounded(inner: InputStream, private var left: Long, private val raf: RandomAccessFile) : FilterInputStream(inner) {
        override fun read(): Int = if (left <= 0) -1 else super.read().also { if (it >= 0) left-- }
        override fun read(b: ByteArray, off: Int, len: Int): Int {
            if (left <= 0) return -1
            val n = super.read(b, off, minOf(len.toLong(), left).toInt())
            if (n > 0) left -= n
            return n
        }
        override fun available(): Int = minOf(super.available().toLong(), left).toInt()
        override fun close() { try { super.close() } finally { raf.close() } }
    }
}
