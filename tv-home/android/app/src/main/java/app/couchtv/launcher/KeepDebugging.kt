package app.couchtv.launcher

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log

/**
 * Home settings, This TV, "Keep debugging on" (default on). Some TVs switch USB debugging or Wireless debugging off by
 * themselves (after an update, a reboot, or a Wi-Fi change), which cuts the computer bridge off. Every 60 s while the app
 * runs, and with WatchRepair's job (about every 15 minutes) when it does not, this puts them back.
 *
 * Only where a computer granted WRITE_SECURE_SETTINGS (apply.sh). USB debugging (adb_enabled) is written straight back.
 * Wireless debugging (adb_wifi_enabled, Android 11+) can make Android ask "Allow wireless debugging on this network?",
 * and Android switches it straight off again on a network it does not trust, so that one backs off: a minute after a
 * refusal, then doubling up to six hours, back to normal as soon as it stays on.
 */
object KeepDebugging {
    private const val TAG = "couchtv.keepdebug"
    private const val PREFS = "keep_debugging"
    const val EVERY_MS = 60_000L
    private val main by lazy { Handler(Looper.getMainLooper()) }
    @Volatile private var ticking = false

    fun wanted(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("on", true)
    fun setWanted(c: Context, on: Boolean) {
        c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("on", on).apply()
        if (on) Thread { runCatching { check(c) } }.start()
    }

    fun granted(c: Context) = c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") == PackageManager.PERMISSION_GRANTED

    /** The 60 s check while the app's process is alive. Started once from App. */
    fun start(c: Context) {
        if (ticking) return
        ticking = true
        val app = c.applicationContext
        val tick = object : Runnable {
            override fun run() {
                Thread { runCatching { check(app) }.onFailure { Log.w(TAG, "check failed: ${it.message}") } }.start()
                main.postDelayed(this, EVERY_MS)
            }
        }
        main.postDelayed(tick, 5_000L)
    }

    /** One check: reads both switches and writes back what [Rules] says. */
    @Synchronized fun check(c: Context) {
        if (!wanted(c) || !granted(c)) return
        val cr = c.contentResolver
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val usb = Settings.Global.getInt(cr, Settings.Global.ADB_ENABLED, 0) == 1
        val wifiNow = if (Build.VERSION.SDK_INT >= 30) Settings.Global.getInt(cr, "adb_wifi_enabled", 0) == 1 else null
        if (wifiNow == true) p.edit().putBoolean("wifi_seen", true).apply()
        // Wireless debugging only where someone switched it on before, and only while plain 5555 is closed: on a TV whose
        // network Android does not trust, switching it on asks "Allow wireless debugging on this network?" on screen.
        val wifi = Rules.wifiToKeep(wifiNow, p.getBoolean("wifi_seen", false), portOpen(5555))
        val st = Rules.State(p.getLong("wifi_last", 0L), p.getInt("wifi_refused", 0))
        val d = Rules.decide(usb, wifi, st, System.currentTimeMillis())
        if (d.usb) {
            Settings.Global.putInt(cr, Settings.Global.ADB_ENABLED, 1)
            Log.i(TAG, "USB debugging was off: switched it back on")
        }
        if (d.wifi) {
            Settings.Global.putInt(cr, "adb_wifi_enabled", 1)
            Log.i(TAG, "Wireless debugging was off: switched it back on (refusals so far ${d.next.refused})")
        }
        p.edit().putLong("wifi_last", d.next.last).putInt("wifi_refused", d.next.refused).apply()
        // Port 5555: on TVs where USB debugging opens it, adbd can stop listening while the switch
        // still says On (14 Nov 2026, 21 hours blind); switching USB debugging off and on is the known fix. Only on a TV
        // where 5555 was seen open before, after two closed checks in a row, at most once every 10 minutes.
        if (usb || d.usb) {
            val open = portOpen(5555)
            val seen = p.getBoolean("seen5555", false) || open
            val closed = if (open) 0 else p.getInt("closed5555", 0) + 1
            val last = p.getLong("toggled5555", 0L)
            val now = System.currentTimeMillis()
            val tries = if (open) 0 else p.getInt("tries5555", 0)
            val toggle = Rules.reopen5555(seen, closed, last, now, tries)
            val e = p.edit().putBoolean("seen5555", seen).putInt("closed5555", if (toggle) 0 else closed)
                .putInt("tries5555", if (toggle) tries + 1 else tries)
            if (toggle) e.putLong("toggled5555", now)
            e.apply()
            if (toggle) {
                Log.i(TAG, "port 5555 closed with USB debugging on: switching USB debugging off and on")
                Settings.Global.putInt(cr, Settings.Global.ADB_ENABLED, 0)
                Thread.sleep(1500)
                Settings.Global.putInt(cr, Settings.Global.ADB_ENABLED, 1)
            }
        }
    }

    private fun portOpen(port: Int) = try {
        java.net.Socket().use { it.connect(java.net.InetSocketAddress("127.0.0.1", port), 500); true }
    } catch (e: Exception) { false }

    /** Plain rules, tested without a TV (KeepDebuggingTest). */
    object Rules {
        const val MIN_GAP_MS = 60_000L
        const val MAX_GAP_MS = 6 * 60 * 60_000L

        /** last: when Wireless debugging was last written on (0 = never); refused: writes in a row it did not stay on after. */
        data class State(val last: Long, val refused: Int)
        data class Do(val usb: Boolean, val wifi: Boolean, val next: State)

        /** The wait after [refused] refusals in a row: 1 min, 2, 4 ... up to 6 hours. */
        fun gap(refused: Int): Long = (MIN_GAP_MS shl refused.coerceIn(0, 20)).coerceAtMost(MAX_GAP_MS)

        const val REOPEN_GAP_MS = 10 * 60_000L

        const val MAX_TRIES = 3

        /** The Wireless debugging value [decide] acts on: null (leave it alone) unless it was on here before and 5555 is closed. */
        fun wifiToKeep(now: Boolean?, seenOn: Boolean, open5555: Boolean): Boolean? =
            when {
                now == null -> null
                now -> true
                !seenOn || open5555 -> null
                else -> false
            }

        /**
         * Switch USB debugging off and on to reopen 5555? Only where it was open before, after 2 closed checks, 10 min
         * apart, and at most [MAX_TRIES] times until it is seen open again (a port opened by `adb tcpip` does not come
         * back this way after a restart, so it stops trying there).
         */
        fun reopen5555(seenOpen: Boolean, closedChecks: Int, lastToggle: Long, now: Long, tries: Int = 0): Boolean =
            seenOpen && closedChecks >= 2 && tries < MAX_TRIES &&
                (lastToggle == 0L || now - lastToggle >= REOPEN_GAP_MS || now < lastToggle)

        /** usbOn: adb_enabled is 1. wifiOn: adb_wifi_enabled is 1, null below Android 11. */
        fun decide(usbOn: Boolean, wifiOn: Boolean?, s: State, now: Long): Do {
            if (wifiOn == null) return Do(!usbOn, false, s)
            if (wifiOn) return Do(!usbOn, false, State(s.last, 0))   // it is on: any earlier refusal is forgotten
            // off again after we wrote it on: count a refusal
            val refused = if (s.last > 0) s.refused + 1 else s.refused
            val due = s.last == 0L || now - s.last >= gap(refused - 1) || now < s.last
            return if (due) Do(!usbOn, true, State(now, refused)) else Do(!usbOn, false, s)
        }
    }
}
