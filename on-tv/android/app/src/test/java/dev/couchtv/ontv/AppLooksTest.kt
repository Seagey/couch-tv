package dev.couchtv.ontv

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/** Your own name and icon on an app tile (#320), as Server.kt keeps them in Home settings. */
class AppLooksTest {
    private fun clean(s: String) = AppLooks.clean(JSONObject(s)).toString()

    @Test fun theIssueExample() {
        assertEquals("""{"com.cvte.tv.tiflauncher":{"name":"PS5","icon":"ps5"}}""",
            clean("""{"com.cvte.tv.tiflauncher":{"name":"  PS5 ","icon":"ps5"}}"""))
    }

    @Test fun onlyTheInputIcons() {
        for (icon in AppLooks.ICONS) assertEquals("""{"a.b":{"icon":"$icon"}}""", clean("""{"a.b":{"icon":"$icon"}}"""))
        for (bad in listOf("\"PS5\"", "\"https://example.com/a.svg\"", "5", "null", "\"\"")) assertEquals("""{"a.b":{}}""", clean("""{"a.b":{"icon":$bad}}"""))
    }

    @Test fun noPicturesFromHere() {
        val out = AppLooks.clean(JSONObject("""{"a.b":{"name":"PC","image":"backgrounds/mine/pc.png"}}""")).getJSONObject("a.b")
        assertFalse(out.has("image"))
        assertEquals("PC", out.getString("name"))
    }

    @Test fun namesAreTidiedAndShort() {
        assertEquals("Play Station", AppLooks.clean(JSONObject("""{"a.b":{"name":" Play   Station "}}""")).getJSONObject("a.b").getString("name"))
        assertEquals(30, AppLooks.clean(JSONObject("""{"a.b":{"name":"${"x".repeat(50)}"}}""")).getJSONObject("a.b").getString("name").length)
        assertEquals("""{"a.b":{}}""", clean("""{"a.b":{"name":5}}"""))
    }

    @Test fun keysAndShapes() {
        assertEquals("""{"3201907018807":{}}""", clean("""{"../x":{},"a b":{},"":{},"com.ok":"PS5","3201907018807":{}}"""))
        val many = JSONObject(); for (i in 0 until 100) many.put("com.app$i", JSONObject().put("name", "n"))
        assertEquals(AppLooks.MAX, AppLooks.clean(many).length())
    }
}
