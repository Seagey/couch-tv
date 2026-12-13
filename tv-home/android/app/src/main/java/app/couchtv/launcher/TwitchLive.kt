package app.couchtv.launcher

import android.content.Context
import android.content.Intent
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.concurrent.Executor

/**
 * Live now (home.twitch_live): which of the household's Twitch channels are streaming, read off the
 * WebView thread from Twitch's own Helix API with the household's own app key (client credentials).
 * The page asks with its settings (the channels); the answer is the last good one, refreshed at most every
 * 90 seconds. The page never holds the key: it comes from [TwitchKey], the app's own store, and the app
 * token is only ever in memory.
 */
internal class TwitchLive(private val worker: Executor, private val key: () -> Pair<String, String>?) {
    private var answer = """{"state":"loading","live":[]}"""
    private var busy = false
    private var nextAttempt = 0L
    private var settingsKey = ""
    private var clientId = ""
    private var clientSecret = ""
    private var logins: List<String> = emptyList()
    private var token = ""
    private var tokenUntil = 0L
    private val avatars = HashMap<String, String>()   // user id -> profile picture link

    @Synchronized
    fun current(settings: String): String {
        val k = key() ?: return """{"state":"off","live":[]}"""   // no key from apply.sh: the row stays hidden
        if (k.first != clientId || k.second != clientSecret) {
            // a new key (apply.sh again): the token was made with the old one
            clientId = k.first
            clientSecret = k.second
            token = ""; tokenUntil = 0L
            nextAttempt = 0L
        }
        if (settings != settingsKey) {
            if (!take(settings)) return """{"state":"off","live":[]}"""
            settingsKey = settings
            nextAttempt = 0L   // new settings: ask again at once
        }
        if (!busy && SystemClock.elapsedRealtime() >= nextAttempt && clientId.isNotEmpty() && logins.isNotEmpty()) {
            busy = true
            worker.execute(::refresh)
        }
        return answer
    }

    private fun take(settings: String): Boolean {
        return try {
            val j = JSONObject(settings)
            val list = ArrayList<String>()
            val arr = j.optJSONArray("channels") ?: JSONArray()
            for (i in 0 until arr.length()) {
                val name = arr.optString(i).trim().lowercase()
                if (Regex("[a-z0-9_]{1,25}").matches(name) && name !in list) list.add(name)
                if (list.size >= 500) break
            }
            logins = list
            true
        } catch (_: Exception) {
            false
        }
    }

    private fun refresh() {
        val id: String
        val names: List<String>
        synchronized(this) { id = clientId; names = logins }
        var wait = 90_000L
        try {
            val live = JSONArray()
            for (chunk in names.chunked(100)) {
                val q = chunk.joinToString("&") { "user_login=" + URLEncoder.encode(it, "UTF-8") }
                val res = helix(id, "streams?first=100&$q") ?: throw IllegalStateException("no answer")
                val data = res.optJSONArray("data") ?: JSONArray()
                for (i in 0 until data.length()) {
                    val st = data.getJSONObject(i)
                    if (st.optString("type") != "live") continue
                    live.put(JSONObject()
                        .put("uid", st.optString("user_id"))
                        .put("login", st.optString("user_login").lowercase())
                        .put("name", st.optString("user_name"))
                        .put("game", st.optString("game_name"))
                        .put("title", st.optString("title"))
                        .put("viewers", st.optInt("viewer_count"))
                        .put("started", st.optString("started_at"))
                        .put("thumb", st.optString("thumbnail_url")))
                }
            }
            fillAvatars(id, live)
            synchronized(this) { answer = JSONObject().put("state", "ok").put("live", live).toString() }
        } catch (_: Exception) {
            wait = 60_000L
            synchronized(this) {
                if (answer.contains("\"loading\"")) answer = """{"state":"error","live":[]}"""
            }
        } finally {
            synchronized(this) {
                nextAttempt = SystemClock.elapsedRealtime() + wait
                busy = false
            }
        }
    }

    // profile pictures, asked once per channel and kept for as long as the app runs
    private fun fillAvatars(id: String, live: JSONArray) {
        val missing = ArrayList<String>()
        for (i in 0 until live.length()) {
            val uid = live.getJSONObject(i).optString("uid")
            if (uid.isNotEmpty() && !avatars.containsKey(uid)) missing.add(uid)
        }
        for (chunk in missing.chunked(100)) {
            val res = helix(id, "users?" + chunk.joinToString("&") { "id=$it" }) ?: break
            val data = res.optJSONArray("data") ?: break
            for (i in 0 until data.length()) {
                val u = data.getJSONObject(i)
                avatars[u.optString("id")] = u.optString("profile_image_url")
            }
        }
        for (i in 0 until live.length()) {
            val o = live.getJSONObject(i)
            o.put("avatar", avatars[o.optString("uid")] ?: "")
        }
    }

