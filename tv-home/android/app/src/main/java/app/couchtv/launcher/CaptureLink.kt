package app.couchtv.launcher

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.KeyEvent
import android.widget.Toast
import app.couchtv.capture.CaptureKeys
import app.couchtv.capture.CaptureFailure
import app.couchtv.capture.CaptureLifecycle
import app.couchtv.capture.CaptureWeb
import app.couchtv.capture.CaptureWeb.readBytesBounded
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.Semaphore

/** The computer remains the capture engine. This link and its countdown observer outlive the home WebView. */
internal object CaptureLink {
    private lateinit var app: Context
    private val worker = Executors.newSingleThreadScheduledExecutor()
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var initialized = false
    @Volatile private var armed: JSONObject? = null
    @Volatile private var armedUntil = 0L
    @Volatile private var armedHintAt = 0L
    @Volatile private var until = 0L
    private var pollFailed = false
    private val capturing = AtomicBoolean(false)
    private val replaySlots = Semaphore(16)
    private val prefs get() = app.getSharedPreferences("home", Context.MODE_PRIVATE)
    fun base(): String? = CaptureWeb.trustedBase(prefs.getString("bridge", null))
    fun tv(): String = prefs.getString("tv", "") ?: ""
    fun key(): String = prefs.getString("pairing_key", "") ?: ""

    val keys by lazy {
        CaptureKeys({ prefs.getString("capture_shortcut", null) }, { prefs.edit().apply { if (it == null) remove("capture_shortcut") else putString("capture_shortcut", it) }.apply() },
            { initialized && KeyWatch.connected && base() != null }, { armed != null && SystemClock.elapsedRealtime() < armedUntil },
            { captureFromGesture() },
            { events ->
                val command = CaptureKeys.replayCommands(events)
                if (command.isNotEmpty() && !replaySlots.tryAcquire()) {
                    error("Too many button presses to replay. Try a slower shortcut.", IllegalStateException("Replay busy"))
                } else if (command.isNotEmpty()) worker.execute {
                    try {
                        val downs = linkedMapOf<app.couchtv.capture.CaptureKey, app.couchtv.capture.CapturePress>()
                        events.forEach { e ->
                            if (e.down && e.repeat == 0) downs[e.key] = e
                            else if (!e.down) downs.remove(e.key)?.let { replayKey(it.key.code, e.at - it.at >= 650) }
                        }
                        downs.values.forEach { replayKey(it.key.code, false) }
                    } catch (e: Exception) { error("The incomplete shortcut could not be replayed. Check the home computer.", e) }
                    finally { replaySlots.release() }
                }
            }, replayable = { code ->
                KeyEvent.keyCodeToString(code).removePrefix("KEYCODE_") in REPLAY_KEYS
            })
    }

    @Synchronized fun ensure(c: Context) {
        app = c.applicationContext
        until = SystemClock.elapsedRealtime() + 180_000
        if (initialized) return
        initialized = true
        worker.scheduleWithFixedDelay({
            if (SystemClock.elapsedRealtime() > until && !keys.wantsKeys()) return@scheduleWithFixedDelay
            try {
                if (base() == null) return@scheduleWithFixedDelay
                val started = SystemClock.elapsedRealtime()
                val s = request("GET", "/api/captures")
                pollFailed = false
                if (started >= armedHintAt) {
                    armed = s.optJSONObject("armed")
                    armedUntil = armed?.optLong("expires_at")?.let { expiry ->
                        SystemClock.elapsedRealtime() + (expiry - System.currentTimeMillis()).coerceIn(0, 120_000)
                    } ?: 0L
                }
            } catch (e: Exception) {
                // Do not repeatedly toast a sleeping computer; the next explicit action reports its failure.
                if (!pollFailed) Log.w("couchtv.capture", "Capture status unavailable; shortcuts are unarmed", e)
                pollFailed = true
                armed = null
            }
        }, 0, 750, TimeUnit.MILLISECONDS)
    }

    fun noteArmed(expiresAt: Long) {
        armedHintAt = SystemClock.elapsedRealtime()
        armedUntil = armedHintAt + (expiresAt - System.currentTimeMillis()).coerceIn(0, 120_000)
        armed = JSONObject().put("expires_at", expiresAt)
        until = maxOf(until, armedHintAt + 180_000)
    }

