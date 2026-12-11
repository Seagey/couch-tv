package dev.couchtv.ontv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Problem reports (CrashReports.kt): the plain rules. What is kept, what is never kept, the words, the note. */
class CrashRulesTest {
    private fun clean(s: String) = CrashRules.scrub(s)

    @Test fun summariesAreShortPlainSentences() {
        assertEquals("Closed while opening Netflix", CrashRules.summary(CrashRules.CRASH, "Netflix"))
        assertEquals("Closed by itself", CrashRules.summary(CrashRules.CRASH, null))
        assertEquals("Closed by itself", CrashRules.summary(CrashRules.CRASH, "  "))
        assertEquals("Froze on the home, then restarted", CrashRules.summary(CrashRules.FREEZE, null))
        assertEquals("Froze while opening Stan, then restarted", CrashRules.summary(CrashRules.FREEZE, "Stan"))
        assertEquals("Stopped suddenly, then restarted", CrashRules.summary(CrashRules.NATIVE, null))
    }

    @Test fun onlyAnAppOpenedJustBeforeIsNamed() {
        assertEquals("Netflix", CrashRules.appFor("Netflix", 1_000, 10_000))
        assertNull(CrashRules.appFor("Netflix", 1_000, 1_000 + CrashRules.LAUNCH_WINDOW_MS + 1))
        assertNull(CrashRules.appFor("Netflix", 5_000, 1_000))   // opened after the crash: not it
        assertNull(CrashRules.appFor(null, 0, 10))
        assertNull(CrashRules.appFor("", 1_000, 2_000))
    }

    @Test fun exitReasonsMapToKinds() {
        assertEquals(CrashRules.FREEZE, CrashRules.exitKind(6))
        assertEquals(CrashRules.NATIVE, CrashRules.exitKind(5))
        assertEquals(CrashRules.CRASH, CrashRules.exitKind(4))
        assertNull(CrashRules.exitKind(10))   // user requested
        assertNull(CrashRules.exitKind(3))    // low memory is not a problem with Couch TV
    }

    @Test fun theDeviceLineIsOneTidyLine() {
        assertEquals("TCL 55C645 · Android 11 · Couch TV 0.13.38", CrashRules.deviceLine("TCL", "55C645", "11", "0.13.38"))
        assertEquals("Google Chromecast · Android 14 · Couch TV 1.0", CrashRules.deviceLine("Google", "Chromecast", "14", "1.0"))
        assertEquals("Sony BRAVIA 4K · Android 9 · Couch TV 1", CrashRules.deviceLine("Sony", "Sony BRAVIA 4K", "9", "1"))
        assertEquals("Android 10 · Couch TV 2", CrashRules.deviceLine(null, null, "10", "2"))
    }

    // ---- nothing personal is kept
    @Test fun linksAddressesAndCodesGoFromAMessage() {
        // the addresses are built in parts so the repo's privacy scan does not read them as real ones
        val m = clean("Failed on https://example.org/path?token=abc and http://${"192"}.168.1.20:5400/api for me@example.com at ${"10"}.0.0.7 mac aa:bb:cc:dd:ee:ff code ABCDE-FGHJK ctv1-AbC_def-123")
        assertFalse(m, m.contains("example.org")); assertFalse(m, m.contains("168.1.20")); assertFalse(m, m.contains("me@example"))
        assertFalse(m, m.contains(".0.0.7")); assertFalse(m, m.contains("aa:bb")); assertFalse(m, m.contains("ABCDE-FGHJK"))
        assertFalse(m, m.contains("AbC_def"))
    }

    @Test fun passwordsTokensWifiAndNamesGoFromAMessage() {
        val m = clean("bad config password=hunter2 token: abcd1234 ssid=MyHomeWifi pin=123456 name=Pat Bearer-less")
        for (bad in listOf("hunter2", "abcd1234", "MyHomeWifi", "123456", "Pat")) assertFalse("$bad in: $m", m.contains(bad))
    }

    @Test fun quotedTextInAMessageIsBlankedButAStackKeepsItsWords() {
        val h = CrashRules.header("java.lang.IllegalStateException", "Cannot read \"Pat's holiday photo.jpg\" or 'Wi-Fi Pass'")
        assertFalse(h, h.contains("Pat")); assertFalse(h, h.contains("Wi-Fi")); assertTrue(h, h.startsWith("java.lang.IllegalStateException: Cannot read"))
        val frame = clean("\tat dev.couchtv.ontv.HomeActivity.launch(HomeActivity.kt:412)")
        assertEquals("at dev.couchtv.ontv.HomeActivity.launch(HomeActivity.kt:412)", frame)
    }

    @Test fun filesLongStringsAndBigNumbersGo() {
        val m = clean("open /data/user/0/dev.couchtv.ontv/files/photos/p1.jpg then /sdcard/DCIM/me.jpg key AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA 1733944800000")
        assertFalse(m, m.contains("p1.jpg")); assertFalse(m, m.contains("DCIM")); assertFalse(m, m.contains("AAAAAAAA")); assertFalse(m, m.contains("1733944800000"))
    }

    @Test fun exceptionsThatCarryDataLoseTheirMessage() {
        assertEquals("org.json.JSONException", CrashRules.header("org.json.JSONException", "Value Pat at name of type String"))
        assertEquals("java.net.UnknownHostException", CrashRules.header("java.net.UnknownHostException", "home.example"))
        assertEquals("java.io.FileNotFoundException", CrashRules.header("java.io.FileNotFoundException", "/data/x/photos/a.jpg: open failed"))
        assertTrue(CrashRules.dropsMessage("javax.net.ssl.SSLHandshakeException"))
        assertFalse(CrashRules.dropsMessage("java.lang.IllegalStateException"))
    }

