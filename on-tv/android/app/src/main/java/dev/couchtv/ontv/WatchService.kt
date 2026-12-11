package dev.couchtv.ontv

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent

/**
 * Sees Amazon's home come on screen, event for event, on Fire OS builds that give third-party
 * apps neither their own ADB nor usage events (both seen blocked on Fire OS 8.1.8.5 / RS8185).
 * FireHome switches this service on with the secure-settings grant, and Android keeps it bound
 * across reboots, so the Home key keeps landing on this app's home with no computer involved.
 *
 * On Xiaomi with "Couch TV in PatchWall's place" on, and on a Fire TV, it also filters keys (see
 * onKeyEvent). Key filtering is requested at run time only then, so on every other TV, and on a
 * Xiaomi with the switch off, no key passes through this app.
 */
class WatchService : AccessibilityService() {
    override fun onServiceConnected() {
        instance = this
        // Play: switched on without Agree on the disclosure: show it, and do nothing until Agree (PlayRules)
        if (!mayAct()) { DisclosureActivity.show(this); return }
        start()
    }
    private fun start() { connected = true; FireHome.readHomes(); applyKeyFilter(); FireHome.onWatchConnected() }
    /**
     * Android unbinds the service when the person switches it off in Accessibility. A force stop or a crash kills the
     * process with no unbind, and the standby kills happen with the screen off, so those are not the person's no
     * (N2, 4 Dec review): the self repair puts the watch back. Our own rebind is told apart by its timestamp.
     */
    override fun onUnbind(intent: android.content.Intent?): Boolean {
        val screenOn = runCatching { getSystemService(android.os.PowerManager::class.java)?.isInteractive == true }.getOrDefault(false)
        val nowMs = android.os.SystemClock.elapsedRealtime(); val app = applicationContext
        val onSettings = lastWindowPkg != null && lastWindowPkg == accessibilitySettingsPackage(app)
        if (FireHomeWindow.unbindMayBeChoice(screenOn, nowMs - ownChangeAt, onSettings, nowMs - lastWindowAt))
            android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
                if (FireHomeWindow.confirmChoice(SelfRepair.watchListed(app))) runCatching { SelfRepair.markDeclined(app) }
            }, FireHomeWindow.CONFIRM_MS)
        return super.onUnbind(intent)
    }
    override fun onDestroy() { connected = false; if (instance === this) instance = null; super.onDestroy() }
    override fun onInterrupt() {}
    private fun mayAct() = PlayRules.watchMayAct(BuildConfig.FLAVOR, Variant.agreed())

    override fun onAccessibilityEvent(e: AccessibilityEvent) {
        if (e.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) { lastWindowPkg = e.packageName?.toString(); lastWindowAt = android.os.SystemClock.elapsedRealtime() }
        if (e.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED || !mayAct()) return
        val pkg = e.packageName?.toString(); val cls = e.className?.toString()
        FireHome.seen(pkg, cls)
        when {
            FireHome.isPatchWall(pkg, cls) -> FireHome.onPatchWall()
            // "Open Couch TV when the TV comes on" is Off: the TV's own home coming up right after a wake is the TV waking, not a Home press
            runCatching { WakeReturn.ignoreHomeNow(this) }.getOrDefault(false) -> android.util.Log.i("couchtv.watch", "home right after a wake, the switch is Off: left alone")
            FireHome.isAmazonHome(pkg, cls) -> FireHome.onAmazonHome()
            else -> FireHome.onOtherHome(pkg, cls)
        }
    }

    /**
     * Xiaomi remotes: the PatchWall button arrives as KEYCODE_BUTTON_5 (scan code 580 on the
     * MiTV-AXFR0's remote, whose layout also maps 150 to it), and the TV's partnercustomizer turns
     * it into a start of PatchWall by name. Here it opens Couch TV instead and is swallowed (a long
     * press's repeats too: one open, on release). Every other key goes straight on; the check costs
     * about 2 to 4 ms per key press on that TV.
     */
    override fun onKeyEvent(e: KeyEvent): Boolean {
        if (!mayAct()) return false
        // Hisense Google TV (#202): Home from inside an app went app -> Google home -> couch-tv,
        // a few seconds of the Google home. Catch the key and open couch-tv directly (one open, on release).
        if (e.keyCode == KeyEvent.KEYCODE_HOME && catchesHome()) {
            if (e.action == KeyEvent.ACTION_UP && !e.isCanceled) App.openHome()
            return true
        }
        // #300: Fire OS starts Amazon's home from the Home key, and its search and Appstore share that
        // activity. The key arrives here first, so it is noted; it is never swallowed, Fire OS still opens
        // its home and FireHome puts couch-tv back on top.
        if (FireHome.isFireTv && e.keyCode == KeyEvent.KEYCODE_HOME && e.action == KeyEvent.ACTION_UP && !e.isCanceled)
            FireHome.noteHomeKey()
        if (e.keyCode != KeyEvent.KEYCODE_BUTTON_5 || !FireHome.replacePatchWall) return false
        if (e.action == KeyEvent.ACTION_UP && !e.isCanceled) App.openHome()
        return true
    }

    private fun catchesHome() = isHisense && App.homeEnabled(App.instance)

    private fun applyKeyFilter() {
        val info = serviceInfo ?: return
        // Fire TV too: the Home key tells Amazon's search and Appstore apart from its home (#300). Every
        // key is then handed straight on, as on any other TV (onKeyEvent returns false for it).
        val want = FireHome.replacePatchWall || isHisense || FireHome.isFireTv
        val has = info.flags and AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS != 0
        if (want == has) return
        info.flags = if (want) info.flags or AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS
            else info.flags and AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS.inv()
        serviceInfo = info
    }

    companion object {
        @Volatile var connected = false
        /** elapsedRealtime of our own write to the accessibility list (a rebind or a switch off): the unbind that follows is not the person. */
        @Volatile var ownChangeAt = -1_000_000L
        fun ownChange() { ownChangeAt = android.os.SystemClock.elapsedRealtime() }
        /** The last window this watch saw (its package) and when: the person switching it off in Accessibility is the last thing on screen before the unbind. */
        @Volatile var lastWindowPkg: String? = null
        @Volatile var lastWindowAt = 0L
        /** The package the TV's Accessibility settings screen belongs to, found at run time (it differs between TVs). */
        fun accessibilitySettingsPackage(c: android.content.Context): String? = runCatching {
            c.packageManager.resolveActivity(android.content.Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS), 0)?.activityInfo?.packageName
        }.getOrNull()
        private val isHisense = android.os.Build.MANUFACTURER.equals("Hisense", ignoreCase = true)
        @Volatile private var instance: WatchService? = null
        /** After "patchwall_replace" changes: start or stop filtering keys straight away. */
        /** Undo Couch TV (Settings): the running watch switches itself off in Android's own list. False when it is not running. */
        fun switchOff(): Boolean {
            val s = instance ?: return false
            if (android.os.Build.VERSION.SDK_INT < 24) return false
            return runCatching { s.disableSelf(); true }.getOrDefault(false)
        }
        /** Play: Agree on the disclosure while the watch was already switched on: it starts its job now. */
        fun agreedNow() {
            instance?.let { s -> android.os.Handler(android.os.Looper.getMainLooper()).post { if (!connected && s.mayAct()) s.start() } }
        }
        /** Play: the watch is switched on in Android's settings but waits for Agree (it reads nothing until then). */
        val waiting: Boolean get() = instance != null && !connected
        fun keyFilterChanged() {
            instance?.let { s -> android.os.Handler(android.os.Looper.getMainLooper()).post { s.applyKeyFilter() } }
        }
    }
}
