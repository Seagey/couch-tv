package app.couchtv.launcher

/**
 * Coming back on when the TV is switched on (AUTOSTART-1204 fix 1, 3 and the step 1 line), as plain decisions
 * with no Android in them, so WakeRulesTest checks them on a computer. WakeReturn does the Android part.
 *
 * The one safe rule (owner, 4 Dec 2026): never cover an HDMI input or live TV at power on. Couch TV opens
 * itself at a wake or a restart only when Couch TV, or the TV's own home, was in front when the TV went off,
 * and only when the TV's own home is positively what is in front now. When nothing says what is in front
 * (UNKNOWN: no usage access and no watch event), Couch TV stays out of the way; the computer route (Setup's
 * Helper) covers those TVs. Google's own home is never switched off.
 *
 * The same rules are in the on-TV app (dev.couchtv.ontv.WakeRules); keep the two in step.
 */
object WakeRules {
    /**
     * Option B, the home coming back on screen (a wake from standby, or back from an app): is the computer still there?
     * A TV's Wi-Fi is often not back for some seconds after a wake, so one failed look is not "the computer is off".
     * Before, one look of about 1 second swapped the working home for the saved copy (Couch original, "The home computer
     * isn't answering", no shows) and looked again only a minute later (a Toshiba, 8 Dec 2026, the computer on all the
     * while). Now it looks again every RESUME_GAP_MS for up to RESUME_WAIT_MS, and stops early when it answers or when
     * keepGoing() says the home is no longer on screen.
     */
    const val RESUME_WAIT_MS = 15_000L
    const val RESUME_GAP_MS = 1_500L
    /** After the saved copy did take over at a wake: the first look for the computer again (then the usual minute). */
    const val OFFLINE_SOON_MS = 5_000L
    fun reachableWithin(check: () -> Boolean, sleep: (Long) -> Unit, now: () -> Long, keepGoing: () -> Boolean = { true },
                        waitMs: Long = RESUME_WAIT_MS, gapMs: Long = RESUME_GAP_MS): Boolean {
        val end = now() + waitMs
        while (true) {
            if (check()) return true
            if (!keepGoing() || now() + gapMs > end) return false
            sleep(gapMs)
        }
    }

    /** What was in front. UNKNOWN: nothing says (no usage access, no watch). */
    enum class Front { OURS, STOCK_HOME, INPUT, OTHER, UNKNOWN }

    const val AMAZON_HOME = "com.amazon.tv.launcher"
    const val GOOGLE_TV_HOME = "com.google.android.apps.tv.launcherx"
    const val ANDROID_TV_HOME = "com.google.android.tvlauncher"
    const val PATCHWALL = "com.mitv.tvhome.atv"
    /** NetTV's launcher (Genius Systems, SEI Robotics NETTV box), a privileged system home (#397). */
    const val NETTV_HOME = "np.com.geniussystems.android.atv.launcher"
    val STOCK_HOMES = setOf(AMAZON_HOME, GOOGLE_TV_HOME, ANDROID_TV_HOME, PATCHWALL, NETTV_HOME, "com.google.android.leanbacklauncher")

    /** Windows that are not a screen the person is looking at. */
    val NOT_SCREENS = setOf("android", "com.android.systemui", "com.google.android.inputmethod.latin")

    /** A screensaver or ambient mode window: see-through, never what was "in front" (Couch TV is still under it). */
    fun isDream(pkg: String): Boolean {
        val p = pkg.lowercase()
        return p.contains("dream") || p.contains("screensaver") || p.contains("backdrop") || p.contains("ambient")
    }

    /** How far back the usage query looks. At a restart the input or app that came forward is older than the wake (BOOT_COMPLETED can be a minute late). */
    const val BOOT_LOOKBACK_MS = 10 * 60_000L
    fun lookBackMs(boot: Boolean, sinceWakeMs: Long, sinceBootMs: Long): Long =
        if (boot) minOf(maxOf(sinceBootMs, sinceWakeMs) + 3_000, BOOT_LOOKBACK_MS) else sinceWakeMs + 3_000
    /** Couch TV's own pauses in the first moments after the screen comes on are the wake's resume and pause, not the person leaving. */
    const val QUIET_AFTER_WAKE_MS = 3_000L

