package dev.couchtv.ontv

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

/** A kids shelf show's id (Kids.cleanShow), the same as bridge/kids.py: two shows never share one. */
class KidsShowIdTest {
    private fun id(title: String, service: String = "", season: Int = 0) =
        Kids.cleanShow(JSONObject().put("title", title).put("service", service).put("season", season))!!.getString("id")

    @Test fun titlesInAnyScriptStayApart() {
        assertEquals("핑크퐁-버스동요-netflix", id("핑크퐁! 버스동요", "netflix"))
        assertNotEquals(id("Маша и Медведь"), id("Фиксики"))
        assertNotEquals(id("काला"), id("कोला"))   // they differ in a vowel sign only
        assertEquals(id("Фиксики"), id(" ФИКСИКИ! "))
    }

    @Test fun aLongTitleKeepsItsSeason() {
        val long = "Miraculous: Tales of Ladybug & Cat Noir"
        assertNotEquals(id(long, "netflix", 1), id(long, "netflix", 2))
    }

    @Test fun aPlainTitleKeepsTheIdItHad() = assertEquals("bluey-abc-iview", id("Bluey", "abc-iview"))
}
