package app.couchtv.launcher

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.provider.Settings
import android.util.Log
import org.json.JSONObject
import java.io.DataInputStream
import java.net.InetSocketAddress
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/**
 * Home settings, This TV, "Private DNS": Android's own Private DNS (DNS over TLS, Android 9+), which blocks ads and
 * trackers for every app on the TV when it points at a blocking server. Fire OS hides the screen for it; the
 * setting is still there. Only where a computer granted WRITE_SECURE_SETTINGS (apply.sh), like Keep
 * debugging on.
 *
 * With a hostname set, Android sends every DNS lookup to that one server and nowhere else, so a server that does not
 * answer cuts the TV off the internet. Two guards: before switching, the server must answer a real DNS question over
 * TLS on port 853; after switching, Android must name it and still call the network working, or the old setting comes
 * back. Off never needs the server, so it always works, even when a server stopped answering later.
 *
 * Couch TV writes the setting only when someone picks a choice on the TV, and the choice lives only on the TV: never in
 * the page's settings, the bridge or config.json. Most homes run the bridge with no pairing key, so any device on the
 * network could otherwise point every lookup at a server of its own. A Private DNS set some other way (adb) stays as
 * it is until someone picks something here. A switch still being checked when the app stops is undone at the next
 * start (recover).
 */
object PrivateDns {
    private const val TAG = "couchtv.privatedns"
    private const val PREFS = "private_dns"
    const val ADGUARD = "dns.adguard-dns.com"
    const val CONTROLD = "p2.freedns.controld.com"
    private const val MODE = "private_dns_mode"
    private const val SPEC = "private_dns_specifier"

    /** The newest pick and what the row shows for it. */
    private val picks = Picks()
    /** Checks running in this process: recover leaves their saved old setting alone. */
    private val busy = java.util.concurrent.atomic.AtomicInteger()

    fun available(c: Context) = Build.VERSION.SDK_INT >= 28 && KeepDebugging.granted(c)

    /** The row's state as JSON, or "" where Couch TV may not change it (the row is not shown). */
    fun status(c: Context): String {
        if (!available(c)) return ""
        val cr = c.contentResolver
        val mode = Settings.Global.getString(cr, MODE)
        val spec = Settings.Global.getString(cr, SPEC)
        val (state, stateHost) = picks.now()
        return JSONObject()
            .put("host", if (Rules.isStrict(mode)) spec.orEmpty() else "")
            .put("own", c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("own", "").orEmpty())
            .put("state", state)
            .put("state_host", stateHost)
            .toString()
    }

    /**
     * A choice someone made on the TV: "off", "adguard", "controld" or a hostname. Answers "" (not allowed here), "bad"
     * (not a hostname), "same" (the TV already has it) or "checking" (a check and the switch run now, off the main
     * thread). Carried out whatever was picked before, so Off works after a server was set with adb.
     */
    fun request(c: Context, value: String?): String {
        if (!available(c)) return ""
        val target = Rules.target(value) ?: return "bad"
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (Rules.isOwn(target)) p.edit().putString("own", target).apply()   // the typed server stays one of the choices
        val cr = c.contentResolver
        if (Rules.decide(target, Settings.Global.getString(cr, MODE), Settings.Global.getString(cr, SPEC)) == Rules.Do.NOTHING) {
            picks.same(target)   // a check of an older choice still running stops
            return "same"
        }
        picks.checking(target)
        val app = c.applicationContext
        busy.incrementAndGet()
        Thread {
            runCatching { switchTo(app, target) }.onFailure { Log.w(TAG, "switch failed: ${it.message}"); picks.report(target, "failed") }
            busy.decrementAndGet()
        }.start()
        return "checking"
    }

    /**
     * At start: a switch whose check never ended (the app stopped or was killed in those 20 s) would leave a server
     * nobody saw working. The old setting saved just before it comes back, unless the TV has moved on since (adb).
     */
    fun recover(c: Context) {
        if (busy.get() > 0 || !available(c)) return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val host = p.getString("undo", null) ?: return
        val cr = c.contentResolver
        if (Rules.undoNeeded(host, Settings.Global.getString(cr, MODE), Settings.Global.getString(cr, SPEC))) {
            Settings.Global.putString(cr, MODE, p.getString("undo_mode", null))
            Settings.Global.putString(cr, SPEC, p.getString("undo_spec", null))
            Log.i(TAG, "the check of $host never ended: the old setting is back")
        }
        p.edit().remove("undo").remove("undo_mode").remove("undo_spec").apply()
    }

