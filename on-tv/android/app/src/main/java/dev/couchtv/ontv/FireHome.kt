package dev.couchtv.ontv

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.os.PowerManager
import android.os.Process
import android.util.Log

/**
 * Fire OS and the home button. Amazon's TVs start Amazon's launcher from the Home key by explicit
 * component: the default-home setting is ignored, and the launcher is a protected package that can
 * be neither disabled nor suspended. This watches for Amazon's home coming on screen and puts this
 * app's home back on top. Amazon's home still flashes up for a moment; without root that is as
 * good as Fire OS allows.
 *
 * Some Fire OS builds also block the TV's own ADB (adbd drops any connection made from the TV
 * itself), so there are three ways to watch, tried in this order:
 *
 *  1. The accessibility watcher (WatchService), event-driven. Needs two one-off grants over ADB
 *     from a computer, kept across reboots:
 *       adb shell pm grant dev.couchtv.ontv android.permission.WRITE_SECURE_SETTINGS
 *       adb shell appops set dev.couchtv.ontv SYSTEM_ALERT_WINDOW allow
 *     Fire OS 6 runs Amazon's own accessibility manager and never binds it (issue #50), so the
 *     setting reads as on while nothing listens: the app then falls through to the next way.
 *  2. App-usage events, polled while the screen is on. Needs usage access, the third grant (give it
 *     on every Fire TV: it is only used where the watcher is not connected):
 *       adb shell appops set dev.couchtv.ontv GET_USAGE_STATS allow
 *  3. The activity log over the TV's own ADB, where that still works (no polling).
 *
 * Runs only on a Fire TV (Amazon's launcher is installed) with "Use as home screen" on, so it does
 * nothing on Google TV or any other Android TV. Poked at boot, on every ADB connect and from the
 * home-screen switch; looks after its own reconnects, so no computer has to stay on.
 */
object FireHome {
    private const val TAG = "couchtv.firehome"
    const val AMAZON_HOME = "com.amazon.tv.launcher"
    // The Home key shows up as ActivityTaskManager starting Amazon's launcher with CATEGORY_HOME.
    // -T1 skips everything already logged, so an old line never causes a jump at start.
    private const val WATCH = "shell:logcat -T1 -v brief ActivityTaskManager:I '*:S'"
    private val lock = Any()
    @Volatile private var running = false
    @Volatile private var lastJump = -JUMP_GAP_MS   // SystemClock.elapsedRealtime of the last jump

    val isFireTv: Boolean get() = Tv.hasPackage(AMAZON_HOME)

