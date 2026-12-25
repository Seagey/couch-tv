package app.couchtv.capture

import android.app.Application
import android.os.Looper
import android.view.KeyEvent
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.Robolectric
import org.robolectric.shadows.ShadowAlertDialog
import java.time.Duration

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class CaptureKeysTest {
    private fun event(action: Int, code: Int = 183, scan: Int = 200, device: Int = 1, at: Long = 1) =
        KeyEvent(1, at, action, code, 0, 0, device, scan)
    @Test fun noOptInPassesKeysThroughAndVirtualReplayNeverLoops() {
        var fired = 0
        val g = JSONObject().put("global", true).put("gesture", CaptureKeys.json(CaptureGesture("single", listOf(CaptureKey(183, 200))))).toString()
        var saved: String? = null
        val keys = CaptureKeys({ saved }, { saved = it }, { true }, { false }, { fired++ }, {})
        assertFalse(keys.event(event(KeyEvent.ACTION_DOWN), false))
        saved = g
        assertFalse(keys.event(event(KeyEvent.ACTION_DOWN, scan = 0, device = -1), false))
        assertTrue(keys.event(event(KeyEvent.ACTION_DOWN), false))
        assertTrue(keys.event(event(KeyEvent.ACTION_UP, at = 100), false))
        assertEquals(1, fired)
        assertTrue(keys.globalEnabled())
        saved = JSONObject().put("global", true).toString()
        assertFalse(keys.globalEnabled())
        keys.disconnect()
    }
    @Test fun learningOnlySavesActuallyObservedGestureAndDefaultsToArmedMode() {
        var saved: String? = null
        val keys = CaptureKeys({ saved }, { saved = it }, { true }, { false }, {}, {})
        val page = keys.Page()
        assertFalse(JSONObject(page.captureShortcutSave(false)).getBoolean("ok"))
        page.captureShortcutStart("single")
        keys.event(event(KeyEvent.ACTION_DOWN), false); keys.event(event(KeyEvent.ACTION_UP, at = 100), false)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(800))
        assertFalse(JSONObject(page.captureShortcutState()).isNull("observed"))
        assertTrue(JSONObject(page.captureShortcutSave(false)).getBoolean("ok"))
        assertFalse(JSONObject(saved!!).getBoolean("global"))
        assertFalse(keys.event(event(KeyEvent.ACTION_DOWN, at = 1000), false))
        keys.disconnect()
    }
    @Test fun reentrantTriggerCannotChangeTheOriginalKeyConsumption() {
        val config = JSONObject().put("global", true)
            .put("gesture", CaptureKeys.json(CaptureGesture("single", listOf(CaptureKey(183, 200))))).toString()
        lateinit var keys: CaptureKeys
        var triggers = 0
        keys = CaptureKeys({ config }, {}, { true }, { false }, {
            triggers++
            assertFalse(keys.event(event(KeyEvent.ACTION_DOWN, code = 184, scan = 201, at = 110), false))
        }, {})
        try {
            assertTrue(keys.event(event(KeyEvent.ACTION_DOWN), false))
            assertTrue(keys.event(event(KeyEvent.ACTION_UP, at = 100), false))
            assertEquals(1, triggers)
        } finally { keys.disconnect() }
    }
    @Test fun conflictsAndEscapeKeysCannotBeLearned() {
        val keys = CaptureKeys({ null }, {}, { true }, { false }, {}, {})
        val page = keys.Page()
        page.captureShortcutStart("single")
        assertFalse(keys.event(event(KeyEvent.ACTION_DOWN), true))
        assertTrue(JSONObject(page.captureShortcutState()).isNull("observed"))
        page.captureShortcutStart("single")
        assertFalse(keys.event(event(KeyEvent.ACTION_DOWN, code = KeyEvent.KEYCODE_BACK), false))
        assertFalse(JSONObject(page.captureShortcutSave(true)).getBoolean("ok"))
        keys.disconnect()
    }
    @Test fun replayIsBalancedAndBoundedToKnownNumericKeys() {
        val k = CaptureKey(183, 200)
        assertEquals("input keyevent 183", CaptureKeys.replayCommands(listOf(CapturePress(k, true, 0))))
        assertEquals("input keyevent --longpress 183", CaptureKeys.replayCommands(listOf(CapturePress(k, true, 0), CapturePress(k, false, 700))))
    }
    @Test fun nativeViewerAllowsOnlyTrustedLanBases() {
        assertEquals("http://192.168.1.5:5400", CaptureWeb.trustedBase("http://192.168.1.5:5400/"))
        assertEquals("https://tv.local", CaptureWeb.trustedBase("https://tv.local"))
        listOf("https://evil.example", "http://tv.local@evil.example", "http://192.168.1.5/path", "file:///capture", "http://192.168.1.5?key=secret").forEach {
            assertNull(it, CaptureWeb.trustedBase(it))
        }
    }
    @Test fun nativeViewerRejectsNumericLookingHostnames() {
        listOf(
            "http://192.168.1.5.evil.example:5400",
            "http://192.foo.168.1.5:5400",
            "http://0172.20.1.5:5400"
        ).forEach { assertNull(it, CaptureWeb.trustedBase(it)) }
    }
    @Test fun nativeLearningDialogEnablesSavingOnlyAfterCompleteObservation() {
        var saved: String? = null
        val keys = CaptureKeys({ saved }, { saved = it }, { true }, { false }, {}, {})
        val activity = Robolectric.buildActivity(android.app.Activity::class.java).setup().get()
        keys.showSetup(activity)
        val selector = ShadowAlertDialog.getLatestAlertDialog()
        selector.listView.performItemClick(selector.listView.getChildAt(0), 0, 0)
        val dialog = ShadowAlertDialog.getLatestAlertDialog()
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(50))
        assertFalse(dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).isEnabled)
        keys.event(event(KeyEvent.ACTION_DOWN), false)
        keys.event(event(KeyEvent.ACTION_UP, at = 100), false)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(900))
        assertTrue(dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).isEnabled)
        dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).performClick()
        assertNotNull(saved)
        assertFalse(JSONObject(saved!!).getBoolean("global"))
        keys.disconnect()
        activity.finish()
    }
}
