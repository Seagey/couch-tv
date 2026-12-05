package dev.couchtv.ontv

import android.app.Application
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.Socket
import java.net.URL

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class ServerSecurityTest {
    private lateinit var srv: Server
    private var port = 0

    @Before fun up() {
        val ctx = RuntimeEnvironment.getApplication()
        Store.init(ctx)
        Tv.init(ctx)
        Auth.resetLocks()
        Auth.clock = { System.currentTimeMillis() }
        srv = Server(ctx, 0)
        srv.start(5000, true)
        port = srv.listeningPort
    }

    @After fun down() {
        srv.stop()
        Auth.resetLocks()
    }

    private fun rawRequest(raw: String): Int {
        Socket("127.0.0.1", port).use { s ->
            s.soTimeout = 3000
            s.getOutputStream().write(raw.toByteArray())
            s.getOutputStream().flush()
            val line = BufferedReader(InputStreamReader(s.getInputStream())).readLine() ?: ""
            return Regex("HTTP/\\d\\.\\d (\\d{3})").find(line)?.groupValues?.get(1)?.toInt() ?: 0
        }
    }

    private fun call(method: String, path: String, body: String? = null, token: String? = null,
                     type: String = "application/json", headers: Map<String, String> = emptyMap()): Int {
        val c = URL("http://127.0.0.1:$port$path").openConnection() as HttpURLConnection
        c.requestMethod = method
        token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
        headers.forEach { (k, v) -> c.setRequestProperty(k, v) }
        if (body != null) {
            c.doOutput = true
            c.setRequestProperty("Content-Type", type)
            c.outputStream.use { it.write(body.toByteArray()) }
        }
        return c.responseCode
    }

    @Test fun spoofedRemoteAddrCannotBypassPairingRateLimit() {
        val pin = Auth.newPin()
        for (i in 1..5) {
            val wrong = "%06d".format((pin.toInt() + i) % 1_000_000)
            val code = call("POST", "/api/pair", """{"pin":"$wrong"}""", headers = mapOf("Remote-Addr" to "10.0.0.$i"))
            assertEquals(401, code)
        }
        val code6 = call("POST", "/api/pair", """{"pin":"000000"}""", headers = mapOf("Remote-Addr" to "10.0.0.99"))
        assertEquals(429, code6)
    }

    @Test fun rejectsDnsRebindingHostAndCrossOrigin() {
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: evil.example:$port\r\nConnection: close\r\n\r\n"))
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nOrigin: null\r\nConnection: close\r\n\r\n"))
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nOrigin: https://evil.example\r\nConnection: close\r\n\r\n"))
        assertEquals(200, rawRequest("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nOrigin: http://127.0.0.1:$port\r\nConnection: close\r\n\r\n"))
    }

    @Test fun ignoresCookieAuthAndRequiresJsonContentTypeOnPosts() {
        val pin = Auth.newPin()
        Auth.pair(pin, "Phone", "127.0.0.1")
        // Cookie auth is no longer accepted
        assertEquals(401, call("GET", "/api/now", headers = mapOf("Cookie" to "couchtv_token=${Auth.internalToken}")))
        // Non-JSON POST is rejected with 415
        assertEquals(415, call("POST", "/api/power", """{"state":"off"}""", token = Auth.internalToken, type = "text/plain"))
    }

    @Test fun adbDiagRestrictsHostToLoopback() {
        assertEquals(400, call("POST", "/api/adb/diag", """{"host":"192.168.1.50","port":5555}""", token = Auth.internalToken))
    }
}
