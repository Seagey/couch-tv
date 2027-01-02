package app.couchtv.launcher

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent

/**
 * The Home button watch. The TV's own home stays installed and switched on (switching it off can
 * leave a Google TV in a boot loop, see docs/TROUBLESHOOTING.md "If your TV loops after a
 * restart"), so on many TVs
 * the Home key, and the TV at power on, still open that home. This watcher sees the TV's own home
 * come on screen and puts couch-tv back on top. On a Xiaomi TV it also catches the Home and Mi
 * keys as they are pressed; the window watch stays the fallback when the TV still starts its home.
 *
 * - Fire TV: Amazon's TVs start Amazon's launcher from the Home key by name.
 * - Google TV and Android TV: the Google home outranks the default-home setting.
 * - Bell's Streamer (Android TV 12): Bell's Fibe TV app is the box's only real home (issue #168).
 *
 * Off until a computer switches it on over ADB (tv-home/tools/apply.sh, or guest-tv's
 * `tools/tv_app.py home`). They also grant WRITE_SECURE_SETTINGS, because Android drops the
 * watcher whenever the app is stopped or updated: with that grant the app puts it back by itself
 * (at start, after an update, after a reboot). The undo takes both away. It only sees which window
 * came forward and reads no screen content. On a TCL with the Google TV home installed it also owns
 * WakeMask, a black overlay over the wake from standby (see docs/TROUBLESHOOTING.md).
 *
 * If couch-tv itself keeps crashing (CrashGuard), the watch stands aside and leaves the TV's own
 * home on screen, so a broken couch-tv can never hold the TV in a loop.
 */
