package app.couchtv.launcher

import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Aerial backgrounds (home.aerials): the household's own video files, kept in one folder on the TV
 * (Apple's aerial screen savers, say), played by the page as the home's background in place of the
 * photos. Read only: the folder is listed, and AerialServer serves a file in that list to the page.
 * Nothing outside the folder, and no sub folder, is ever read. Needs storage read access
 * (READ_EXTERNAL_STORAGE up to Android 12, READ_MEDIA_VIDEO from 13), granted by the computer only for
 * this feature.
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

    /**
     * The folder's clips, listed afresh at most every few seconds, or when the folder itself changes. Listing it
     * and checking each file goes through Android's shared storage layer (FUSE on Android 11): about 140 ms a time
     * on a Shield, paid on every one of the video player's byte range reads (three to five in a row to start a clip).
     */
    private class Listing(val folder: String, val dirModified: Long, val files: List<File>, @Volatile var checkedAt: Long)
    @Volatile private var listing: Listing? = null
    private const val LIST_FRESH_MS = 5_000L

    private fun files(folder: String): List<File> {
        if (!folder.startsWith("/") || folder.contains("..")) return emptyList()
        val now = android.os.SystemClock.elapsedRealtime()
        val l = listing
        if (l != null && l.folder == folder && now - l.checkedAt < LIST_FRESH_MS) return l.files
        val dir = File(folder)
        val modified = dir.lastModified()
        if (l != null && l.folder == folder && modified == l.dirModified && modified != 0L) { l.checkedAt = now; return l.files }
        val list = (dir.listFiles() ?: return emptyList())
            .filter { it.isFile && VIDEO.matches(it.name) && it.canRead() }
            .sortedBy { it.name.lowercase() }
        listing = Listing(folder, modified, list, now)
        return list
    }

    private val posterLock = Any()
    /** Where in a clip its still is taken, and where the clip goes on from after an app (app.js AER_STILL_AT). */
    const val STILL_AT_S = 10L

    /** A still of the clip's first frame as a 1920x1080 JPEG, made once with Android's own decoder and kept in
     *  [cache]. The page shows it while the clip itself is not on screen (on the way out to an app and back),
     *  so the home is never black there; the clip starts from that same frame and fades in over it. (Copying
     *  a frame from the playing clip in the page comes out flat grey on a Shield.) Null if it cannot be made. */
    fun poster(folder: String, name: String, cache: File): File? {
        val f = file(folder, name) ?: return null
        val dir = File(cache, "aerial-posters").apply { mkdirs() }
        val stem = name.replace(Regex("[^A-Za-z0-9._]"), "_") + "~"
        val key = stem + "k" + STILL_AT_S + "-" + f.length() + "-" + f.lastModified() + ".jpg"
        val out = File(dir, key)
        if (out.length() > 0) return out
        synchronized(posterLock) {   // one 4K decode at a time
            if (out.length() > 0) return out
            val r = MediaMetadataRetriever()
            try {
                r.setDataSource(f.absolutePath)
                // The key frame at or before STILL_AT_S (stillAtUs): the clip goes on from that very frame when the
                // home is back. Not the first frame: Apple's aerials open on black and brighten, so the home came
                // back black. (An exact frame between key frames failed while a clip played: the decoder was busy.)
                val atUs = stillAtUs(f)
                val raw: Bitmap? = r.getFrameAtTime(atUs, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                val bmp: Bitmap = raw?.let { if (it.width == 1920 && it.height == 1080) it else Bitmap.createScaledBitmap(it, 1920, 1080, true).also { s -> if (s !== it) it.recycle() } }
                    ?: run { android.util.Log.w("couchtv.aerial", "no frame for $name"); return null }
                val tmp = File(dir, "$key.tmp")
                tmp.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 88, it) }
                bmp.recycle()
                if (!tmp.renameTo(out)) { tmp.delete(); return null }
                // an older still of the same clip (the file was replaced) goes
                dir.listFiles()?.filter { it.name.startsWith(stem) && it.name != key }?.forEach { it.delete() }
                return out
            } catch (e: Throwable) {
                android.util.Log.w("couchtv.aerial", "no still for $name: $e")
                return null
            } finally {
                runCatching { r.release() }
            }
        }
    }

    private val stillAt = java.util.concurrent.ConcurrentHashMap<String, Long>()
    /** The time (µs) of the clip's key frame at or before STILL_AT_S, where its still is; 0 for a short clip. */
    fun stillAtUs(f: File): Long = stillAt.getOrPut(f.path + ":" + f.length()) {
        val x = android.media.MediaExtractor()
        try {
            x.setDataSource(f.path)
            val t = (0 until x.trackCount).firstOrNull { x.getTrackFormat(it).getString(android.media.MediaFormat.KEY_MIME)?.startsWith("video/") == true }
                ?: return@getOrPut 0L
            x.selectTrack(t)
            val dur = runCatching { x.getTrackFormat(t).getLong(android.media.MediaFormat.KEY_DURATION) }.getOrDefault(0L)
            if (dur < STILL_AT_S * 2_000_000L) return@getOrPut 0L
            x.seekTo(STILL_AT_S * 1_000_000L, android.media.MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
            x.sampleTime.coerceAtLeast(0L)
        } catch (_: Throwable) { 0L } finally { runCatching { x.release() } }
    }

    /** The time of the key frame at or before [atUs] (the clip's 1080p copies have one every 2 s). */
    fun syncAtOrBefore(f: File, atUs: Long): Long {
        val x = android.media.MediaExtractor()
        return try {
            x.setDataSource(f.path)
            val t = (0 until x.trackCount).firstOrNull { x.getTrackFormat(it).getString(android.media.MediaFormat.KEY_MIME)?.startsWith("video/") == true }
                ?: return 0L
            x.selectTrack(t)
            x.seekTo(atUs.coerceAtLeast(0L), android.media.MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
            x.sampleTime.coerceAtLeast(0L)
        } catch (_: Throwable) { 0L } finally { runCatching { x.release() } }
    }

    /**
     * The key frame at or before [atSec] of a clip playing as an app opens (at most 2 s back in the 1080p copies), with
     * its time: the copy of the home laid over the page for the way back shows it, so the home does not jump to the clip's 10 s
     * still (a different picture, often brighter: a white flash, then a frozen screen), and the clip goes on from it
     * when the home is back. About 0.6 s on a Shield, made while the app opens; its time is looked up (MediaExtractor) while it decodes. The
     * exact frame on screen (OPTION_CLOSEST) took 2.7 s and failed: the page's own decoder is still held. Kept in
     * [lastFrame] for the page's JPEG ([frame]).
     */
    class Frame(val name: String, val atUs: Long, val bmp: Bitmap)
    // smaller than the screen: the copy is laid over the home for a moment, dimmed, and the clip fades in over it
    private const val FRAME_W = 1280
    private const val FRAME_H = 720
    @Volatile var lastFrame: Frame? = null
    fun grabFrame(folder: String, name: String, atSec: Double): Frame? {
        val f = file(folder, name) ?: return null
        val wantUs = (atSec * 1e6).toLong().coerceAtLeast(0L)
        synchronized(posterLock) {
            var syncUs = -1L
            val sync = Thread { syncUs = syncAtOrBefore(f, wantUs) }.apply { start() }
            val r = MediaMetadataRetriever()
            try {
                r.setDataSource(f.absolutePath)
                val bmp: Bitmap = (if (android.os.Build.VERSION.SDK_INT >= 27) r.getScaledFrameAtTime(wantUs, MediaMetadataRetriever.OPTION_PREVIOUS_SYNC, FRAME_W, FRAME_H)
                    else r.getFrameAtTime(wantUs, MediaMetadataRetriever.OPTION_PREVIOUS_SYNC)) ?: return null
                sync.join(1000)
                if (syncUs < 0) return null
                return Frame(name, syncUs, bmp).also { lastFrame = it }
            } catch (e: Throwable) {
                android.util.Log.w("couchtv.aerial", "no frame of $name at $atSec: $e")
                return null
            } finally {
                runCatching { r.release() }
            }
        }
    }

    /** That frame as a JPEG for the page (AerialServer frame/<clip>?t=): the last grab if it is the one, else a new grab. */
    fun frame(folder: String, name: String, atSec: Double, cache: File): Pair<File, Long>? {
        val wantUs = (atSec * 1e6).toLong().coerceAtLeast(0L)
        val fr = lastFrame?.takeIf { it.name == name && Math.abs(it.atUs - wantUs) < 1000 && !it.bmp.isRecycled }
            ?: grabFrame(folder, name, atSec) ?: return null
        val f = file(folder, name) ?: return null
        val dir = File(cache, "aerial-frames").apply { mkdirs() }
        synchronized(posterLock) {
            val key = name.replace(Regex("[^A-Za-z0-9._]"), "_") + "@" + fr.atUs + "-" + f.length() + ".jpg"
            val out = File(dir, key)
            if (out.length() > 0) return out to fr.atUs
            val tmp = File(dir, "$key.tmp")
            return try {
                tmp.outputStream().use { fr.bmp.compress(Bitmap.CompressFormat.JPEG, 85, it) }
                dir.listFiles()?.filter { it.name != "$key.tmp" }?.forEach { it.delete() }
                if (tmp.renameTo(out)) out to fr.atUs else { tmp.delete(); null }
            } catch (_: Throwable) { tmp.delete(); null }
        }
    }

    /** The file named, only if it is one of the folder's clips. */
    fun file(folder: String, name: String): File? = files(folder).firstOrNull { it.name == name }
}
