package app.couchtv.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Home settings, Apps, Show apps not made for TV: the page's kept settings, and which apps the switch added. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
class OtherAppsTest {
    @Test fun offUnlessThePageSwitchedItOn() {
        assertTrue(OtherApps.on("""{"s":{"look":"night","other_apps":true},"updated":1,"pending":false}"""))
        for (s in listOf(null, "", "other_apps", """{"s":{}}""", """{"s":{"other_apps":false}}""", """{"s":{"other_apps":"true"}}""", """{"other_apps":true}"""))
            assertFalse("$s", OtherApps.on(s))
    }

    @Test fun onlyAppsWithNoTvEntryCount() {
        assertEquals(setOf("c.installer"), OtherApps.added(
            tv = listOf("a.tv", "b.both"), launcher = listOf("b.both", "com.amazon.venezia", "c.installer"), always = setOf("com.amazon.venezia")))
    }
}
