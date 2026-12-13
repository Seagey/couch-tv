package app.couchtv.launcher

import app.couchtv.launcher.WakeRules.Brand
import app.couchtv.launcher.WakeRules.Front
import org.junit.Assert.*
import org.junit.Test

/** The safe rule for coming back on when the TV is switched on, the self check and the words (AUTOSTART-1204). */
class WakeRulesTest {
    private val me = setOf("app.couchtv.launcher")
    private fun means(overlay: Boolean = false, watch: Boolean = false, watchBuild: Boolean = true, usage: Boolean = false, sdk: Int = 34,
                      play: Boolean = false, overlayScreen: Boolean = true, usageScreen: Boolean = true, accessScreen: Boolean = true) =
        WakeRules.Means(overlay, watch, watchBuild, usage, sdk, play, overlayScreen, usageScreen, accessScreen)

    // ---- the safe rule: never cover an input or live TV
    @Test fun reopensWhenCouchTvWasInFrontAndTheTvsHomeCameUp() {
        assertTrue(WakeRules.shouldReopen(Front.OURS, Front.STOCK_HOME, true))
        assertTrue(WakeRules.shouldReopen(Front.STOCK_HOME, Front.STOCK_HOME, true))
    }
    @Test fun neverReopensWhenWhatIsInFrontIsUnknown() {
        // owner, 4 Dec 2026: safety wins; those TVs are covered by the computer route
        for (off in Front.values()) assertFalse("went off $off", WakeRules.shouldReopen(off, Front.UNKNOWN, true))
    }
    @Test fun onlyAPositiveHomeOpensIt() {
        for (off in Front.values()) for (now in Front.values())
            if (WakeRules.shouldReopen(off, now, true)) {
                assertTrue(off == Front.OURS || off == Front.STOCK_HOME)
                assertEquals(Front.STOCK_HOME, now)
            }
    }
    @Test fun restartLooksBackToBootAndAWakeLooksBackAboutFiveSeconds() {
        assertEquals(5_000L, WakeRules.lookBackMs(false, 2_000, 9_999_999))
        assertEquals(60_000L + 3_000, WakeRules.lookBackMs(true, 2_000, 60_000))
        assertEquals(WakeRules.BOOT_LOOKBACK_MS, WakeRules.lookBackMs(true, 2_000, 9_999_999))
    }
    @Test fun screensaverWindowsAreSeeThrough() {
        assertEquals(Front.UNKNOWN, WakeRules.classify("com.google.android.apps.tv.dreamx", me))
        assertEquals(Front.UNKNOWN, WakeRules.classify("com.google.android.backdrop", me))
        val e = listOf(1L to "com.google.android.tvlauncher", 5L to "com.google.android.apps.tv.dreamx")
        assertEquals("com.google.android.tvlauncher", WakeRules.lastForeground(e, 0))
    }
    @Test fun neverCoversAnInputOrLiveTv() {
        for (off in Front.values()) assertFalse("went off $off", WakeRules.shouldReopen(off, Front.INPUT, true))
    }
    @Test fun neverCoversAnotherApp() {
        for (off in Front.values()) assertFalse(WakeRules.shouldReopen(off, Front.OTHER, true))
    }
    @Test fun staysOutWhenAnInputOrAppWasInFrontWhenTheTvWentOff() {
        for (off in listOf(Front.INPUT, Front.OTHER, Front.UNKNOWN))
            for (now in Front.values()) assertFalse("$off then $now", WakeRules.shouldReopen(off, now, true))
    }
    @Test fun doesNothingWhenSwitchedOffOrAlreadyThere() {
        assertFalse(WakeRules.shouldReopen(Front.OURS, Front.STOCK_HOME, false))
        assertTrue(WakeRules.alreadyThere(Front.OURS))
        assertFalse(WakeRules.shouldReopen(Front.OURS, Front.OURS, true))
    }

    // ---- what is in front
    @Test fun classifiesPackages() {
        assertEquals(Front.OURS, WakeRules.classify("app.couchtv.launcher", me))
        assertEquals(Front.STOCK_HOME, WakeRules.classify("com.google.android.apps.tv.launcherx", me))
        assertEquals(Front.STOCK_HOME, WakeRules.classify("com.google.android.tvlauncher", me))
        assertEquals(Front.STOCK_HOME, WakeRules.classify("com.amazon.tv.launcher", me))
        assertEquals(Front.STOCK_HOME, WakeRules.classify("np.com.geniussystems.android.atv.launcher", me))  // NetTV (#397)
        assertEquals(Front.INPUT, WakeRules.classify("com.android.tv", me))
        assertEquals(Front.INPUT, WakeRules.classify("com.mediatek.tvinput.hdmi", me))
        assertEquals(Front.OTHER, WakeRules.classify("com.netflix.ninja", me))
        assertEquals(Front.UNKNOWN, WakeRules.classify(null, me))
        assertEquals(Front.UNKNOWN, WakeRules.classify("com.android.systemui", me))
    }
    @Test fun lastForegroundIgnoresSystemWindowsAndOldEvents() {
        val e = listOf(1L to "com.netflix.ninja", 5L to "com.android.tv", 9L to "com.android.systemui")
        assertEquals("com.android.tv", WakeRules.lastForeground(e, 0))
        assertNull(WakeRules.lastForeground(e, 6))
    }