    /** Where the wait after the screen comes on is spent: the TV brings its input back first (1.1 s on a Xiaomi). */
    const val WAIT_MS = 2_000L
    /** Opening by hand this soon after a wake is the TV's own return to Couch TV, not the person. */
    const val CAME_ON_MS = 12_000L
    /** The self check looks at this long after a wake. */
    const val MISS_WINDOW_MS = 5 * 60_000L
    /** The Fix it card shows at most once a day. */
    const val CARD_GAP_MS = 24 * 60 * 60_000L

    fun isInput(pkg: String): Boolean {
        val p = pkg.lowercase()
        return p == "com.android.tv" || p == "com.google.android.tv" || p.contains("tvinput") || p.contains("hdmi") ||
            p.contains(".tv.input") || p.contains("livetv") || p.contains("live.tv") || p.contains("inputsource")
    }

    /** What a package name that came forward is. Null or a system window: UNKNOWN. */
    fun classify(pkg: String?, ours: Set<String>): Front = when {
        pkg == null || pkg in NOT_SCREENS || isDream(pkg) -> Front.UNKNOWN
        pkg in ours -> Front.OURS
        pkg in STOCK_HOMES -> Front.STOCK_HOME
        isInput(pkg) -> Front.INPUT
        else -> Front.OTHER
    }

    /**
     * Reopen Couch TV at a wake or a restart?
     * [wentOff]: what was in front when the TV went off (or last known, after a power cut).
     * [now]: what is in front 2 s after the wake. [enabled]: "Open Couch TV when the TV comes on" (default on).
     * Only a positive STOCK_HOME opens it: UNKNOWN is never a reason to cover what may be an input (owner, 4 Dec 2026).
     */
    fun shouldReopen(wentOff: Front, now: Front, enabled: Boolean): Boolean {
        if (!enabled) return false
        if (wentOff != Front.OURS && wentOff != Front.STOCK_HOME) return false
        return now == Front.STOCK_HOME
    }

    /**
     * N3 (4 Dec review): on a TV with no usage access and no watch nothing can say what is in front, so the rule never
     * opens and no miss would ever be counted. This is the "would have opened if it could see" case: Couch TV was in
     * front when the TV went off, the front is still unknown, and neither usage access nor the watch is there. It
     * only lets a hand open 12 s to 5 min later count as a miss, so the card gives its steps. It opens nothing.
     */
    fun wouldOpenIfItCouldSee(wentOff: Front, now: Front, enabled: Boolean, usage: Boolean, watch: Boolean): Boolean =
        enabled && wentOff == Front.OURS && now == Front.UNKNOWN && !usage && !watch

    /**
     * N4 (4 Dec review): with both Couch TV apps on one TV, only the one that holds the home role, or is the configured
     * home, opens at a wake. [otherInstalled]: the other Couch TV app is on this TV. [iHoldHome] / [otherHoldsHome]:
     * which one Android's home role (or the Home key) goes to. [iAmConfiguredHome]: neither holds it, and this app
     * is the one set up as the home.
     */
    fun ownsWake(iHoldHome: Boolean, otherInstalled: Boolean, otherHoldsHome: Boolean, iAmConfiguredHome: Boolean): Boolean = when {
        !otherInstalled -> true
        iHoldHome -> true
        otherHoldsHome -> false
        else -> iAmConfiguredHome
    }

    /**
     * The computer (Couch TV Setup's Helper, the bridge) reads this Settings.Global key and does nothing at switch on when it is "0".
     * Written when the person changes "Open Couch TV when the TV comes on" and once at app start. With both Couch TV apps on the TV
     * only the one that holds the home writes it ([ownsWake]); null means write nothing. Same text in both apps: keep them in step.
     */
    const val OPEN_ON_SWITCH_ON_KEY = "couchtv_open_on_switch_on"
    fun openOnSwitchOnValue(enabled: Boolean, ownsWake: Boolean): String? = if (!ownsWake) null else if (enabled) "1" else "0"

