package app.couchtv.launcher

import android.app.Notification
import android.app.PendingIntent
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.Drawable
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.ConcurrentHashMap

/**
 * The recommendation cards apps post as notifications (Netflix posts a batch, and Fire TV's own home reads
 * the same ones), for Keep watching on a TV whose apps put nothing in Watch Next (#122, #183).
 *
 * Off until notification access is granted to this service (docs/CONFIG.md, "Apps' picks on a Fire TV"):
 *   adb shell cmd notification allow_listener app.couchtv.launcher/app.couchtv.launcher.AppPicksListener
 * or `APP_PICKS=1 sh tv-home/tools/apply.sh`. Without it this class holds nothing and the page gets no cards.
 * Local only: nothing is sent anywhere, and only a notification whose category is "recommendation" is read
 * (its title, its text and its picture, never a message or an ongoing one). Netflix takes a batch back soon
 * after posting it, so the newest few picks of each app are kept after the notification goes.
 *
 * shortcut: the picks live in memory, so a restart of the app or the TV empties them until the apps post
 * again (the listener also reads the notifications still showing when it connects). Keep them on disk if
 * that turns out to be too empty on a real Fire TV.
 */
object AppPicks {
    const val PREFIX = "nt:"
    /** The newest picks kept for each app, and in all. The page shows watch_next_per_app of them. */
    const val PER_APP = 10
    const val MAX = 60
    private const val PICTURE_W = 336

    /** One pick: [id] is the same for the same app and title, [at] when it was posted, [art] whether a picture is held. */
    data class Pick(val id: String, val pkg: String, val title: String, val text: String, val at: Long, val art: Boolean)

    private val picks = ArrayList<Pick>()   // oldest first; lock on it
    private val pictures = ConcurrentHashMap<String, ByteArray>()
    private val intents = ConcurrentHashMap<String, PendingIntent>()
    @Volatile var connected = false

    /** A notification counts when an app posts it as a recommendation with a title, and it is not this app's own. */
    fun counts(category: String?, pkg: String, title: CharSequence?, own: String): Boolean =
        category == Notification.CATEGORY_RECOMMENDATION && pkg != own && !title.isNullOrBlank()

    /** Stable per app and title. A full SHA-1, so two titles never share an id (a 32-bit hash could). */
    fun idOf(pkg: String, title: String): String = PREFIX + java.security.MessageDigest.getInstance("SHA-1")
        .digest((pkg + "\n" + title).toByteArray()).joinToString("") { "%02x".format(it) }

    /** Adds [p] as the newest, replacing an older copy of it, and keeps the newest [perApp] of its app and [max] in all. Returns the ids dropped. */
    fun remember(list: MutableList<Pick>, p: Pick, perApp: Int = PER_APP, max: Int = MAX): List<String> {
        val dropped = ArrayList<String>()
        list.removeAll { it.id == p.id }
        list.add(p)
        while (list.count { it.pkg == p.pkg } > perApp) list.removeAt(list.indexOfFirst { it.pkg == p.pkg }).also { dropped.add(it.id) }
        while (list.size > max) list.removeAt(0).also { dropped.add(it.id) }
        return dropped
    }

    /**
     * The picks as Keep watching cards, the shape of a Watch Next row ("wn": true, so OK opens it with
     * openWatchNext), newest first, at most [perApp] from any one app. The text line stands in for the episode.
     */
    fun cards(list: List<Pick>, perApp: Int, label: (String) -> String, art: (Pick) -> String): JSONArray {
        val out = JSONArray()
        val per = HashMap<String, Int>()
        for (p in list.sortedByDescending { it.at }) {
            val n = (per[p.pkg] ?: 0) + 1
            if (n > perApp) continue
            per[p.pkg] = n
            out.put(JSONObject().apply {
                put("id", p.id)
                put("wn", true)
                put("pick", true)
                put("title", p.title)
                put("episode_title", p.text)
                if (p.art) put("backdrop", art(p))
                put("app", JSONObject().put("package", p.pkg).put("name", label(p.pkg)))
                put("package", p.pkg)
                put("engaged", p.at)
            })
        }
        return out
    }

    fun snapshot(): List<Pick> = synchronized(picks) { ArrayList(picks) }
    fun picture(id: String): ByteArray? = pictures[id]
    fun intent(id: String): PendingIntent? = intents[id]
    fun pkgOf(id: String): String? = synchronized(picks) { picks.firstOrNull { it.id == id }?.pkg }

    /** Never throws: another app's notification must not take the home down. */
    internal fun take(ctx: Context, s: StatusBarNotification): Boolean = try {
        val n = s.notification
        val title = n?.extras?.getCharSequence(Notification.EXTRA_TITLE)
        if (n == null || !counts(n.category, s.packageName, title, ctx.packageName)) false
        else {
            val id = idOf(s.packageName, title.toString())
            val jpg = picture(ctx, n)?.let { jpeg(it) }
            val p = Pick(id, s.packageName, title.toString(), n.extras.getCharSequence(Notification.EXTRA_TEXT)?.toString() ?: "",
                s.postTime, jpg != null)
            // a repost replaces both: no picture or no link this time means none is kept from before
            if (jpg != null) pictures[id] = jpg else pictures.remove(id)
            n.contentIntent?.let { intents[id] = it } ?: intents.remove(id)
            synchronized(picks) { remember(picks, p) }.forEach { pictures.remove(it); intents.remove(it) }
            true
        }
    } catch (e: Throwable) { false }   // includes OutOfMemoryError from a huge picture

    private fun picture(ctx: Context, n: Notification): Bitmap? = try {
        (n.extras.getParcelable(Notification.EXTRA_PICTURE) as? Bitmap)
            ?: n.getLargeIcon()?.let { bitmap(it.loadDrawable(ctx)) }
    } catch (e: Throwable) { null }   // no picture beats no pick

    private fun bitmap(d: Drawable?): Bitmap? {
        if (d == null) return null
        if (d is BitmapDrawable) return d.bitmap
        val w = d.intrinsicWidth.coerceAtLeast(1)
        val h = d.intrinsicHeight.coerceAtLeast(1)
        return Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { d.setBounds(0, 0, w, h); d.draw(Canvas(it)) }
    }

    private fun jpeg(b: Bitmap): ByteArray {
        val s = if (b.width > PICTURE_W) Bitmap.createScaledBitmap(b, PICTURE_W, (b.height * PICTURE_W / b.width).coerceAtLeast(1), true) else b
        return ByteArrayOutputStream().also { s.compress(Bitmap.CompressFormat.JPEG, 85, it) }.toByteArray()
    }
}

/** The service Android binds once notification access is granted. Does nothing else. */
class AppPicksListener : NotificationListenerService() {
    override fun onListenerConnected() {
        AppPicks.connected = true
        try { activeNotifications?.forEach { AppPicks.take(this, it) } } catch (_: RuntimeException) {}
    }

    override fun onListenerDisconnected() { AppPicks.connected = false }

    override fun onNotificationPosted(s: StatusBarNotification) { AppPicks.take(this, s) }
}
