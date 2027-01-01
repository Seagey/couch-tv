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
        for (bad in listOf("localhost", "192.0.2.1", "https://dns.example.com/dns-query", "dns example.com",
                "-dns.example.com", "dns-.example.com", "dns..example.com", "dns_x.example.com", "a".repeat(64) + ".com")) {
            assertNull(bad, Rules.cleanHost(bad))
        }
    }

    @Test fun nothingToDoWhenTheTvAlreadyHasIt() {
        assertEquals(Do.NOTHING, Rules.decide(PrivateDns.ADGUARD, "hostname", "DNS.adguard-dns.com"))
        assertEquals(Do.NOTHING, Rules.decide(Rules.OFF, null, null))
        assertEquals(Do.NOTHING, Rules.decide(Rules.OFF, "opportunistic", PrivateDns.ADGUARD))
        assertEquals(Do.NOTHING, Rules.decide(Rules.OFF, "off", null))
    }

    @Test fun aPickIsCarriedOutWhateverWasPickedBefore() {
        // Off picked before, a server set with adb since: picking Off again switches it off
        assertEquals(Do.SWITCH, Rules.decide(Rules.OFF, "hostname", "dns.example.com"))
        assertEquals(Do.SWITCH, Rules.decide(PrivateDns.CONTROLD, "hostname", PrivateDns.ADGUARD))
        assertEquals(Do.SWITCH, Rules.decide(PrivateDns.ADGUARD, null, null))
    }

    @Test fun onlyATypedServerIsOwn() {
        assertTrue(Rules.isOwn("abc123.dns.nextdns.io"))
        for (v in listOf(Rules.OFF, PrivateDns.ADGUARD, PrivateDns.CONTROLD)) assertFalse(v, Rules.isOwn(v))
    }

    @Test fun anUnfinishedCheckIsUndoneOnlyWhileTheTvStillHasThatServer() {
        assertTrue(Rules.undoNeeded("dns.example.com", "hostname", "DNS.example.com"))
        assertFalse(Rules.undoNeeded("dns.example.com", "hostname", PrivateDns.ADGUARD))   // changed since (adb)
        assertFalse(Rules.undoNeeded("dns.example.com", "opportunistic", "dns.example.com"))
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

    @Test fun offWorksAfterAServerWasSetWithAdb() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "opportunistic")
        assertEquals("same", PrivateDns.request(ctx, "off"))   // Off, the TV already has it
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "hostname")   // then adb sets a server
        Settings.Global.putString(ctx.contentResolver, "private_dns_specifier", "dns.example.com")
        assertEquals("checking", PrivateDns.request(ctx, "off"))
        val until = System.currentTimeMillis() + 5_000L
        while (JSONObject(PrivateDns.status(ctx)).getString("state") != "off" && System.currentTimeMillis() < until) Thread.sleep(20)
        assertEquals("opportunistic", Settings.Global.getString(ctx.contentResolver, "private_dns_mode"))
    }

    @Test fun aTypedServerIsKeptOnTheTv() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "hostname")
        Settings.Global.putString(ctx.contentResolver, "private_dns_specifier", "abc123.dns.nextdns.io")
        assertEquals("same", PrivateDns.request(ctx, " TLS://ABC123.dns.nextdns.io:853/ "))
        assertEquals("abc123.dns.nextdns.io", JSONObject(PrivateDns.status(ctx)).getString("own"))
        Settings.Global.putString(ctx.contentResolver, "private_dns_specifier", PrivateDns.CONTROLD)
        assertEquals("same", PrivateDns.request(ctx, "controld"))
        assertEquals("abc123.dns.nextdns.io", JSONObject(PrivateDns.status(ctx)).getString("own"))   // a known server does not replace it
    }

    @Test fun recoverPutsBackTheSettingACheckCutShortLeft() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        // the app stopped while dns.example.com was being checked, with Control D set before it
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "hostname")
        Settings.Global.putString(ctx.contentResolver, "private_dns_specifier", "dns.example.com")
        val p = ctx.getSharedPreferences("private_dns", Context.MODE_PRIVATE)
        p.edit().putString("undo", "dns.example.com").putString("undo_mode", "hostname").putString("undo_spec", PrivateDns.CONTROLD).commit()
        PrivateDns.recover(ctx)
        assertEquals(PrivateDns.CONTROLD, Settings.Global.getString(ctx.contentResolver, "private_dns_specifier"))
        assertNull(p.getString("undo", null))
        // nothing saved: nothing changes
        PrivateDns.recover(ctx)
        assertEquals(PrivateDns.CONTROLD, Settings.Global.getString(ctx.contentResolver, "private_dns_specifier"))
    }

    @Test fun recoverLeavesAChangeMadeSince() {
        shadowOf(ctx as Application).grantPermissions("android.permission.WRITE_SECURE_SETTINGS")
        Settings.Global.putString(ctx.contentResolver, "private_dns_mode", "hostname")
        Settings.Global.putString(ctx.contentResolver, "private_dns_specifier", PrivateDns.ADGUARD)   // set with adb since
        val p = ctx.getSharedPreferences("private_dns", Context.MODE_PRIVATE)
        p.edit().putString("undo", "dns.example.com").putString("undo_mode", "opportunistic").commit()
        PrivateDns.recover(ctx)
        assertEquals("hostname", Settings.Global.getString(ctx.contentResolver, "private_dns_mode"))
        assertEquals(PrivateDns.ADGUARD, Settings.Global.getString(ctx.contentResolver, "private_dns_specifier"))
        assertNull(p.getString("undo", null))
    }

    @Test fun anOlderCheckFinishingDoesNotReportForTheNewerPick() {
        val p = PrivateDns.Picks()
        p.checking(PrivateDns.ADGUARD)
        p.checking(PrivateDns.CONTROLD)
        p.report(PrivateDns.ADGUARD, "on")
        assertEquals("checking" to PrivateDns.CONTROLD, p.now())
        p.report(PrivateDns.CONTROLD, "failed")
        assertEquals("failed" to PrivateDns.CONTROLD, p.now())
    }

    @Test fun aCheckDroppedForAPickTheTvHadEndsIdle() {
        val p = PrivateDns.Picks()
        p.checking(PrivateDns.ADGUARD)
        p.same(Rules.OFF)
        assertFalse(p.isNewest(PrivateDns.ADGUARD))
        p.report(PrivateDns.ADGUARD, "idle")
        assertEquals("idle", p.now().first)
    }

    @Test fun aCheckDroppedForANewerCheckLeavesItsWait() {
        val p = PrivateDns.Picks()
        p.checking(PrivateDns.ADGUARD)
        p.checking(PrivateDns.CONTROLD)
        p.report(PrivateDns.ADGUARD, "idle")
        assertEquals("checking" to PrivateDns.CONTROLD, p.now())
    }

    @Test fun pickingTheServerBeingCheckedAgainStillShowsItsOutcome() {
        val p = PrivateDns.Picks()
        p.checking(PrivateDns.ADGUARD)
        p.same(PrivateDns.ADGUARD)   // Android already has it while the check watches it
        p.report(PrivateDns.ADGUARD, "back")
        assertEquals("back" to PrivateDns.ADGUARD, p.now())
    }
}