    private fun helix(id: String, path: String): JSONObject? {
        for (attempt in 0..1) {
            val bearer = appToken() ?: return null
            var c: HttpURLConnection? = null
            try {
                c = URL("https://api.twitch.tv/helix/$path").openConnection() as HttpURLConnection
                c.connectTimeout = 8000
                c.readTimeout = 10000
                c.setRequestProperty("Client-Id", id)
                c.setRequestProperty("Authorization", "Bearer $bearer")
                val code = c.responseCode
                if (code == 401 && attempt == 0) { synchronized(this) { token = ""; tokenUntil = 0L }; continue }
                if (code != 200) return null
                val text = c.inputStream.bufferedReader().use { it.readText() }
                if (text.length > 2_000_000) return null
                return JSONObject(text)
            } finally {
                c?.disconnect()
            }
        }
        return null
    }

    // an app access token (client credentials), kept until shortly before it runs out
    private fun appToken(): String? {
        val id: String
        val secret: String
        synchronized(this) {
            if (token.isNotEmpty() && SystemClock.elapsedRealtime() < tokenUntil) return token
            id = clientId; secret = clientSecret
        }
        var c: HttpURLConnection? = null
        try {
            c = URL("https://id.twitch.tv/oauth2/token").openConnection() as HttpURLConnection
            c.connectTimeout = 8000
            c.readTimeout = 10000
            c.requestMethod = "POST"
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
            val body = "client_id=" + URLEncoder.encode(id, "UTF-8") +
                "&client_secret=" + URLEncoder.encode(secret, "UTF-8") + "&grant_type=client_credentials"
            c.outputStream.use { it.write(body.toByteArray()) }
            if (c.responseCode != 200) return null
            val j = JSONObject(c.inputStream.bufferedReader().use { it.readText() })
            val t = j.optString("access_token")
            if (t.isEmpty()) return null
            val life = j.optLong("expires_in", 3600L).coerceIn(300L, 60L * 24 * 3600) * 1000L
            synchronized(this) { token = t; tokenUntil = SystemClock.elapsedRealtime() + life - 120_000L }
            return t
        } catch (_: Exception) {
            return null
        } finally {
            c?.disconnect()
        }
    }
}

/**
 * Live now's Twitch app key, kept in the app's own private store ("twitch"), apart from the page's
 * settings. apply.sh sends it as the "twitch_b64" extra (home-config.py --twitch, from .env); "none",
 * an empty value or one that does not check out takes the kept key away, and Live now answers "off".
 */
internal object TwitchKey {
    private const val STORE = "twitch"
    private val KEY = Regex("[A-Za-z0-9]{10,64}")

    private fun store(ctx: Context) = ctx.applicationContext.getSharedPreferences(STORE, Context.MODE_PRIVATE)

    fun readExtras(ctx: Context, i: Intent) {
        val v = i.getStringExtra("twitch_b64")?.trim() ?: return
        val k = if (v.isEmpty() || v == "none") null else try {
            parse(String(android.util.Base64.decode(v, android.util.Base64.DEFAULT), Charsets.UTF_8))
        } catch (x: Exception) { null }
        val e = store(ctx).edit()
        if (k == null) e.remove("client_id").remove("client_secret")
        else e.putString("client_id", k.first).putString("client_secret", k.second)
        e.commit()
    }

    /** The kept key (client id to secret), or null when there is none. */
    fun get(ctx: Context): Pair<String, String>? {
        val sp = store(ctx)
        val id = sp.getString("client_id", null) ?: return null
        val secret = sp.getString("client_secret", null) ?: return null
        return if (KEY.matches(id) && KEY.matches(secret)) id to secret else null
    }

    /** {"client_id","client_secret"} as home-config.py --twitch makes it, checked; null for anything else. */
    internal fun parse(json: String): Pair<String, String>? = try {
        val j = JSONObject(json)
        val id = j.optString("client_id").trim()
        val secret = j.optString("client_secret").trim()
        if (KEY.matches(id) && KEY.matches(secret)) id to secret else null
    } catch (x: Exception) { null }
}
