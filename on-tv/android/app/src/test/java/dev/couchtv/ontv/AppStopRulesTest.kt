package dev.couchtv.ontv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Quit app and Restart app on the on-TV app (#308): what may be force stopped (AppStopRules). */
class AppStopRulesTest {
    @Test fun anOrdinaryAppIsAllowed() {
        assertEquals(AppStopRules.Verdict.OK, AppStopRules.check("com.netflix.ninja"))
        assertEquals(AppStopRules.Verdict.OK, AppStopRules.check("com.google.android.youtube.tv"))
        assertEquals("am force-stop com.netflix.ninja", AppStopRules.forceStopCommand("com.netflix.ninja"))
    }

    @Test fun theTvsOwnHomeAndCouchTvStay() {
        for (p in listOf("com.android.vending", "dev.couchtv.ontv", "app.couchtv.launcher",
            "com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher", "com.android.tv.launcher",
            "com.android.systemui", "com.google.android.tungsten.setupwraith", "com.amazon.tv.launcher")) {
            assertEquals(p, AppStopRules.Verdict.PROTECTED, AppStopRules.check(p))
            assertNull(p, AppStopRules.forceStopCommand(p))
        }
    }

    @Test fun onlyLettersDigitsUnderscoresAndDotsPass() {
        assertTrue(AppStopRules.validName("com.a_b.c9"))
        for (bad in listOf(null, "", "netflix", "com.", ".com.a", "9com.a", "com.a b", "com.a;reboot", "com.a&&id", "com.a\$(id)",
            "com.a`id`", "com.a'x", "com.a|x", "com.a\nid", "com.a-b.c", "com/a.b", "com.a.b ", "a".repeat(201) + ".b")) {
            assertFalse("$bad", AppStopRules.validName(bad))
            assertEquals("$bad", AppStopRules.Verdict.INVALID, AppStopRules.check(bad))
            assertNull("$bad", AppStopRules.forceStopCommand(bad))
        }
    }
}