    /** True when Couch TV is already where the person left it, so there is nothing to open and it counts as "came on". */
    fun alreadyThere(now: Front) = now == Front.OURS

    /**
     * The self check: the person opened Couch TV by hand [sinceWake] ms after a wake, and Couch TV had not come
     * on by itself since that wake ([cameOnSinceWake]). Times are elapsed milliseconds; the first CAME_ON_MS are
     * the TV's own return and the reopen, never a miss. [wantedOpen]: the rule wanted to open Couch TV at that
     * wake (the feature is on, the TV went off on Couch TV or its home, and its home was in front): if it
     * rightly left an input or an app alone, opening Couch TV by hand later is not a miss.
     */
    fun isMiss(sinceWake: Long, cameOnSinceWake: Boolean, wantedOpen: Boolean, handOpenedAfterRestart: Boolean = false): Boolean =
        wantedOpen && !cameOnSinceWake && sinceWake <= MISS_WINDOW_MS && (sinceWake > CAME_ON_MS || handOpenedAfterRestart)

    // ----------------------------------------------------------------------- real TV test 4 Dec 2026 (a real Google TV)

    /**
     * Who started Couch TV, in order. After a restart, Couch TV came on by itself when the first start was this app's own reopen ([StartKind.OWN],
     * the extra [EXTRA_OWN_OPEN]) or the TV starting its home role ([StartKind.HOME], the HOME category). It is a miss when the first start was
     * a real hand start ([StartKind.HAND]: a launcher, `am start`) before either: a real Google TV ran its restart path after the person opened
     * Couch TV by hand, and that reopen counted as coming on, so no card showed. No clock is used: Couch TV is often the home itself, and a
     * TV's BOOT_COMPLETED can come late.
     */
    enum class StartKind { OWN, HOME, HAND }
    class Start(val at: Long, val kind: StartKind)
    enum class BootVerdict { NONE, CAME_ON, HAND_FIRST }

    /** The extra every start made by this app (and the Helper and Setup on its behalf) carries. */
    const val EXTRA_OWN_OPEN = "couchtv_own_open"
    fun startKind(hasOwnExtra: Boolean, isHomeIntent: Boolean): StartKind =
        if (hasOwnExtra) StartKind.OWN else if (isHomeIntent) StartKind.HOME else StartKind.HAND

    fun bootVerdict(starts: List<Start>): BootVerdict {
        val first = starts.minByOrNull { it.at } ?: return BootVerdict.NONE
        return if (first.kind == StartKind.HAND) BootVerdict.HAND_FIRST else BootVerdict.CAME_ON
    }

    /** At a restart, starts noted before decide only count if Couch TV stayed on screen: when the TV's own home, an input or another app is in front at decide, they did not. */
    fun startsKept(starts: List<Start>, frontAtBoot: Front): List<Start> =
        if (frontAtBoot == Front.STOCK_HOME || frontAtBoot == Front.INPUT || frontAtBoot == Front.OTHER) emptyList() else starts

    /** A miss counted by the look back for this boot is not counted again when the boot call arrives late. */
    fun keepMissCounted(boot: Boolean, lookBackCountedIt: Boolean): Boolean = boot && lookBackCountedIt

    /** A boot is judged once per process: BOOT_COMPLETED and the watch binding both call it, and the second call must not reset what was seen. */
    fun shouldJudgeBoot(boot: Boolean, alreadyJudged: Boolean): Boolean = !(boot && alreadyJudged)

    /** Show the card now? [misses]: counted so far, including this one. */
    fun showCard(misses: Int, neverAgain: Boolean, sinceLastCardMs: Long?): Boolean =
        misses >= 1 && !neverAgain && (sinceLastCardMs == null || sinceLastCardMs >= CARD_GAP_MS)