    @Test fun aLongMessageIsCut() {
        val h = CrashRules.header("java.lang.RuntimeException", "x ".repeat(500))
        assertTrue(h.length <= CrashRules.LINE_MAX + 1)
    }

    @Test fun theTraceHasTheClassTheStackAndTheCause() {
        val t = IllegalStateException("outer", IllegalArgumentException("inner \"secret name\""))
        val s = CrashRules.traceOf(t)
        assertTrue(s, s.startsWith("java.lang.IllegalStateException: outer"))
        assertTrue(s, s.contains("\tat dev.couchtv.ontv.CrashRulesTest.theTraceHasTheClassTheStackAndTheCause"))
        assertTrue(s, s.contains("Caused by: java.lang.IllegalArgumentException: inner"))
        assertFalse(s, s.contains("secret name"))
        assertTrue(s.length <= CrashRules.TEXT_MAX)
    }

    @Test fun aLoopingCauseDoesNotHang() {
        val a = RuntimeException("a"); val b = RuntimeException("b", a)
        a.initCause(b)
        assertTrue(CrashRules.traceOf(b).isNotEmpty())
    }

    @Test fun aFreezeKeepsOnlyTheMainThreadAndKeepsItsName() {
        val anr = "----- pid 123 at 2026-12-11 -----\nCmd line: dev.couchtv.ontv\n\n\"Binder:1\" prio=5 tid=2 Native\n  at x.Y.z(Y.java:1)\n\n" +
            "\"main\" prio=5 tid=1 Sleeping\n  | sysTid=123 nice=-10\n  at java.lang.Thread.sleep(Native Method)\n  at dev.couchtv.ontv.Server.run(Server.kt:9)\n\n\"other\" prio=5\n  at no.Way(No.java:1)\n"
        val b = CrashRules.mainThreadBlock(anr)
        assertTrue(b, b.startsWith("\"main\" prio=5 tid=1 Sleeping"))
        assertTrue(b, b.contains("Server.run(Server.kt:9)"))
        assertFalse(b, b.contains("no.Way")); assertFalse(b, b.contains("Binder"))
        assertEquals("", CrashRules.mainThreadBlock("nothing here"))
    }

    @Test fun aFreezeBlockIsCappedToFortyLines() {
        val anr = "\"main\" prio=5 tid=1 Runnable\n" + (1..100).joinToString("\n") { "  at a.B.c$it(B.java:$it)" } + "\n"
        assertEquals(CrashRules.ANR_LINES, CrashRules.mainThreadBlock(anr).lines().size)
    }

    @Test fun theFullTextHasTheFactsAndTheTrace() {
        val t = CrashRules.fullText(1_700_000_000_000L, "Closed by itself", "TCL 55C645 · Android 11 · Couch TV 0.13.38", 30, "github", "java.lang.X\n\tat a.B.c(B.kt:1)")
        for (want in listOf("Couch TV problem report", "Time: 20", "What happened: Closed by itself", "Device: TCL 55C645", "Android API level: 30", "Build: github", "java.lang.X")) assertTrue("$want in $t", t.contains(want))
    }

    // ---- the note on the home
    @Test fun theNoteIsForANewReportFromJustNow() {
        val now = 10_000_000L
        assertTrue(CrashRules.shouldNote(now - 5_000, 0, now))
        assertFalse(CrashRules.shouldNote(now - 5_000, now - 5_000, now))          // already told
        assertFalse(CrashRules.shouldNote(now - 5_000, now - 1_000, now))          // an older one was told after
        assertFalse(CrashRules.shouldNote(now - CrashRules.NOTE_RECENT_MS - 1, 0, now))   // an old report: no note
        assertFalse(CrashRules.shouldNote(null, 0, now))
        assertFalse(CrashRules.shouldNote(now + 10 * 60_000, 0, now))               // from the future (a wrong clock)
        assertEquals(8, CrashRules.NOTE_SECONDS)
    }

    @Test fun onlyTheLastFiveStay() {
        assertEquals(emptyList<Long>(), CrashRules.toDelete(listOf(1, 2, 3, 4, 5)))
        assertEquals(listOf(2L, 1L), CrashRules.toDelete(listOf(1, 2, 3, 4, 5, 6, 7)))
        assertEquals(listOf(1L), CrashRules.toDelete(listOf(6, 5, 4, 3, 2, 1)))
    }

    @Test fun anIdIsDigitsOnly() {
        assertEquals(1733944800000L, CrashRules.validId("1733944800000"))
        for (bad in listOf("", "../x", "12a", "1/2", "-5", "12345678901234567", " 1")) assertNull(bad, CrashRules.validId(bad))
    }

    @Test fun aReportSurvivesJson() {
        val r = CrashReport(5, 5, "crash", "Netflix", "Closed while opening Netflix", "TCL", "trace", "text")
        val back = CrashReport.from(r.stored())
        assertNotNull(back); assertEquals(r, back)
        assertFalse(r.brief().has("trace")); assertFalse(r.brief().has("text"))
        assertTrue(r.full().has("trace"))
        assertNull(CrashReport.from(org.json.JSONObject("{}")))
        // no app is a real null, not the word "null" (the phone showed "Closed while opening null")
        val none = CrashReport(6, 6, "crash", null, "Closed by itself", "TCL", "trace", "text")
        assertNull(CrashReport.from(none.stored())!!.app)
        assertNull(CrashReport.from(org.json.JSONObject(none.stored().toString()))!!.app)
        assertEquals("Closed by itself", CrashRules.summary("crash", CrashReport.from(none.stored())!!.app))
    }
}
