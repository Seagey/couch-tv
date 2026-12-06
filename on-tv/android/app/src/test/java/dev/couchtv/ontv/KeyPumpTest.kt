package dev.couchtv.ontv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** KeyPump only takes the key lines Tv.kt writes; anything else goes to the shell as before. */
class KeyPumpTest {
    @Test fun readsTheLinesTvWrites() {
        assertEquals(KeyPump.Keys(false, listOf("KEYCODE_DPAD_UP")), KeyPump.parse("input keyevent KEYCODE_DPAD_UP"))
        assertEquals(KeyPump.Keys(true, listOf("KEYCODE_HOME")), KeyPump.parse("input keyevent --longpress KEYCODE_HOME"))
        assertEquals(KeyPump.Keys(false, listOf("19", "20")), KeyPump.parse("  input   keyevent 19 20 "))
    }

    @Test fun leavesEverythingElseToTheShell() {
        assertNull(KeyPump.parse("input text hello"))
        assertNull(KeyPump.parse("input keyevent"))
        assertNull(KeyPump.parse("input keyevent --longpress"))
        assertNull(KeyPump.parse("input keyevent --doubletap KEYCODE_HOME"))
        assertNull(KeyPump.parse("settings put global adb_enabled 1"))
        assertNull(KeyPump.parse(""))
    }

    @Test fun namesAndNumbers() {
        val table = mapOf("KEYCODE_DPAD_UP" to 19, "KEYCODE_HOME" to 3)
        val from = { s: String -> table[s] ?: 0 }
        assertEquals(19, KeyPump.keyCode("KEYCODE_DPAD_UP", from))
        assertEquals(19, KeyPump.keyCode("DPAD_UP", from))
        assertEquals(3, KeyPump.keyCode("3", from))
        assertNull(KeyPump.keyCode("KEYCODE_NOT_A_KEY", from))
        assertNull(KeyPump.keyCode("0", from))
    }
}
