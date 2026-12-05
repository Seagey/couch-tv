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

    // NanoHTTPD 2.3.1 already writes its own remote-addr over a sent one, so this guards the lock's address, not a fix
    @Test fun spoofedRemoteAddrCannotBypassPairingRateLimit() {
        val pin = Auth.newPin()
        for (i in 1..4) {
            val wrong = "%06d".format((pin.toInt() + i) % 1_000_000)
            val code = call("POST", "/api/pair", """{"pin":"$wrong"}""", headers = mapOf("Remote-Addr" to "203.0.113.$i"))
            assertEquals(401, code)
        }
        // the fifth wrong code from this one socket address locks it, whatever Remote-Addr each try claimed
        val wrong5 = "%06d".format((pin.toInt() + 5) % 1_000_000)
        assertEquals(429, call("POST", "/api/pair", """{"pin":"$wrong5"}""", headers = mapOf("Remote-Addr" to "203.0.113.5")))
        assertEquals(429, call("POST", "/api/pair", """{"pin":"$pin"}""", headers = mapOf("Remote-Addr" to "203.0.113.99")))
    }

    @Test fun rejectsDnsRebindingHostAndCrossOrigin() {
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: evil.example:$port\r\nConnection: close\r\n\r\n"))
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: 192.0.2.7.evil.example:$port\r\nConnection: close\r\n\r\n"))
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nConnection: close\r\n\r\n"))
        // a name on the home network still works (an AI agent or a script that uses the TV's mDNS or router name)
        assertEquals(200, rawRequest("GET /api/health HTTP/1.1\r\nHost: example.local:$port\r\nConnection: close\r\n\r\n"))
        assertEquals(200, rawRequest("GET /api/health HTTP/1.1\r\nHost: [::1]:$port\r\nConnection: close\r\n\r\n"))
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nOrigin: null\r\nConnection: close\r\n\r\n"))
        assertEquals(403, rawRequest("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nOrigin: https://evil.example\r\nConnection: close\r\n\r\n"))
        assertEquals(200, rawRequest("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nOrigin: http://127.0.0.1:$port\r\nConnection: close\r\n\r\n"))
    }

    @Test fun requiresJsonContentTypeOnPosts() {
        assertEquals(415, call("POST", "/api/power", """{"state":"off"}""", token = Auth.internalToken, type = "text/plain"))
        assertEquals(415, call("POST", "/api/pair", """{"pin":"000000"}""", type = "application/x-www-form-urlencoded"))
    }

    // HomeActivity sets this cookie in the TV's own WebView, and the home page (tv-home/web/app.js) has no
    // other token: without it every call from the TV home answers 401.
    @Test fun homePageCookieWorksFromThisTvOnly() {
        assertEquals(200, call("GET", "/api/now", headers = mapOf("Cookie" to "couchtv_token=${Auth.internalToken}")))
        val lan = java.net.NetworkInterface.getNetworkInterfaces().toList().filter { it.isUp && !it.isLoopback }
            .flatMap { it.inetAddresses.toList() }.firstOrNull { it is java.net.Inet4Address }?.hostAddress
        org.junit.Assume.assumeTrue("no network address to call from", lan != null)
        val c = URL("http://$lan:$port/api/now").openConnection() as HttpURLConnection
        c.setRequestProperty("Cookie", "couchtv_token=${Auth.internalToken}")
        assertEquals(401, c.responseCode)
        val ok = URL("http://$lan:$port/api/now").openConnection() as HttpURLConnection
        ok.setRequestProperty("Authorization", "Bearer ${Auth.internalToken}")
        assertEquals(200, ok.responseCode)
    }

    @Test fun adbDiagRestrictsHostToLoopback() {
        assertEquals(400, call("POST", "/api/adb/diag", """{"host":"192.0.2.50","port":5555}""", token = Auth.internalToken))
    }
}
