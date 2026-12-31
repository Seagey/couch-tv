package app.couchtv.launcher

import java.io.File

/**
 * The app pictures the home draws itself and keeps on disk (filesDir/banners and filesDir/icons).
 * One file per app, named "<package>-<the app's update time>-<format>", so an app update draws it
 * again. A package name has no "-", so "<package>-" starts only that app's files.
 */
object DrawnArt {
    /** The picture, or null when the file is missing or empty (a write that was cut short). */
    fun read(file: File): ByteArray? = if (file.length() > 0) runCatching { file.readBytes() }.getOrNull() else null

    /**
     * Writes the picture whole or not at all, and deletes the app's older pictures: the ones from
     * before an update, and older formats. Without that, every app update left one more file behind.
     */
    fun write(file: File, pkg: String, bytes: ByteArray) {
        file.parentFile?.listFiles()?.filter { it.name.startsWith("$pkg-") && it.name != file.name }?.forEach { it.delete() }
        val tmp = File(file.path + ".tmp")
        tmp.writeBytes(bytes)
        if (!tmp.renameTo(file)) tmp.delete()
    }

    /** Deletes every file in [dir] not named in [keep]: removed apps' pictures and older ones. An empty [keep] deletes nothing. */
    fun sweep(dir: File, keep: Set<String>) {
        if (keep.isEmpty()) return
        dir.listFiles()?.filter { it.name !in keep }?.forEach { it.delete() }
    }
}
