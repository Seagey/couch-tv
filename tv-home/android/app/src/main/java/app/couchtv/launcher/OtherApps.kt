package app.couchtv.launcher

import android.content.Context
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import org.json.JSONObject

/**
 * Home settings, Apps, "Show apps not made for TV": apps with an ordinary launcher entry and no TV one
 * (a package installer, a phone app). Off unless the person switches it on; the page keeps the choice
 * with its other settings ({"s": {"other_apps": true}}). The on-TV app has the same file.
 */
object OtherApps {
    const val SETTINGS_KEY = "tvhome.settings"

    fun on(settings: String?): Boolean = settings != null && settings.contains("other_apps") &&
        runCatching { JSONObject(settings).optJSONObject("s")?.opt("other_apps") == true }.getOrDefault(false)

    /** The ones listed only because of the switch: no TV entry, and not always shown. */
    fun added(tv: List<String>, launcher: List<String>, always: Set<String>): Set<String> = launcher.toSet() - tv.toSet() - always

    /** A screen another app may open: not private to its app, and no permission we do not hold. */
    fun opens(c: Context, a: ActivityInfo): Boolean =
        a.exported && (a.permission.isNullOrEmpty() || c.checkSelfPermission(a.permission) == PackageManager.PERMISSION_GRANTED)
}
