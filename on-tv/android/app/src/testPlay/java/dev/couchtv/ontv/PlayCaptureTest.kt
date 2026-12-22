package dev.couchtv.ontv

import android.app.Application
import android.content.ComponentName
import android.content.pm.PackageManager
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.net.HttpURLConnection
import java.net.URL

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class PlayCaptureTest {
    @Test fun noCaptureRoutesPreviewComponentOrNewWatchPermission() {
        val ctx = RuntimeEnvironment.getApplication()
        Store.init(ctx); Tv.init(ctx)
        val server = Server(ctx, 0)
        server.start(5000, true)
        try {
            for (path in listOf("/api/screenshot", "/api/screen-small", "/api/captures/" + "a".repeat(48))) {
                val c = URL("http://127.0.0.1:${server.listeningPort}$path").openConnection() as HttpURLConnection
                c.setRequestProperty("Authorization", "Bearer ${Auth.internalToken}")
                try { assertEquals(path, 404, c.responseCode) } finally { c.disconnect() }
            }
            assertFalse(server.captures.status().getJSONObject("capabilities").getBoolean("supported"))
            val activity = ctx.packageManager.getActivityInfo(ComponentName(ctx, CaptureActivity::class.java), PackageManager.MATCH_DISABLED_COMPONENTS)
            assertFalse(activity.enabled)
            val info = ctx.packageManager.getPackageInfo(ctx.packageName, PackageManager.GET_PERMISSIONS)
            assertFalse(info.requestedPermissions.orEmpty().any { it.contains("CAPTURE_VIDEO") || it.contains("READ_FRAME_BUFFER") })
        } finally { server.stop() }
    }
}