    // ---- the self check
    @Test fun missOnlyBetweenTwelveSecondsAndFiveMinutes() {
        assertFalse(WakeRules.isMiss(3_000, false, true))
        assertTrue(WakeRules.isMiss(30_000, false, true))
        assertTrue(WakeRules.isMiss(5 * 60_000L, false, true))
        assertFalse(WakeRules.isMiss(5 * 60_000L + 1, false, true))
        assertFalse("came on by itself", WakeRules.isMiss(30_000, true, true))
    }
    @Test fun noMissWhenTheRuleRightlyLeftAnInputOrAppAlone() {
        assertFalse(WakeRules.isMiss(30_000, false, false))
    }
    @Test fun cardRules() {
        assertFalse(WakeRules.showCard(0, false, null))
        assertTrue(WakeRules.showCard(1, false, null))
        assertFalse("do not show again", WakeRules.showCard(3, true, null))
        assertFalse("once a day", WakeRules.showCard(2, false, 60_000))
        assertTrue(WakeRules.showCard(2, false, WakeRules.CARD_GAP_MS))
    }

    // ---- the words
    private fun allWords(): List<String> {
        val out = ArrayList<String>()
        for (b in Brand.values()) for (m in listOf(means(), means(watch = true, overlay = true, usage = true), means(watchBuild = false), means(sdk = 26), means(play = true), means(overlayScreen = false, usageScreen = false, accessScreen = false))) {
            val p = WakeRules.fixPlan(b, m); out.add(p.title); out.addAll(p.lines)
            out.add(WakeRules.switchOnLine(m, true)); out.add(WakeRules.switchOnLine(m, false)); out.add(WakeRules.switchOnLine(m, false, false))
            WakeRules.watchStepLine(m)?.let { out.add(it) }
        }
        return out
    }
    @Test fun noDashesAndSentenceCase() {
        for (w in allWords()) {
            assertFalse("dash in: $w", w.any { it == '-' || it == '–' || it == '—' })
            assertTrue("sentence case: $w", w.first().isUpperCase())
            assertFalse("never says cannot or not possible: $w", w.contains("cannot", true) || w.contains("not possible", true))
        }
    }
    @Test fun fixCardIsOneStepPerLineAndNeverEmpty() {
        for (b in Brand.values()) {
            val p = WakeRules.fixPlan(b, means())
            assertTrue(p.lines.isNotEmpty())
            for (l in p.lines) assertFalse("one step per line: $l", l.contains("\n") || Regex("Step \\d.*Step \\d").containsMatchIn(l))
        }
    }
    @Test fun sonyAndTclGetThePowerOnPathAndTheWatchStep() {
        for (b in listOf(Brand.SONY, Brand.TCL)) {
            val lines = WakeRules.fixPlan(b, means()).lines.joinToString("\n")
            assertTrue(lines.contains("Power on behaviour to Home screen"))
            assertTrue(lines.contains("Settings, System, Power and energy, Power on behaviour"))
            assertTrue(lines.contains(WakeRules.PATH_WATCH))
            assertTrue(lines.contains(WakeRules.PATH_OVERLAY))
        }
    }
    @Test fun plainApkPointsToSetupOnAComputer() {
        val lines = WakeRules.fixPlan(Brand.SONY, means(watchBuild = false)).lines
        assertTrue(lines.contains(WakeRules.COMPUTER_LINE))
        assertFalse(lines.any { it.contains(WakeRules.PATH_WATCH) })
        assertTrue(WakeRules.switchOnLine(means(watchBuild = false), true).contains(WakeRules.COMPUTER_LINE))
        assertNull(WakeRules.watchStepLine(means(watchBuild = false)))
    }
    @Test fun stepOneWalksThroughTheWatchUntilItIsOn() {
        assertEquals("Turn on Home button watch: ${WakeRules.PATH_WATCH}", WakeRules.watchStepLine(means()))
        assertNull(WakeRules.watchStepLine(means(watch = true)))
    }
    @Test fun switchOnLineMatchesWhatTheTvWillReallyDo() {
        assertTrue(WakeRules.switchOnLine(means(watch = true), true).contains("opens again if it was open"))
        assertTrue(WakeRules.switchOnLine(means(sdk = 26, usage = true), false).contains("opens again"))   // Android 9 and older start screens freely
        assertTrue(WakeRules.switchOnLine(means(), true).startsWith("When you switch the TV on: Google TV shows first"))
        assertTrue(WakeRules.switchOnLine(means(), false).contains("your TV's own home shows first"))
        assertTrue(WakeRules.switchOnLine(means(watch = true), true, enabled = false).contains("out of the way"))
    }
    // ---- the switch the computer reads (Settings.Global couchtv_open_on_switch_on)
    @Test fun theSwitchOnKeyIsWrittenAsOneOrZeroOnlyByTheAppThatHoldsTheHome() {
        assertEquals("couchtv_open_on_switch_on", WakeRules.OPEN_ON_SWITCH_ON_KEY)
        assertEquals("1", WakeRules.openOnSwitchOnValue(enabled = true, ownsWake = true))
        assertEquals("0", WakeRules.openOnSwitchOnValue(enabled = false, ownsWake = true))
        assertNull("the other Couch TV app holds the home: write nothing", WakeRules.openOnSwitchOnValue(enabled = true, ownsWake = false))
        assertNull(WakeRules.openOnSwitchOnValue(enabled = false, ownsWake = false))
    }
    // ---- row 6 (4 Dec review): a screen permission alone never sees the front, so it never opens
    @Test fun canOpenNeedsAScreenWayAndAWayToSeeTheFront() {
        assertFalse("overlay alone is blind", means(overlay = true).canOpen)
        assertFalse("Android 9 with no usage access and no watch is blind", means(sdk = 26).canOpen)
        assertTrue(means(overlay = true, usage = true).canOpen)
        assertTrue(means(watch = true).canOpen)
        assertTrue(means(sdk = 26, usage = true).canOpen)
        assertFalse("usage access alone cannot start a screen", means(usage = true).canOpen)
    }
    @Test fun overlayAloneIsToldTheTruthAndUsageAccessIsAStepNotAnOption() {
        val m = means(overlay = true)
        assertFalse(WakeRules.switchOnLine(m, true).contains("opens again"))
        val usageLine = WakeRules.fixPlan(Brand.SONY, m).lines.first { it.contains(WakeRules.PATH_USAGE) }
        assertFalse(usageLine, usageLine.contains("Optional"))
        assertTrue(usageLine, usageLine.contains("Turn on Usage access"))
        // with the watch on, the watch sees the windows, so Usage access really is optional
        val withWatch = WakeRules.fixPlan(Brand.SONY, means(watch = true)).lines.first { it.contains(WakeRules.PATH_USAGE) }
        assertTrue(withWatch, withWatch.contains("Optional"))
    }
    @Test fun playBuildAsksForNothingItLacksAndSaysItDoesNotOpenAtPowerOn() {
        for (b in Brand.values()) {
            val lines = WakeRules.fixPlan(b, means(play = true)).lines.joinToString("\n")
            assertFalse(lines.contains(WakeRules.PATH_OVERLAY)); assertFalse(lines.contains(WakeRules.PATH_USAGE))
        }
        assertTrue(WakeRules.switchOnLine(means(play = true, watch = true), true).contains(WakeRules.COMPUTER_LINE)); assertEquals(WakeRules.PLAY_SWITCH_ON, WakeRules.switchOnLine(means(play = true, watch = true), true))
    }
    @Test fun aPathIsListedOnlyWhereItsSettingsScreenExists() {
        val lines = WakeRules.fixPlan(Brand.OTHER, means(overlayScreen = false, usageScreen = false, accessScreen = false)).lines.joinToString("\n")
        assertFalse(lines.contains(WakeRules.PATH_OVERLAY)); assertFalse(lines.contains(WakeRules.PATH_USAGE)); assertFalse(lines.contains(WakeRules.PATH_WATCH))
        assertNull(WakeRules.watchStepLine(means(accessScreen = false)))
    }
    @Test fun cardStillGivesStepsWhenEveryPermissionIsOn() {
        val all = means(overlay = true, watch = true, usage = true)
        for (b in listOf(Brand.GOOGLE, Brand.SONY, Brand.TCL, Brand.HISENSE)) {
            val lines = WakeRules.fixPlan(b, all).lines
            assertTrue("$b has a Power on step", lines.any { it.contains("Power on behaviour") || it.contains("Power") })
            assertTrue("$b has the computer line", lines.contains(WakeRules.COMPUTER_LINE))
        }
        assertTrue(WakeRules.fixPlan(Brand.GOOGLE, all).lines.any { it.contains("Set Power on behaviour to Home screen") })
        for (b in Brand.values()) assertTrue("$b card is never only a title and a note", WakeRules.fixPlan(b, all).lines.contains(WakeRules.COMPUTER_LINE))
    }
    @Test fun noMissWhenAHomePressComesAfterARuleThatLeftTheTvAlone() {
        // the rule rightly left an input or an app alone: a Home press 20 s, 2 min or 4 min later is the person, not a miss
        for (ms in listOf(13_000L, 20_000L, 120_000L, 5 * 60_000L)) assertFalse("at $ms", WakeRules.isMiss(ms, false, false))
        // and nothing counts after the five minute window or inside the TV's own 12 s
        assertFalse(WakeRules.isMiss(6 * 60_000L, false, true)); assertFalse(WakeRules.isMiss(12_000, false, true))
        // the rule never wants to open over an input or an app
        for (now in listOf(Front.INPUT, Front.OTHER, Front.UNKNOWN)) for (off in Front.values()) assertFalse(WakeRules.shouldReopen(off, now, true))
    }
    @Test fun brands() {
        assertEquals(Brand.SONY, WakeRules.brand("Sony"))
        assertEquals(Brand.TCL, WakeRules.brand("TCL"))
        assertEquals(Brand.FIRE, WakeRules.brand("Whatever", fireHome = true))
        assertEquals(Brand.OTHER, WakeRules.brand("Acme"))
    }

