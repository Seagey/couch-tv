package dev.couchtv.ontv

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.widget.Toast
import app.couchtv.capture.CaptureFailure
import app.couchtv.capture.CaptureKeys
import app.couchtv.capture.CaptureLifecycle
import app.couchtv.capture.Png
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.URLEncoder
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.Semaphore

/** The foreground bridge service, not HomeActivity's WebView, owns all capture timers and bytes. */
internal class CaptureHost(private val ctx: Context, private val port: () -> Int) {
    val state = CaptureLifecycle(SystemClock::elapsedRealtime)
    private val timer = Executors.newSingleThreadScheduledExecutor()
    private val worker = Executors.newSingleThreadExecutor()
    @Volatile private var closed = false
    @Volatile private var captureThread: Thread? = null
    @Volatile private var lastError: String? = null
    private val main = Handler(Looper.getMainLooper())
    private val ticker = timer.scheduleWithFixedDelay({
        try {
            state.current()
            state.trigger(dueOnly = true)?.let { ticket -> submit(ticket) }
        } catch (e: Exception) { report(e) }
    }, 200, 200, TimeUnit.MILLISECONDS)

    fun supported() = PlayRules.screenshots(BuildConfig.FLAVOR)
    private fun ready() {
        if (!supported()) throw CaptureFailure(409, "capture_unsupported", "Screenshots are not included in the Google Play version.")
        if (!Adb.connected) throw CaptureFailure(503, "capture_unready", "The TV's existing key connection is not connected. Connect it in Phone remote, Set it up first.")
    }

    fun status(): JSONObject {
        val supported = supported()
        val reason = when { !supported -> "Screenshots are not included in the Google Play version."
            !Adb.connected -> "The TV's existing key connection is not connected."
            else -> "" }
        return JSONObject().put("ok", true).put("capabilities", JSONObject().put("supported", supported)
            .put("ready", supported && Adb.connected).put("reason", reason)
            .put("shortcuts", supported && Variant.hasWatch && WatchService.connected).put("preview", supported))
            .put("capture", state.current()?.let { metadata(it, true) } ?: JSONObject.NULL)
            .put("armed", state.armed()?.let { JSONObject().put("id", it.id).put("expires_at", it.expiresAt).put("due_at", it.dueAt ?: JSONObject.NULL).put("preview_on_tv", it.preview) } ?: JSONObject.NULL)
            .put("last_error", lastError ?: JSONObject.NULL)
    }

    fun metadata(i: CaptureLifecycle.Image, owner: Boolean): JSONObject = JSONObject()
        .put("id", i.id).put("created_at", i.createdAt).put("expires_at", i.expiresAt)
        .put("width", i.width).put("height", i.height).put("mime", "image/png").also { o ->
            if (owner) App.lanAddress()?.takeIf { !it.startsWith("127.") && it != "::1" }?.let {
                o.put("share_url", "http://$it:${port()}/capture#capture=${i.id}&share=${i.nonce}&tv=${URLEncoder.encode(Store.TV_ID, "UTF-8")}")
            }
        }

    fun action(b: JSONObject): JSONObject {
        val replace = if (b.has("replace") && !b.isNull("replace")) b.optString("replace") else null
        when (b.optString("action")) {
            "capture" -> {
                val armId = if (b.has("arm_id")) b.opt("arm_id") as? String ?: "" else null
                ready()
                take(state.begin(replace, b.optBoolean("preview_on_tv", false), armId))
            }
            "arm" -> {
                ready()
                if (!b.has("countdown") || b.opt("countdown") !is Number) throw CaptureFailure(400, "capture_countdown", "Choose no countdown or 10 seconds.")
                val count = b.getInt("countdown")
                if (b.getDouble("countdown") != count.toDouble()) throw CaptureFailure(400, "capture_countdown", "Choose no countdown or 10 seconds.")
                state.arm(count, replace, b.optBoolean("preview_on_tv", true)); lastError = null
            }
            "cancel" -> cancel()
            else -> throw CaptureFailure(400, "capture_action", "Choose capture, arm or cancel.")
        }
        return status()
    }

    fun trigger() {
        try {
            ready()
            val ticket = state.trigger(global = Captures.keys.globalEnabled()) ?: return
            submit(ticket)
        } catch (e: Exception) { report(e, true) }
    }

    fun captureAfterDismissal(replace: String?) {
        try { ready(); submit(state.begin(replace, true)) } catch (e: Exception) { report(e, true) }
    }

    private fun submit(ticket: CaptureLifecycle.Ticket) {
        if (closed) { state.failed(ticket); return }
        worker.submit { try { take(ticket) } catch (e: Exception) { report(e, true) } }
    }