    @Synchronized private fun switchTo(c: Context, target: String) {
        if (!picks.isNewest(target)) return picks.report(target, "idle")   // picked something else while an older check ran
        val cr = c.contentResolver
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (target == Rules.OFF) {
            Settings.Global.putString(cr, MODE, "opportunistic")   // Android's default: the network's own DNS
            picks.report(target, "off")
            Log.i(TAG, "Private DNS off: the network's own DNS again")
            return
        }
        if (!probe(target)) {
            picks.report(target, "failed")
            Log.i(TAG, "$target did not answer over TLS on port 853: nothing changed")
            return
        }
        if (!picks.isNewest(target)) return picks.report(target, "idle")
        val oldMode = Settings.Global.getString(cr, MODE)
        val oldSpec = Settings.Global.getString(cr, SPEC)
        val cm = c.getSystemService(ConnectivityManager::class.java)
        val wasWorking = cm?.activeNetwork?.let { cm.getNetworkCapabilities(it) }
            ?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true
        // kept on disk before the switch, so a check cut short by the app stopping is undone at the next start (recover)
        p.edit().putString("undo", target).putString("undo_mode", oldMode).putString("undo_spec", oldSpec).commit()
        Settings.Global.putString(cr, SPEC, target)
        Settings.Global.putString(cr, MODE, "hostname")
        var ok = false
        try {
            ok = accepted(cm, target, wasWorking)
        } finally {
            // not accepted, or the check itself failed: a server nobody saw working must not stay
            if (!ok) {
                Settings.Global.putString(cr, MODE, oldMode)
                Settings.Global.putString(cr, SPEC, oldSpec)
                picks.report(target, "back")
                Log.i(TAG, "Android did not accept $target: the old setting is back ($oldMode $oldSpec)")
            }
            p.edit().remove("undo").remove("undo_mode").remove("undo_spec").commit()
        }
        if (!ok) return
        picks.report(target, "on")
        Log.i(TAG, "Private DNS is now $target")
    }

    /**
     * Android names the server within 20 s, and a network it called working before still is 5 s later. A network
     * Android never called working (no internet check on some TVs) only needs the name.
     */
    private fun accepted(cm: ConnectivityManager?, host: String, wasWorking: Boolean): Boolean {
        if (cm == null) return false
        var named = 0L
        val until = System.currentTimeMillis() + 20_000L
        while (System.currentTimeMillis() < until) {
            Thread.sleep(1_000L)
            val net = cm.activeNetwork ?: continue
            val lp = cm.getLinkProperties(net) ?: continue
            val ok = cm.getNetworkCapabilities(net)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true
            if (!host.equals(lp.privateDnsServerName, ignoreCase = true)) continue
            if (named == 0L) named = System.currentTimeMillis()
            // Android checks the network again after the change: a few seconds named and working is a pass
            if (wasWorking && !ok) return false
            if (System.currentTimeMillis() - named >= 5_000L) return true
        }
        return false
    }

    /** One DNS question (example.com, A) over TLS to [host]:853. True when a DNS answer comes back. */
    private fun probe(host: String): Boolean {
        val plain = java.net.Socket()
        return try {
            plain.connect(InetSocketAddress(host, 853), 5_000)
            plain.soTimeout = 5_000
            // layered on the connected socket with the name, so the server is asked for that name's certificate (SNI)
            val s = (SSLSocketFactory.getDefault() as SSLSocketFactory).createSocket(plain, host, 853, true) as SSLSocket
            s.startHandshake()
            // a socket from the default factory checks the certificate chain, not the name on it
            if (!HttpsURLConnection.getDefaultHostnameVerifier().verify(host, s.session)) return false
            val id = (System.nanoTime() and 0xFFFF).toInt()
            val q = Rules.query(id, "example.com")
            s.outputStream.apply { write(byteArrayOf((q.size shr 8).toByte(), q.size.toByte()) + q); flush() }
            val inp = DataInputStream(s.inputStream)
            val len = inp.readUnsignedShort()
            if (len < 12 || len > 4096) return false
            val a = ByteArray(len)
            inp.readFully(a)
            Rules.answerOk(id, a)
        } catch (e: Exception) {
            false
        } finally {
            runCatching { plain.close() }
        }
    }