    // ---- N3: no usage access and no watch, a hand open after a wake still counts
    @Test fun blindTvCountsAHandOpenWhenCouchTvWasInFrontAtOff() {
        assertTrue(WakeRules.wouldOpenIfItCouldSee(Front.OURS, Front.UNKNOWN, true, usage = false, watch = false))
        assertTrue(WakeRules.isMiss(60_000, false, true))
        // it never opens: the safe rule is untouched
        assertFalse(WakeRules.shouldReopen(Front.OURS, Front.UNKNOWN, true))
    }
    @Test fun blindRuleNeedsAllOfItsParts() {
        assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.OURS, Front.UNKNOWN, false, false, false))   // feature off
        assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.OURS, Front.UNKNOWN, true, true, false))     // usage access can see
        assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.OURS, Front.UNKNOWN, true, false, true))     // the watch can see
        assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.OTHER, Front.UNKNOWN, true, false, false))   // not on Couch TV at off
        assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.INPUT, Front.UNKNOWN, true, false, false))
        assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.UNKNOWN, Front.UNKNOWN, true, false, false))
        for (now in listOf(Front.INPUT, Front.OTHER, Front.STOCK_HOME, Front.OURS)) assertFalse(WakeRules.wouldOpenIfItCouldSee(Front.OURS, now, true, false, false))
    }

    // ---- N4: with both Couch TV apps on one TV only the one that holds the home reopens
    @Test fun onlyTheAppThatHoldsTheHomeOpensAtWake() {
        assertTrue(WakeRules.ownsWake(iHoldHome = false, otherInstalled = false, otherHoldsHome = false, iAmConfiguredHome = false))
        assertTrue(WakeRules.ownsWake(true, true, false, false))
        assertFalse(WakeRules.ownsWake(false, true, true, true))
        assertFalse(WakeRules.ownsWake(false, true, true, false))
        // neither holds it (Google's own home): the configured one opens, the other stays quiet
        assertTrue(WakeRules.ownsWake(false, true, false, true))
        assertFalse(WakeRules.ownsWake(false, true, false, false))
    }

    // ---- row 16: Allow restricted settings
    @Test fun restrictedSettingsStepComesBeforeTheWatchStep() {
        val lines = WakeRules.fixPlan(Brand.SONY, means().let { WakeRules.Means(false, false, true, false, 34, false, true, true, true, true, restricted = true) }).lines
        val r = lines.indexOfFirst { it.contains("Allow restricted settings") }
        val w = lines.indexOfFirst { it.contains(WakeRules.PATH_WATCH) }
        assertTrue(r >= 0 && w > r)
        assertTrue(lines[r].contains("three dots"))
    }
    @Test fun noRestrictedStepWhenAllowedOrOlderAndroidOrNothingToUnlock() {
        fun lines(sdk: Int, restricted: Boolean, watch: Boolean = false, overlay: Boolean = false) =
            WakeRules.fixPlan(Brand.SONY, WakeRules.Means(overlay, watch, true, false, sdk, false, true, true, true, true, restricted = restricted)).lines.joinToString("\n")
        assertFalse(lines(34, false).contains("Allow restricted settings"))
        assertFalse(lines(30, true).contains("Allow restricted settings"))
        assertFalse(lines(34, true, watch = true, overlay = true).contains("Allow restricted settings"))
    }

    // ---- N11: the title is plain and positive
    @Test fun cardTitleIsPositive() {
        for (b in Brand.values()) assertEquals("Let's make Couch TV open every time", WakeRules.fixPlan(b, means()).title)
    }

    // ---- round 3, bug 4: the switch Off means the watch ignores the TV's own home right after a wake
    @Test fun switchOffIgnoresTheHomeInTheFirst30SecondsAfterAWake() {
        assertTrue(WakeRules.ignoreHomeAfterWake(false, 0))
        assertTrue(WakeRules.ignoreHomeAfterWake(false, 2_500))
        assertTrue(WakeRules.ignoreHomeAfterWake(false, 30_000))
    }
    @Test fun switchOffStillBringsCouchTvBackLaterAndWithNoWake() {
        assertFalse(WakeRules.ignoreHomeAfterWake(false, 30_001))
        assertFalse(WakeRules.ignoreHomeAfterWake(false, 100_000 + 5_000_000))   // no wake yet: a huge gap
        assertFalse(WakeRules.ignoreHomeAfterWake(false, -1))
    }
    @Test fun switchOnNeverIgnoresTheHome() {
        assertFalse(WakeRules.ignoreHomeAfterWake(true, 0))
        assertFalse(WakeRules.ignoreHomeAfterWake(true, 5_000))
    }

    // ---- round 3, bug 3: look back for a wake when Couch TV is opened by hand and nothing recorded it
    private val ON = WakeRules.EvKind.SCREEN_ON
    private val OFF = WakeRules.EvKind.SCREEN_OFF
    private val FG = WakeRules.EvKind.FOREGROUND
    private val ago = 1_000_000L
    /** Couch TV in front, screen off at -400 s, on at -100 s, the TV's own home comes forward 1 s after. */
    private fun missedWake(offPkg: String = "app.couchtv.launcher", afterPkg: String? = WakeRules.GOOGLE_TV_HOME) = listOfNotNull(
        WakeRules.Ev(ago - 900_000, FG, offPkg), WakeRules.Ev(ago - 400_000, OFF), WakeRules.Ev(ago - 100_000, ON),
        afterPkg?.let { WakeRules.Ev(ago - 99_000, FG, it) })
    @Test fun lookBackCountsAMissedWakeWhenCouchTvWasInFrontAtTheScreenOff() {
        val lb = WakeRules.lookBack(missedWake(), ago, 0L, me, true)!!
        assertTrue(lb.wanted); assertEquals(ago - 100_000, lb.wakeAt)
        // and that is a miss for the self check when it is opened now (100 s after the wake)
        assertTrue(WakeRules.isMiss(100_000, false, lb.wanted))
    }
    @Test fun lookBackNothingWhenTheSwitchIsOff() = assertNull(WakeRules.lookBack(missedWake(), ago, 0L, me, false))
    @Test fun lookBackNotWantedWhenAnotherAppOrAnInputWasInFrontAtTheScreenOff() {
        assertFalse(WakeRules.lookBack(missedWake(offPkg = "com.netflix.ninja"), ago, 0L, me, true)!!.wanted)
        assertFalse(WakeRules.lookBack(missedWake(offPkg = "com.google.android.tv"), ago, 0L, me, true)!!.wanted)
    }
    @Test fun lookBackNotWantedWhenTheTvWokeOnAnInputOrCouchTvCameOnItself() {
        assertFalse(WakeRules.lookBack(missedWake(afterPkg = "com.google.android.tv"), ago, 0L, me, true)!!.wanted)
        assertFalse(WakeRules.lookBack(missedWake(afterPkg = "app.couchtv.launcher"), ago, 0L, me, true)!!.wanted)
        assertFalse(WakeRules.lookBack(missedWake(afterPkg = null), ago, 0L, me, true)!!.wanted)   // nothing came forward: it was already there
    }
    @Test fun lookBackNothingToJudgeWhenTheWakeIsTooNewTooOldOrCountedAlready() {
        assertNull(WakeRules.lookBack(missedWake(), ago - 100_000 + 5_000, 0L, me, true))            // 5 s: the TV's own return
        assertNull(WakeRules.lookBack(missedWake(), ago - 100_000 + 400_000, 0L, me, true))          // 400 s: past the 5 minute window
        assertNull(WakeRules.lookBack(missedWake(), ago, ago - 100_000, me, true))                    // judged already
        assertNull(WakeRules.lookBack(emptyList(), ago, 0L, me, true))
    }
    @Test fun lookBackJudgesTheNewestWakeOnly() {
        val two = listOf(WakeRules.Ev(ago - 5_000_000, FG, "app.couchtv.launcher"), WakeRules.Ev(ago - 4_900_000, OFF), WakeRules.Ev(ago - 4_800_000, ON)) + missedWake()
        assertEquals(ago - 100_000, WakeRules.lookBack(two, ago, 0L, me, true)!!.wakeAt)
    }
    @Test fun lookBackHandOpenEventIsNotTheWakesOwn() {
        // Couch TV opened by hand 100 s after the wake is in the log too, but outside the 12 s window after the wake
        val withHandOpen = missedWake() + WakeRules.Ev(ago - 1_000, FG, "app.couchtv.launcher")
        assertTrue(WakeRules.lookBack(withHandOpen, ago, 0L, me, true)!!.wanted)
    }

    // ---- "Fix it for me" (27 Jan 2027): the heartbeat and the request rules
    @Test fun aHeartbeatUnderTwoMinutesOldIsFresh() {
        assertTrue(WakeRules.helperFresh(1_000L, 1_000L))
        assertTrue(WakeRules.helperFresh(1_000L, 1_000L + 119))
        assertTrue(WakeRules.helperFresh(1_000L, 1_000L + 120))
        assertFalse(WakeRules.helperFresh(1_000L, 1_000L + 121))
    }
    @Test fun noHeartbeatOrOneFarAheadOfTheClockIsNotFresh() {
        assertFalse(WakeRules.helperFresh(null, 5_000L))
        assertTrue(WakeRules.helperFresh(5_005L, 5_000L))     // a few seconds ahead: the clocks are not exact
        assertFalse(WakeRules.helperFresh(9_000L, 5_000L))    // the TV's clock moved back: not trusted
    }
    @Test fun theHeartbeatIsReadOnlyAsSeconds() {
        assertEquals(1_800_000_000L, WakeRules.parseSeen("1800000000"))
        assertEquals(1_800_000_000L, WakeRules.parseSeen(" 1800000000\n"))
        for (bad in listOf(null, "", "null", "abc", "1; reboot", "12", "1800000000000000")) assertNull("$bad", WakeRules.parseSeen(bad))
    }
    @Test fun theBigButtonShowsOnlyWhenEveryRuleAllowsIt() {
        fun offer(fresh: Boolean = true, enabled: Boolean = true, never: Boolean = false, play: Boolean = false, owns: Boolean = true, write: Boolean = true) =
            WakeRules.canOfferFix(fresh, enabled, never, play, owns, write)
        assertTrue(offer())
        assertFalse("no fresh heartbeat", offer(fresh = false))
        assertFalse("the switch is Off", offer(enabled = false))
        assertFalse("Do not show again", offer(never = true))
        assertFalse("Play build", offer(play = true))
        assertFalse("the other Couch TV app holds the home", offer(owns = false))
        assertFalse("cannot write the request", offer(write = false))
    }
    @Test fun anAnswerCountsOnlyForItsOwnRequest() {
        assertEquals(WakeRules.FixCode.OK, WakeRules.parseResult("1800000000123:ok", "1800000000123"))
        assertEquals(WakeRules.FixCode.POWER, WakeRules.parseResult("1800000000123:power", "1800000000123"))
        assertEquals(WakeRules.FixCode.FAILED, WakeRules.parseResult("1800000000123:failed\n", "1800000000123"))
        assertEquals(WakeRules.FixCode.CHECK, WakeRules.parseResult("1800000000123:check", "1800000000123"))
        assertNull(WakeRules.parseResult("1800000000123:working", "1800000000123"))     // claimed, not done yet
        assertNull(WakeRules.parseResult("1800000000122:ok", "1800000000123"))     // an old answer
        assertNull(WakeRules.parseResult("1800000000123:maybe", "1800000000123"))
        assertNull(WakeRules.parseResult("", "1800000000123"))
        assertNull(WakeRules.parseResult(null, "1800000000123"))
        assertNull(WakeRules.parseResult(":ok", ""))
    }
    @Test fun theFixWordsArePlain() {
        assertEquals("Fixed. Couch TV will open next time.", WakeRules.fixWords(WakeRules.FixCode.OK))
        assertTrue(WakeRules.FIX_FAILED.endsWith("The steps are below."))
        assertTrue(WakeRules.FIX_SILENT.endsWith("The steps are below."))
        assertEquals("Fixed. If Couch TV still does not open, check the TV's Power on setting.", WakeRules.fixWords(WakeRules.FixCode.CHECK))
        assertEquals(75_000L, WakeRules.FIX_WAIT_MS)
        assertEquals("Your computer will fix this. It takes about 10 seconds.", WakeRules.FIX_LINE)
        for (w in listOf(WakeRules.FIX_BUTTON, WakeRules.FIX_LINE, WakeRules.FIX_WORKING, WakeRules.SHOW_STEPS, WakeRules.FIX_OK,
                         WakeRules.FIX_POWER, WakeRules.FIX_CHECK, WakeRules.FIX_FAILED, WakeRules.FIX_SILENT, WakeRules.OPEN_SETTINGS)) {
            assertFalse(w, w.contains('–') || w.contains('—'))
            assertFalse(w, w.contains("Beta") || w.contains("Experimental"))
        }
        for (c in listOf(WakeRules.FixCode.OK, WakeRules.FixCode.POWER, WakeRules.FixCode.CHECK, WakeRules.FixCode.FAILED, null)) assertTrue(WakeRules.fixWords(c).isNotEmpty())
    }

    // ---- real TV test 4 Dec 2026 (Toshiba Google TV): who started Couch TV, in order
    private fun st(at: Long, k: WakeRules.StartKind) = WakeRules.Start(at, k)
    private val OWN = WakeRules.StartKind.OWN
    private val HOME = WakeRules.StartKind.HOME
    private val HAND = WakeRules.StartKind.HAND
    @Test fun startKindsAreToldApart() {
        assertEquals(OWN, WakeRules.startKind(hasOwnExtra = true, isHomeIntent = false))
        assertEquals(OWN, WakeRules.startKind(hasOwnExtra = true, isHomeIntent = true))
        assertEquals(HOME, WakeRules.startKind(hasOwnExtra = false, isHomeIntent = true))
        assertEquals(HAND, WakeRules.startKind(hasOwnExtra = false, isHomeIntent = false))
    }
    @Test fun theRealToshibaCaseIsAMissWithTheCard() {
        // watch off, boot, Google home, hand open at 65 s, then the restart path reopens (own, 66 s)
        val starts = listOf(st(65_000, HAND), st(66_000, OWN))
        assertEquals(WakeRules.BootVerdict.HAND_FIRST, WakeRules.bootVerdict(starts))
        assertTrue(WakeRules.isMiss(2_000, false, true, handOpenedAfterRestart = true))
        assertTrue(WakeRules.showCard(1, neverAgain = false, sinceLastCardMs = null))
        assertFalse("never again still wins", WakeRules.showCard(1, neverAgain = true, sinceLastCardMs = null))
        assertFalse("card gap still wins", WakeRules.showCard(2, neverAgain = false, sinceLastCardMs = 60_000))
        assertTrue("the Fix it for me button shows with a fresh Helper heartbeat", WakeRules.canOfferFix(true, true, false, false, true, true))
        assertFalse(WakeRules.canOfferFix(false, true, false, false, true, true))
    }
    @Test fun theWatchReopenAtThirtySecondsCameOn() {
        val starts = listOf(st(30_000, OWN), st(70_000, HAND))
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(starts))
    }
    @Test fun theSystemStartingCouchTvAsHomeAtSeventySecondsCameOn() {
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(listOf(st(70_000, HOME))))
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(listOf(st(70_000, HOME), st(75_000, HAND))))
    }
    @Test fun aHelperStartWithTheMarkCameOn() {
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(listOf(st(20_000, OWN))))
    }
    @Test fun aSecondBootCallAfterComingOnKeepsIt() {
        val starts = listOf(st(30_000, OWN))
        assertTrue(WakeRules.shouldJudgeBoot(boot = true, alreadyJudged = false))
        assertFalse("the watch binding at 75 s must not judge the boot again", WakeRules.shouldJudgeBoot(boot = true, alreadyJudged = true))
        assertTrue("a screen on wake is always judged", WakeRules.shouldJudgeBoot(boot = false, alreadyJudged = true))
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(starts))
    }
    @Test fun noStartsYetIsNoVerdictAndOrderBeatsListOrder() {
        assertEquals(WakeRules.BootVerdict.NONE, WakeRules.bootVerdict(emptyList()))
        assertEquals(WakeRules.BootVerdict.HAND_FIRST, WakeRules.bootVerdict(listOf(st(9, OWN), st(3, HAND))))
    }
    @Test fun aHandOpenInsideTheFirstTwelveSecondsIsOnlyAMissAfterARestart() {
        assertFalse(WakeRules.isMiss(4_000, false, true))
        assertFalse(WakeRules.isMiss(4_000, false, false, handOpenedAfterRestart = true))
        assertFalse(WakeRules.isMiss(5 * 60_000L + 1, false, true, handOpenedAfterRestart = true))
        assertFalse(WakeRules.isMiss(4_000, true, true, handOpenedAfterRestart = true))
    }
    @Test fun googleTvReadsGoogleTvHomeScreen() {
        val m = WakeRules.Means(overlay = false, watch = false, watchBuild = true, usage = false, sdk = 30, googleTv = true)
        val lines = WakeRules.fixPlan(Brand.OTHER, m).lines.joinToString("\n")      // a Toshiba Google TV is the OTHER brand
        assertTrue(lines, lines.contains("Settings, System, Power and energy, Power-on behaviour."))
        assertTrue(lines, lines.contains("Power-on behaviour to Google TV home screen, not Last used input"))
        assertEquals("Settings, System, Power and energy, Power-on behaviour.", WakeRules.powerOnPath(Brand.OTHER, true))
        assertTrue(WakeRules.fixWords(WakeRules.FixCode.POWER, true).contains("Google TV home screen"))
        for (w in lines.lines() + WakeRules.FIX_POWER_GTV) {
            assertFalse("dash in: $w", w.any { it == '–' || it == '—' })
            assertTrue(w.first().isUpperCase())
        }
    }
    @Test fun otherBrandsKeepTheirOwnWord() {
        for (b in listOf(Brand.SONY, Brand.TCL, Brand.GOOGLE)) {
            val lines = WakeRules.fixPlan(b, means()).lines.joinToString("\n")
            assertTrue(lines.contains("Power on behaviour to Home screen"))
            assertFalse(lines.contains("Google TV home screen"))
        }
        assertEquals(WakeRules.FIX_POWER, WakeRules.fixWords(WakeRules.FixCode.POWER))
        assertFalse(WakeRules.FIX_POWER.contains("Google TV"))
    }

    @Test fun startsThatDidNotStayOnScreenAreForgotten() {
        val home = listOf(st(5_000, HOME))
        // system starts Couch TV as home, the TV's boot controller puts Google's home on top, then a hand open
        val kept = WakeRules.startsKept(home, WakeRules.Front.STOCK_HOME)
        assertEquals(WakeRules.BootVerdict.HAND_FIRST, WakeRules.bootVerdict(kept + st(70_000, HAND)))
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(kept + st(70_000, OWN)))
        assertEquals("another app or an input in front is the same", emptyList<WakeRules.Start>(), WakeRules.startsKept(home, WakeRules.Front.INPUT))
        assertEquals(home, WakeRules.startsKept(home, WakeRules.Front.OURS))
        assertEquals("nothing known: keep them", home, WakeRules.startsKept(home, WakeRules.Front.UNKNOWN))
        assertEquals(WakeRules.BootVerdict.CAME_ON, WakeRules.bootVerdict(WakeRules.startsKept(home, WakeRules.Front.OURS) + st(70_000, HAND)))
    }
    @Test fun theCheckWordsUseTheGoogleTvName() {
        assertEquals("Fixed. If Couch TV still does not open, check the TV's Power-on behaviour.", WakeRules.fixWords(WakeRules.FixCode.CHECK, googleTv = true))
        assertEquals("Fixed. If Couch TV still does not open, check the TV's Power on setting.", WakeRules.fixWords(WakeRules.FixCode.CHECK, googleTv = false))
        assertFalse(WakeRules.FIX_CHECK_GTV.contains('–') || WakeRules.FIX_CHECK_GTV.contains('—'))
    }
    @Test fun aMissTheLookBackCountedIsNotCountedAgainAtTheBootCall() {
        assertTrue(WakeRules.keepMissCounted(boot = true, lookBackCountedIt = true))
        assertFalse(WakeRules.keepMissCounted(boot = true, lookBackCountedIt = false))
        assertFalse("a screen on wake is a new wake", WakeRules.keepMissCounted(boot = false, lookBackCountedIt = true))
    }
    @Test fun getCouchTvSetupQrWordsAndWhereItShows() {
        assertEquals("https://couchtv.joshuaseage.com/get/", WakeRules.GET_SETUP_URL)
        assertEquals("Get Couch TV Setup", WakeRules.GET_SETUP_TITLE)
        assertEquals("Scan to put it on a computer.", WakeRules.GET_SETUP_LINE)
        assertFalse(WakeRules.GET_SETUP_LINE.contains('–') || WakeRules.GET_SETUP_LINE.contains('—'))
        // Step 1 shows it where its switch on line points at a computer, and not where Couch TV opens by itself
        assertTrue(WakeRules.showsGetSetup(WakeRules.switchOnLine(means(watchBuild = false), true)))
        assertTrue(WakeRules.showsGetSetup(WakeRules.switchOnLine(means(play = true), false)))
        assertFalse(WakeRules.showsGetSetup(WakeRules.switchOnLine(means(), true, enabled = false)))
        assertFalse(WakeRules.showsGetSetup(""))
    }

    // ---- option B after a wake: the Wi-Fi is not back yet, the computer is on (a Toshiba, 8 Dec 2026)
    private class Clock { var t = 0L; var looks = 0 }
    private fun look(c: Clock, answersAtMs: Long?, keepGoing: () -> Boolean = { true }, waitMs: Long = WakeRules.RESUME_WAIT_MS) =
        WakeRules.reachableWithin({ c.looks++; c.t += 1_200; answersAtMs != null && c.t >= answersAtMs }, { c.t += it }, { c.t }, keepGoing, waitMs)

    @Test fun aComputerThatAnswersAtOnceIsLookedForOnce() {
        val c = Clock()
        assertTrue(look(c, 0))
        assertEquals(1, c.looks)
    }
    @Test fun wiFiBackAfterSomeSecondsKeepsTheHomeAndItsDesign() {
        // before: one look, then the saved copy (Couch original, "The home computer isn't answering") for a minute
        val c = Clock()
        assertTrue(look(c, 8_000))
        assertTrue(c.looks in 3..5)
        assertTrue(c.t < WakeRules.RESUME_WAIT_MS)
    }
    @Test fun aComputerThatIsReallyOffGivesUpWithinTheWait() {
        val c = Clock()
        assertFalse(look(c, null))
        assertTrue("gave up at ${c.t}", c.t <= WakeRules.RESUME_WAIT_MS + 1_200)
        assertTrue(c.looks >= 5)
    }
    @Test fun stopsLookingWhenTheHomeIsNoLongerOnScreen() {
        val c = Clock()
        assertFalse(look(c, null, keepGoing = { c.looks < 2 }))
        assertEquals(2, c.looks)
    }
    @Test fun theFirstLookAgainAfterTheSavedCopyIsSoon() {
        assertTrue(WakeRules.OFFLINE_SOON_MS <= 10_000)
    }
}