    /** Usage access, the no-ADB way to see Amazon's home come forward. */
    val usageAllowed: Boolean
        get() = runCatching {
            App.instance.getSystemService(AppOpsManager::class.java)
                .checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), App.instance.packageName) == AppOpsManager.MODE_ALLOWED
        }.getOrDefault(false)

    private val wanted: Boolean
        get() = isFireTv && App.homeEnabled(App.instance)

    /**
     * Amazon's launcher package also holds Fire OS's Settings screens (`.ui.MainSettingsActivity`)
     * and search screens. Only an actual HOME activity counts, never the whole package.
     */
    fun isAmazonHome(pkg: String?, cls: String?) = FireHomeWindow.isHome(pkg, cls, homeClasses)

    /**
     * #300: Fire OS 8 draws Amazon's search and its Appstore in the same activity as its home
     * (HomeActivity_vNext), so a window event alone cannot say which of them came forward. The Home key can:
     * Fire OS starts that activity from the key, and the watch sees the key before the activity starts
     * ([WatchService.onKeyEvent], which asks for the key filter on a Fire TV for this).
     *
     * The gate stays off until a Home key has reached the watch on this TV: on a Fire OS build that never
     * hands the key over, every window event still counts, so the Home button is never lost to this gate.
     * A press couch-tv sends itself is recent, but it does not open the gate (see [FireHomeWindow.HomeKey]).
     */
    private val homeKeys = FireHomeWindow.HomeKey({ android.os.SystemClock.elapsedRealtime() }, HOME_KEY_GRACE_MS)
    private const val HOME_KEY_GRACE_MS = 2_000L

    /** The watch caught the Home key on the TV: recent, and the gate is on for good (#300). */
    fun noteHomeKey() {
        if (homeKeys.caught()) Log.i(TAG, "a Home key reached the watch: search and the store are left alone (#300)")
    }

    /** Couch-tv sent a Home press itself (the phone remote): recent, but it does not open the gate (#300). */
    fun noteSentHomeKey() = homeKeys.sent()

    /** The WatchService saw Amazon's home come on screen. */
    fun onAmazonHome() {
        // Recents is its own Amazon activity (issue #223). The Home screen under it reports itself
        // for a moment as it opens, which is not a Home press, so a window just after Recents is left alone.
        if (android.os.SystemClock.elapsedRealtime() - recentsAt < RECENTS_QUIET_MS) {
            Log.i(TAG, "Amazon home right after Recents: left alone")
            return
        }
        // #300: with the key arriving, only a Home press brings couch-tv back; search and the Appstore,
        // which share this activity, are left open. Power on is handled in onWatchConnected.
        if (isFireTv && homeKeys.gateOn() && !homeKeys.recent()) {
            Log.i(TAG, "Amazon home without a Home key: search or the store, left alone")
            return
        }
        if (wanted) jump()
    }
    @Volatile private var recentsAt = -RECENTS_QUIET_MS
    private const val RECENTS_QUIET_MS = 2_500L

    /**
     * Any other TV (a Haier, a TCL, Google TV, issue #98): the Home key can open the maker's own
     * home by name and ignore the default home, so a home screen that is not this app coming
     * forward gets this one put back on top. Only the activities the TV lists as a HOME screen
     * count (never its Settings or setup screens), only with "Use as home screen" on, and only
     * while the person has switched the Home watch on in Accessibility (or a computer did).
     */
    @Volatile private var homeClasses: Set<String> = emptySet()
    fun readHomes() {
        val c = App.instance
        homeClasses = runCatching {
            c.packageManager.queryIntentActivities(
                android.content.Intent(android.content.Intent.ACTION_MAIN).addCategory(android.content.Intent.CATEGORY_HOME), 0)
                .filter { it.activityInfo.packageName != c.packageName }
                .map { it.activityInfo.name }.toSet()
        }.getOrDefault(emptySet())
    }
    /**
     * Xiaomi (opt-in, "patchwall_replace" on the setup page): Couch TV takes PatchWall's place.
     * On Xiaomi's Android TV builds PatchWall (com.mitv.tvhome.atv) is a launcher app, not the HOME:
     * the TV's partnercustomizer opens it by name from the remote's PatchWall button (KEYCODE_BUTTON_5,
     * see WatchService.onKeyEvent) and when the screen comes on, so no intent filter can claim it.
     * With the switch on, PatchWall coming forward (its tile, the button, power-on) opens Couch TV
     * instead (its own Settings screens are left alone), and at power-on Couch TV opens unless the TV
     * is going back to an HDMI or TV input. Tested on a Redmi MiTV-AXFR0 (Android 11).
     */
    const val PATCHWALL = "com.mitv.tvhome.atv"
    private const val TV_APP = "com.android.tv"
    val isXiaomi: Boolean = android.os.Build.MANUFACTURER.equals("Xiaomi", ignoreCase = true)
    val replacePatchWall: Boolean get() = isXiaomi && Store.bool("patchwall_replace")

    fun isPatchWall(pkg: String?, cls: String?) =
        pkg == PATCHWALL && cls != null && cls.startsWith("com.mitv.") && !cls.contains("Settings", ignoreCase = true)
    /**
     * PatchWall coming forward. Not in the first moments after the screen came on (or the TV booted): the TV
     * opens PatchWall itself then, even when it is about to go back to an HDMI or TV input, and opening Couch
     * TV here would cover the input. onScreenOn decides for that window, after the input has had its say.
     */
    fun onPatchWall() {
        if (!replacePatchWall) return
        if (wakeAt > 0 && android.os.SystemClock.elapsedRealtime() - wakeAt < WAKE_WINDOW_MS) {
            Log.i(TAG, "PatchWall during a wake: left to the screen-on check")
            return
        }
        jump(force = true)
    }
    @Volatile private var wakeAt = 0L
    private const val WAKE_WINDOW_MS = 6_000L

    // The last real screen that came forward (the watch sees them all), so power-on needs no extra calls.
    private val notScreens = setOf("android", "com.android.systemui", "com.google.android.inputmethod.latin")
    @Volatile private var lastPkg: String? = null
    @Volatile private var amazonHomeInFront = false
    @Volatile private var amazonHomeAt = 0L   // elapsedRealtime Amazon's home was last seen in front (#264)
    @Volatile private var otherHomeInFront = false   // a Google TV or maker home (homeClasses), for the check after a jump (#332)
    @Volatile private var followUps = 0
    private const val MAX_FOLLOW_UPS = 3   // a TV that keeps refusing the jump is not fought every 1.2 s for ever
    private val later = android.os.Handler(android.os.Looper.getMainLooper())
    fun seen(pkg: String?, cls: String?) {
        if (pkg == null || pkg in notScreens) return
        if (pkg == AMAZON_HOME && cls != null && cls.contains("RecentDeepLinkActivity")) {
            recentsAt = android.os.SystemClock.elapsedRealtime()
        }
        lastPkg = pkg
        runCatching { WakeReturn.seen(App.instance, pkg) }
        val now = android.os.SystemClock.elapsedRealtime()
        val homeNow = isAmazonHome(pkg, cls)
        if (homeNow) amazonHomeAt = now
        val ownWindow = pkg == BuildConfig.APPLICATION_ID
        // #264: held through a hint window between two quick Home presses, never past couch-tv's own window,
        // another app, or AMAZON_HOME_HOLD_MS (see FireHomeWindow.amazonHomeInFrontNow). The package lookup
        // only runs while a hold is there to drop.
        val otherApp = !ownWindow && !homeNow && amazonHomeInFront && isApp(pkg)
        amazonHomeInFront = FireHomeWindow.amazonHomeInFrontNow(
            amazonHomeNow = homeNow, ownWindow = ownWindow, otherApp = otherApp, sinceSeenMs = sinceAmazonHome())
        otherHomeInFront = !homeNow && pkg != BuildConfig.APPLICATION_ID && cls != null && cls in homeClasses
        followUps = 0   // a new screen: the checks after the next jump start again
    }

    /**
     * A real app on this TV: it has an icon to open. Fire OS shows hint windows (a CEC one touch play
     * message, for one) after a Home press, and those must not count as the person leaving the home.
     */
    private fun isApp(pkg: String): Boolean {
        if (pkg == AMAZON_HOME) return false
        val pm = App.instance.packageManager
        return runCatching {
            pm.getLeanbackLaunchIntentForPackage(pkg) != null || pm.getLaunchIntentForPackage(pkg) != null
        }.getOrDefault(false)
    }

    /** Screen on or boot. The 2 s wait lets the TV bring its input back first (1.1 s after screen-on on the MiTV-AXFR0). */
    fun onScreenOn() {
        if (!replacePatchWall) return
        wakeAt = android.os.SystemClock.elapsedRealtime()
        later.removeCallbacksAndMessages(null)
        later.postDelayed({
            if (lastPkg == TV_APP) Log.i(TAG, "screen on: the TV is going back to an input, Couch TV stays back")
            else App.openHome()
        }, 2_000)
    }

    /**
     * The watch has just connected (WatchService.start).
     *
     * Fire TV at power on: Fire OS starts Amazon's home a few milliseconds after this app's process comes
     * up for the watch (31 ms on a Fire TV Stick 4K Max, Fire OS 7.7.1.3; 54 ms on the sticks in issue
     * #44), so Amazon's window event can arrive before the watch is connected and is never seen (a race:
     * on that stick one power on of two). A Home press then changes nothing either: Amazon's home is
     * already in front, so no window comes forward, and the home stayed on Amazon's until couch-tv was
     * opened by hand. A stick powered from the TV's USB port restarts every time the TV is switched on,
     * so it can happen at any power on. The watch reads no windows, so it goes by the clock, as the TV
     * home app does since issue #44
     * (FireWatch.onServiceConnected): connected in the first minutes after a restart on a Fire TV with
     * "Use as home screen" on, nothing but Amazon's home can be in front, so the home goes on top once.
     * Any later Amazon home is seen as usual.
     *
     * Then the usage-events look for other TVs (Hisense), as before.
     */
    fun onWatchConnected() {
        if (wanted && FireHomeWindow.justRestarted(android.os.SystemClock.elapsedRealtime())) {
            Log.i(TAG, "watch connected just after a restart: putting the home in front")
            jump()
        }
        checkFrontAtConnect()
    }

    fun onOtherHome(pkg: String?, cls: String?) {
        if (pkg == null || cls == null || pkg == BuildConfig.APPLICATION_ID) return
        if (App.homeEnabled(App.instance) && cls in homeClasses) jump(force = true)
    }

    /**
     * Hisense Google TV (Android 11): after a cold start the Google home is already in
     * front before the watch binds, so no window event ever reaches [onOtherHome] and it stays up.
     * When the watch connects, look at the last screen that came forward (usage events) and act on it
     * as if its window event had just arrived. An HDMI input or live TV is not a home and is left alone.
     */
    fun checkFrontAtConnect() {
        later.postDelayed({
            runCatching {
                val usm = App.instance.getSystemService(UsageStatsManager::class.java)
                val now = System.currentTimeMillis()
                val events = usm.queryEvents(now - 10 * 60_000, now)
                val e = UsageEvents.Event()
                var pkg: String? = null; var cls: String? = null
                while (events.getNextEvent(e)) {
                    if (e.eventType != UsageEvents.Event.MOVE_TO_FOREGROUND || e.packageName in notScreens) continue
                    pkg = e.packageName; cls = e.className
                }
                Log.i(TAG, "watch connected, in front: $pkg/$cls")
                if (pkg != null && cls != null && cls in homeClasses) seen(pkg, cls).also { onOtherHome(pkg, cls) }
            }.onFailure { Log.w(TAG, "front check at connect", it) }
        }, 2_000)
    }

    /** Cheap to call often: starts the watcher once, only while it is wanted. */
    fun poke() {
        if (!wanted) return
        if (!SelfRepair.declined(App.instance)) selfEnableWatch()   // never against the person turning it off in Accessibility
        if (WatchService.connected) return   // event-driven: nothing to poll
        if (!(usageAllowed || Adb.everAllowed || Adb.paired)) return
        synchronized(lock) {
            if (running) return
            running = true
        }
        Thread({ watch() }, "firehome").start()
    }

    /**
     * With the secure-settings grant (`pm grant ... WRITE_SECURE_SETTINGS`, once over ADB from a
     * computer), switch the accessibility watcher on, and back on when an update or a settings
     * reset switches it off.
     */
    fun selfEnableWatchNow() = selfEnableWatch()
    private fun selfEnableWatch() {
        val c = App.instance
        // Play: only the person switches the watch on, in Android's settings, after the disclosure (PlayRules)
        if (!PlayRules.switchesWatchOnItself(BuildConfig.FLAVOR)) return
        if (c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") != android.content.pm.PackageManager.PERMISSION_GRANTED) return
        runCatching {
            val cr = c.contentResolver
            val me = "${c.packageName}/${WatchService::class.java.name}"
            // Only couch-tv-ontv-watch.apk declares the service; the plain APK must not name it.
            val declared = runCatching {
                c.packageManager.getServiceInfo(android.content.ComponentName(c, WatchService::class.java), 0); true
            }.getOrDefault(false)
            val cur = android.provider.Settings.Secure.getString(cr, "enabled_accessibility_services")
            FireHomeWindow.watchServices(cur, me, declared)?.let {
                android.provider.Settings.Secure.putString(cr, "enabled_accessibility_services", it)
                Log.i(TAG, if (declared) "switched the home watch service on" else "took out the home watch this APK does not have")
            }
            if (declared) android.provider.Settings.Secure.putInt(cr, "accessibility_enabled", 1)
        }.onFailure { Log.w(TAG, "could not switch the watch service on: ${it.message}") }
    }

    private fun watch() {
        try {
            while (wanted && !WatchService.connected) {
                if (usageAllowed) watchUsage() else watchAdb()
                Thread.sleep(3_000)
            }
        } catch (e: InterruptedException) {
        } finally {
            synchronized(lock) { running = false }
            Log.i(TAG, "watcher stopped")
            // "Use as home screen" may have come back on while the thread was winding down.
            if (wanted) poke()
        }
    }

    /** App-usage events, polled while the screen is on. No ADB involved. */
    private fun watchUsage() {
        Log.i(TAG, "watching for Amazon's home (usage events)")
        val usm = App.instance.getSystemService(UsageStatsManager::class.java)
        val power = App.instance.getSystemService(PowerManager::class.java)
        var since = System.currentTimeMillis()
        var lastStamp = since   // newest event already handled
        while (wanted && usageAllowed && !WatchService.connected) {
            Thread.sleep(if (power.isInteractive) 500 else 3_000)
            val now = System.currentTimeMillis()
            // Look back well past the last poll: on Fire OS 6 (Android 7.1) Amazon's home took 3 to 9 s to
            // come up after Netflix or Prime Video, and its MOVE_TO_FOREGROUND arrived in the usage log that
            // late, stamped with the earlier time, so a 1 s overlap missed it and Home stayed on Amazon's.
            // Events at or before lastStamp were handled already, so none causes a second jump.
            val events = runCatching { usm.queryEvents(since - USAGE_LOOKBACK_MS, now) }.getOrNull() ?: continue
            since = now
            val e = UsageEvents.Event()
            var amazonInFront = false
            while (events.getNextEvent(e)) {
                if (e.eventType != UsageEvents.Event.MOVE_TO_FOREGROUND) continue
                if (e.timeStamp <= lastStamp) continue
                lastStamp = e.timeStamp
                Log.i(TAG, "front: ${e.packageName}")
                seen(e.packageName, e.className)   // keeps amazonHomeInFront true to the screen without the accessibility watch
                when {
                    isAmazonHome(e.packageName, e.className) -> amazonInFront = true
                    e.packageName == BuildConfig.APPLICATION_ID || e.packageName == AMAZON_HOME -> amazonInFront = false
                }
            }
            if (amazonInFront) { Log.i(TAG, "Amazon's home came forward, jumping"); jump() }
        }
    }

    /** The activity log over the TV's own ADB: event-driven, for Fire OS builds that still allow it. */
    private fun watchAdb() {
        Log.i(TAG, "watching for Amazon's home (ADB log)")
        var guarded = false
        while (wanted && !usageAllowed && !WatchService.connected) {
            if (!Adb.connected) {
                guarded = false
                // Silent reconnect (the TV slept, adbd restarted). Never pops "Allow debugging?".
                if (!runCatching { Adb.ensure() }.getOrDefault(false)) { Thread.sleep(15_000); continue }
            }
            if (!guarded) { guard(); guarded = true }
            try {
                val stream = Adb.stream(WATCH)
                stream.openInputStream().bufferedReader().use { r ->
                    while (wanted) {
                        val line = r.readLine() ?: break
                        if ("android.intent.category.HOME" in line && AMAZON_HOME in line) jump()
                    }
                }
            } catch (e: Exception) { Log.w(TAG, "watch: ${e.message}") }
            Thread.sleep(3_000)
        }
    }

    private fun jump(force: Boolean = false) {
        if (!force && !wanted) return
        // Not the wall clock: Fire OS starts with a stale clock (20 to 90 minutes behind on a Stick 4K Max,
        // 12 days in issue #44) and corrects it a few seconds after the jump at power on. A correction
        // backwards would hold every later jump for as long as the clock went back.
        val now = android.os.SystemClock.elapsedRealtime()
        if (now - lastJump < JUMP_GAP_MS) {
            // One jump per press, not one per event. A second press inside the gap brings Amazon's home
            // back with no later window event to react to, so look again once the gap is over.
            recheck.removeCallbacks(again)
            recheck.postDelayed(again, lastJump + JUMP_GAP_MS - now)
            return
        }
        lastJump = now
        bringForward()
        // #332, a TCL Google TV: LauncherX restarted itself 15 ms after the jump and won. Home presses
        // after that bring no new window event (LauncherX is already in front), so Home stayed on
        // Google TV. Look once more after the gap, whatever the watch saw in between.
        recheck.removeCallbacks(again)
        recheck.postDelayed(again, JUMP_GAP_MS)
    }
    private const val JUMP_GAP_MS = 1500L   // #264: one look after a jump, then 3 more at 1.5, 3 and 4.5 s
    private const val FRONT_CHECK_MS = 800L   // Android 10: how long to wait before checking the move worked
    private const val APP_SWITCH_MS = 5_500L  // Android 9 and older: just past the 5 s app-switch delay
    private const val USAGE_LOOKBACK_MS = 20_000L   // how far back each usage poll looks for late events

    /**
     * #264: is Amazon's home still the screen in front? Couch-tv's own window and another app clear it in
     * [seen]; this only adds the time cap, so a flag left over from an old jump can never act on its own.
     */
    private fun amazonHomeFront(): Boolean = FireHomeWindow.amazonHomeInFrontNow(
        amazonHomeNow = amazonHomeInFront, ownWindow = false, otherApp = false,
        sinceSeenMs = sinceAmazonHome())

    /** How long ago Amazon's home was last seen, or a value past every hold when it never was (a fresh start). */
    private fun sinceAmazonHome(): Long {
        val at = amazonHomeAt
        return if (at == 0L) Long.MAX_VALUE else android.os.SystemClock.elapsedRealtime() - at
    }
    private val recheck = android.os.Handler(android.os.Looper.getMainLooper())
    private val again = Runnable {
        if (followUps < MAX_FOLLOW_UPS &&
            FireHomeWindow.homeStillInFront(amazonHomeFront(), otherHomeInFront, HomeActivity.isInFront())) {
            followUps++
            Log.i(TAG, "another home still in front after the gap")
            // Force past another home only while the person has couch-tv's home on, as onOtherHome does.
            jump(force = otherHomeInFront && App.homeEnabled(App.instance))
        }
    }

    /**
     * Fire TV on Android 9 and older: Android holds an app's activity starts for 5 s after a Home press
     * (the app-switch delay). Seen on a Fire TV Cube (3rd gen, Fire OS 7.7.1.7): Amazon's home stayed up
     * for 5 s, and another press in that time buried the held start under Amazon's home for good.
     * Moving this app's own task to the front is not an activity start and was not held there. Only
     * when the home is the top of that task (setup shares it). Before the home has ever opened, on
     * Android 11 and newer (background start limits) and on other TVs below Android 10: a normal start, as before.
     *
     * Android 10 (SDK 29), any TV, since issue #202: a Hisense Android TV 10 held the start for about 5 s
     * after a Home press and the home never came back. Android may quietly refuse the move there, so
     * [FRONT_CHECK_MS] later we check the home is in front and start it normally if not.
     */
    private fun bringForward() {
        val sdk = android.os.Build.VERSION.SDK_INT
        if (sdk >= 30 || (sdk < 29 && !isFireTv)) { App.openHome(); return }
        val task = runCatching {
            App.instance.getSystemService(android.app.ActivityManager::class.java).appTasks.firstOrNull {
                it.taskInfo.topActivity?.className == HomeActivity::class.java.name
            }
        }.getOrNull()
        if (task != null && runCatching { task.moveToFront() }.isSuccess) {
            Log.i(TAG, "Amazon's home came forward: moved the home's task to the front")
            HomeActivity.home()
            if (sdk == 29) recheck.postDelayed({
                if (!HomeActivity.isInFront()) {
                    Log.i(TAG, "the move to front did not show the home: starting it")
                    App.openHome()
                }
            }, FRONT_CHECK_MS)
            // Fire OS 6 (Android 7.1): the move is dropped silently inside the app-switch delay after a
            // Home press, and the usage watch sees no later event to react to, so Amazon's home stayed.
            // Look once the delay is over and start the home if Amazon's is still the one in front.
            if (sdk < 29) recheck.postDelayed({
                if (amazonHomeFront() && !HomeActivity.isInFront()) {
                    Log.i(TAG, "the move to front was dropped (app-switch delay): starting the home")
                    App.openHome()
                }
            }, APP_SWITCH_MS)
        } else {
            Log.i(TAG, "Amazon's home came forward: starting the home")
            App.openHome()
        }
    }

    /** The home the system falls back to for everything that is not the Home key itself. Best-effort. */
    private fun guard() {
        runCatching { Adb.shell("cmd package set-home-activity ${BuildConfig.APPLICATION_ID}/.HomeAlias", 8_000) }
    }
}