    private fun take(ticket: CaptureLifecycle.Ticket) {
        try {
            captureThread = Thread.currentThread()
            if (!state.active(ticket)) throw CaptureFailure(409, CaptureLifecycle.CANCELLED, "The capture was cancelled.")
            ready()
            val bytes = Tv.screenshot()
            Png.check(bytes)
            // Validate actual decoding too, without retaining a second full-size bitmap.
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0 || bounds.outMimeType != "image/png")
                throw CaptureFailure(502, "capture_invalid", "The TV returned an unreadable PNG picture.")
            val probe = BitmapFactory.Options().apply { inSampleSize = 8 }
            val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, probe)
                ?: throw CaptureFailure(502, "capture_invalid", "The TV returned an unreadable PNG picture.")
            bitmap.recycle()
            val image = state.complete(ticket, bytes)
            lastError = null
            if (ticket.preview) main.post {
                if (!closed && state.current()?.id == image.id) CaptureActivity.open(ctx)
            }
        } catch (e: Exception) {
            val cancelled = !state.active(ticket)
            state.failed(ticket)
            if (cancelled || e is InterruptedException) throw CaptureFailure(409, CaptureLifecycle.CANCELLED, "The capture was cancelled.")
            if (e is CaptureFailure || e is ApiError) throw e
            throw CaptureFailure(502, "capture_failed", "The TV screenshot failed: ${e.message ?: e.javaClass.simpleName}")
        } finally {
            captureThread = null
            Thread.interrupted()
        }
    }

    fun finish(id: String) { state.finish(id); captureThread?.interrupt() }
    fun cancel() { state.cancel(); captureThread?.interrupt(); lastError = null }
    fun close() { closed = true; ticker.cancel(false); state.close(); captureThread?.interrupt(); timer.shutdownNow(); worker.shutdownNow() }
    private fun report(e: Exception, visible: Boolean = false) {
        if (closed || e is InterruptedException || (e is CaptureFailure && e.key == CaptureLifecycle.CANCELLED)) return
        lastError = e.message ?: "The screenshot failed."
        Log.w("couchtv.capture", "Capture failed", e)
        if (visible) main.post { Toast.makeText(ctx, lastError, Toast.LENGTH_LONG).show() }
    }

    companion object {
        fun compact(): ByteArray {
            val png = Tv.screenshot()
            Png.check(png)
            val options = BitmapFactory.Options().apply { inSampleSize = 2 }
            val src = BitmapFactory.decodeByteArray(png, 0, png.size, options)
                ?: throw CaptureFailure(502, "capture_invalid", "The TV returned an unreadable picture.")
            var resized: Bitmap? = null
            try {
                val bitmap = if (src.width > 960) Bitmap.createScaledBitmap(src, 960, maxOf(1, src.height * 960 / src.width), true).also { resized = it } else src
                val out = ByteArrayOutputStream()
                if (!bitmap.compress(Bitmap.CompressFormat.JPEG, 75, out)) throw CaptureFailure(502, "capture_invalid", "The picture could not be made smaller.")
                return out.toByteArray()
            } finally { resized?.recycle(); src.recycle() }
        }
    }
}

internal object Captures {
    @Volatile var host: CaptureHost? = null
    private val replayWorker = Executors.newSingleThreadExecutor()
    private val replaySlots = Semaphore(16)
    val keys by lazy {
        CaptureKeys({ Store.str("capture_shortcut") }, { Store.putStr("capture_shortcut", it) },
            { host != null && PlayRules.screenshots(BuildConfig.FLAVOR) && Variant.hasWatch && WatchService.connected && Adb.connected },
            { host?.state?.armed() != null }, { host?.trigger() },
            { events ->
                val command = CaptureKeys.replayCommands(events)
                if (command.isNotEmpty() && !replaySlots.tryAcquire()) {
                    Log.w("couchtv.capture", "Replay queue is full")
                    Handler(Looper.getMainLooper()).post { Toast.makeText(Store.context(), "Too many button presses to replay. Try a slower shortcut.", Toast.LENGTH_LONG).show() }
                } else if (command.isNotEmpty()) replayWorker.execute {
                    try { Adb.shell(command) } catch (e: Exception) {
                        Log.w("couchtv.capture", "Could not replay the incomplete shortcut", e)
                        Handler(Looper.getMainLooper()).post { Toast.makeText(Store.context(), "The button could not be replayed. Check the TV connection.", Toast.LENGTH_LONG).show() }
                    } finally { replaySlots.release() }
                }
            }, { WatchService.keyFilterChanged() })
    }
}
