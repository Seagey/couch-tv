package dev.couchtv.ontv

/** Amazon hosts search and Settings in its launcher package as well as the actual home. */
internal object FireHomeWindow {
    /**
     * How long after a restart (SystemClock.elapsedRealtime) a newly connected watch counts as connected
     * at power on, when Amazon's home has already come up unseen. The TV home app uses the same two
     * minutes (FireWatch, issue #44).
     */
    const val BOOT_WINDOW_MS = 2 * 60_000L
    fun justRestarted(sinceBootMs: Long): Boolean = sinceBootMs in 0 until BOOT_WINDOW_MS

    /**
     * After a jump, jump again only while the last screen that came forward is another home and
     * couch-tv's own home is not showing (#332). FireHome caps the looks after one window event.
     */
    fun homeStillInFront(amazonHome: Boolean, otherHome: Boolean, ownHomeShown: Boolean): Boolean =
        (amazonHome || otherHome) && !ownHomeShown

    /**
     * #264: how long Amazon's home keeps counting as the screen in front after its window event.
     * It is never held longer than this, nor past the looks after a jump ([FireHome]).
     */
    const val AMAZON_HOME_HOLD_MS = 6_000L

    /**
     * #264: is Amazon's home the screen in front? A second, quick Home press brings it forward while the
     * jump to couch-tv is still settling, and that press fires no new window event, so the flag has to
     * outlive the first event. But it must never outlive the screen it describes: a stale one would let
     * the look after a jump pull somebody out of an app they had just opened.
     *
     * So it is dropped as soon as couch-tv's own window comes forward (a window event: [homeStillInFront]'s
     * ownHomeShown is [HomeActivity.isInFront()], which can still read false when that event arrives) or
     * any other app does, and [sinceSeenMs] caps the rest.
     *
     * @param amazonHomeNow this window event was Amazon's home
     * @param ownWindow couch-tv's own window (package [BuildConfig.APPLICATION_ID]) came forward
     * @param otherApp another app came forward: not a home, a hint window or a system overlay
     * @param sinceSeenMs how long ago Amazon's home was last seen (ignored while [amazonHomeNow])
     */
    fun amazonHomeInFrontNow(amazonHomeNow: Boolean, ownWindow: Boolean, otherApp: Boolean, sinceSeenMs: Long): Boolean =
        !ownWindow && !otherApp && (amazonHomeNow || sinceSeenMs <= AMAZON_HOME_HOLD_MS)

    /** #300: a Home key press counts as recent within [graceMs] of it. No key ever seen is not recent. */
    fun homeKeyRecent(homeKeyAt: Long, now: Long, graceMs: Long): Boolean =
        homeKeyAt > 0 && now - homeKeyAt in 0..graceMs

    /**
     * #300: the two Home-key facts, kept apart. A press couch-tv sends itself (the phone remote) is recent,
     * but only a key the WatchService caught turns the gate on: only that proves Fire OS hands the Home key
     * to an accessibility service. A gate opened by our own press would ignore every later real Home press
     * on a TV that never hands the key over.
     */
    class HomeKey(private val now: () -> Long, private val graceMs: Long) {
        @Volatile private var at = 0L           // elapsedRealtime of the last Home press, 0 if none
        @Volatile private var fromWatch = false  // the watch itself caught a Home key

        /** A Home press couch-tv sent: recent, but the gate stays as it was. */
        fun sent() { at = now() }

        /** The watch caught the key: recent, and the gate is on from now on. True the first time only. */
        fun caught(): Boolean {
            at = now()
            val first = !fromWatch
            fromWatch = true
            return first
        }

        /** Amazon's home without a Home key is search or the store only once the gate is on. */
        fun gateOn(): Boolean = fromWatch

        fun recent(): Boolean = homeKeyRecent(at, now(), graceMs)
    }

    fun isHome(pkg: String?, cls: String?, resolvedHomes: Set<String> = emptySet()): Boolean =
        pkg == "com.amazon.tv.launcher" && cls != null &&
            (cls == "com.amazon.tv.launcher.ui.HomeActivity_vNext" ||
                cls == "com.amazon.tv.launcher.ui.HomeActivity" || cls in resolvedHomes)

    /**
     * The new enabled_accessibility_services value for the home watch, or null to leave it alone.
     * Only the watch build (couch-tv-ontv-watch.apk) has the service: there it is added once. The plain
     * build has none, so it never writes it, and takes out a stale entry an earlier plain 0.13.3 wrote
     * (Android would otherwise keep listing a service this app does not have).
     */
    fun watchServices(current: String?, me: String, declared: Boolean): String? {
        val list = (current ?: "").split(':').filter { it.isNotEmpty() }
        return when {
            declared && me !in list -> (list + me).joinToString(":")
            !declared && me in list -> list.filter { it != me }.joinToString(":")
            else -> null
        }
    }

    /** What the self repair does about the watch (row 4 and N2 of the 4 Dec review): [wasOn] it was listed on at an earlier look, [declined] the person turned it off, [enable] put it back now. */
    class WatchChoice(val wasOn: Boolean, val declined: Boolean, val enable: Boolean)

    /**
     * The watch is put back unless the person turned it off. Listed: on, and any earlier no is forgotten (the person
     * switched it on again). Not listed: Android also drops a service when the app is force stopped, crashes, or a TV's
     * memory cleaner kills it, so "was listed, now gone" is not the person's no. Only [declined], which the watch
     * writes when it is unbound with the screen on and the app alive (see [unbindIsChoice]), or when the person
     * switches it off in Couch TV's own switch, keeps it off. Never listed: switched on while the home switch is on.
     * Listed but not bound is the caller's rebind, not this rule.
     */
    fun watchChoice(listed: Boolean, wasOn: Boolean, declined: Boolean, homeOn: Boolean): WatchChoice {
        if (listed) return WatchChoice(true, false, false)
        return WatchChoice(wasOn, declined, homeOn && !declined)
    }

    /** Within this long of our own write to the accessibility list, an unbind is our own rebind, not the person. */
    const val OWN_CHANGE_MS = 15_000L

    /**
     * The watch was unbound: is that the person switching it off? Yes when the screen is on and it was not our own
     * rebind or repair. A force stop or a crash kills the process with no unbind at all, and a standby kill happens
     * with the screen off.
     */
    /** The unbind follows the TV's Accessibility settings screen within this long, and the entry must still be missing [CONFIRM_MS] later. */
    const val SETTINGS_WINDOW_MS = 30_000L
    const val CONFIRM_MS = 5_000L

    /**
     * Could this unbind be the person switching the watch off? Only with the screen on, not our own rebind, the TV's Accessibility settings
     * screen the last window seen, and within [SETTINGS_WINDOW_MS] of it. A rewrite of the list by the Helper, Setup, another app or a boot tool is not.
     */
    fun unbindMayBeChoice(screenOn: Boolean, sinceOwnChangeMs: Long, lastWindowWasAccessibilitySettings: Boolean, sinceLastWindowMs: Long): Boolean =
        screenOn && sinceOwnChangeMs > OWN_CHANGE_MS && lastWindowWasAccessibilitySettings && sinceLastWindowMs in 0..SETTINGS_WINDOW_MS

    /** Still missing from Android's list a few seconds later: the person's no. Put back by somebody else: not. */
    fun confirmChoice(listedAgain: Boolean): Boolean = !listedAgain
}
