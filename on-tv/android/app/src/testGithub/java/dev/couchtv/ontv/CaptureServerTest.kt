package dev.couchtv.ontv

import android.app.Application
import app.couchtv.capture.CapturePng
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.net.HttpURLConnection
import java.net.URL

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class CaptureServerTest {
    private lateinit var server: Server
    @Before fun up() {
        val ctx = RuntimeEnvironment.getApplication()
        Store.init(ctx); Tv.init(ctx)
        server = Server(ctx, 0)
        server.start(5000, true)
    }
    @After fun down() { server.stop() }

    private data class Reply(val status: Int, val body: ByteArray, val headers: Map<String?, List<String>>) {
        fun json() = JSONObject(body.toString(Charsets.UTF_8))
    }
    private fun call(path: String, method: String = "GET", auth: String? = "Bearer ${Auth.internalToken}", cookie: Boolean = false): Reply {
        val c = URL("http://127.0.0.1:${server.listeningPort}$path").openConnection() as HttpURLConnection
        c.requestMethod = method
        c.connectTimeout = 3000; c.readTimeout = 3000
        auth?.let { c.setRequestProperty("Authorization", it) }
        if (cookie) c.setRequestProperty("Cookie", "couchtv_token=${Auth.internalToken}")
        if (method == "POST") {
            c.doOutput = true; c.setRequestProperty("Content-Type", "application/json")
            c.outputStream.use { it.write("{}".toByteArray()) }
        }
        try {
            val status = c.responseCode
            return Reply(status, (if (status < 400) c.inputStream else c.errorStream).use { it.readBytes() }, c.headerFields)
        } finally { c.disconnect() }
    }
    private fun seed() = server.captures.state.let { it.complete(it.begin(null, false), CapturePng.image()) }

    @Test fun collectionRequiresOwnerEvenWithValidImageCapability() {
        val i = seed()
        assertEquals(401, call("/api/captures", auth = null).status)
        assertEquals(401, call("/api/captures", auth = "Capture ${i.nonce}", cookie = true).status)
        val r = call("/api/captures")
        assertEquals(200, r.status)
        assertEquals(i.id, r.json().getJSONObject("capture").getString("id"))
        assertEquals(PlayRules.screenshots(BuildConfig.FLAVOR), r.json().getJSONObject("capabilities").getBoolean("supported"))
    }
    @Test fun scopedTokenReadsOnlyItsImageAndMetadataWithoutShareCredential() {
        val i = seed()
        val r = call("/api/captures/${i.id}", auth = "Capture ${i.nonce}")
        assertEquals(200, r.status)
        val m = r.json().getJSONObject("capture")
        assertFalse(m.has("share_url")); assertFalse(m.has("nonce"))
        val png = call("/api/captures/${i.id}/image", auth = "Capture ${i.nonce}")
        assertArrayEquals(i.bytes, png.body)
        assertTrue(png.headers.entries.any { it.key.equals("Cache-Control", true) && it.value.any { v -> v.contains("no-store") } })
        assertEquals(401, call("/api/now", auth = "Capture ${i.nonce}", cookie = true).status)
        assertEquals(401, call("/api/captures/${i.id}/image", auth = "Capture wrong", cookie = true).status)
    }
    @Test fun finishRevokesExactIdAndStaleFinishCannotDeleteReplacement() {
        val a = seed()
        val b = server.captures.state.let { it.complete(it.begin(a.id, false), CapturePng.image()) }
        assertEquals(404, call("/api/captures/${a.id}/finish", method = "POST").status)
        assertEquals(401, call("/api/captures/${b.id}/finish", method = "POST", auth = "Capture ${a.nonce}").status)
        assertEquals(200, call("/api/captures/${b.id}/finish", method = "POST", auth = "Capture ${b.nonce}").status)
        assertEquals(404, call("/api/captures/${b.id}/image").status)
        assertNull(server.captures.state.current())
    }
    @Test fun stopDropsAllMemoryAndCancelsArmedCallbacks() {
        seed()
        val host = server.captures
        server.stop()
        assertNull(host.state.current())
        assertNull(host.state.armed())
        assertNull(Captures.host)
    }
    @Test fun playCannotUseCompactOrRawCaptureAndPlainGithubDoesNotGainWatcher() {
        if (BuildConfig.FLAVOR == "play") {
            assertEquals(404, call("/api/screen-small").status)
            assertEquals(404, call("/api/screenshot").status)
            assertFalse(call("/api/captures").json().getJSONObject("capabilities").getBoolean("supported"))
        } else {
            assertFalse(Variant.hasWatch)
            assertFalse(call("/api/captures").json().getJSONObject("capabilities").getBoolean("shortcuts"))
        }
    }
    @Test fun capturePageAndLocalAssetsAreServedWithoutPairing() {
        for (path in listOf("/capture", "/tv/capture.js", "/tv/capture.css", "/tv/buttons.css", "/tv/qr.js"))
            assertEquals(path, 200, call(path, auth = null).status)
    }
    @Test fun ownerArmStatusCarriesFreshIdAfterCancellationAndRearm() {
        val first = server.captures.state.arm(0, null, true)
        assertEquals(first.id, call("/api/captures").json().getJSONObject("armed").getString("id"))
        server.captures.cancel()
        assertTrue(call("/api/captures").json().isNull("armed"))
        val second = server.captures.state.arm(0, null, true)
        val current = call("/api/captures").json().getJSONObject("armed").getString("id")
        assertNotEquals(first.id, current)
        assertEquals(second.id, current)
    }
}
