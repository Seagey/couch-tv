package app.couchtv.launcher

import android.app.Application
import android.os.Looper
import fi.iki.elonen.NanoHTTPD
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import java.time.Duration

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class CaptureActivityTest {
    class RecordingActivity : CaptureActivity() {
        var viewerVisible = false
        val calls = mutableListOf<Pair<String?, Boolean>>()
        override fun onStart() { super.onStart(); viewerVisible = true }
        override fun onStop() { viewerVisible = false; super.onStop() }
        fun repeatedStop() = super.onStop()
        internal override fun deferredCapture(replace: String?): () -> Unit =
            { calls.add(replace to viewerVisible) }
    }

    private lateinit var activity: ActivityController<RecordingActivity>
    private lateinit var server: NanoHTTPD

    @Before fun up() {
        server = object : NanoHTTPD(0) {
            override fun serve(session: IHTTPSession): Response =
                newFixedLengthResponse("""{"ok":true,"capture":null,"armed":null}""")
        }
        server.start(1000, true)
        RuntimeEnvironment.getApplication().getSharedPreferences("home", 0).edit()
            .putString("bridge", "http://127.0.0.1:${server.listeningPort}").apply()
        activity = Robolectric.buildActivity(RecordingActivity::class.java).setup().visible()
    }

    @After fun down() {
        RuntimeEnvironment.getApplication().getSharedPreferences("home", 0).edit().remove("bridge").apply()
        activity.pause().stop().destroy()
        server.stop()
    }

    private fun assertDeferred(replace: String) {
        val a = activity.get()
        a.Controls().captureNow(replace)
        assertTrue(a.isFinishing)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(2))
        assertTrue(a.viewerVisible)
        assertTrue(a.calls.isEmpty())
        activity.pause().stop()
        a.repeatedStop()
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(449))
        assertTrue(a.calls.isEmpty())
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1))
        assertEquals(listOf(replace.ifEmpty { null } to false), a.calls)
        a.repeatedStop()
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(2))
        assertEquals(1, a.calls.size)
    }

    @Test fun replacementCaptureRunsOnceAfterStopAndNeverWhileViewerVisible() {
        assertDeferred("accepted-pending-image")
    }

    @Test fun captureWithoutReplacementPassesNullOnlyAfterStop() {
        assertDeferred("")
    }
}
