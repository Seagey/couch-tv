package dev.couchtv.ontv

import android.app.Application
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.net.HttpURLConnection
import java.net.URL

/** The problem report calls (Server.kt, CrashReports.kt): paired phones only, newest first, five kept, delete all. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class CrashReportsServerTest {
    private lateinit var srv: Server
    private var port = 0

    @Before fun up() {
        val ctx = RuntimeEnvironment.getApplication()
        Store.init(ctx); Tv.init(ctx)
        CrashReports.install(ctx)
        CrashReports.deleteAll()
        Auth.resetLocks(); Auth.clock = { System.currentTimeMillis() }
        srv = Server(ctx, 0); srv.start(5000, true); port = srv.listeningPort
    }

    @After fun down() { CrashReports.deleteAll(); srv.stop(); Auth.resetLocks() }

    private fun call(method: String, path: String, token: String? = Auth.internalToken): Pair<Int, JSONObject> {
        val c = URL("http://127.0.0.1:$port$path").openConnection() as HttpURLConnection
        c.requestMethod = method
        token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
        if (method == "POST") { c.doOutput = true; c.setRequestProperty("Content-Type", "application/json"); c.outputStream.use { it.write("{}".toByteArray()) } }
        val code = c.responseCode
        val text = (if (code < 400) c.inputStream else c.errorStream).bufferedReader().readText()
        return code to JSONObject(text)
    }

    private fun crash(msg: String) {
        CrashReports.saveCrash(Thread.currentThread(), IllegalStateException(msg))
        Thread.sleep(3)   // ids are the time in milliseconds
    }

    @Test fun anUnpairedPhoneSeesNothing() {
        assertEquals(401, call("GET", "/api/crash-reports", token = null).first)
        assertEquals(401, call("GET", "/api/crash-reports/123", token = null).first)
        assertEquals(401, call("POST", "/api/crash-reports/delete-all", token = null).first)
        assertEquals(401, call("GET", "/api/crash-reports", token = "wrong").first)
    }

    @Test fun listReadAndDelete() {
        assertEquals(0, call("GET", "/api/crash-reports").second.getInt("count"))
        crash("first"); crash("second")
        val list = call("GET", "/api/crash-reports").second
        assertEquals(2, list.getInt("count"))
        val rows = list.getJSONArray("reports")
        assertTrue(rows.getJSONObject(0).getLong("time") >= rows.getJSONObject(1).getLong("time"))   // newest first
        assertFalse(rows.getJSONObject(0).has("trace"))
        val id = rows.getJSONObject(0).getString("id")
        val one = call("GET", "/api/crash-reports/$id").second.getJSONObject("report")
        assertTrue(one.getString("trace").contains("IllegalStateException: second"))
        assertTrue(one.getString("text").startsWith("Couch TV problem report"))
        assertEquals(404, call("GET", "/api/crash-reports/99").first)
        assertEquals(400, call("GET", "/api/crash-reports/..%2Fx").first)
        assertEquals(2, call("POST", "/api/crash-reports/delete-all").second.getInt("deleted"))
        assertEquals(0, call("GET", "/api/crash-reports").second.getInt("count"))
    }

    @Test fun onlyTheLastFiveAreKept() {
        repeat(8) { crash("n$it") }
        val rows = call("GET", "/api/crash-reports").second.getJSONArray("reports")
        assertEquals(5, rows.length())
        val first = call("GET", "/api/crash-reports/${rows.getJSONObject(0).getString("id")}").second.getJSONObject("report")
        assertTrue(first.getString("trace").contains("n7"))
    }

    @Test fun theNoteComesOnceForANewReport() {
        assertFalse(CrashReports.takeNote())
        crash("x")
        assertTrue(CrashReports.takeNote())
        assertFalse(CrashReports.takeNote())
        crash("y")
        assertTrue(CrashReports.takeNote())
    }
}