    /** Latest MOVE_TO_FOREGROUND package from (timestamp, package) pairs, ignoring system windows. */
    fun lastForeground(events: List<Pair<Long, String>>, sinceMs: Long): String? =
        events.filter { it.first >= sinceMs && it.second !in NOT_SCREENS && !isDream(it.second) }.maxByOrNull { it.first }?.second

    // ----------------------------------------------------------------------- round 3 (emulator report, 4 Dec 2026)

    /**
     * Bug 4: with "Open Couch TV when the TV comes on" Off, the Home button watch still put Couch TV back when the TV's own
     * home appeared right after a wake. When it is Off, the watch ignores the TV's own home coming forward in the first
     * WAKE_HOME_QUIET_MS after a wake or a restart. A Home press later, or a Home key the watch catches itself, still works.
     * [sinceWakeMs]: elapsed ms since the last wake (a huge number when there has been none).
     */
    const val WAKE_HOME_QUIET_MS = 30_000L
    fun ignoreHomeAfterWake(enabled: Boolean, sinceWakeMs: Long): Boolean = !enabled && sinceWakeMs in 0..WAKE_HOME_QUIET_MS

    /** One thing the TV's usage log says: the screen coming on or going off, or a screen coming to the front. */
    enum class EvKind { SCREEN_ON, SCREEN_OFF, FOREGROUND }
    class Ev(val at: Long, val kind: EvKind, val pkg: String? = null)

    /** What a look back found: the wake (wall clock ms) it judged, and whether the rule wanted Couch TV open at it. */
    class LookBack(val wakeAt: Long, val wanted: Boolean)

    /**
     * Bug 3: the self check only knew a wake when the watch's screen receiver was running. When Couch TV is opened by hand and
     * no wake is known, look back in the usage log (usage access granted) for the last screen on. Judge it the same way the
     * live rule does: Couch TV (or the TV's own home) was in front at the screen off before it, and the TV's own home
     * came forward in the first CAME_ON_MS after it with Couch TV not among them. Null when there is nothing to judge:
     * the switch is Off, no wake in the last 12 s to 5 min (a hand open earlier than that is the TV's own return), or that
     * wake was judged already ([countedWakeAt]). Times are wall clock ms. The usage log's own newest events (the hand open)
     * come after the window, so they cannot count as the wake's.
     */
    fun lookBack(events: List<Ev>, nowMs: Long, countedWakeAt: Long, ours: Set<String>, enabled: Boolean): LookBack? {
        if (!enabled) return null
        val wake = events.filter { it.kind == EvKind.SCREEN_ON }.maxByOrNull { it.at } ?: return null
        val since = nowMs - wake.at
        if (since <= CAME_ON_MS || since > MISS_WINDOW_MS || wake.at <= countedWakeAt) return null
        val off = events.filter { it.kind == EvKind.SCREEN_OFF && it.at < wake.at }.maxByOrNull { it.at } ?: return LookBack(wake.at, false)
        val before = events.filter { it.kind == EvKind.FOREGROUND && it.pkg != null && it.at <= off.at }.map { it.at to it.pkg!! }
        val wentOff = classify(lastForeground(before, 0L), ours)
        val after = events.filter { it.kind == EvKind.FOREGROUND && it.pkg != null && it.at >= wake.at && it.at <= wake.at + CAME_ON_MS }.map { it.at to it.pkg!! }
        val now = if (after.any { classify(it.second, ours) == Front.OURS }) Front.OURS else classify(lastForeground(after, 0L), ours)
        return LookBack(wake.at, shouldReopen(wentOff, now, true))
    }

    // ------------------------------------------------------------------------------------ brands and words

    enum class Brand { SONY, TCL, HISENSE, XIAOMI, PHILIPS, GOOGLE, FIRE, OTHER }

    fun brand(maker: String?, model: String? = null, fireHome: Boolean = false): Brand {
        val m = (maker ?: "").lowercase()
        return when {
            fireHome || m == "amazon" -> Brand.FIRE
            m == "sony" -> Brand.SONY
            m == "tcl" || m.contains("tcl") -> Brand.TCL
            m == "hisense" -> Brand.HISENSE
            m == "xiaomi" -> Brand.XIAOMI
            m.contains("philips") || m == "tp vision" || m == "tpvision" -> Brand.PHILIPS
            m == "google" -> Brand.GOOGLE
            else -> Brand.OTHER
        }
    }

