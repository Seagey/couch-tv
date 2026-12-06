package dev.couchtv.ontv

import android.os.SystemClock
import android.view.InputDevice
import android.view.InputEvent
import android.view.KeyCharacterMap
import android.view.KeyEvent
import android.view.ViewConfiguration

/**
 * Fast key presses for the phone remote.
 *
 * `input keyevent` starts a new Java process for every press. On a TV with 1 GB of memory that took
 * 1.0 to 1.7 s per press (a Changhong AI PONT, Android TV 11, measured Dec 2026), so the phone remote
 * felt about 3 s behind. KeyPump is started once, inside the key shell, as ADB's shell user:
 *
 *   CLASSPATH=<this app's apk> app_process /system/bin dev.couchtv.ontv.KeyPump
 *
 * It then reads the same lines Adb.quick() writes ("input keyevent [--longpress] KEY ...") from its
 * standard input and injects the keys itself, the way `input` does, without starting anything new.
 * A line it cannot handle runs through `sh -c` as before, and if it cannot start at all, or stops,
 * the key shell carries on as a plain shell and every press goes the old way (Adb.openKeyShell).
 */
object KeyPump {
    /** What a line asks for, or null when it is not a key line KeyPump handles itself. */
    data class Keys(val longPress: Boolean, val keys: List<String>)

    /** Plain parsing, no Android: tested in KeyPumpTest. */
    fun parse(line: String): Keys? {
        val words = line.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.size < 3 || words[0] != "input" || words[1] != "keyevent") return null
        var rest = words.drop(2)
        var long = false
        if (rest.first() == "--longpress") { long = true; rest = rest.drop(1) }
        if (rest.isEmpty() || rest.any { it.startsWith("-") }) return null   // other flags: let `input` do it
        return Keys(long, rest)
    }

    /** "KEYCODE_DPAD_UP", "DPAD_UP" or "19" to a key code, or null when unknown. */
    fun keyCode(name: String, fromString: (String) -> Int): Int? {
        name.toIntOrNull()?.let { return it.takeIf { c -> c > 0 } }
        val full = if (name.startsWith("KEYCODE_")) name else "KEYCODE_$name"
        return fromString(full).takeIf { it != KeyEvent.KEYCODE_UNKNOWN }
    }

    @JvmStatic
    fun main(args: Array<String>) {
        val inject = try { injector() } catch (t: Throwable) {
            System.err.println("keypump: cannot inject (${t.javaClass.simpleName}), staying out of the way")
            return
        }
        println("keypump: ready")
        System.out.flush()
        val input = System.`in`.bufferedReader()
        while (true) {
            val line = input.readLine() ?: break
            if (line.isBlank()) continue
            if (line.trim() == "keypump stop") break
            val keys = parse(line)
            val codes = keys?.keys?.map { keyCode(it) { s -> KeyEvent.keyCodeFromString(s) } }
            val ok = keys != null && codes != null && codes.all { it != null } && try {
                codes.forEach { press(inject, it!!, keys.longPress) }
                true
            } catch (t: Throwable) { false }
            if (!ok) runCatching { ProcessBuilder("/system/bin/sh", "-c", line).inheritIO().start().waitFor() }
        }
    }

    /** InputManagerGlobal (Android 14 and newer) or InputManager: injectInputEvent(event, mode). */
    private fun injector(): (InputEvent) -> Boolean {
        val im = runCatching {
            Class.forName("android.hardware.input.InputManagerGlobal").getMethod("getInstance").invoke(null)
        }.getOrNull() ?: Class.forName("android.hardware.input.InputManager").getMethod("getInstance").invoke(null)
        val m = im!!.javaClass.getMethod("injectInputEvent", InputEvent::class.java, Int::class.javaPrimitiveType)
        return { e -> m.invoke(im, e, 0 /* INJECT_INPUT_EVENT_MODE_ASYNC */) as Boolean }
    }

    /** Down, then up, like `input keyevent`; a long press holds for the long press time first. */
    private fun press(inject: (InputEvent) -> Boolean, code: Int, long: Boolean) {
        val now = SystemClock.uptimeMillis()
        fun ev(action: Int, time: Long, repeat: Int, flags: Int) = KeyEvent(now, time, action, code, repeat, 0,
            KeyCharacterMap.VIRTUAL_KEYBOARD, 0, flags, InputDevice.SOURCE_KEYBOARD)
        check(inject(ev(KeyEvent.ACTION_DOWN, now, 0, 0)))
        var upTime = now
        if (long) {
            Thread.sleep(ViewConfiguration.getLongPressTimeout().toLong())
            upTime = SystemClock.uptimeMillis()
            inject(ev(KeyEvent.ACTION_DOWN, upTime, 1, KeyEvent.FLAG_LONG_PRESS))
        }
        check(inject(ev(KeyEvent.ACTION_UP, upTime, 0, 0)))
    }
}