    fun captureAfterDismissal(replace: String?) {
        if (!capturing.compareAndSet(false, true)) { error("A picture is already being taken.", IllegalStateException("Capture busy")); return }
        worker.execute { try { capture(replace) } finally { capturing.set(false) } }
    }
    private fun captureFromGesture() {
        if (!capturing.compareAndSet(false, true)) return
        worker.execute {
            try {
                // Refresh before acting: an expired/cancelled arm may not authorize replacing an image.
                val s = request("GET", "/api/captures")
                val body = gestureRequest(s, keys.globalEnabled()) ?: return@execute
                capture(body)
            } catch (e: Exception) { error("Could not take the screenshot: ${e.message}", e) }
            finally { capturing.set(false) }
        }
    }
    private fun capture(replace: String?) {
        capture(JSONObject().put("action", "capture").put("preview_on_tv", false).also {
            if (replace != null) it.put("replace", replace)
        })
    }

    internal fun gestureRequest(status: JSONObject, global: Boolean): JSONObject? {
        val a = status.optJSONObject("armed")
        if (a == null && !global) return null
        return JSONObject().put("action", "capture").put("preview_on_tv", false).also { body ->
            if (a != null) {
                val id = (a.opt("id") as? String)?.takeIf { it.isNotBlank() }
                    ?: throw CaptureFailure(409, CaptureLifecycle.CANCELLED,
                        "This host cannot validate the armed capture. Update it before using an armed shortcut.")
                body.put("arm_id", id)
                status.optJSONObject("capture")?.optString("id")?.takeIf { it.isNotEmpty() }?.let { body.put("replace", it) }
            }
        }
    }

    private fun capture(body: JSONObject) {
        try {
            val s = request("POST", "/api/captures", body)
            if (s.optJSONObject("capture")?.optString("id").isNullOrEmpty()) throw java.io.IOException("No picture returned.")
            armed = null
            main.post { CaptureActivity.open(app) }
        } catch (e: Exception) { error("Could not take the screenshot: ${e.message}", e) }
    }

    private fun replayKey(code: Int, hold: Boolean) {
        request("POST", "/api/key", JSONObject().put("key", KeyEvent.keyCodeToString(code)).put("hold", hold))
    }

    private fun request(method: String, path: String, body: JSONObject? = null): JSONObject {
        val base = base() ?: throw java.io.IOException("No trusted home-computer address is configured.")
        val tv = tv()
        val url = "$base$path" + if (tv.isNotEmpty()) "?tv=${URLEncoder.encode(tv, "UTF-8")}" else ""
        val c = URL(url).openConnection() as HttpURLConnection
        c.requestMethod = method; c.connectTimeout = 4000; c.readTimeout = 25_000; c.instanceFollowRedirects = false
        key().takeIf { it.isNotEmpty() }?.let { c.setRequestProperty("Authorization", "Bearer $it") }
        try {
            if (body != null) {
                c.doOutput = true; c.setRequestProperty("Content-Type", "application/json")
                c.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val status = c.responseCode
            val stream = if (status in 200..299) c.inputStream else c.errorStream
            val obj = stream?.use { JSONObject(it.readBytesBounded(128 * 1024).toString(Charsets.UTF_8)) }
                ?: throw java.io.IOException("HTTP $status")
            if (status !in 200..299 || !obj.optBoolean("ok")) throw java.io.IOException(obj.optString("error", "HTTP $status"))
            return obj
        } finally { c.disconnect() }
    }

    private fun error(message: String, e: Exception) {
        Log.w("couchtv.capture", message, e)
        main.post { Toast.makeText(app, message, Toast.LENGTH_LONG).show() }
    }

    private val REPLAY_KEYS = setOf("DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT", "DPAD_CENTER",
        "VOLUME_UP", "VOLUME_DOWN", "VOLUME_MUTE", "MENU", "SEARCH", "CAPTIONS", "CHANNEL_UP", "CHANNEL_DOWN",
        "MEDIA_PLAY", "MEDIA_PAUSE", "MEDIA_PLAY_PAUSE", "MEDIA_STOP", "MEDIA_NEXT", "MEDIA_PREVIOUS",
        "MEDIA_REWIND", "MEDIA_FAST_FORWARD", "PROG_RED", "PROG_GREEN", "PROG_YELLOW", "PROG_BLUE",
        "BUTTON_A", "BUTTON_B", "BUTTON_X", "BUTTON_Y", "APP_SWITCH", "ALL_APPS", "BOOKMARK",
        "MOVE_HOME", "MOVE_END", "PAGE_UP", "PAGE_DOWN", "ENTER", "SPACE", "TAB",
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9")
}
