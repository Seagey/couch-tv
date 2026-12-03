package dev.couchtv.ontv

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.Process
import android.os.SystemClock
import android.provider.Settings
import android.util.Log

/**
 * Coming back on when the TV is switched on, for every Android TV (AUTOSTART-1204 fix 1 and 3). The Android
 * half; the decisions are WakeRules (plain, tested on a computer). The Xiaomi pattern from FireHome.onScreenOn,
 * with the one safe rule: Couch TV only reopens when it, or the TV's own home, was in front when the TV went off
 * (or was last known to be, after a power cut), and nothing else has come in front since. An HDMI input or live
 * TV is never covered. Usage access is used where granted to see what is in front; without it the app goes by
 * its own last known state (and the watch, where it runs).
 *
 * Also the self check: opening Couch TV by hand 12 s to 5 min after a wake, when it did not come on by itself,
 * counts one miss and shows the Fix it card (FixItActivity). No report is sent anywhere: this app has no
 * problem report or telemetry route to put it in.
 */
object WakeReturn {
    private const val TAG = "couchtv.wake"
    private const val PREFS = "couchtv_wake"
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var wakeAt = -1L      // elapsedRealtime of the last wake or boot; -1 never
    @Volatile private var cameOnAt = -1L    // elapsedRealtime Couch TV came on since that wake; -1 not yet
    @Volatile private var missCounted = false
    @Volatile private var lastWake = -100_000L
    private val ours get() = setOf(BuildConfig.APPLICATION_ID)

    private fun prefs(c: Context) = c.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** Settings, "Open Couch TV when the TV comes on", on unless switched off. */
    fun enabled(c: Context) = prefs(c).getBoolean("enabled", true)
    fun setEnabled(c: Context, on: Boolean) = prefs(c).edit().putBoolean("enabled", on).apply()

    private fun save(c: Context, f: WakeRules.Front) = prefs(c).edit().putString("front", f.name).apply()
    fun lastFront(c: Context): WakeRules.Front =
        runCatching { WakeRules.Front.valueOf(prefs(c).getString("front", null) ?: "") }.getOrDefault(WakeRules.Front.UNKNOWN)

    private fun interactive(c: Context) = c.getSystemService(PowerManager::class.java)?.isInteractive != false

    // ---------------------------------------------------------------------------------- what was in front

    /** One of Couch TV's screens came to the front. */
    fun oursResumed(c: Context) { save(c, WakeRules.Front.OURS); onFront(c) }

    /** One of Couch TV's screens went back. While the screen is still on, something else is in front now. */
    fun oursPaused(c: Context) {
        main.postDelayed({
            if (interactive(c) && !App.inForeground && lastFront(c) == WakeRules.Front.OURS) save(c, WakeRules.Front.OTHER)
        }, 700)
    }

    /** The watch saw this screen come forward (FireHome.seen). */
    fun seen(c: Context, pkg: String?) {
        val f = WakeRules.classify(pkg, ours)
        if (f != WakeRules.Front.UNKNOWN) { save(c, f); seenPkg = pkg; seenAt = SystemClock.elapsedRealtime() }
    }
    @Volatile private var seenPkg: String? = null
    @Volatile private var seenAt = 0L