    /**
     * The newest pick on the TV and the state the row shows: idle, checking, on, off, failed or back. Only the newest
     * pick's check reports, so an older one finishing while a newer one waits can't show as the newer one's outcome.
     * A check dropped for a pick the TV already had ("same") ends the row's wait with idle, since nothing else will.
     */
    class Picks {
        private var newest = ""
        private var newestChecks = false
        private var state = "idle"
        private var host = ""

        @Synchronized fun now() = state to host
        @Synchronized fun isNewest(target: String) = target == newest
        @Synchronized fun same(target: String) { newest = target; newestChecks = false }
        @Synchronized fun checking(target: String) { newest = target; newestChecks = true; state = "checking"; host = target }
        @Synchronized fun report(target: String, outcome: String) {
            if (target == newest) state = outcome else if (!newestChecks) state = "idle"
        }
    }

    /** Plain rules, tested without a TV (PrivateDnsTest). */
    object Rules {
        const val OFF = "off"
        enum class Do { NOTHING, SWITCH }

        fun isStrict(mode: String?) = mode == "hostname"

        /** "off", a known server's hostname or a typed one, or null when [value] is neither. */
        fun target(value: String?): String? {
            val v = value?.trim()?.lowercase() ?: return null
            return when (v) {
                OFF -> OFF
                "adguard" -> ADGUARD
                "controld" -> CONTROLD
                else -> cleanHost(v)
            }
        }

        /**
         * A hostname Android takes for Private DNS: letters, digits and hyphens in dot-separated labels, at least two
         * labels, not an IP address. "tls://", a port 853 and a trailing dot are taken off, since people paste them.
         */
        fun cleanHost(raw: String): String? {
            var h = raw.trim().lowercase()
            h = h.removePrefix("tls://").removeSuffix("/").removeSuffix(":853").removeSuffix(".")
            if (h.isEmpty() || h.length > 253) return null
            val labels = h.split('.')
            if (labels.size < 2) return null
            val label = Regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
            if (!labels.all { label.matches(it) }) return null
            if (labels.last().all { it.isDigit() }) return null   // 192.0.2.1 is a number, not a name
            return h
        }

        /** A typed server, not Off or one of the two known ones. */
        fun isOwn(target: String) = target != OFF && target != ADGUARD && target != CONTROLD

        /**
         * A pick on the TV against the TV's setting now, never against an earlier pick: NOTHING when the TV already
         * has it, else SWITCH.
         */
        fun decide(target: String, mode: String?, spec: String?): Do {
            val strict = isStrict(mode)
            if (target == OFF && !strict) return Do.NOTHING
            if (target != OFF && strict && target.equals(spec, ignoreCase = true)) return Do.NOTHING
            return Do.SWITCH
        }

        /** A saved old setting for the switch to [host] goes back only while the TV still has [host] (recover). */
        fun undoNeeded(host: String, mode: String?, spec: String?) = isStrict(mode) && host.equals(spec, ignoreCase = true)

        /** A DNS question for [name], type A, class IN, recursion wanted. */
        fun query(id: Int, name: String): ByteArray {
            val b = java.io.ByteArrayOutputStream()
            b.write(id shr 8 and 0xFF); b.write(id and 0xFF)
            b.write(0x01); b.write(0x00)             // flags: recursion desired
            b.write(0); b.write(1)                   // one question
            repeat(6) { b.write(0) }                 // no answer, authority or additional records
            for (part in name.split('.')) {
                val bytes = part.toByteArray(Charsets.US_ASCII)
                b.write(bytes.size); b.write(bytes)
            }
            b.write(0)
            b.write(0); b.write(1)                   // type A
            b.write(0); b.write(1)                   // class IN
            return b.toByteArray()
        }

        /** A reply to question [id] that a working DNS server gives: an answer, or "no such name". */
        fun answerOk(id: Int, a: ByteArray): Boolean {
            if (a.size < 12) return false
            val gotId = (a[0].toInt() and 0xFF shl 8) or (a[1].toInt() and 0xFF)
            val isReply = a[2].toInt() and 0x80 != 0
            val rcode = a[3].toInt() and 0x0F
            return gotId == id && isReply && (rcode == 0 || rcode == 3)
        }
    }
}