    /** Which of the ways Android allows an app to open a screen from the background this TV has. */
    class Means(val overlay: Boolean, val watch: Boolean, val watchBuild: Boolean, val usage: Boolean, val sdk: Int,
                /** The Play build: it opens at power on through Home presses only, and has no overlay or usage permission to ask for. */
                val play: Boolean = false,
                /** Whether this TV has the Settings screen for each (an intent that resolves), so the card lists a path only where it exists. */
                val overlayScreen: Boolean = true, val usageScreen: Boolean = true, val accessScreen: Boolean = true,
                /** The TV's Settings screen resolves, for the Power settings button. */
                val settingsScreen: Boolean = true,
                /** Android 13 and newer, installed by hand (not from the store): Accessibility and Display over other apps stay greyed out until "Allow restricted settings" is on (row 16, 4 Dec review). */
                val restricted: Boolean = false,
                /** This TV has the App info screen, for the Open App info button. */
                val appInfoScreen: Boolean = true,
                /** Google TV (the Google TV home is installed): its Power on menu reads "Power-on behaviour" and "Google TV home screen". */
                val googleTv: Boolean = false) {
        /** Android 9 and older let any app start a screen; newer ones need a running watch or "Display over other apps". */
        /**
         * Couch TV opens at switch on only when it can start a screen (Android 9 and older, "Display over other apps", or the
         * watch) AND can tell the TV's own home from an input or an app (Usage access, or the watch, which sees the windows).
         * With the screen permission alone the front is never known, so the rule never opens: it is not counted as able.
         */
        val canOpen: Boolean get() = (sdk <= 28 || overlay || watch) && (usage || watch)
    }

    const val PATH_RESTRICTED = "Settings, Apps, Couch TV, the three dots menu at the top, Allow restricted settings. If the three dots are not there, try to switch the next step on once, then come back."
    const val PATH_OVERLAY = "Settings, Apps, Special app access, Display over other apps, Couch TV, On."
    const val PATH_WATCH = "Settings, Accessibility, Home button watch, On."
    const val PATH_USAGE = "Settings, Apps, Special app access, Usage access, Couch TV, On."
    const val NOTHING_POSSIBLE = "This TV always switches on to its own home. Press Home, or open Couch TV from your apps."

    /** The power on setting's menu path, where the maker is known to have one. */
    const val GOOGLE_TV_POWER_PATH = "Settings, System, Power and energy, Power-on behaviour."
    fun powerOnPath(b: Brand, googleTv: Boolean = false): String? = if (googleTv) GOOGLE_TV_POWER_PATH else when (b) {
        Brand.SONY, Brand.TCL, Brand.PHILIPS, Brand.GOOGLE -> "Settings, System, Power and energy, Power on behaviour."
        Brand.HISENSE, Brand.XIAOMI, Brand.OTHER -> "Settings, Device preferences, Power, or Settings, System, Power."
        Brand.FIRE -> null
    }

    /** The Fix it card: a heading and one step per line. Plain words, Australian spelling, sentence case, no dashes. */
    class FixPlan(val title: String, val lines: List<String>)

    const val COMPUTER_LINE = "Couch TV Setup on a computer that stays on opens Couch TV every time the TV turns on."

