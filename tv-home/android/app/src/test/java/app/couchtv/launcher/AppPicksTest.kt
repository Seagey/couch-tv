package app.couchtv.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The apps' picks (AppPicks.kt): which notifications count, what is kept after an app takes a batch back, and the cards. */
class AppPicksTest {
    private val own = "app.couchtv.launcher"
    private fun pick(pkg: String, title: String, at: Long, art: Boolean = false) =
        AppPicks.Pick(AppPicks.idOf(pkg, title), pkg, title, "text of $title", at, art)

    @Test fun onlyAppRecommendationsWithATitleCount() {
        assertTrue(AppPicks.counts("recommendation", "com.netflix.ninja", "Ozark", own))
        assertFalse("a message is not a pick", AppPicks.counts("msg", "com.netflix.ninja", "Ozark", own))
        assertFalse("no category", AppPicks.counts(null, "com.netflix.ninja", "Ozark", own))
        assertFalse("no title", AppPicks.counts("recommendation", "com.netflix.ninja", null, own))
        assertFalse("a blank title", AppPicks.counts("recommendation", "com.netflix.ninja", "  ", own))
        assertFalse("never this app's own", AppPicks.counts("recommendation", own, "Ozark", own))
    }

    @Test fun theSameAppAndTitleIsOnePickAndAnotherAppIsNot() {
        assertEquals(AppPicks.idOf("a.b", "Ozark"), AppPicks.idOf("a.b", "Ozark"))
        assertNotEquals(AppPicks.idOf("a.b", "Ozark"), AppPicks.idOf("c.d", "Ozark"))
        assertTrue(AppPicks.idOf("a.b", "Ozark").startsWith(AppPicks.PREFIX))
    }

    @Test fun anAppKeepsItsNewestPicksAfterTakingTheRestBack() {
        val list = ArrayList<AppPicks.Pick>()
        val dropped = ArrayList<String>()
        for (i in 1..5) dropped += AppPicks.remember(list, pick("n", "Show $i", i.toLong()), perApp = 3, max = 10)
        assertEquals(listOf("Show 3", "Show 4", "Show 5"), list.map { it.title })
        assertEquals(listOf(AppPicks.idOf("n", "Show 1"), AppPicks.idOf("n", "Show 2")), dropped)
    }

    @Test fun aRepostedPickMovesToTheNewestAndOneAppDoesNotCrowdOutAnother() {
        val list = ArrayList<AppPicks.Pick>()
        AppPicks.remember(list, pick("n", "Ozark", 1), perApp = 2, max = 3)
        AppPicks.remember(list, pick("p", "Lupin", 2), perApp = 2, max = 3)
        AppPicks.remember(list, pick("n", "Ozark", 3), perApp = 2, max = 3)
        assertEquals(listOf("Lupin", "Ozark"), list.map { it.title })
        assertEquals("the same pick posted again is one pick", 3L, list.last().at)
        AppPicks.remember(list, pick("n", "Dark", 4), perApp = 2, max = 3)
        AppPicks.remember(list, pick("n", "Giri", 5), perApp = 2, max = 3)
        assertEquals("Lupin stays: the other app only loses its own oldest", listOf("Lupin", "Dark", "Giri"), list.map { it.title })
    }

    @Test fun theTotalIsCapped() {
        val list = ArrayList<AppPicks.Pick>()
        for (i in 1..5) AppPicks.remember(list, pick("app$i", "T$i", i.toLong()), perApp = 3, max = 3)
        assertEquals(listOf("T3", "T4", "T5"), list.map { it.title })
    }

    @Test fun cardsAreWatchNextShapedNewestFirstAndLimitedPerApp() {
        val list = listOf(pick("n", "Old", 1), pick("n", "Mid", 2), pick("p", "Other", 3), pick("n", "New", 4, art = true))
        val cards = AppPicks.cards(list, 2, { "App " + it }, { "art/" + it.id })
        assertEquals(listOf("New", "Other", "Mid"), (0 until cards.length()).map { cards.getJSONObject(it).getString("title") })
        val c = cards.getJSONObject(0)
        assertEquals(AppPicks.idOf("n", "New"), c.getString("id"))
        assertTrue(c.getBoolean("wn"))
        assertTrue(c.getBoolean("pick"))
        assertEquals("text of New", c.getString("episode_title"))
        assertEquals(4L, c.getLong("engaged"))
        assertEquals("n", c.getString("package"))
        assertEquals("App n", c.getJSONObject("app").getString("name"))
        assertEquals("art/" + AppPicks.idOf("n", "New"), c.getString("backdrop"))
        assertFalse("a pick with no picture has no backdrop", cards.getJSONObject(1).has("backdrop"))
    }

    @Test fun noPicksIsAnEmptyList() {
        assertEquals(0, AppPicks.cards(emptyList(), 5, { it }, { "" }).length())
    }
}
