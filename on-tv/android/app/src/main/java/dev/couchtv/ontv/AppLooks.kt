package dev.couchtv.ontv

import org.json.JSONObject

/**
 * Your own name and icon on an app tile (#320): Home settings' "app_looks", set with the TV remote (hold OK on
 * an app, Name and icon) or the phone's Arrange apps. {"<package>": {"name": "PS5", "icon": "ps5"}}. The same
 * rules as the bridge (bridge/config.py app_looks) and the home itself (tv-home/web/app.js appLooks): a name
 * of up to 30 characters and only the input tiles' icons. No pictures come this way: those are config.json's
 * alone (home.app_looks[].image, a file inside the TV app), and this app has no config.json.
 */
object AppLooks {
    /** The dock tile pictures the home draws for an input (docs/CONFIG.md, home.inputs), also an app's own icon. */
    val ICONS = setOf("hdmi", "cable", "pc", "ps5", "xbox", "switch")
    const val MAX = 60
    private val KEY = Regex("[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}")

    fun clean(raw: JSONObject): JSONObject {
        val out = JSONObject()
        for (pkg in raw.keys()) {
            if (out.length() >= MAX) break
            if (!KEY.matches(pkg)) continue
            val item = raw.opt(pkg) as? JSONObject ?: continue
            val o = JSONObject()
            val name = (item.opt("name") as? String)?.trim()?.split(Regex("\\s+"))?.joinToString(" ")?.take(30).orEmpty()
            if (name.isNotEmpty()) o.put("name", name)
            val icon = item.opt("icon") as? String
            if (icon != null && icon in ICONS) o.put("icon", icon)
            out.put(pkg, o)
        }
        return out
    }
}
