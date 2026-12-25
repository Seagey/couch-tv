package app.couchtv.capture

import android.app.Activity
import android.app.AlertDialog
import android.app.Application
import android.os.Looper
import android.webkit.JsResult
import android.webkit.WebView
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowAlertDialog

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class, shadows = [CaptureWebTest.RecordingResult::class])
class CaptureWebTest {
    @Implements(JsResult::class)
    class RecordingResult {
        val answers = mutableListOf<Boolean>()
        @Implementation fun confirm() { answers += true }
        @Implementation fun cancel() { answers += false }
    }

    private lateinit var activity: ActivityController<Activity>
    private lateinit var web: WebView
    private val viewer = "http://127.0.0.1:5400/capture?tv=test&tvui=1"

    @Before fun up() {
        activity = Robolectric.buildActivity(Activity::class.java).setup().visible()
        web = CaptureWeb.show(activity.get(), "http://127.0.0.1:5400", "test", "memory-only", Any(), Any())
        activity.get().setContentView(web)
    }

    @After fun down() {
        ShadowAlertDialog.getLatestAlertDialog()?.dismiss()
        activity.pause().stop().destroy()
        web.destroy()
    }

    private fun confirm(probe: ResultProbe, url: String = viewer) {
        val chrome = web.webChromeClient
        assertNotNull("The capture viewer must handle JavaScript replacement confirmations", chrome)
        assertTrue(chrome!!.onJsConfirm(web, url, "Replace the pending picture?", probe.result))
    }

    @Test fun replacementConfirmationOnlyAcceptsAfterExplicitPositivePress() {
        assertNotNull("The capture viewer must handle JavaScript replacement confirmations", web.webChromeClient)
        val probe = ResultProbe()
        confirm(probe)
        assertTrue(probe.answers.isEmpty())
        val dialog = ShadowAlertDialog.getLatestAlertDialog()
        assertTrue(dialog.isShowing)
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        assertEquals(listOf(true), probe.answers)
        assertFalse(dialog.isShowing)
    }

    @Test fun negativeBackCancellationAndDismissNeverAcceptReplacement() {
        for (cancel in listOf<(AlertDialog) -> Unit>(
            { it.getButton(AlertDialog.BUTTON_NEGATIVE).performClick() },
            { it.cancel() },
            { it.dismiss() },
        )) {
            val probe = ResultProbe()
            confirm(probe)
            cancel(ShadowAlertDialog.getLatestAlertDialog())
            shadowOf(Looper.getMainLooper()).idle()
            assertEquals(listOf(false), probe.answers)
        }
    }

    @Test fun untrustedOriginOrNonViewerPageCannotOpenConfirmation() {
        for (url in listOf("https://outside.example/capture", "http://127.0.0.1:5401/capture",
                "http://127.0.0.1:5400/tv/", "about:blank")) {
            val probe = ResultProbe()
            confirm(probe, url)
            assertEquals(listOf(false), probe.answers)
        }
        assertNull(ShadowAlertDialog.getLatestAlertDialog())
    }

    @Test fun detachingViewerCancelsPendingConfirmationExactlyOnce() {
        val probe = ResultProbe()
        confirm(probe)
        activity.get().setContentView(android.view.View(activity.get()))
        shadowOf(Looper.getMainLooper()).idle()
        assertEquals(listOf(false), probe.answers)
        assertFalse(ShadowAlertDialog.getLatestAlertDialog().isShowing)
    }

    private class ResultProbe {
        val result: JsResult = Shadow.newInstanceOf(JsResult::class.java)
        val answers get() = Shadow.extract<RecordingResult>(result).answers
    }
}
