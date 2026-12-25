package app.couchtv.launcher

import android.app.Application
import app.couchtv.capture.CaptureFailure
import app.couchtv.capture.CaptureLifecycle
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class CaptureLinkTest {
    @Test fun armedGestureCarriesExactTokenAndConfirmedReplacement() {
        val status = JSONObject().put("armed", JSONObject().put("id", "arm-one"))
            .put("capture", JSONObject().put("id", "pending-image"))
        val body = CaptureLink.gestureRequest(status, false)!!
        assertEquals("arm-one", body.getString("arm_id"))
        assertEquals("pending-image", body.getString("replace"))
        assertFalse(body.getBoolean("preview_on_tv"))
    }

    @Test fun preparedGestureCannotCaptureAfterCancelAndRearm() {
        val state = CaptureLifecycle({ 0L })
        val first = state.arm(0, null, true)
        val request = CaptureLink.gestureRequest(JSONObject().put("armed", JSONObject().put("id", first.id)), false)!!
        state.cancel()
        val second = state.arm(0, null, true)
        try {
            state.begin(null, false, request.getString("arm_id"))
            fail("A previously prepared request must not capture the new session")
        } catch (e: CaptureFailure) {
            assertEquals(409, e.status)
            assertEquals(CaptureLifecycle.CANCELLED, e.key)
        }
        assertEquals(second.id, state.armed()!!.id)
        assertFalse(state.isBusy())
    }

    @Test fun legacyArmedResponseCannotFallBackToUnguardedCapture() {
        for (id in listOf(null, "", 42)) {
            val arm = JSONObject().put("expires_at", 120_000L)
            if (id != null) arm.put("id", id)
            for (global in listOf(false, true)) {
                try {
                    CaptureLink.gestureRequest(JSONObject().put("armed", arm), global)
                    fail("Missing arm identity must be reported, not silently bypassed")
                } catch (e: CaptureFailure) {
                    assertEquals(409, e.status)
                    assertEquals(CaptureLifecycle.CANCELLED, e.key)
                }
            }
        }
    }

    @Test fun explicitGlobalModeCanCaptureWithoutArmButCannotReuseReplacementConsent() {
        val status = JSONObject().put("armed", JSONObject.NULL).put("capture", JSONObject().put("id", "pending"))
        assertNull(CaptureLink.gestureRequest(status, false))
        val global = CaptureLink.gestureRequest(status, true)!!
        assertFalse(global.has("arm_id"))
        assertFalse(global.has("replace"))
        assertEquals("capture", global.getString("action"))
    }
}
