package app.couchtv.launcher

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.Process
import android.os.SystemClock
import android.provider.Settings
import android.util.Log

/**
 * Coming back on when the TV is switched on, for every Android TV (AUTOSTART-1204 fix 1 and 3), the TV home
 * app's half (the on-TV app has its own, dev.couchtv.ontv.WakeReturn). It runs while the Home button watch
 * (FireWatch) is bound, which keeps the app alive, plus the boot receiver. The decisions are WakeRules (plain,
 * tested on a computer). The one safe rule: Couch TV only reopens when it, or the TV's own home, was in front when the TV went off
 * (or was last known to be, after a power cut), and the TV's own home is positively what is in front now. An HDMI
 * input or live TV is never covered, and when nothing says what is in front, Couch TV stays out of the way (the
 * computer route covers those TVs). Usage access is used where granted to see what is in front; without it the
 * app goes by what the watch saw.
 *
 * "In front when the TV went off" is frozen at the screen off (or just before a screensaver starts) in its own
 * pref, front_at_off, and only that is read at the wake: the wake's own resume and pause of Couch TV, and the
 * watch's first events, cannot overwrite it. At a restart the last known front is used, and the usage query
 * looks back to boot.
 *
 * Also the self check: opening Couch TV by hand 12 s to 5 min after a wake, when the rule wanted to open it and
 * it did not come on, counts one miss and shows the Fix it card (FixItActivity), only while Couch TV is in front.
 * No report is sent anywhere: TvReport.kt only hands the design page the TV's memory and kind, it has no route to
 * our server for a missed start.
 */
object WakeReturn {
    private const val TAG = "couchtv.wake"
    private const val PREFS = "couchtv_wake"
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var wakeAt = -1L      // elapsedRealtime of the last wake or boot; -1 never, or the feature is off
    @Volatile private var cameOnAt = -1L    // elapsedRealtime Couch TV came on since that wake; -1 not yet
    @Volatile private var wanted = false    // the rule wanted to open Couch TV at this wake
    @Volatile private var missCounted = false
    @Volatile private var wakeIsRestart = false   // the last wake was the TV finishing a restart
    @Volatile private var lookBackCounted = false   // the look back already counted a miss for this boot
    @Volatile private var fromLookBack = false
    @Volatile private var bootJudged = false      // this process already judged its boot (BOOT_COMPLETED and the watch binding both call onWake)
    private val starts = java.util.concurrent.CopyOnWriteArrayList<WakeRules.Start>()   // every start of Couch TV since the process began, with who made it
    @Volatile private var lastWake = -100_000L
    @Volatile private var pausedAt = -100_000L
    @Volatile private var dreaming = false
    @Volatile private var dreamStoppedAt = -100_000L
    private val ours = setOf("app.couchtv.launcher")

    private fun prefs(c: Context) = c.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** Bug 4: the Home button watch asks this for every TV home window: true while the switch is Off and the TV just woke or restarted. */
    fun ignoreHomeNow(c: Context): Boolean =
        WakeRules.ignoreHomeAfterWake(enabled(c), SystemClock.elapsedRealtime() - lastWake)

    /** Home settings, "Open Couch TV when the TV comes on", on unless switched off. */
    fun available() = true
    fun enabled(c: Context) = available() && prefs(c).getBoolean("enabled", true)
    fun setEnabled(c: Context, on: Boolean) { prefs(c).edit().putBoolean("enabled", on).apply(); publishSwitchOn(c) }