    fun fixPlan(b: Brand, m: Means): FixPlan {
        val lines = ArrayList<String>()
        val title = "Let's make Couch TV open every time"
        var n = 0
        powerOnPath(b, m.googleTv)?.let { p ->
            n++; lines.add("Step $n. On the TV, open $p")
            n++; lines.add(if (m.googleTv) "Step $n. Set Power-on behaviour to Google TV home screen, not Last used input."
                           else "Step $n. Set Power on behaviour to Home screen, not Last input.")
        }
        // Android 13 and newer greys out the watch and overlay switches for an app installed by hand, until this is allowed
        val needsWatch = m.watchBuild && !m.watch && m.accessScreen
        val needsOverlay = !m.play && !m.overlay && m.sdk > 28 && m.overlayScreen
        if (m.restricted && m.sdk >= 33 && (needsWatch || needsOverlay)) { n++; lines.add("Step $n. Allow restricted settings: $PATH_RESTRICTED") }
        // the Home button watch is a normal step on every Android TV and Google TV (owner, 4 Dec 2026)
        if (m.watchBuild && !m.watch && m.accessScreen) { n++; lines.add("Step $n. Turn on Home button watch: $PATH_WATCH") }
        // the Play build has neither permission, and a TV without the screen has no path to it
        if (!m.play && !m.overlay && m.sdk > 28 && m.overlayScreen) { n++; lines.add("Step $n. Turn on Display over other apps: $PATH_OVERLAY") }
        if (!m.play && !m.usage && m.usageScreen) { n++; lines.add("Step $n. " + (if (m.watch) "Optional, so Couch TV can see what was open: " else "Turn on Usage access, so Couch TV can see what was open: ") + PATH_USAGE) }
        // always: with every permission on, this is still the sure way (and the Power on step above is what is left to check)
        lines.add(COMPUTER_LINE)
        if (b == Brand.GOOGLE || b == Brand.FIRE) lines.add("Google's or Amazon's own home may show for a moment first. Couch TV then comes back on top.")
        if (lines.isEmpty()) lines.add(NOTHING_POSSIBLE)
        return FixPlan(title, lines)
    }

    /** Step 1's plain "When you switch the TV on" line, matching what this TV will really do. */
    const val PLAY_SWITCH_ON = "When you switch the TV on: your TV's own home shows first. " + COMPUTER_LINE
    fun switchOnLine(m: Means, googleTv: Boolean, enabled: Boolean = true): String = when {
        m.play -> PLAY_SWITCH_ON
        !enabled -> "When you switch the TV on: Couch TV stays out of the way. Open it from your apps."
        m.canOpen -> "When you switch the TV on: Couch TV opens again if it was open when the TV went off. If the TV starts on an input or live TV, Couch TV stays out of the way."
        m.watchBuild -> "When you switch the TV on: " + (if (googleTv) "Google TV" else "your TV's own home") + " shows first. Turn on Home button watch (" + PATH_WATCH.trimEnd('.') + ") and Couch TV comes on by itself."
        else -> "When you switch the TV on: " + (if (googleTv) "Google TV" else "your TV's own home") + " shows first. " + COMPUTER_LINE
    }

    /** Step 1's walk through for the Home button watch, a normal step on every TV that has it in this APK. Null when it is on already or this APK has none. */
    fun watchStepLine(m: Means): String? =
        if (m.watchBuild && !m.watch && m.accessScreen) "Turn on Home button watch: $PATH_WATCH" else null

    // ------------------------------------------------------------------------- "Fix it for me" (27 Jan 2027)

    /**
     * The card's "Fix it for me" button talks to Couch TV Setup's Helper on the computer through three global settings (no network
     * listener, no discovery). The Helper writes HELPER_KEY (the TV's own clock, seconds) every 30 s while it is looking after this TV;
     * the card writes REQUEST_KEY (its time in ms) and the Helper answers in RESULT_KEY as "<request>:<ok|power|failed>".
     * Same text in the on-TV app and the TV home app: keep the two in step.
     */
    const val HELPER_KEY = "couchtv_helper_seen"
    const val REQUEST_KEY = "couchtv_fix_request"
    const val RESULT_KEY = "couchtv_fix_result"
    /** A heartbeat younger than this means a computer is looking after this TV right now (the Helper beats every 30 s). */
    const val HELPER_FRESH_S = 120L
    /** The card waits this long for the answer, counted from when the request is written (the repair takes about 10 s, the Helper looks every 5 s, and a TV that dropped its link backs off up to 60 s before it is asked again). */
    const val FIX_WAIT_MS = 75_000L

