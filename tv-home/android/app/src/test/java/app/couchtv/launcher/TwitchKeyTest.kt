package app.couchtv.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Live now's Twitch app key comes from the computer on its own ("twitch_b64"), never from the page. */
class TwitchKeyTest {
    private val id = "testid" + "a".repeat(8)
    private val secret = "testsecret" + "b".repeat(8)

    @Test fun aComputerStartMayCarryIt() {
        assertTrue(StartRules.SETTINGS.contains("twitch_b64"))
    }

    @Test fun onlyTheExactShapeIsKept() {
        assertEquals(id to secret, TwitchKey.parse("""{"client_id":"$id","client_secret":"$secret"}"""))
        assertNull(TwitchKey.parse("""{"client_id":"$id"}"""))
        assertNull(TwitchKey.parse("""{"client_id":"short","client_secret":"$secret"}"""))
        assertNull(TwitchKey.parse("""{"client_id":"$id","client_secret":"has spaces in it"}"""))
        assertNull(TwitchKey.parse("none"))
        assertNull(TwitchKey.parse(""))
    }

    @Test fun noKeyIsOffWhateverThePageSends() {
        // an older page still sending the key in its settings gets nothing from it
        val live = TwitchLive({ throw AssertionError("nothing to ask Twitch") }) { null }
        val old = """{"client_id":"$id","client_secret":"$secret","channels":["somebody"]}"""
        assertEquals("""{"state":"off","live":[]}""", live.current(old))
    }
}