    /**
     * Tells the computer (Helper, bridge) whether this TV should open Couch TV at switch on: Settings.Global couchtv_open_on_switch_on,
     * "1" or "0" (WakeRules.openOnSwitchOnValue). Needs WRITE_SECURE_SETTINGS from Setup; without it nothing is written and nothing breaks.
     */
    fun publishSwitchOn(c: Context) {
        runCatching {
            if (c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") != PackageManager.PERMISSION_GRANTED) return
            val v = WakeRules.openOnSwitchOnValue(enabled(c), ownsWake(c)) ?: return
            if (android.provider.Settings.Global.getString(c.contentResolver, WakeRules.OPEN_ON_SWITCH_ON_KEY) != v)
                android.provider.Settings.Global.putString(c.contentResolver, WakeRules.OPEN_ON_SWITCH_ON_KEY, v)
        }
    }

    private fun front(c: Context, key: String): WakeRules.Front =
        runCatching { WakeRules.Front.valueOf(prefs(c).getString(key, null) ?: "") }.getOrDefault(WakeRules.Front.UNKNOWN)

    /**
     * The screen receiver for the whole app process, not only while the Home button watch is bound: Couch TV opened by hand
     * after a wake then knows of the wake (bug 3, round 3). Safe to call again; onWake ignores a second call within 4 s.
     */
    private var receiver: android.content.BroadcastReceiver? = null
    @Synchronized fun ensureReceiver(c: Context) {
        if (receiver != null) return
        val app = c.applicationContext
        val r = object : android.content.BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                when (i.action) {
                    Intent.ACTION_SCREEN_ON -> onWake(c, false)
                    Intent.ACTION_DREAMING_STARTED -> dream(c, true)
                    Intent.ACTION_DREAMING_STOPPED -> dream(c, false)
                    else -> onScreenOff(c)
                }
            }
        }
        runCatching {
            app.registerReceiver(r, android.content.IntentFilter().apply {
                addAction(Intent.ACTION_SCREEN_ON); addAction(Intent.ACTION_SCREEN_OFF); addAction(Intent.ACTION_SHUTDOWN)
                addAction(Intent.ACTION_DREAMING_STARTED); addAction(Intent.ACTION_DREAMING_STOPPED) })
            receiver = r
        }
    }

    /** The running state: what was last seen in front. Also what a restart goes by (nothing wrote over it while the TV was off). */
    private fun save(c: Context, f: WakeRules.Front) = prefs(c).edit().putString("front", f.name).apply()
    fun lastFront(c: Context): WakeRules.Front = front(c, "front")

    /** The state frozen when the TV went off. Only onScreenOff and dream write it; only the wake reads and clears it. */
    private fun saveOff(c: Context, f: WakeRules.Front) = prefs(c).edit().putString("front_at_off", f.name).apply()
    private fun takeOff(c: Context): WakeRules.Front = front(c, "front_at_off").also { prefs(c).edit().remove("front_at_off").apply() }

    private fun interactive(c: Context) = c.getSystemService(PowerManager::class.java)?.isInteractive != false

    // ---------------------------------------------------------------------------------- what was in front

    /** One of Couch TV's screens came to the front. */
    fun oursResumed(c: Context) { save(c, WakeRules.Front.OURS); onFront(c) }

    /**
     * One of Couch TV's screens went back. While the screen is on (and not just woken, and no screensaver), something
     * else is in front now.
     */
    fun oursPaused(c: Context) {
        pausedAt = SystemClock.elapsedRealtime()
        main.postDelayed({
            val sinceWake = SystemClock.elapsedRealtime() - lastWake
            if (interactive(c) && !dreaming && sinceWake > WakeRules.QUIET_AFTER_WAKE_MS &&
                !MainActivity.isInFront() && lastFront(c) == WakeRules.Front.OURS) save(c, WakeRules.Front.OTHER)
        }, 700)
    }

    /** The watch saw this screen come forward (FireHome.seen). A screensaver window says nothing (classify: UNKNOWN). */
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

    /** The newest real screen in the last [lookBackMs] by usage events, or null. */
    private fun usageFront(c: Context, lookBackMs: Long): String? = runCatching {
        val usm = c.getSystemService(UsageStatsManager::class.java)
        val now = System.currentTimeMillis()
        val events = usm.queryEvents(now - lookBackMs, now)
        val e = UsageEvents.Event()
        val list = ArrayList<Pair<Long, String>>()
        while (events.getNextEvent(e)) if (e.eventType == UsageEvents.Event.MOVE_TO_FOREGROUND) list.add(e.timeStamp to e.packageName)
        WakeRules.lastForeground(list, 0L)
    }.getOrNull()

    /**
     * What is in front now: Couch TV, else the newest real screen by usage events (at a restart looking back to boot),
     * else what the watch saw since the wake. Nothing says: UNKNOWN, and Couch TV stays out of the way.
     */
    private fun currentFront(c: Context, boot: Boolean): WakeRules.Front {
        if (MainActivity.isInFront()) return WakeRules.Front.OURS
        val now = SystemClock.elapsedRealtime()
        if (usageAllowed(c)) {
            usageFront(c, WakeRules.lookBackMs(boot, now - wakeAt, now))?.let { return WakeRules.classify(it, ours) }
        }
        if (seenAt > 0 && (boot || seenAt >= wakeAt)) return WakeRules.classify(seenPkg, ours)
        return WakeRules.Front.UNKNOWN
    }

    // ------------------------------------------------------------------------------------- off, on, boot

    /** What is in front as the TV goes off: Couch TV, else usage events where granted, else the last known state. */
    private fun frontNow(c: Context): WakeRules.Front {
        if (MainActivity.isInFront()) return WakeRules.Front.OURS
        if (usageAllowed(c)) usageFront(c, WakeRules.BOOT_LOOKBACK_MS)?.let { return WakeRules.classify(it, ours) }
        return lastFront(c)
    }

    /** A screensaver (ambient mode) is starting or stopping. The state is frozen before it starts: it covers Couch TV, it does not replace it. */
    fun dream(c: Context, started: Boolean) {
        if (!available()) return
        if (!started) { dreaming = false; dreamStoppedAt = SystemClock.elapsedRealtime(); return }
        dreaming = true
        // Couch TV paused only because the screensaver came on top of it
        if (lastFront(c) == WakeRules.Front.OTHER && SystemClock.elapsedRealtime() - pausedAt < 3_000) save(c, WakeRules.Front.OURS)
        saveOff(c, frontNow(c))
    }

    /** The screen went off (or the TV is shutting down): freeze what was in front. A screensaver ahead of the off already did. */
    fun onScreenOff(c: Context) {
        publishSwitchOn(c)   // the home may have moved between the two Couch TV apps: the one that holds it says so
        if (!available()) return
        if (dreaming || SystemClock.elapsedRealtime() - dreamStoppedAt < 3_000) return
        saveOff(c, frontNow(c))
    }

    /** The screen came on, or the TV finished starting (boot = true). */
    fun onWake(c: Context, boot: Boolean) {
        if (!available()) return
        val now = SystemClock.elapsedRealtime()
        if (!WakeRules.shouldJudgeBoot(boot, bootJudged)) return   // the second boot call keeps what the first saw (cameOnAt, wanted)
        if (now - lastWake < 4_000) return
        lastWake = now; dreaming = false
        if (boot) bootJudged = true
        cameOnAt = -1; missCounted = WakeRules.keepMissCounted(boot, lookBackCounted); wanted = false
        if (!boot) { lookBackCounted = false; fromLookBack = false }
        wakeIsRestart = boot
        // Feature off: nothing opens, and nothing is counted as a miss
        if (!enabled(c)) { wakeAt = -1; return }
        wakeAt = now
        prefs(c).edit().putLong("lookback_wake", System.currentTimeMillis()).apply()   // this wake is known live: a later look back must not judge it again
        val wentOff = if (boot) lastFront(c) else takeOff(c)
        main.postDelayed({ decide(c, boot, wentOff) }, WakeRules.WAIT_MS)
    }

    private const val OTHER_APP = "dev.couchtv.ontv"

    /**
     * N4: with both Couch TV apps on this TV, only the one that holds the home role (or is the configured home) opens
     * at a wake; the other stays quiet. [Home key goes to] is read from Android, the other app by its package.
     */
    internal fun ownsWake(c: Context): Boolean {
        val other = runCatching { c.packageManager.getPackageInfo(OTHER_APP, 0); true }.getOrDefault(false)
        if (!other) return true
        val homePkg = runCatching {
            c.packageManager.resolveActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), PackageManager.MATCH_DEFAULT_ONLY)?.activityInfo?.packageName
        }.getOrNull()
        return WakeRules.ownsWake(HomeRole.held(c), true, homePkg == OTHER_APP, true)
    }

    private fun decide(c: Context, boot: Boolean, wentOff: WakeRules.Front) {
        if (!ownsWake(c)) { Log.i(TAG, "wake: the other Couch TV app holds the home, staying quiet"); return }
        val now = currentFront(c, boot)
        if (boot && WakeRules.startsKept(starts.toList(), now).isEmpty()) starts.clear()   // those starts did not stay on screen
        if (WakeRules.alreadyThere(now)) {
            // Couch TV is in front already. After a restart that only counts as coming on by itself when the first start was ours or the TV's home role.
            if (boot && WakeRules.bootVerdict(starts.toList()) == WakeRules.BootVerdict.HAND_FIRST) {
                if (WakeRules.shouldReopen(wentOff, WakeRules.Front.STOCK_HOME, enabled(c))) { wanted = true; selfCheck(c) }
            } else cameOnAt = SystemClock.elapsedRealtime()
            return
        }
        if (WakeRules.shouldReopen(wentOff, now, enabled(c))) {
            Log.i(TAG, "${if (boot) "restart" else "wake"}: Couch TV was ${wentOff.name.lowercase()} when the TV went off and ${now.name.lowercase()} is in front: opening it")
            wanted = true   // came on = Couch TV really arriving in front (onFront), not just asking
            if (CrashGuard.standingAside(c)) return   // a crashing couch-tv never holds the TV
            runCatching { c.startActivity(Intent(c, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra(WakeRules.EXTRA_OWN_OPEN, true)) }
        } else if (WakeRules.wouldOpenIfItCouldSee(wentOff, now, enabled(c), usageAllowed(c), FireWatch.connected)) {
            // N3: nothing can see the front here (no usage access, no watch). Nothing is opened, but a hand open soon after
            // counts as a miss, so the Fix it card gives its steps.
            wanted = true
            Log.i(TAG, "wake: cannot see what is in front (no usage access, no watch): not opening, but a hand open will count")
        } else Log.i(TAG, "wake: left alone (went off ${wentOff.name}, in front ${now.name})")
    }

    // ------------------------------------------------------------------------------------- self check

    /** A home or setup screen of ours came to the front. */
    fun onFront(c: Context) {
        if (wakeAt < 0) {
            // No wake known here: the screen receiver was not running (the Home button watch is off and the app was stopped, or
            // the switch was off). Look back in the usage log for a recent wake, off the main thread (bug 3, round 3).
            if (lookingBack.compareAndSet(false, true)) Thread {
                val found = runCatching { lookBackWake(c) }.getOrDefault(false)
                lookingBack.set(false)
                if (found) main.post { selfCheck(c) }
            }.start()
            return
        }
        selfCheck(c)
    }
    private val lookingBack = java.util.concurrent.atomic.AtomicBoolean(false)

    /** The usage log as plain events: screen on and off (Android 9 and newer record them) and screens coming forward. */
    private fun usageEvents(c: Context, lookBackMs: Long): List<WakeRules.Ev> {
        val usm = c.getSystemService(UsageStatsManager::class.java)
        val now = System.currentTimeMillis()
        val events = usm.queryEvents(now - lookBackMs, now)
        val e = UsageEvents.Event()
        val out = ArrayList<WakeRules.Ev>()
        while (events.getNextEvent(e)) when (e.eventType) {
            UsageEvents.Event.MOVE_TO_FOREGROUND -> out.add(WakeRules.Ev(e.timeStamp, WakeRules.EvKind.FOREGROUND, e.packageName))
            15 -> out.add(WakeRules.Ev(e.timeStamp, WakeRules.EvKind.SCREEN_ON))    // SCREEN_INTERACTIVE
            16 -> out.add(WakeRules.Ev(e.timeStamp, WakeRules.EvKind.SCREEN_OFF))   // SCREEN_NON_INTERACTIVE
        }
        return out
    }

    /** True when a wake 12 s to 5 min ago is found where the rule wanted Couch TV open and it did not come on (WakeRules.lookBack). */
    private fun lookBackWake(c: Context): Boolean {
        if (!available() || !enabled(c) || !usageAllowed(c)) return false
        val p = prefs(c)
        val now = System.currentTimeMillis()
        val lb = WakeRules.lookBack(usageEvents(c, LOOK_BACK_MS), now, p.getLong("lookback_wake", 0L), ours, true) ?: return false
        p.edit().putLong("lookback_wake", lb.wakeAt).apply()   // each wake is judged once
        Log.i(TAG, "looked back: a wake ${(now - lb.wakeAt) / 1000} s ago, the rule ${if (lb.wanted) "wanted" else "did not want"} Couch TV open")
        if (!lb.wanted) return false
        wakeAt = SystemClock.elapsedRealtime() - (now - lb.wakeAt); cameOnAt = -1; wanted = true; missCounted = false; fromLookBack = true
        return true
    }
    private const val LOOK_BACK_MS = 24 * 60 * 60_000L

    private fun selfCheck(c: Context) {
        if (wakeAt < 0) return
        val since = SystemClock.elapsedRealtime() - wakeAt
        // After a restart: came on by itself when the first start was ours or the TV's home role; a hand start first is a miss (WakeRules.bootVerdict)
        val verdict = if (wakeIsRestart) WakeRules.bootVerdict(starts.toList()) else WakeRules.BootVerdict.NONE
        if (verdict == WakeRules.BootVerdict.CAME_ON) { if (cameOnAt < 0) cameOnAt = SystemClock.elapsedRealtime(); return }
        val handFirst = verdict == WakeRules.BootVerdict.HAND_FIRST
        if (since <= WakeRules.CAME_ON_MS && !handFirst) {
            if (cameOnAt < 0) cameOnAt = SystemClock.elapsedRealtime()
            return
        }
        if (WakeRules.isMiss(since, cameOnAt >= 0 && !handFirst, wanted, handFirst) && !missCounted) { missCounted = true; if (fromLookBack) lookBackCounted = true; recordMiss(c) }
    }

    /**
     * Couch TV was started. One that does not carry [WakeRules.EXTRA_OWN_OPEN] was not this app's own reopen: the person opened it (Home key,
     * a launcher, `am start`). Called from the activities' onCreate and onNewIntent. Then, after a restart, the self check runs at once:
     * a hand open that lands on an instance the late restart reopen just made does not resume the activity, so nothing else would look.
     */
    fun noteStart(c: Context, intent: Intent?) {
        val own = intent?.getBooleanExtra(WakeRules.EXTRA_OWN_OPEN, false) == true
        val home = intent?.hasCategory(Intent.CATEGORY_HOME) == true
        val kind = WakeRules.startKind(own, home)
        starts.add(WakeRules.Start(SystemClock.elapsedRealtime(), kind))
        Log.i(TAG, "start noted: ${kind.name.lowercase()}")
        if (kind == WakeRules.StartKind.HAND && wakeIsRestart && wakeAt >= 0) main.post { selfCheck(c) }
    }

    private fun recordMiss(c: Context) {
        if (!enabled(c)) return
        val p = prefs(c)
        val misses = p.getInt("misses", 0) + 1
        val last = p.getLong("card_at", 0L)
        val gap = if (last == 0L) null else System.currentTimeMillis() - last
        p.edit().putInt("misses", misses).apply()
        Log.i(TAG, "opened by hand after a wake, the rule wanted it open and it did not come on by itself: miss $misses")
        if (WakeRules.showCard(misses, p.getBoolean("never_again", false), gap)) {
            main.postDelayed({
                // never over an app: only while Couch TV is still what is in front
                if (MainActivity.isInFront() && interactive(c)) {
                    p.edit().putLong("card_at", System.currentTimeMillis()).apply()
                    runCatching { c.startActivity(Intent(c, FixItActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                }
            }, 1_500)
        }
    }
    fun neverAgain(c: Context) = prefs(c).edit().putBoolean("never_again", true).apply()

    // --------------------------------------------------------------------------------- this TV's means

    private fun screenExists(c: Context, i: Intent) = runCatching { c.packageManager.resolveActivity(i, 0) != null }.getOrDefault(false)
    fun overlayIntent(c: Context) = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, android.net.Uri.parse("package:${c.packageName}"))
    fun usageIntent() = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)
    fun accessIntent() = Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)
    fun settingsIntent() = Intent(Settings.ACTION_SETTINGS)
    fun appInfoIntent(c: Context) = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.parse("package:${c.packageName}"))

    /**
     * Android 13 and newer, an app put on by hand (not from the Play store): its accessibility and overlay switches are
     * greyed out until "Allow restricted settings" is on in App info (row 16, 4 Dec review). False once it is allowed.
     */
    fun restrictedNeeded(c: Context): Boolean = runCatching {
        if (Build.VERSION.SDK_INT < 33) return false
        val installer = if (Build.VERSION.SDK_INT >= 33) c.packageManager.getInstallSourceInfo(c.packageName).installingPackageName else null
        if (installer == "com.android.vending") return false
        val mode = c.getSystemService(AppOpsManager::class.java).unsafeCheckOpNoThrow("android:access_restricted_settings", Process.myUid(), c.packageName)
        mode != AppOpsManager.MODE_ALLOWED
    }.getOrDefault(false)

    // ------------------------------------------------------------------------- "Fix it for me" (27 Jan 2027)

    private fun globalString(c: Context, key: String): String? = runCatching { Settings.Global.getString(c.contentResolver, key) }.getOrNull()

    /** True while Couch TV Setup's Helper on a computer is looking after this TV (its heartbeat is under two minutes old). */
    fun helperFresh(c: Context): Boolean = WakeRules.helperFresh(WakeRules.parseSeen(globalString(c, WakeRules.HELPER_KEY)), System.currentTimeMillis() / 1000)

    /** The request goes in a global setting: this app may write it only with the secure settings grant (Setup and the Helper give it). */
    private fun canWriteRequest(c: Context) = c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") == PackageManager.PERMISSION_GRANTED

    /** Show the big Fix it for me button on the card? The rules are WakeRules.canOfferFix. */
    fun canOfferFix(c: Context): Boolean = WakeRules.canOfferFix(
        helperFresh = helperFresh(c), enabled = enabled(c), neverAgain = prefs(c).getBoolean("never_again", false),
        play = false, ownsWake = ownsWake(c), canWrite = canWriteRequest(c))

    /** The person pressed Fix it for me: re-check every rule, then ask the Helper. The request id, or null when it was not asked. */
    fun requestFix(c: Context): String? {
        if (!canOfferFix(c)) return null
        runCatching { FireWatch.clearDeclined(c) }   // pressing Fix it for me is the person asking for the watch: the Helper's repair must not be refused by an old no
        val id = System.currentTimeMillis().toString()
        return runCatching {
            Settings.Global.putString(c.contentResolver, WakeRules.RESULT_KEY, "")
            if (Settings.Global.putString(c.contentResolver, WakeRules.REQUEST_KEY, id)) id else null
        }.getOrNull()
    }

    /** The Helper's answer for request [id], or null while it is not there. */
    fun fixAnswer(c: Context, id: String): WakeRules.FixCode? = WakeRules.parseResult(globalString(c, WakeRules.RESULT_KEY), id)

    /** Nobody answered in time: take the request back so it is not acted on later. */
    fun withdrawFix(c: Context) { runCatching { Settings.Global.putString(c.contentResolver, WakeRules.REQUEST_KEY, "") } }

    fun means(c: Context): WakeRules.Means = WakeRules.Means(
        overlay = runCatching { Settings.canDrawOverlays(c) }.getOrDefault(false),
        watch = FireWatch.connected,
        watchBuild = true,
        usage = usageAllowed(c),
        sdk = Build.VERSION.SDK_INT,
        play = false,
        overlayScreen = screenExists(c, overlayIntent(c)),
        usageScreen = screenExists(c, usageIntent()),
        accessScreen = screenExists(c, accessIntent()),
        settingsScreen = screenExists(c, settingsIntent()),
        restricted = restrictedNeeded(c),
        appInfoScreen = screenExists(c, appInfoIntent(c)),
        googleTv = HomeRole.googleTv(c))

    fun brand(): WakeRules.Brand = WakeRules.brand(Build.MANUFACTURER, Build.MODEL,
        Build.MANUFACTURER.equals("Amazon", ignoreCase = true))
}
