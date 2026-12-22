package app.couchtv.capture

import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import android.webkit.JavascriptInterface
import org.json.JSONArray
import org.json.JSONObject

/**
 * An adapter for an existing key watcher, not another accessibility service. Replayed shell keys have
 * no physical device/scancode and are never recognized again. Only selected physical keys wait.
 */
class CaptureKeys(
    private val load: () -> String?,
    private val save: (String?) -> Unit,
    private val available: () -> Boolean,
    private val armed: () -> Boolean,
    private val trigger: () -> Unit,
    private val replay: (List<CapturePress>) -> Unit,
    private val changed: () -> Unit = {},
    private val replayable: (Int) -> Boolean = { true },
) {
    private val main = Handler(Looper.getMainLooper())
    private var recognizer: CaptureRecognizer? = null
    private var raw: String? = null
    private var global = false
    private var learning: String? = null
    private var learned: CaptureGesture? = null
    private var learnUntil = 0L
    private var lastEvent = 0L
    private var message = ""
    private val observed = mutableListOf<CapturePress>()
    private val learnHeld = mutableSetOf<CaptureKey>()
    private val swallowUp = mutableSetOf<CaptureKey>()
    private var running = false

    @Synchronized fun wantsKeys(): Boolean = available() && (learning != null || config() != null)
    @Synchronized fun globalEnabled(): Boolean = config() != null && global

    private fun config(): CaptureRecognizer? {
        val now = load()
        if (now == raw) return recognizer
        recognizer?.flush()?.replay?.takeIf { it.isNotEmpty() }?.let(replay)
        raw = now
        recognizer = try {
            val o = JSONObject(now ?: "{}")
            global = o.optBoolean("global", false)
            parse(o.optJSONObject("gesture"))?.takeIf { it.keys.all { key -> replayable(key.code) } }?.let { CaptureRecognizer(it) }
        } catch (e: org.json.JSONException) { message = "The saved shortcut is invalid. Learn it again."; null }
        return recognizer
    }

    @Synchronized fun event(e: KeyEvent, reserved: Boolean): Boolean {
        // Android's shell input is a virtual device. This also prevents replay loops.
        if (e.deviceId < 0 || e.scanCode <= 0 || e.keyCode == KeyEvent.KEYCODE_UNKNOWN) return false
        val key = CaptureKey(e.keyCode, e.scanCode)
        if (key in swallowUp) { if (e.action == KeyEvent.ACTION_UP) swallowUp.remove(key); return true }
        if (e.action != KeyEvent.ACTION_DOWN && e.action != KeyEvent.ACTION_UP) return false
        val press = CapturePress(key, e.action == KeyEvent.ACTION_DOWN, e.eventTime, e.repeatCount, e.isCanceled)
        if (!available()) {
            val r = config() ?: return false
            deliver(r.offer(press, false))
            return lastConsume
        }
        val escape = e.keyCode in CaptureGesture.ESCAPE
        if (reserved || escape || !replayable(e.keyCode)) {
            if (learning != null) { cancelLearning(); message = "That button is reserved. Choose another button." }
            config()?.flush()?.replay?.takeIf { it.isNotEmpty() }?.let(replay)
            return false
        }
        if (learning != null) {
            if (e.repeatCount == 0) observed.add(press)
            if (press.down) learnHeld.add(key) else learnHeld.remove(key)
            lastEvent = SystemClock.elapsedRealtime()
            if (observed.size > 32 || e.isCanceled) { cancelLearning(); message = "That gesture could not be learned. Try a shorter one." }
            startTick()
            return true
        }
        val r = config() ?: return false
        deliver(r.offer(press, global || armed()))
        startTick()
        return lastConsume
    }

    private var lastConsume = false
    private fun deliver(r: CaptureRecognizer.Result) {
        lastConsume = r.consume
        if (r.replay.isNotEmpty()) replay(r.replay)
        if (r.fire) trigger()
    }

    private val tick = object : Runnable {
        override fun run() {
            synchronized(this@CaptureKeys) {
                if (!running) return
                val now = SystemClock.elapsedRealtime()
                if (learning != null && (now >= learnUntil || (observed.isNotEmpty() && learnHeld.isEmpty() && now - lastEvent >= 700))) {
                    learned = CaptureLearning.observed(learning!!, observed)
                    message = if (learned != null) "Gesture observed. Save to enable it." else "That gesture was not reported. Try another button or the countdown."
                    swallowUp.addAll(learnHeld); learnHeld.clear(); learning = null
                }
                config()?.let { deliver(if (available() && (global || armed())) it.tick(now) else it.flush()) }
                main.postDelayed(this, 40)
            }
        }
    }

    private fun startTick() { if (!running) { running = true; main.postDelayed(tick, 40) } }
    @Synchronized fun disconnect() {
        running = false; main.removeCallbacks(tick)
        config()?.flush()?.replay?.takeIf { it.isNotEmpty() }?.let(replay)
        if (learning != null || learned != null) message = "The key watcher disconnected. Start learning again."
        cancelLearning()
    }

    private fun cancelLearning() { swallowUp.addAll(learnHeld); learnHeld.clear(); observed.clear(); learning = null; learned = null }

    inner class Page {
        @JavascriptInterface fun captureShortcutStart(kind: String): String = synchronized(this@CaptureKeys) {
            if (!available()) return@synchronized error("The existing key watcher is not available. Use the countdown, or switch the compatible watcher on in Accessibility.")
            if (kind !in setOf("single", "double", "long", "sequence", "chord")) return@synchronized error("Choose a supported gesture.")
            cancelLearning()
            learning = kind; learnUntil = SystemClock.elapsedRealtime() + 15_000; lastEvent = 0
            message = "Press the gesture now. Home, Back, power and existing app buttons are left alone."
            startTick(); changed(); state()
        }

        fun showSetup(a: android.app.Activity) {
            if (!available()) {
                android.app.AlertDialog.Builder(a).setTitle("Screenshot shortcut")
                    .setMessage("A compatible existing key watcher and connected TV link are needed. The plain on-TV APK and Google Play version cannot add this shortcut. Use the 10-second countdown instead.")
                    .setPositiveButton("OK", null).show()
                return
            }
            val page = Page()
            val kinds = arrayOf("single", "double", "long", "sequence", "chord")
            val labels = arrayOf("Single press", "Double press", "Long press", "Short sequence (2–4 buttons)", "Reported combination (2–4 buttons)")
            android.app.AlertDialog.Builder(a).setTitle("Learn a screenshot shortcut")
                .setItems(labels) { _, n ->
                    page.captureShortcutStart(kinds[n])
                    val text = android.widget.TextView(a).apply { setPadding(32, 24, 32, 24); textSize = 20f }
                    val dialog = android.app.AlertDialog.Builder(a).setTitle(labels[n]).setView(text)
                        .setPositiveButton("Use only while armed", null).setNeutralButton("Always available…", null)
                        .setNegativeButton("Cancel") { _, _ -> page.captureShortcutCancel() }.create()
                    val poll = object : Runnable {
                        override fun run() {
                            if (!dialog.isShowing) return
                            synchronized(this@CaptureKeys) {
                                val g = learned
                                text.text = message + if (g == null) "" else "\n\n" + g.keys.joinToString(" → ") {
                                    val label = when (it.code) { 183 -> "Red"; 184 -> "Green"; 185 -> "Yellow"; 186 -> "Blue"
                                        else -> KeyEvent.keyCodeToString(it.code).removePrefix("KEYCODE_").replace('_', ' ') }
                                    "$label (code ${it.code}, scan ${it.scan})"
                                }
                                dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).isEnabled = g != null
                                dialog.getButton(android.app.AlertDialog.BUTTON_NEUTRAL).isEnabled = g != null
                            }
                            main.postDelayed(this, 150)
                        }
                    }
                    dialog.setOnDismissListener { main.removeCallbacks(poll); page.captureShortcutCancel() }
                    dialog.setOnShowListener {
                        dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                            val r = JSONObject(page.captureShortcutSave(false))
                            if (r.optBoolean("ok")) dialog.dismiss() else text.text = r.optString("error")
                        }
                        dialog.getButton(android.app.AlertDialog.BUTTON_NEUTRAL).setOnClickListener {
                            android.app.AlertDialog.Builder(a).setTitle("Enable outside armed captures?")
                                .setMessage("This button gesture will take a screenshot in other apps too. An incomplete gesture is replayed, which briefly delays its normal action. A pending picture is never replaced without confirmation. Test your remote first; Home, Back and power stay unchanged.")
                                .setPositiveButton("Enable everywhere") { _, _ ->
                                    val r = JSONObject(page.captureShortcutSave(true))
                                    if (r.optBoolean("ok")) dialog.dismiss() else text.text = r.optString("error")
                                }.setNegativeButton("Keep armed only", null).show()
                        }
                        poll.run()
                    }
                    dialog.show()
                }
                .setNeutralButton("Turn shortcut off") { _, _ -> page.captureShortcutClear() }
                .setNegativeButton("Cancel", null).show()
        }
        @JavascriptInterface fun captureShortcutState(): String = synchronized(this@CaptureKeys) { state() }
        @JavascriptInterface fun captureShortcutSave(global: Boolean): String = synchronized(this@CaptureKeys) {
            val g = learned ?: return@synchronized error("Observe a complete gesture before saving.")
            save(JSONObject().put("global", global).put("gesture", json(g)).toString())
            config(); learned = null; message = if (global) "Shortcut enabled everywhere. Turn it off here at any time." else "Shortcut enabled only while a capture is armed."
            changed(); state()
        }
        @JavascriptInterface fun captureShortcutCancel(): String = synchronized(this@CaptureKeys) { cancelLearning(); changed(); state() }
        @JavascriptInterface fun captureShortcutClear(): String = synchronized(this@CaptureKeys) {
            cancelLearning(); save(null); config(); message = "Screenshot shortcut is off."; changed(); state()
        }
    }

    fun showSetup(a: android.app.Activity) = Page().showSetup(a)

    @Synchronized private fun state(): String = JSONObject().put("ok", true).put("available", available())
        .put("learning", learning ?: JSONObject.NULL).put("observed", learned?.let { json(it) } ?: JSONObject.NULL)
        .put("gesture", config()?.gesture?.let { json(it) } ?: JSONObject.NULL).put("global", global)
        .put("message", message).toString()
    private fun error(s: String) = JSONObject().put("ok", false).put("error", s).toString()

    companion object {
        fun json(g: CaptureGesture) = JSONObject().put("kind", g.kind).put("keys", JSONArray().also { a ->
            g.keys.forEach { a.put(JSONObject().put("keycode", it.code).put("scancode", it.scan)) }
        })
        fun parse(o: JSONObject?): CaptureGesture? {
            o ?: return null
            val a = o.optJSONArray("keys") ?: return null
            if (a.length() !in 1..4) return null
            val g = CaptureGesture(o.optString("kind"), (0 until a.length()).map {
                val k = a.getJSONObject(it); CaptureKey(k.optInt("keycode", -1), k.optInt("scancode", -1))
            })
            return g.takeIf { it.valid() }
        }

        /** Shell input emits balanced taps (or a long press); hardware releases stay suppressed by the recognizer. */
        fun replayCommands(events: List<CapturePress>): String {
            val downs = linkedMapOf<CaptureKey, CapturePress>(); val commands = mutableListOf<String>()
            fun command(p: CapturePress, until: Long) {
                commands += "input keyevent ${if (until - p.at >= CaptureRecognizer.LONG_MS) "--longpress " else ""}${p.key.code}"
            }
            events.forEach { e -> if (e.down && e.repeat == 0) downs[e.key] = e else if (!e.down) downs.remove(e.key)?.let { command(it, e.at) } }
            downs.values.forEach { command(it, it.at) }
            return commands.joinToString("; ")
        }
    }
}
