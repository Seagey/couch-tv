package dev.couchtv.ontv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The Couch TV setup screen's words (SetupWords.kt): plain, and right after pairing it says so. */
class SetupWordsTest {
    private val jargon = Regex("\\b(ADB|adb|accessibility|debugging|IP)\\b")

    @Test fun showsTheCodeWhileOneIsLive() {
        assertEquals("Phone code  123 456", SetupWords.pairLine("123456", 0, null))
    }

    @Test fun oneScanPairsWithTheCodeInTheFragment() {
        assertEquals("http://192.0.2.5:5400/#pin=123456", SetupWords.qrLink("http://192.0.2.5:5400", "123456"))
        // no live code: the plain address; no network: no QR
        assertEquals("http://192.0.2.5:5400", SetupWords.qrLink("http://192.0.2.5:5400", null))
        assertEquals(null, SetupWords.qrLink(null, "123456"))
        // only six digits ever go in, and never in the query string (a request line can be logged)
        assertEquals("http://192.0.2.5:5400", SetupWords.qrLink("http://192.0.2.5:5400", "12345a"))
        assertFalse(SetupWords.qrLink("http://192.0.2.5:5400", "123456")!!.contains("?"))
        // Home settings on the phone (/api/phone-link): the same check, on the /setup page
        assertEquals("http://192.0.2.5:5400/setup#pin=123456", SetupWords.qrLink("http://192.0.2.5:5400", "123456", "/setup"))
        assertEquals("http://192.0.2.5:5400/setup", SetupWords.qrLink("http://192.0.2.5:5400", "12345", "/setup"))
        assertTrue(SetupWords.nextLine("123456", 0, false).contains("scan"))
    }

    @Test fun saysPairedRightAfterPairing() {
        // the report: after pairing the TV said "Phone code: press New phone code", which looks like it failed
        assertEquals("Your phone is paired", SetupWords.pairLine(null, 1, 5_000))
        assertTrue(SetupWords.nextLine(null, 1, false).startsWith("Next: press Open the home"))
    }

    @Test fun laterItCountsThePhones() {
        assertEquals("1 phone is paired", SetupWords.pairLine(null, 1, 60 * 60_000L))
        assertEquals("2 phones are paired", SetupWords.pairLine(null, 2, null))
        assertEquals("No phone yet: press New phone code", SetupWords.pairLine(null, 0, null))
    }

    @Test fun lockedSaysSoInsteadOfACodeThatWouldBeRefused() {
        // Fable 0814 item 2: while pairing is locked for everyone the screen shows the lock and its time
        assertEquals("Too many wrong codes. Pairing opens again in 10 min", SetupWords.pairLine("123456", 0, null, 600))
        assertEquals("Too many wrong codes. Pairing opens again in 1 min", SetupWords.pairLine(null, 1, null, 30))
        assertTrue(SetupWords.nextLine(null, 0, false, 600).endsWith("press New phone code."))
        assertEquals("Phone code  123 456", SetupWords.pairLine("123456", 0, null, 0))
        listOf(SetupWords.pairLine(null, 0, null, 600), SetupWords.nextLine(null, 0, false, 600)).forEach { assertFalse(it, jargon.containsMatchIn(it) || it.contains("–") || it.contains("—")) }
    }

    @Test fun firstScreenHasNoJargon() {
        val all = listOf(SetupWords.pairLine(null, 0, null), SetupWords.nextLine("123456", 0, false), SetupWords.nextLine(null, 1, true),
            SetupWords.keysLine(false, false, false), SetupWords.keysLine(true, false, false), SetupWords.keysLine(false, false, true))
        all.forEach { assertFalse(it, jargon.containsMatchIn(it)) }
    }

    @Test fun homeFromComputerPointsAtSetupInOneLine() {
        assertEquals("Couch TV Setup on a computer sets the Home button up for you.", SetupWords.HOME_FROM_COMPUTER)
        assertFalse(SetupWords.HOME_FROM_COMPUTER, Regex("adb|Platform Tools|[–—]", RegexOption.IGNORE_CASE).containsMatchIn(SetupWords.HOME_FROM_COMPUTER))
    }

    @Test fun saysPlainlyWhenTheTvNeverAnswered() {
        // the whole Allow debugging wait went by with no answer (a real TCL kept a hidden question open)
        assertEquals(SetupWords.NOT_ASKED, SetupWords.keysLine(false, false, false, notAsked = true))
        assertTrue(SetupWords.NOT_ASKED.contains("restart it"))
        // Android's own words for its box, and the way to its Allow button (Down lands on Cancel)
        assertTrue(SetupWords.NOT_ASKED.contains("\"Allow USB debugging?\""))
        val wait = SetupWords.keysLine(false, true, false)
        assertTrue(wait, wait.contains("\"Allow USB debugging?\"") && wait.contains("Down, Left, press Allow") && !wait.contains("press OK"))
        assertTrue(wait.split(" ").size <= 14)
        // a new wait under way wins over the old no answer
        assertTrue(SetupWords.keysLine(false, true, false, notAsked = true).startsWith("On the TV's \"Allow USB debugging?\""))
        // connected wins over everything
        assertEquals("The phone remote can press every key and type on the TV.", SetupWords.keysLine(true, false, false, notAsked = true))
    }