    private fun usageAllowed(c: Context) = runCatching {
        c.getSystemService(AppOpsManager::class.java)
            .checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), c.packageName) == AppOpsManager.MODE_ALLOWED
    }.getOrDefault(false)

    /** What is in front [sinceWake] ms after a wake: usage events where granted, else what the watch saw since, else unknown. */
    private fun currentFront(c: Context): WakeRules.Front {
        if (App.inForeground) return WakeRules.Front.OURS
        val sinceWake = SystemClock.elapsedRealtime() - wakeAt
        if (usageAllowed(c)) {
            val f = runCatching {
                val usm = c.getSystemService(UsageStatsManager::class.java)
                val now = System.currentTimeMillis()
                val events = usm.queryEvents(now - sinceWake - 3_000, now)
                val e = UsageEvents.Event()
                val list = ArrayList<Pair<Long, String>>()
                while (events.getNextEvent(e)) if (e.eventType == UsageEvents.Event.MOVE_TO_FOREGROUND) list.add(e.timeStamp to e.packageName)
                WakeRules.lastForeground(list, 0L)
            }.getOrNull()
            if (f != null) return WakeRules.classify(f, ours)
        }
        if (seenAt >= wakeAt && seenAt > 0) return WakeRules.classify(seenPkg, ours)
        return WakeRules.Front.UNKNOWN
    }

    // ------------------------------------------------------------------------------------- off, on, boot

    /** The screen went off (or the TV is shutting down): remember if Couch TV was in front. */
    fun onScreenOff(c: Context) { if (App.inForeground) save(c, WakeRules.Front.OURS) }

    /** The screen came on, or the TV finished starting (boot = true). */
    fun onWake(c: Context, boot: Boolean) {
        val now = SystemClock.elapsedRealtime()
        if (now - lastWake < 4_000) return
        lastWake = now; wakeAt = now; cameOnAt = -1; missCounted = false
        if (!enabled(c)) return
        main.postDelayed({ decide(c, boot) }, WakeRules.WAIT_MS)
    }

    private fun decide(c: Context, boot: Boolean) {
        val wentOff = lastFront(c)
        val now = currentFront(c)
        if (WakeRules.alreadyThere(now)) { cameOnAt = SystemClock.elapsedRealtime(); return }
        if (WakeRules.shouldReopen(wentOff, now, enabled(c))) {
            Log.i(TAG, "${if (boot) "restart" else "wake"}: Couch TV was ${wentOff.name.lowercase()} when the TV went off and ${now.name.lowercase()} is in front: opening it")
            cameOnAt = SystemClock.elapsedRealtime()
            App.openHome()
        } else Log.i(TAG, "wake: left alone (went off ${wentOff.name}, in front ${now.name})")
    }

    // ------------------------------------------------------------------------------------- self check

    /** A home or setup screen of ours came to the front. */
    fun onFront(c: Context) {
        if (wakeAt < 0) return
        val since = SystemClock.elapsedRealtime() - wakeAt
        if (since <= WakeRules.CAME_ON_MS) { if (cameOnAt < 0) cameOnAt = SystemClock.elapsedRealtime(); return }
        if (WakeRules.isMiss(since, cameOnAt >= 0) && !missCounted) { missCounted = true; recordMiss(c) }
    }

    private fun recordMiss(c: Context) {
        val p = prefs(c)
        val misses = p.getInt("misses", 0) + 1
        val last = p.getLong("card_at", 0L)
        val gap = if (last == 0L) null else System.currentTimeMillis() - last
        p.edit().putInt("misses", misses).apply()
        Log.i(TAG, "opened by hand after a wake, and it did not come on by itself: miss $misses")
        if (WakeRules.showCard(misses, p.getBoolean("never_again", false), gap)) {
            p.edit().putLong("card_at", System.currentTimeMillis()).apply()
            main.postDelayed({ runCatching { c.startActivity(Intent(c, FixItActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } }, 1_500)
        }
    }
    fun neverAgain(c: Context) = prefs(c).edit().putBoolean("never_again", true).apply()

    // --------------------------------------------------------------------------------- this TV's means

    fun means(c: Context): WakeRules.Means = WakeRules.Means(
        overlay = runCatching { Settings.canDrawOverlays(c) }.getOrDefault(false),
        watch = WatchService.connected,
        watchBuild = Variant.hasWatch,
        usage = usageAllowed(c),
        sdk = Build.VERSION.SDK_INT)

    fun brand(c: Context) = WakeRules.brand(Build.MANUFACTURER, Build.MODEL, FireHome.isFireTv)
}
