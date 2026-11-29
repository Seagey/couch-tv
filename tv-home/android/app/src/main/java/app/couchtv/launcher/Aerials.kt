package app.couchtv.launcher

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

    private fun files(folder: String): List<File> {
        val dir = File(folder)
        if (!folder.startsWith("/") || folder.contains("..")) return emptyList()
        return (dir.listFiles() ?: return emptyList())
            .filter { it.isFile && VIDEO.matches(it.name) && it.canRead() }
            .sortedBy { it.name.lowercase() }
    }

    /** The file named, only if it is one of the folder's clips. */
    fun file(folder: String, name: String): File? = files(folder).firstOrNull { it.name == name }
}
