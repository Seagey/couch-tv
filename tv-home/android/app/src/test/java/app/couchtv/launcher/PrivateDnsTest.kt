package app.couchtv.launcher

import android.app.Application
import android.content.Context
import android.provider.Settings
import app.couchtv.launcher.PrivateDns.Rules
import app.couchtv.launcher.PrivateDns.Rules.Do
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Private DNS: which hostnames are taken, when Couch TV writes the setting, and the DNS question it checks with. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class PrivateDnsTest {
    private val ctx: Context get() = RuntimeEnvironment.getApplication()

    @Test fun knownServersAndOff() {
        assertEquals(PrivateDns.ADGUARD, Rules.target("adguard"))
        assertEquals(PrivateDns.CONTROLD, Rules.target(" ControlD "))
        assertEquals(Rules.OFF, Rules.target("OFF"))
        assertNull(Rules.target(null))
        assertNull(Rules.target(""))
    }

    @Test fun typedHostnamesAreCleaned() {
        assertEquals("abc123.dns.nextdns.io", Rules.cleanHost("  ABC123.dns.NextDNS.io "))
        assertEquals("dns.example.com", Rules.cleanHost("tls://dns.example.com:853/"))
        assertEquals("dns.example.com", Rules.cleanHost("dns.example.com."))
        assertEquals("1dot1dot1dot1.cloudflare-dns.com", Rules.cleanHost("1dot1dot1dot1.cloudflare-dns.com"))
    }

    @Test fun notHostnamesAreRefused() {
        for (bad in listOf("localhost", "192.168.1.1", "https://dns.example.com/dns-query", "dns example.com",
                "-dns.example.com", "dns-.example.com", "dns..example.com", "dns_x.example.com", "a".repeat(64) + ".com")) {
            assertNull(bad, Rules.cleanHost(bad))
        }
    }

    @Test fun nothingToDoWhenTheTvAlreadyHasIt() {
        assertEquals(Do.NOTHING, Rules.decide(PrivateDns.ADGUARD, "hostname", "DNS.adguard-dns.com", null))
        assertEquals(Do.NOTHING, Rules.decide(Rules.OFF, null, null, null))
        assertEquals(Do.NOTHING, Rules.decide(Rules.OFF, "opportunistic", PrivateDns.ADGUARD, null))
        assertEquals(Do.NOTHING, Rules.decide(Rules.OFF, "off", null, null))
    }

    @Test fun aChangeMadeElsewhereIsLeftAlone() {
        // Couch TV switched it off before; someone set a server with adb since: the same choice at the next start leaves it
        assertEquals(Do.LEAVE, Rules.decide(Rules.OFF, "hostname", "dns.example.com", Rules.OFF))
        assertEquals(Do.LEAVE, Rules.decide(PrivateDns.CONTROLD, null, null, PrivateDns.CONTROLD))
    }

    @Test fun aNewChoiceSwitches() {
        assertEquals(Do.SWITCH, Rules.decide(PrivateDns.CONTROLD, "hostname", PrivateDns.ADGUARD, PrivateDns.ADGUARD))
        assertEquals(Do.SWITCH, Rules.decide(Rules.OFF, "hostname", PrivateDns.ADGUARD, PrivateDns.ADGUARD))
        assertEquals(Do.SWITCH, Rules.decide(PrivateDns.ADGUARD, null, null, null))
    }

    @Test fun theQuestionIsAPlainDnsQuery() {
        val q = Rules.query(0x1234, "example.com")
        val head = byteArrayOf(0x12, 0x34, 0x01, 0x00, 0, 1, 0, 0, 0, 0, 0, 0)
        assertArrayEquals(head, q.copyOfRange(0, 12))
        val name = byteArrayOf(7) + "example".toByteArray() + byteArrayOf(3) + "com".toByteArray() + byteArrayOf(0)
        assertArrayEquals(name, q.copyOfRange(12, 12 + name.size))
        assertArrayEquals(byteArrayOf(0, 1, 0, 1), q.copyOfRange(q.size - 4, q.size))
    }

    @Test fun onlyAReplyToOurQuestionCounts() {
        fun reply(id: Int, flags1: Int, flags2: Int) = byteArrayOf((id shr 8).toByte(), id.toByte(), flags1.toByte(), flags2.toByte()) + ByteArray(8)
        assertTrue(Rules.answerOk(0x1234, reply(0x1234, 0x81, 0x80)))    // an answer
        assertTrue(Rules.answerOk(0x1234, reply(0x1234, 0x81, 0x83)))    // no such name: still a working server
        assertFalse(Rules.answerOk(0x1234, reply(0x1234, 0x81, 0x82)))   // server failure
        assertFalse(Rules.answerOk(0x1234, reply(0x4321, 0x81, 0x80)))   // someone else's reply
        assertFalse(Rules.answerOk(0x1234, reply(0x1234, 0x01, 0x00)))   // a question, not a reply
        assertFalse(Rules.answerOk(0x1234, ByteArray(5)))
    }

    @Test fun withoutTheGrantThereIsNoRow() {
        assertEquals("", PrivateDns.status(ctx))
        assertEquals("", PrivateDns.request(ctx, "adguard"))
    }

    @Test fun withTheGrantTheRowShowsTheServer() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "hostname")
        Settings.Global.putString(ctx.contentResolver, "private_dns_specifier", PrivateDns.CONTROLD)
        assertEquals(PrivateDns.CONTROLD, JSONObject(PrivateDns.status(ctx)).getString("host"))
        assertEquals("same", PrivateDns.request(ctx, "controld"))   // already set: nothing written, no check
        assertEquals("bad", PrivateDns.request(ctx, "not a host"))
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "opportunistic")
        assertEquals("", JSONObject(PrivateDns.status(ctx)).getString("host"))
    }
}