    /** [seenSec]: the heartbeat as read, [nowSec]: this TV's clock. A beat a little ahead of the clock still counts; a long way ahead (the clock moved) does not. */
    fun helperFresh(seenSec: Long?, nowSec: Long): Boolean = seenSec != null && nowSec - seenSec in -10L..HELPER_FRESH_S

    private val SECONDS = Regex("^\\d{9,12}$")
    fun parseSeen(value: String?): Long? = value?.trim()?.takeIf { SECONDS.matches(it) }?.toLong()

    /**
     * Show the big "Fix it for me" button? Never when the person switched "Open Couch TV when the TV comes on" Off or chose Do not
     * show again, never in the Play build (it does not open at power on), only for the app that holds the home role
     * ([ownsWake]), only while a computer is looking after the TV ([helperFresh]), and only if this app can write the request ([canWrite]).
     */
    fun canOfferFix(helperFresh: Boolean, enabled: Boolean, neverAgain: Boolean, play: Boolean, ownsWake: Boolean, canWrite: Boolean): Boolean =
        helperFresh && enabled && !neverAgain && !play && ownsWake && canWrite

    /** CHECK: fixed, but this TV's Power on setting could not be read or set, so the person is asked to look at it. */
    enum class FixCode { OK, POWER, CHECK, FAILED }

    /** The answer for request [id], or null while the answer is not there (or is for another request). */
    fun parseResult(value: String?, id: String): FixCode? {
        val v = value?.trim() ?: return null
        val at = v.indexOf(':')
        if (at <= 0 || v.substring(0, at) != id) return null
        return when (v.substring(at + 1)) { "ok" -> FixCode.OK; "power" -> FixCode.POWER; "check" -> FixCode.CHECK; "failed" -> FixCode.FAILED; else -> null }
    }

    /** A card opened before the computer's heartbeat was written looks again this often, for this long. */
    const val HELPER_LOOK_EVERY_MS = 3_000L
    const val HELPER_LOOK_FOR_MS = 60_000L

    /** "Get Couch TV Setup": a QR to the page that puts Couch TV Setup on a computer, beside the steps that need no computer (mockup 6, 5 Dec 2026). */
    const val GET_SETUP_URL = "https://couchtv.joshuaseage.com/get/"
    const val GET_SETUP_TITLE = "Get Couch TV Setup"
    const val GET_SETUP_LINE = "Scan to put it on a computer."
    /** Step 1 shows the QR only where its "When you switch the TV on" line points at a computer. */
    fun showsGetSetup(switchOn: String): Boolean = switchOn.contains(COMPUTER_LINE)

    const val FIX_BUTTON = "Fix it for me"
    const val FIX_LINE = "Your computer will fix this. It takes about 10 seconds."
    const val FIX_WORKING = "Your computer is fixing it now."
    const val SHOW_STEPS = "Show me the steps"
    const val FIX_OK = "Fixed. Couch TV will open next time."
    const val FIX_POWER = "Nearly fixed. One setting is left that only the TV can change: Power on behaviour, then Home screen."
    const val FIX_POWER_GTV = "Nearly fixed. One setting is left that only the TV can change: Power-on behaviour, then Google TV home screen."
    const val FIX_CHECK = "Fixed. If Couch TV still does not open, check the TV's Power on setting."
    const val FIX_CHECK_GTV = "Fixed. If Couch TV still does not open, check the TV's Power-on behaviour."
    const val FIX_FAILED = "Your computer could not finish this. The steps are below."
    const val FIX_SILENT = "Your computer did not answer. Check it is on. The steps are below."
    const val OPEN_SETTINGS = "Open Settings"
    fun fixWords(code: FixCode?, googleTv: Boolean = false): String = when (code) {
        FixCode.OK -> FIX_OK
        FixCode.POWER -> if (googleTv) FIX_POWER_GTV else FIX_POWER
        FixCode.CHECK -> if (googleTv) FIX_CHECK_GTV else FIX_CHECK
        FixCode.FAILED -> FIX_FAILED
        null -> FIX_SILENT
    }
}