    // ---- the step screens (owner approved the mockups, 23 Nov 2026) ----

    private fun stepWords(): List<String> {
        val out = ArrayList<String>()
        for (k in SetupSteps.HomeStep.values()) for (r in listOf("google", HomeAsk.LEFT, HomeAsk.NO_QUESTION)) {
            out += SetupWords.homeStepLine(k, false, r); out += SetupWords.homeStepLine(k, true, r)
            out += SetupWords.homeStepButton(k); out += SetupWords.homeStepSecond(k); out += SetupWords.helpLine(r)
        }
        out += listOf(SetupWords.HOME_TITLE, SetupWords.OPEN_TITLE, SetupWords.OPEN_LINE, SetupWords.OPEN_BUTTON, SetupWords.HOME_DONE,
            SetupWords.READY_TITLE, SetupWords.readyLine(true), SetupWords.readyLine(false), SetupWords.READY_NOTE_START + SetupWords.SETTINGS,
            SetupWords.HELP_TITLE, SetupWords.HELP_KEYS_BUTTON, SetupWords.stepOf(1), SetupWords.stepOf(2)) + SetupWords.HELP_WAYS
        return out
    }

    @Test fun theStepsSayExactlyTheApprovedWords() {
        assertEquals("Step 1 of 2", SetupWords.stepOf(1))
        assertEquals("Make Couch TV your home", SetupWords.HOME_TITLE)
        assertEquals("Then the Home button on your remote opens Couch TV.", SetupWords.homeStepLine(SetupSteps.HomeStep.ASK))
        assertEquals("Make it my home", SetupWords.homeStepButton(SetupSteps.HomeStep.ASK))
        assertEquals("Skip", SetupWords.homeStepSecond(SetupSteps.HomeStep.ASK))
        assertEquals("This TV keeps Google's home on the Home button. Couch TV stays one press away in your apps row.",
            SetupWords.homeStepLine(SetupSteps.HomeStep.EXPLAIN, reason = "google"))
        assertEquals("Next", SetupWords.homeStepButton(SetupSteps.HomeStep.EXPLAIN))
        assertEquals("More help", SetupWords.homeStepSecond(SetupSteps.HomeStep.EXPLAIN))
        assertEquals("Open your new home", SetupWords.OPEN_TITLE)
        assertEquals("Pick a design or start with Couch original. You can change it any time from your phone or computer.", SetupWords.OPEN_LINE)
        assertEquals("Open the home", SetupWords.OPEN_BUTTON)
        assertEquals("Couch TV is ready", SetupWords.READY_TITLE)
        assertEquals("Press Home on your remote, or open your home from here.", SetupWords.readyLine(true))
        assertEquals("Want a phone remote? It's in Settings", SetupWords.READY_NOTE_START + SetupWords.SETTINGS)
    }

    @Test fun theStepsAreShort() {
        // one short line per screen: the long notes live in Settings and behind More help
        stepWords().forEach { assertTrue("too long: $it", it.split(' ').size <= 22) }
        assertTrue(SetupWords.homeStepButton(SetupSteps.HomeStep.ASK).split(' ').size <= 4)
    }

    @Test fun theStepsHaveNoJargonDashesOrHedges() {
        stepWords().forEach {
            assertFalse(it, jargon.containsMatchIn(it))
            assertFalse(it, Regex("[–—]|\\s-\\s|\\bBeta\\b|Experimental|coming soon", RegexOption.IGNORE_CASE).containsMatchIn(it))
            assertFalse(it, Regex("couch-tv(?![-./])").containsMatchIn(it))
            // no phone pairing at the start: the steps never mention codes or scanning a phone
            assertFalse(it, Regex("phone code|pair", RegexOption.IGNORE_CASE).containsMatchIn(it))
        }
    }

    @Test fun theStepsHandOverToTheHomesWelcome() {
        // the home's first-run welcome (tv-home/web, first-run-welcome) offers a design code or Couch Original
        assertTrue(SetupWords.OPEN_LINE.contains("design") && SetupWords.OPEN_LINE.contains("Couch original"))
    }

    @Test fun moreHelpGivesBothWaysRound() {
        assertTrue(SetupWords.helpLine("google").contains("Google's home on the Home button"))
        // the TV never names TV brands or types (owner's rule)
        for (r in listOf("google", HomeAsk.LEFT, HomeAsk.NO_QUESTION))
            assertFalse(SetupWords.helpLine(r), Regex("TCL|Hisense|Sony|Fire TV|Google TV|Android TV").containsMatchIn(SetupWords.helpLine(r)))
        assertTrue(SetupWords.HELP_WAYS[0].contains("Make Home open Couch TV"))
        assertTrue(SetupWords.HELP_WAYS[1].contains("computer"))
        assertTrue(SetupWords.homeStepLine(SetupSteps.HomeStep.BUSY, busy = "Downloading… 40%") == "Downloading… 40%")
    }

    @Test fun settingsIsWhereTheOldMoreWas() {
        listOf(SetupWords.keysLine(false, false, true), HomeKeyRules.STEPS).forEach {
            assertFalse(it, Regex("\\bMore\\b").containsMatchIn(it))
            assertTrue(it, it.contains("Settings"))
        }
    }
}