class FireWatch : AccessibilityService() {
    private var last = 0L
    private val handler = Handler(Looper.getMainLooper())
    private var wakeMask: WakeMask? = null
    /** True while the latest window change this service saw was the TV's own home (events only, no screen reading). */
    private var stockInFront = false
    /** That home is Amazon's: see [moveToFront]. */
    private var amazonInFront = false
    private var recheckPending = false
    /** When (elapsedRealtime) the TV's own home last came forward, couch-tv's own window last did, and any other app's last did. 0 = never. */
    private var stockAt = 0L
    private var ownAt = 0L
    private var otherAt = 0L
    private val recheck = Runnable {
        recheckPending = false
        if (shouldRecheckBringBack(stockInFront, stockAt, ownAt, otherAt) && !CrashGuard.standingAside(this)) bringBack()
    }
    // Amazon's launcher sends this on every Home press, with no permission (tested on an AFTNE4E43F, Fire OS 8.1.8.6).
    // A Home press over its Appstore page sends no window event, so only this ends the page's stay (see [storeOpenedNow]).
    private val homePressed = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) { onAmazonHomePressed() }
    }
    private var homePressedOn = false

    override fun onInterrupt() {}

    /** Whether key filtering is switched on for this service now ([setKeyFilter]); and what the window in front last asked for. */
    @Volatile var keyFilterOn = false
        private set
    @Volatile var keyFilterAsked = false
        private set

    /**
     * Switches key filtering on or off, only when that changes (each change makes Android rebuild its input filter).
     * The service info is null before Android has bound the service: then nothing changes and the next call tries again.
     */
    private fun setKeyFilter(want: Boolean) {
        keyFilterAsked = want
        if (want == keyFilterOn) return
        runCatching {
            val info = serviceInfo ?: return
            info.flags = if (want) info.flags or AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS
                else info.flags and AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS.inv()
            serviceInfo = info
            keyFilterOn = want
            Log.i("couchtv.firewatch", "key filtering ${if (want) "on" else "off"}")
        }
    }

    /** Xiaomi TVs (issue #54) and KTC/JVC TVs (a double press of Home left the Google home up): every other TV's Home key is left exactly as before. */
    public override fun onKeyEvent(event: KeyEvent): Boolean {   // public for the unit tests (FireWatchKeysTest)
        // Volume keys are never ours. On a TV they do not even get here (see [keyFilterWanted]); this keeps it so on any other build.
        if (isVolumeKey(event.keyCode)) return false
        if (!catchesHomeKey()) return false
        val homeKey = event.keyCode == KeyEvent.KEYCODE_HOME ||
            (event.keyCode == KeyEvent.KEYCODE_BUTTON_5 && event.scanCode == XIAOMI_MI_SCAN)
        if (!homeKey || CrashGuard.standingAside(this)) return false
        // already home: just back to the first tile, never a fresh start of the home (see MainActivity.homeInFront)
        if (event.action == KeyEvent.ACTION_UP && event.repeatCount == 0 && !MainActivity.homeInFront()) bringBack()
        return true
    }

    override fun onServiceConnected() {
        connected = true
        runCatching { clearDeclined(applicationContext) }   // bound again: the person switched it on (we never switch it on against a no)
        // Key filtering is switched on at run time and only on the TVs in [catchesHomeKey], so no other TV sees key presses here.
        // On Sony it then follows the window in front (see [keyFilterWanted]); at bind it starts on, as before, since a
        // Home press with the TV's own home already in front sends no window event and only the key catch sees it.
        if (catchesHomeKey()) setKeyFilter(keyFilterWanted(true, filtersOnlyAtHome(), true))
        homeClasses = homeActivitiesOf(this)
        Log.i("couchtv.firewatch", "the Home button watch is connected")
        // The TV's own home can come up before this service is bound, and then its window event is
        // never seen (issue #44: Amazon's home sat on screen about 30 s at boot). The service has no
        // permission to read windows (that would be reading the screen), so it goes by the clock
        // instead: bound in the first minutes after a restart, nothing but the TV's own home can be
        // in front, so couch-tv goes on top once. Fire OS, and TCL Google TVs (issue #94): TCL's own
        // boot controller opens the Google home at power on before this service is bound, so its
        // window event is never seen, and a Home press then changes nothing (the Google home is
        // already in front). Other Google TVs are left alone: one can start on an HDMI input or
        // live TV, and that must never be covered.
        if ((android.os.Build.MANUFACTURER.equals("Amazon", ignoreCase = true) || TclPlaceholderInput.isTcl()) &&
            SystemClock.elapsedRealtime() < BOOT_WINDOW_MS && !CrashGuard.standingAside(this) && WakeReturn.enabled(this)) {
            Log.i("couchtv.firewatch", "bound just after a restart: putting couch-tv in front")
            runCatching { startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra(WakeRules.EXTRA_OWN_OPEN, true)) }
        }
        wakeMask?.close()
        wakeMask = WakeMask.start(this, handler)
        if (!homePressedOn && runCatching { packageManager.getPackageInfo(AMAZON_HOME, 0) }.isSuccess) runCatching {
            val f = IntentFilter(AMAZON_HOME_PRESSED)
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(homePressed, f, Context.RECEIVER_EXPORTED) else registerReceiver(homePressed, f)
            homePressedOn = true
        }
        // Every Android TV: come back when the TV is switched on, if couch-tv or the TV's own home was in front when it went off (WakeReturn)
        runCatching {
            WakeReturn.ensureReceiver(this)   // one receiver for the process (also started by App), so a wake is known with the watch off
            if (SystemClock.elapsedRealtime() < BOOT_WINDOW_MS) WakeReturn.onWake(this, true)   // bound just after a restart
        }
    }

    override fun onUnbind(intent: Intent?): Boolean {
        connected = false
        // Android unbinds the service when the person switches it off in Accessibility (screen on). A force stop or a crash kills the
        // process with no unbind, and a standby kill happens with the screen off, so those are not the person's no (row 24, 4 Dec review).
        val screenOn = runCatching { getSystemService(android.os.PowerManager::class.java)?.isInteractive == true }.getOrDefault(false)
        val nowMs = SystemClock.elapsedRealtime(); val app = applicationContext
        // Only the TV's own Accessibility settings screen, seen just before the unbind, makes it the person's no (a rewrite of the list by the
        // Helper, Setup, another app or a boot tool is not), and only if the entry is still missing a few seconds later.
        val onSettings = lastWindowPkg != null && lastWindowPkg == accessibilitySettingsPackage(app)
        if (unbindMayBeChoice(screenOn, nowMs - ownChangeAt, onSettings, nowMs - lastWindowAt))
            handler.postDelayed({ if (confirmChoice(listed(app))) runCatching { markDeclined(app) } }, CONFIRM_MS)
        handler.removeCallbacks(recheck)
        recheckPending = false
        wakeMask?.close()
        wakeMask = null
        stopHomePressed()
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        wakeMask?.close()
        stopHomePressed()
        super.onDestroy()
    }

    private fun stopHomePressed() {
        if (homePressedOn) runCatching { unregisterReceiver(homePressed) }
        homePressedOn = false
    }

    /** Amazon's home got a Home intent: the Appstore page's stay ends, and a press over that page brings couch-tv back. */
    private fun onAmazonHomePressed() {
        val wasOpen = storeOpenedOnPurpose
        storeOpenedOnPurpose = false
        if (!homePressedBringsBack(wasOpen, lastWindowPkg) || CrashGuard.standingAside(this)) return
        Log.i("couchtv.firewatch", "Home pressed over Amazon's Appstore page: bringing couch-tv back")
        amazonInFront = true
        bringBack()
    }

    override fun onAccessibilityEvent(e: AccessibilityEvent) {
        if (e.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = e.packageName?.toString()
        lastWindowPkg = pkg; lastWindowAt = SystemClock.elapsedRealtime()   // for onUnbind: was the Accessibility settings screen the last window?
        // Fibe opened from couch-tv's own tile stays open (see [fibeOpenedNow]). Once any other window
        // comes forward, after the launch has settled, Fibe is only ever replaced again by a new open.
        if (pkg != BELL_FIBE_HOME && pkg != null && fibeOpenedOnPurpose && !fibeInGrace()) fibeOpenedOnPurpose = false
        // The Appstore page's stay ends when couch-tv is back in front. Apps opened from the page keep it, so Back returns there.
        if (pkg == packageName && storeOpenedOnPurpose && !storeInGrace()) storeOpenedOnPurpose = false
        val cls = e.className?.toString()
        // Sony: the Home key is caught only while couch-tv or the TV's own home is in front, so a held volume key works in apps.
        // Set before the bring back below, so a quick second Home press is caught. couch-tv still resumed counts as home: a
        // panel or the volume bar over it does not pause it, an app opening does (Android pauses couch-tv before the app's
        // window comes forward, and both run on this process's main thread).
        if (pkg != null && filtersOnlyAtHome())
            setKeyFilter(keyFilterWanted(catchesHomeKey(), true, pkg == packageName || isStockHome(pkg, cls) || MainActivity.isInFront()))
        WakeReturn.seen(this, pkg)
        wakeMask?.windowChanged(pkg, cls)
        stockInFront = isStockHome(pkg, cls) &&
            !(pkg == AMAZON_HOME && settingsAllowed()) &&
            !storeStays(pkg, storeOpenedOnPurpose) &&
            !(pkg == BELL_FIBE_HOME && fibeOpenedOnPurpose)
        // Kept for the re-check (#175): a window event from an app that is closing arrives after the
        // TV's home has come forward, and must not hide that the home is what is in front.
        val now = SystemClock.elapsedRealtime()
        if (stockInFront) stockAt = now
        else if (pkg == packageName) ownAt = now
        else if (pkg != null) otherAt = now
        amazonInFront = stockInFront && e.packageName?.toString() == AMAZON_HOME
        if (!stockInFront) return
        if (CrashGuard.standingAside(this)) return
        // "Open Couch TV when the TV comes on" is Off: the TV's own home coming up right after a wake is the TV waking, not a Home press
        if (WakeReturn.ignoreHomeNow(this)) { Log.i("couchtv.firewatch", "the TV's own home right after a wake, and the switch is Off: left alone"); return }
        val wait = DEBOUNCE_MS - (System.currentTimeMillis() - last)
        if (wait > 0) {
            // Skipped as a repeat press. Some Google TVs (seen on a Xiaomi) keep the Google home as the
            // resolved home, so quick Home presses can leave it in front with no further window event
            // (issue #54): look once more when the debounce ends. One re-check at most, never a loop.
            if (!recheckPending) {
                recheckPending = true
                handler.postDelayed(recheck, wait + 50)
            }
            return
        }
        bringBack()
    }

    private fun bringBack() {
        last = System.currentTimeMillis()
        // Android 9 and older hold activity starts for 5 s after a Home press on every TV, not only
        // Fire TV (seen on a Xiaomi MiTV-AXSO2: a second press in that time left the Google home up).
        if ((amazonInFront || Build.VERSION.SDK_INT <= 29) && moveToFront()) {
            // Android 10 only (issue #202): the move can be refused quietly by background start limits,
            // so look again shortly and fall back to the normal start if the home is still not in front.
            if (Build.VERSION.SDK_INT == 29) handler.postDelayed({
                if (!MainActivity.isInFront()) {
                    Log.i("couchtv.firewatch", "the move to front did not show the home: starting it")
                    startHome()
                }
            }, FRONT_CHECK_MS)
            return
        }
        startHome()
    }

    private fun startHome() {
        // No custom fade: one (220 ms, from transparent) left a black screen on a Shield while the page woke up.
        // No animation at all: Android's own one faded the app out showing its launch screen (Stremio's grey
        // with its logo) over the home for most of a second. The home is there at once, its last frame under it.
        // Now the home grows in over the app instead (res/anim/home_enter.xml): the page's cover (a copy of the
        // home taken before the app opened, MainActivity.coverWith) is what fades in, never a black page, and
        // the clip starts loading while it moves, so the wait for it is hidden in the animation.
        val i = Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra(MainActivity.EXTRA_ANIMATED, true).putExtra(WakeRules.EXTRA_OWN_OPEN, true)
        val anim = runCatching { android.app.ActivityOptions.makeCustomAnimation(this, R.anim.home_enter, R.anim.app_exit).toBundle() }.getOrNull()
        runCatching { startActivity(i, anim) }.onFailure {
            runCatching { startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION).putExtra(WakeRules.EXTRA_OWN_OPEN, true)) }
        }
    }

    /**
     * Any TV on Android 9 and older: Android holds an app's activity starts for 5 s after a Home press
     * (the app-switch delay). Seen with the on-TV app on a Fire TV Cube (3rd gen, Fire OS 7.7.1.7):
     * Amazon's home stayed up for 5 s, and another press in that time buried the held start under
     * Amazon's home for good. Moving couch-tv's own task to the front is not an activity start and was
     * not held there. False (a normal start, as before) before the home has ever opened and on
     * Android 11 and newer (background start limits).
     *
     * Android 10 (SDK 29) is included since issue #202: a Hisense Android TV 10 still held the start
     * for about 5 s after a Home press (option A) and the on-TV app never came back. There Android may
     * quietly refuse the move, so [bringBack] checks [FRONT_CHECK_MS] later that the home is in front
     * and starts it normally if not. Android 11 and newer are unchanged.
     */
    private fun moveToFront(): Boolean {
        if (Build.VERSION.SDK_INT >= 30) return false
        val task = runCatching {
            getSystemService(android.app.ActivityManager::class.java).appTasks.firstOrNull {
                it.taskInfo.topActivity?.className == MainActivity::class.java.name
            }
        }.getOrNull() ?: return false
        if (runCatching { task.moveToFront() }.isFailure) return false
        Log.i("couchtv.firewatch", "the TV's own home came forward: moved couch-tv's task to the front")
        MainActivity.backToFirstTile()
        return true
    }

    /** After an update or a reboot: put the watcher back if it was switched on. */
    class Restore : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            if (i.action == Intent.ACTION_MY_PACKAGE_REPLACED) CrashGuard.reset(c)   // a new version gets a fresh try
            if (i.action == Intent.ACTION_BOOT_COMPLETED) WakeReturn.onWake(c, true)   // restart: couch-tv comes back if it was in front (a window start needs the watch or Display over other apps)
            runCatching { ensure(c) }
            if (i.action == Intent.ACTION_MY_PACKAGE_REPLACED) {   // updated from Home settings: the home comes back by itself
                val pending = goAsync()
                runCatching { UpdateReturn.replaced(c) { pending.finish() } }.onFailure { pending.finish() }
            }
        }
    }

    companion object {
        /** Set while Android has this service bound. */
        @Volatile var connected = false

        private const val PREFS = "couchtv_firewatch"
        private const val DECLINED = "watch_declined"
        /** Within this long of our own write to the accessibility list, an unbind is our own rebind, not the person. */
        const val OWN_CHANGE_MS = 15_000L
        @Volatile var ownChangeAt = -1_000_000L
        /** Call right before this app takes the watch out of Android's list and puts it back. */
        fun ownChange() { ownChangeAt = SystemClock.elapsedRealtime() }

        /** The person turned the watch off (unbound with the screen on, or Couch TV's own switch): it is never switched back on by itself. */
        fun declined(c: Context): Boolean = runCatching { c.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(DECLINED, false) }.getOrDefault(false)
        fun markDeclined(c: Context) { c.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(DECLINED, true).apply() }
        /** The person switched it on again (Couch TV's own switch, or Accessibility): the watch is wanted again. */
        fun clearDeclined(c: Context) { c.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(DECLINED, false).apply() }

        /** The last window this watch saw (its package) and when: the person switching it off in Accessibility is the last thing on screen before the unbind. */
        @Volatile var lastWindowPkg: String? = null
        @Volatile var lastWindowAt = 0L
        /** The unbind follows the TV's Accessibility settings screen within this long. */
        const val SETTINGS_WINDOW_MS = 30_000L
        /** And the entry must still be missing this long after the unbind (an outside put back is at once). */
        const val CONFIRM_MS = 5_000L

        /** The package the TV's Accessibility settings screen belongs to, found at run time (it differs between TVs). */
        fun accessibilitySettingsPackage(c: Context): String? = runCatching {
            c.packageManager.resolveActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), 0)?.activityInfo?.packageName
        }.getOrNull()

        /**
         * The watch was unbound: could that be the person switching it off? Only with the screen on, not our own rebind, the TV's Accessibility
         * settings screen the last window seen, and within [SETTINGS_WINDOW_MS] of it. [confirmChoice] decides five seconds later.
         */
        fun unbindMayBeChoice(screenOn: Boolean, sinceOwnChangeMs: Long, lastWindowWasAccessibilitySettings: Boolean, sinceLastWindowMs: Long): Boolean =
            screenOn && sinceOwnChangeMs > OWN_CHANGE_MS && lastWindowWasAccessibilitySettings && sinceLastWindowMs in 0..SETTINGS_WINDOW_MS

        /** Still missing from Android's list a few seconds later: the person's no. Put back by somebody else: not. */
        fun confirmChoice(listedAgain: Boolean): Boolean = !listedAgain

        /** Is the watch in Android's list of switched on accessibility services? */
        fun listed(c: Context): Boolean = runCatching {
            (Settings.Secure.getString(c.contentResolver, "enabled_accessibility_services") ?: "").split(':')
                .any { it == "${c.packageName}/${FireWatch::class.java.name}" || it == "${c.packageName}/.FireWatch" }
        }.getOrDefault(false)

        /** What the computer's `watch_back` message is answered with: "declined" (the person turned it off), "on" (listed), or "off" (could not be put back here). */
        fun watchBackAnswer(declined: Boolean, listedAfter: Boolean, connected: Boolean): String = when { declined -> "declined"; listedAfter && connected -> "on"; else -> "off" }

        /**
         * Couch TV Setup's Helper found the watch missing (Android takes it out of the list when the app is force stopped) and asks
         * for it back through SetupLink, which also starts a stopped app with no screen. Never against the person's own off.
         */
        fun watchBack(c: Context): String {   // blocks about 6 s at most (a foreground broadcast has 10 s, cold start included): call it from a worker thread (SetupLink's goAsync)
            if (declined(c)) return watchBackAnswer(true, false, false)
            ensure(c)
            var bound = waitConnected(3_000)
            // listed but not bound (a stopped app): take it out and put it back once (2 s), then look again; not bound by about 6 s in total is "off"
            if (!bound && listed(c)) { rebindNow(c); bound = waitConnected(1_000) }
            return watchBackAnswer(false, listed(c), connected)
        }
        private fun waitConnected(ms: Long): Boolean {
            val end = System.nanoTime() + ms * 1_000_000L   // real time, not the device clock
            while (!connected && System.nanoTime() < end) Thread.sleep(150)
            return connected
        }
        private const val FRONT_CHECK_MS = 800L   // Android 10: how long to wait before checking the move worked
        private const val DEBOUNCE_MS = 1200L   // one jump per press, not one per event
        private const val BOOT_WINDOW_MS = 2 * 60_000L

        /**
         * The watch listed as on in Settings but not bound (what a force-stop leaves behind, the same
         * blind spot as issue #37): take it out of the list and put it back so Android binds it.
         * Call a few seconds after the app starts, once Android has had its chance to bind it itself.
         */
        fun rebindIfUnbound(c: Context) {
            if (connected) return
            Thread { rebindNow(c) }.start()
        }

        /** [rebindIfUnbound] on the calling thread (it sleeps 2 s between the two writes). */
        fun rebindNow(c: Context) {
            if (connected) return
            if (c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") != PackageManager.PERMISSION_GRANTED) return
            runCatching {
                val cr = c.contentResolver
                val me = "${c.packageName}/${FireWatch::class.java.name}"
                val list = (Settings.Secure.getString(cr, "enabled_accessibility_services") ?: "").split(':').filter { it.isNotEmpty() && it != "null" }
                if (list.none { it == me || it == "${c.packageName}/.FireWatch" } || connected) return@runCatching
                Log.i("couchtv.firewatch", "listed but not bound: rebinding the Home button watch")
                ownChange()
                val rest = list.filter { it != me && it != "${c.packageName}/.FireWatch" }
                Settings.Secure.putString(cr, "enabled_accessibility_services", rest.joinToString(":"))
                Thread.sleep(2000)
                Settings.Secure.putString(cr, "enabled_accessibility_services", (rest + me).joinToString(":"))
            }
        }

        /**
         * The one re-check after a quick second Home press (#175). Normally the latest window event
         * decides: [stockInFront]. On a Chromecast with Google TV (Android 14) the app that is closing
         * (Jellyfin) sends its window event after the Google home's, so the latest event is no longer the
         * home although the home is what is in front, and later Home presses send no new event at all.
         * So the re-check also brings couch-tv back when the TV's own home came after couch-tv's last
         * window, and the only events since were another app's within [CLOSING_SETTLE_MS] of the home's:
         * that is the app closing. An app the user really opened takes longer than that, and keeps the
         * screen. Times are elapsedRealtime; 0 means never.
         */
        fun shouldRecheckBringBack(stockInFront: Boolean, stockAt: Long, ownAt: Long, otherAt: Long): Boolean {
            if (stockInFront) return true
            if (stockAt == 0L || stockAt <= ownAt) return false
            return otherAt <= stockAt || otherAt - stockAt <= CLOSING_SETTLE_MS
        }

        /** How soon after the TV's home an event from another app still counts as that app closing (#175 logged about 1.2 s). */
        private const val CLOSING_SETTLE_MS = 2_000L

        const val AMAZON_HOME = "com.amazon.tv.launcher"
        // MiTV-MOOQ1's Mi-logo key reports BUTTON_5 with this scan code, not KEYCODE_HOME.
        private const val XIAOMI_MI_SCAN = 580
        private fun isXiaomi() = Build.MANUFACTURER.equals("Xiaomi", ignoreCase = true)
        /** KTC builds the JVC 4K ISDB TV (Android 11): on it a double Home press opens the Google home and no window event follows. */
        private fun isKtc() = Build.MANUFACTURER.equals("KTC", ignoreCase = true)
        /** Sony BRAVIA (CT1, Google TV, Android 14): a double Home press left the Google home up, the same as KTC (#258). */
        private fun isSony() = Build.MANUFACTURER.equals("Sony", ignoreCase = true)
        /** Nokia Android TV 11 reports its manufacturer as "My": the same double Home race left tvlauncher up (#256). */
        private fun isNokiaMy() = Build.MANUFACTURER.equals("My", ignoreCase = true)
        /** Skyworth 4K Google TV Stick (Android 14): the same quick Home press race left the Google home up (#256). */
        private fun isSkyworth() = Build.MANUFACTURER.equals("SkyworthDigital", ignoreCase = true)
        /** Hisense Google TV (#202): Home from inside an app took ~3-5 s (app exit, Google home, then the swap). */
        private fun isHisense() = Build.MANUFACTURER.equals("Hisense", ignoreCase = true)
        /** Panasonic Android TV 10 (Vestel board, #202): the move to front is refused and the backup start waits out the 5 s app-switch delay. */
        private fun isPanasonic() = Build.MANUFACTURER.equals("Panasonic", ignoreCase = true)
        /** NVIDIA Shield (Android TV 11): the system starts tvlauncher by name on Home, so the stock home flashed up for about a second before the watch brought couch-tv back. */
        private fun isNvidia() = Build.MANUFACTURER.equals("NVIDIA", ignoreCase = true)
        private fun catchesHomeKey() = isXiaomi() || isKtc() || isSony() || isNokiaMy() || isSkyworth() || isHisense() || isPanasonic() || isNvidia()
        /** The TVs whose key filtering follows the window in front (see [keyFilterWanted]): Sony only. */
        private fun filtersOnlyAtHome() = isSony()

        /**
         * Should key filtering be on? While any accessibility service filters keys, a TV moves the volume one step for a
         * held volume key (Raihan, Sony BRAVIA, 16 Dec 2026). Android's key filter (KeyboardInterceptor) hands Volume up and
         * down to the TV's policy, which on a TV sends them to the audio straight away and drops them there, so they never
         * reach [onKeyEvent], and the press never reaches the input dispatcher, which is what repeats a held key. Returning
         * false for volume cannot help: only having the filter off does.
         *
         * So on Sony ([onlyAtHome]) the Home key is caught only while couch-tv or the TV's own home is in front, which is where
         * the quick double press of #258 starts. In any other app the filter is off, a held volume key works, and a Home press
         * goes the window way as on every other Google TV (a single press that way worked on the Sony of #258); once the TV's
         * own home comes forward the filter is on again for the next press. Every other TV in [catchesHomeKey] keeps it on.
         */
        fun keyFilterWanted(catchesHome: Boolean, onlyAtHome: Boolean, ownOrStockHomeInFront: Boolean): Boolean =
            catchesHome && (!onlyAtHome || ownOrStockHomeInFront)

        fun isVolumeKey(keyCode: Int): Boolean = keyCode == KeyEvent.KEYCODE_VOLUME_UP ||
            keyCode == KeyEvent.KEYCODE_VOLUME_DOWN || keyCode == KeyEvent.KEYCODE_VOLUME_MUTE
        const val GOOGLE_TV_HOME = "com.google.android.apps.tv.launcherx"
        const val ANDROID_TV_HOME = "com.google.android.tvlauncher"
        /** Google's older Leanback launcher (Android TV 7 and 8, e.g. a Sony Bravia on Android 7.0). */
        const val LEANBACK_HOME = "com.google.android.leanbacklauncher"
        /** Bell's Fibe TV app (Bell Streamer, Canada): its MainTvActivity is the box's HOME, and also its live TV. */
        const val BELL_FIBE_HOME = "com.quickplay.android.bellmediaplayer"
        private const val BELL_FIBE_ACTIVITY = "ca.bell.fiberemote.tv.MainTvActivity"
        /** NetTV's launcher (Genius Systems, SEI Robotics NETTV box, Android 14): a privileged system HOME (#397). */
        const val NETTV_HOME = "np.com.geniussystems.android.atv.launcher"
        private const val NETTV_ACTIVITY = "np.com.geniussystems.android.stb.launcher.MainActivity"
        /** Fire OS's own Settings screen, opened by name (see [amazonSettings]). */
        const val AMAZON_SETTINGS = "$AMAZON_HOME.ui.MainSettingsActivity"
        /** Fire OS's Settings app package (the plain Settings action goes through it too). */
        const val AMAZON_SETTINGS_PKG = "com.amazon.tv.settings"
        private const val SETTINGS_GRACE_MS = 8_000L
        @Volatile private var settingsUntil = 0L

        /**
         * couch-tv just opened the TV's Settings itself (issue #123): for a few seconds Amazon's home
         * coming forward is Settings being drawn, not a Home press, so the watch leaves it alone.
         * Only Amazon's own windows are spared; the Google homes and a real Home press later are not.
         */
        fun allowSettingsNow() { settingsUntil = SystemClock.elapsedRealtime() + SETTINGS_GRACE_MS }
        fun settingsAllowed(): Boolean = SystemClock.elapsedRealtime() < settingsUntil

        private const val FIBE_GRACE_MS = 5_000L
        @Volatile private var fibeOpenedOnPurpose = false
        @Volatile private var fibeSince = 0L

        /**
         * couch-tv just opened Fibe itself (issue #168): Fibe's home screen is also its live TV, so
         * while it stays in front the watch leaves it alone. It ends when another window comes forward.
         * The limit: Fibe opened from anywhere else (a Fibe button on the remote, say) looks the same as
         * a Home press and is replaced by couch-tv. That is the trade off, and it is documented.
         */
        fun fibeOpenedNow() { fibeSince = SystemClock.elapsedRealtime(); fibeOpenedOnPurpose = true }
        private fun fibeInGrace(): Boolean = SystemClock.elapsedRealtime() - fibeSince < FIBE_GRACE_MS

        /** Sent by Amazon's launcher, with no permission, whenever its home gets a Home intent: a Home press, or Fire OS's own home about 30 s into sleep. */
        const val AMAZON_HOME_PRESSED = "com.amazon.tv.launcher.HOME_PRESSED"
        /** Opens one page of Amazon's home by its navigation id, read from the extra [AMAZON_NODE_EXTRA]. */
        const val AMAZON_NAVIGATE_NODE = "amazon.intent.action.NAVIGATE_NODE"
        const val AMAZON_NODE_EXTRA = "locationID"
        /** The Appstore page of Amazon's home ("For You" and "Categories"). */
        const val AMAZON_APPS_NODE = "apps_destination"
        private const val STORE_GRACE_MS = 5_000L
        @Volatile private var storeOpenedOnPurpose = false
        @Volatile private var storeSince = 0L

        /**
         * Fire OS 8's Appstore page, opened by its navigation id. The Appstore's own start asks Amazon's home for a
         * page called "apps", which Fire OS 8.1.8.6 does not have ("unable to perform action"). And the page is drawn
         * inside `HomeActivity_vNext`, so the watch took it for a Home press (#300). Null where Amazon's home does not
         * declare the intent (older Fire OS): the caller keeps the Appstore's own start there.
         */
        fun amazonAppstore(pm: PackageManager): Intent? = runCatching {
            val cls = "$AMAZON_HOME.ui.HomeActivity_vNext"
            // Asked by action, not by name: a start by name would resolve on any build that has the screen, intent or not.
            val declared = pm.queryIntentActivities(Intent(AMAZON_NAVIGATE_NODE).setPackage(AMAZON_HOME), 0).any { it.activityInfo?.name == cls }
            if (!declared) null
            else Intent(AMAZON_NAVIGATE_NODE).setComponent(ComponentName(AMAZON_HOME, cls)).putExtra(AMAZON_NODE_EXTRA, AMAZON_APPS_NODE)
        }.getOrNull()

        /**
         * couch-tv just opened Amazon's Appstore page itself: Amazon's home stays in front until the next Home press
         * ([AMAZON_HOME_PRESSED]) or until couch-tv is back in front. The limit: the same page opened from anywhere else
         * still looks like a Home press and is replaced by couch-tv, as before.
         */
        fun storeOpenedNow() { storeSince = SystemClock.elapsedRealtime(); storeOpenedOnPurpose = true }
        /** The Appstore page did not open after all (the start failed): Amazon's home is a Home press again. */
        fun storeDone() { storeOpenedOnPurpose = false }
        private fun storeInGrace(): Boolean = SystemClock.elapsedRealtime() - storeSince < STORE_GRACE_MS
        /** A window of Amazon's home is the Appstore page, not a Home press, while that page is open on purpose. */
        fun storeStays(pkg: String?, storeOpen: Boolean): Boolean = storeOpen && pkg == AMAZON_HOME
        /** A Home press ([AMAZON_HOME_PRESSED]) brings couch-tv back itself only when it ends the page's stay with Amazon's home the last window. */
        fun homePressedBringsBack(storeWasOpen: Boolean, lastPkg: String?): Boolean = storeWasOpen && lastPkg == AMAZON_HOME

        private val STOCK_HOMES = listOf(AMAZON_HOME, GOOGLE_TV_HOME, ANDROID_TV_HOME, LEANBACK_HOME, BELL_FIBE_HOME, NETTV_HOME)

        /** Stock activities that the TV itself lists as a HOME screen (read when the service binds). */
        @Volatile var homeClasses: Set<String> = emptySet()

        /**
         * Google TV's home is not always `.home.HomeActivity`: a TCL on Android TV 11 starts
         * `.home.VanillaModeHomeActivity` (issue #51). Whatever the package declares as a HOME
         * activity is the home; its profile, account and setup screens are not HOME activities.
         */
        fun homeActivitiesOf(c: Context): Set<String> = runCatching {
            val q = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
            c.packageManager.queryIntentActivities(q, 0)
                .filter { it.activityInfo.packageName in STOCK_HOMES }
                .map { it.activityInfo.name }.toSet()
        }.getOrDefault(emptySet())

        /**
         * The TV's own home screen, not its other screens. Amazon's launcher package also holds
         * Fire OS's Settings screens, and the Google TV home package holds profile, account and
         * setup screens: only the home itself is replaced.
         */
        fun isStockHome(pkg: String?, cls: String?, homes: Set<String> = homeClasses): Boolean = when (pkg) {
            AMAZON_HOME -> cls == "$AMAZON_HOME.ui.HomeActivity_vNext" || cls == "$AMAZON_HOME.ui.HomeActivity" || (cls != null && cls in homes)
            GOOGLE_TV_HOME -> cls == "$GOOGLE_TV_HOME.home.HomeActivity" || cls == "$GOOGLE_TV_HOME.home.VanillaModeHomeActivity" || (cls != null && cls in homes)
            ANDROID_TV_HOME -> cls == "$ANDROID_TV_HOME.MainActivity" || (cls != null && cls in homes)
            LEANBACK_HOME -> cls == "$LEANBACK_HOME.MainActivity" || (cls != null && cls in homes)
            // Fibe's other screens (players, settings) are not its home: only the HOME activity is replaced.
            BELL_FIBE_HOME -> cls == BELL_FIBE_ACTIVITY || (cls != null && cls in homes)
            NETTV_HOME -> cls == NETTV_ACTIVITY || (cls != null && cls in homes)
            else -> false
        }

        /**
         * The TV's Settings, as an intent that does not go through Amazon's home. On Fire OS the plain
         * Settings action goes through Amazon's home on its way there (`HomeActivity_vNext` draws the
         * Settings panel inside itself), so [isStockHome] cannot tell it from a Home press and the
         * Home button watch puts couch-tv straight back (issue #75, the same as #5 in the on-TV app).
         * Fire OS's own Settings screen, started by name, stays on screen. Null on any other TV,
         * which keeps the plain Settings action.
         */
        fun amazonSettings(pm: PackageManager): Intent? {
            val i = Intent().setComponent(ComponentName(AMAZON_HOME, AMAZON_SETTINGS))
            return if (runCatching { pm.getPackageInfo(AMAZON_HOME, 0) }.isSuccess && pm.resolveActivity(i, 0) != null) i else null
        }

        /** Puts the watcher back on, only where a computer granted secure settings and the TV has a stock home. */
        fun ensure(c: Context) {
            if (declined(c)) return   // the person turned it off: never switched back on by itself
            if (c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") != PackageManager.PERMISSION_GRANTED) return
            if (STOCK_HOMES.none { p -> runCatching { c.packageManager.getPackageInfo(p, 0) }.isSuccess }) return
            runCatching {
                val cr = c.contentResolver
                val me = "${c.packageName}/${FireWatch::class.java.name}"
                val list = (Settings.Secure.getString(cr, "enabled_accessibility_services") ?: "").split(':').filter { it.isNotEmpty() && it != "null" }
                if (list.none { it == me || it == "${c.packageName}/.FireWatch" }) {
                    Settings.Secure.putString(cr, "enabled_accessibility_services", (list + me).joinToString(":"))
                    Log.i("couchtv.firewatch", "switched the Home button watch back on")
                }
                Settings.Secure.putInt(cr, "accessibility_enabled", 1)
            }.onFailure { Log.w("couchtv.firewatch", "could not switch the watch on: ${it.message}") }
        }
    }
}
