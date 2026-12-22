package dev.couchtv.ontv

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import android.util.Log
import io.github.muntashirakon.adb.AbsAdbConnectionManager
import io.github.muntashirakon.adb.AdbStream
import io.github.muntashirakon.adb.android.AdbMdns
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.OutputStream
import java.math.BigInteger
import java.net.InetAddress
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.PrivateKey
import java.security.SecureRandom
import java.security.cert.Certificate
import java.security.cert.CertificateFactory
import java.security.spec.PKCS8EncodedKeySpec
import java.util.Date
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * The TV talking to its own ADB, so it can press keys in other apps, type, and read what is playing.
 *
 * Two routes, tried in this order:
 *  1. "tcp": plain ADB on 127.0.0.1:5555. Older Android TV, Fire OS, and any TV where network
 *     debugging (or `adb tcpip 5555` from a computer) is on. The TV asks "Allow debugging?" once.
 *  2. "tls": Android 11+ wireless debugging. Paired once with the 6 digit code from
 *     Developer options > Wireless debugging > Pair device with pairing code. The connect port is
 *     random, so it is found by mDNS (_adb-tls-connect._tcp) on every start.
 *
 * The app's own RSA key and certificate are made on first run and kept in the app's private files.
 */
object Adb {
    private const val TAG = "couchtv.adb"
    private lateinit var ctx: Context
    private val io = Executors.newCachedThreadPool()
    private val lock = Any()

    @Volatile var route: String? = null; private set          // "tcp" | "tls" | null
    @Volatile var state: String = "off"; private set           // off | connecting | waiting_for_allow | connected | needs_pairing | failed
    @Volatile var lastError: String? = null; private set
    @Volatile var tlsPort: Int? = null; private set
    /**
     * The last "Allow debugging?" wait ran out with no answer at all. On a real TCL (20 Nov 2026) adbd
     * kept an earlier question it believed was still open (it had been hidden behind another app) and
     * never showed a new one, until the TV was restarted.
     */
    @Volatile var unanswered = false; private set

    private val mgr by lazy { Manager(ctx) }

    /** The app's ADB key pair, for the step-by-step diagnostic (AdbDiag). */
    fun keyPair(): Pair<PrivateKey, java.security.interfaces.RSAPublicKey> = mgr.key to (mgr.cert.publicKey as java.security.interfaces.RSAPublicKey)

    fun init(c: Context) { ctx = c.applicationContext }

    // Our own flag, never the library's: its isConnected() takes a lock that connect() holds while
    // waiting for "Allow", and calling it from the UI thread froze the setup screen (ANR in testing).
    val connected: Boolean get() = route != null
    val paired: Boolean get() = Store.bool("adb_tls_paired")
    val everAllowed: Boolean get() = Store.bool("adb_ok_once")

    fun status(): Map<String, Any?> = mapOf(
        "connected" to connected, "route" to route, "state" to state, "error" to lastError,
        "tls_paired" to paired, "tls_port" to tlsPort, "ever_allowed" to everAllowed,
        "can_self_enable" to canWriteSecure(), "overlay" to Settings.canDrawOverlays(ctx),
        "sdk" to Build.VERSION.SDK_INT, "probe" to lastProbe, "unanswered" to unanswered,
    )

    /**
     * Connect if not connected. interactive=true waits up to 2 minutes for someone to press "Allow" on
     * the TV; background calls wait AdbPolicy.BACKGROUND_ALLOW_SECONDS (long enough to answer a box the TV raised:
     * an 8 s wait dropped the connection before Allow, so Allow was ignored and the box came back) and never start a
     * pairing, and after one unanswered box they leave plain 5555 alone until someone presses Connect. preferTls tries wireless
     * debugging first (used straight after pairing).
     */
    fun ensure(interactive: Boolean = false, preferTls: Boolean = false): Boolean = synchronized(lock) {
        if (connected) return true
        Log.i(TAG, "ensure(interactive=$interactive, preferTls=$preferTls)")
        closeQuietly()
        state = "connecting"
        lastError = null
        if (interactive) { unanswered = false; Store.putBool(AdbPolicy.BG_UNANSWERED, false) }
        background = !interactive
        // Some Android 13+ Google TVs never show "Allow debugging?" for a new key on 5555 (seen on one
        // TV after its Google home was switched off), so do not make people wait 2 minutes there.
        allowSeconds = AdbPolicy.allowSeconds(interactive, Build.VERSION.SDK_INT, Store.bool("adb_ok_tcp"))
        mgr.setTimeout(allowSeconds, TimeUnit.SECONDS)
        // Paired TVs use wireless debugging first. Plain 5555 is tried in the background only once it
        // has been allowed before, so a background retry never pops "Allow debugging?" over a show.
        val order = if (preferTls || paired) listOf("tls", "tcp") else listOf("tcp", "tls")
        for (r in order) {
            val ok = if (r == "tcp") AdbPolicy.mayTryTcp(interactive, Store.bool("adb_ok_tcp"), Store.bool(AdbPolicy.BG_UNANSWERED)) && tryTcp()
                else tryTls(interactive)
            if (ok) return true
        }
        route = null
        state = if (!paired && Build.VERSION.SDK_INT >= 30 && !portOpen(5555)) "needs_pairing" else "failed"
        false
    }

    @Volatile var lastProbe: String? = null; private set
    @Volatile private var allowSeconds = AdbPolicy.BACKGROUND_ALLOW_SECONDS
    @Volatile private var background = true   // this ensure() is a background one (no one pressed Connect)

    /**
     * Plain ADB on port 5555: 127.0.0.1 first, then the TV's own network address (some adbd builds
     * treat the two differently). Each address is probed with a bare CNXN first, so a daemon that
     * accepts the socket but never answers fails in seconds with a clear error, instead of the
     * library waiting the whole Allow timeout.
     */
    private fun tryTcp(): Boolean {
        val hosts = listOfNotNull("127.0.0.1", App.lanAddress()).distinct()
        var fireBlocked = false
        for (host in hosts) {
            if (!portOpen(5555, host)) { Log.i(TAG, "tcp $host:5555 closed"); continue }
            val probe = probeCnxn(host, 5555, 5000)
            lastProbe = "$host:5555 $probe"
            Log.i(TAG, "tcp probe $host:5555 -> $probe")
            if (!probe.startsWith("AUTH") && !probe.startsWith("CNXN") && !probe.startsWith("STLS")) {
                // Fire OS 6.7.1.1, 7.6.6.9 and 8.1.0.3 on hang up on an app's own CNXN (CVE-2024-27350, issue #12)
                if (FireHome.isFireTv && probe.startsWith("closed by adbd")) fireBlocked = true
                else note("$host:5555 accepted the connection but adbd did not answer the handshake ($probe)")
                continue
            }
            if (connectWatched(host, 5555, "tcp")) return true
            // a background try whose box went unanswered: never raise a second box from the next address
            if (background && Store.bool(AdbPolicy.BG_UNANSWERED)) break
        }
        if (fireBlocked) note(FIRE_BLOCKED)
        return false
    }

    // Fire OS 6.7.1.1, 7.6.6.9, 8.1.0.3 and newer block an app from using the TV's own ADB (Amazon's fix for
    // CVE-2024-27350). Nothing on the TV changes that; a home computer running the bridge still can.
    const val FIRE_BLOCKED = "Amazon switched this off in a Fire TV update. For keys and typing from the phone, use Couch TV Setup on a computer that stays on."

    /**
     * Runs the library's connect with our own watchdog (its timeout plus 10 s). If it hangs, the
     * socket is closed from outside so the call returns and the error says where it stopped.
     */
    private fun connectWatched(host: String, port: Int, r: String): Boolean {
        state = if (r == "tcp") "waiting_for_allow" else "connecting"
        val limitMs = allowSeconds * 1000 + 10_000
        Log.i(TAG, "$r $host:$port: library connect start (waits up to $allowSeconds s for Allow, watchdog ${limitMs / 1000} s)")
        val started = System.currentTimeMillis()
        val f = io.submit<Boolean> { mgr.connect(host, port) }
        try {
            val ok = f.get(limitMs, TimeUnit.MILLISECONDS)
            Log.i(TAG, "$r $host:$port: library connect returned $ok after ${System.currentTimeMillis() - started} ms")
            if (ok) return onConnected(r)
            // the whole 2 minute wait went by with no Allow and no refusal: nobody pressed, Cancel, or the TV
            // never showed the question at all (see unanswered). Said once, in place of the note below.
            if (r == "tcp" && background && AdbPolicy.ranOut(System.currentTimeMillis() - started, allowSeconds)) {
                // The TV showed its box for a background check and nobody answered (launch audit, 24 Nov 2026: after
                // Update to, the box came back again and again). Not again from the background: the next box waits for
                // Let the phone press keys, Connect.
                Store.putBool(AdbPolicy.BG_UNANSWERED, true)
                note("No answer to \"Allow USB debugging?\". Press Let the phone press keys, then Connect.")
            } else if (r == "tcp" && allowSeconds >= 120 && AdbPolicy.ranOut(System.currentTimeMillis() - started, allowSeconds)) {
                unanswered = true
                note(SetupWords.NOT_ASKED)
            } else { Log.i(TAG, "$host:$port: no answer to Allow debugging in time (or the TV refused)")
                note("No answer to \"Allow USB debugging?\" in time." +
                if (Build.VERSION.SDK_INT >= 33) " On Android 13 or newer the TV may never ask: use the newer TVs steps in Home settings on your phone." else " Press Let the phone press keys again.") }
        } catch (e: java.util.concurrent.TimeoutException) {
            if (r == "tcp" && background) Store.putBool(AdbPolicy.BG_UNANSWERED, true)   // the box stood the whole wait
            note("$host:$port: library connect hung for ${limitMs / 1000} s, closed it")
        } catch (e: java.util.concurrent.ExecutionException) {
            val c = e.cause ?: e
            note("$host:$port: ${c.javaClass.simpleName}: ${c.message}")
        } catch (e: Throwable) { note("$host:$port: ${e.javaClass.simpleName}: ${e.message}") }
        giveUpCleanly(f, "$r $host:$port")
        return false
    }

    /**
     * The app stops waiting for Allow: its own socket to adbd is closed at once, whether the library's connect()
     * returned or still hangs, and nothing of it is left running. A half-open connection would make the next
     * connect() return false at once, and one left waiting kept adbd's question "pending" on a TCL (AllowWait).
     */
    private fun giveUpCleanly(f: java.util.concurrent.Future<Boolean>, what: String) {
        // getAdbConnection() waits on the lock a hung connect() holds, so reach the field directly
        runCatching {
            val fld = AbsAdbConnectionManager::class.java.getDeclaredField("mAdbConnection").apply { isAccessible = true }
            (fld.get(mgr) as? java.io.Closeable)?.close()
        }.onFailure { Log.w(TAG, "could not close the connection: ${it.message}") }
        f.cancel(true)
        closeQuietly()
        Log.i(TAG, "$what: gave up waiting, connection closed")
    }

    /**
     * Sends one plain CNXN and reports the first packet adbd sends back: "AUTH token" (normal for a
     * secure adbd), "CNXN" (already trusted, or insecure), "STLS" (a TLS-only port), or why none came.
     */
    fun probeCnxn(host: String, port: Int, ms: Int): String {
        val t0 = System.currentTimeMillis()
        return try {
            java.net.Socket().use { s ->
                s.tcpNoDelay = true
                s.connect(java.net.InetSocketAddress(host, port), 2000)
                s.soTimeout = ms
                val payload = "host::features=shell_v2,cmd,stat_v2\u0000".toByteArray()
                val cmd = 0x4e584e43   // "CNXN"
                val head = java.nio.ByteBuffer.allocate(24).order(java.nio.ByteOrder.LITTLE_ENDIAN)
                    .putInt(cmd).putInt(0x01000001).putInt(256 * 1024).putInt(payload.size)
                    .putInt(payload.sumOf { it.toInt() and 0xff }).putInt(cmd.inv()).array()
                s.getOutputStream().apply { write(head + payload); flush() }
                val buf = ByteArray(24); var n = 0
                while (n < 24) { val r = s.getInputStream().read(buf, n, 24 - n); if (r < 0) return "closed by adbd after ${System.currentTimeMillis() - t0} ms"; n += r }
                val bb = java.nio.ByteBuffer.wrap(buf).order(java.nio.ByteOrder.LITTLE_ENDIAN)
                val c = bb.int; val a0 = bb.int; val a1 = bb.int
                val name = String(byteArrayOf(c.toByte(), (c shr 8).toByte(), (c shr 16).toByte(), (c shr 24).toByte()), Charsets.US_ASCII)
                "$name arg0=0x${a0.toString(16)} arg1=$a1 in ${System.currentTimeMillis() - t0} ms"
            }
        } catch (e: java.net.SocketTimeoutException) {
            "no reply in $ms ms"
        } catch (e: Exception) {
            "${e.javaClass.simpleName}: ${e.message}"
        }
    }

    /** Wireless debugging, once paired. The port is random, so it is found by mDNS every time. */
    private fun tryTls(interactive: Boolean): Boolean {
        if (!paired || Build.VERSION.SDK_INT < 30) return false
        selfEnableWireless()
        val port = discover(AdbMdns.SERVICE_TYPE_TLS_CONNECT, if (interactive) 10_000 else 6_000)
        if (port == null) { note("Wireless debugging is not on. Check it is switched on in Developer options, and that the TV is on Wi-Fi."); return false }
        tlsPort = port
        Log.i(TAG, "wireless debugging on port $port")
        return connectWatched("127.0.0.1", port, "tls")
    }

    private fun note(msg: String) {
        lastError = (lastError?.let { "$it; " } ?: "") + msg
        Log.w(TAG, msg)
    }

    /**
     * Pair with this TV's wireless debugging. The TV must be showing the "Pair device with pairing
     * code" dialog. port is optional: found by mDNS when left out.
     */
    fun pair(code: String, port: Int?): Map<String, Any?> = synchronized(lock) {
        if (Build.VERSION.SDK_INT < 30) return mapOf("ok" to false, "error" to "This TV is older than Android 11: use the older TVs steps.")
        val p = port ?: discover(AdbMdns.SERVICE_TYPE_TLS_PAIRING, 10_000)
            ?: return mapOf("ok" to false, "error" to "Couldn't find the code screen. On the TV open Developer options, Wireless debugging, Pair device with pairing code, and leave it open. Or type the port number it shows.")
        return try {
            val ok = mgr.pair("127.0.0.1", p, code.trim())
            if (!ok) mapOf("ok" to false, "error" to "That code didn't work. Check the code and try again.")
            else {
                Store.putBool("adb_tls_paired", true)
                lastError = null
                mapOf("ok" to true, "paired_port" to p)
            }
        } catch (e: javax.net.ssl.SSLHandshakeException) {
            Log.w(TAG, "pair tls handshake", e)
            mapOf("ok" to false, "error" to "The TV closed the pairing handshake. Make sure the pairing code dialog is still open and the port matches; if this TV has no Wireless debugging switch, enable USB debugging and run adb tcpip 5555 from a computer instead.")
        } catch (e: Exception) {
            Log.w(TAG, "pair", e)
            mapOf("ok" to false, "error" to "That didn't work. Check the code and try again.")
        }
    }

    private fun onConnected(r: String): Boolean {
        route = r; state = "connected"; lastError = null; unanswered = false
        Store.putBool(AdbPolicy.BG_UNANSWERED, false)
        Store.putBool("adb_ok_once", true)
        if (r == "tcp") Store.putBool("adb_ok_tcp", true)
        Log.i(TAG, "connected over $r")
        // One-off grants that make the app work better, and keep working when ADB is off:
        //  - draw over other apps: lets the app open other apps with plain intents from the background
        //  - write secure settings: lets the app switch wireless debugging back on after a reboot
        //  - usage access: the Home button watch for Fire OS 6, which never connects the accessibility watcher (#50)
        //  - read TV listings: lets Keep watching read Android's Watch Next rows (WatchNext.kt)
        // Play: none of these grants (PlayRules.changesTvRules); key presses, typing and opening apps stay
        if (PlayRules.changesTvRules(BuildConfig.FLAVOR)) io.execute {
            runCatching { shell("appops set ${BuildConfig.APPLICATION_ID} SYSTEM_ALERT_WINDOW allow", 8000) }
            runCatching { shell("appops set ${BuildConfig.APPLICATION_ID} GET_USAGE_STATS allow", 8000) }
            if (Build.VERSION.SDK_INT >= 30) runCatching { shell("pm grant ${BuildConfig.APPLICATION_ID} android.permission.WRITE_SECURE_SETTINGS", 8000) }
            runCatching { shell("pm grant ${BuildConfig.APPLICATION_ID} " + if (Build.VERSION.SDK_INT >= 29) "android.permission.READ_TV_LISTINGS" else "com.android.providers.tv.permission.READ_EPG_DATA", 8000) }
            FireHome.poke()
        }
        return true
    }

    /** Android 11+ turns wireless debugging off after a reboot. With the secure-settings grant, turn it back on. */
    fun selfEnableWireless(): Boolean {
        if (Build.VERSION.SDK_INT < 30 || !canWriteSecure() || !PlayRules.changesTvRules(BuildConfig.FLAVOR)) return false
        return try {
            val cr = ctx.contentResolver
            if (Settings.Global.getInt(cr, Settings.Global.ADB_ENABLED, 0) != 1) Settings.Global.putInt(cr, Settings.Global.ADB_ENABLED, 1)
            if (Settings.Global.getInt(cr, "adb_wifi_enabled", 0) != 1) {
                Settings.Global.putInt(cr, "adb_wifi_enabled", 1)
                Thread.sleep(1500)
            }
            true
        } catch (e: Exception) { Log.w(TAG, "self enable", e); false }
    }

    private fun canWriteSecure() = ctx.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") == PackageManager.PERMISSION_GRANTED

    private fun discover(type: String, ms: Long): Int? {
        val found = AtomicInteger(-1)
        val latch = CountDownLatch(1)
        val mdns = AdbMdns(ctx, type) { _: InetAddress?, port: Int -> if (port > 0) { found.set(port); latch.countDown() } }
        return try {
            mdns.start()
            latch.await(ms, TimeUnit.MILLISECONDS)
            found.get().takeIf { it > 0 }
        } catch (e: Exception) { null } finally { runCatching { mdns.stop() } }
    }

    fun portOpen(port: Int, host: String = "127.0.0.1") = try {
        java.net.Socket().use { it.connect(java.net.InetSocketAddress(host, port), 400); true }
    } catch (e: Exception) { false }

    fun disconnect() = synchronized(lock) { closeQuietly(); route = null; state = "off" }

    private fun closeQuietly() {
        route = null
        keyShell = null
        runCatching { mgr.disconnect() }
    }

    // ---------------------------------------------------------------- running things

    /** Runs a shell command and returns its output. Throws if ADB is not connected. */
    fun shell(cmd: String, timeoutMs: Long = 15_000): String = String(exec("shell:$cmd", timeoutMs), Charsets.UTF_8)

    // One ADB command at a time: the library numbers new streams without a lock, and two opened
    // at once (the now-playing poll and a launch check) got mixed up in testing.
    private val execLock = java.util.concurrent.locks.ReentrantLock(true)

    /**
     * A long-lived stream (a logcat follow, say). The caller owns it: reads it until it dies and
     * closes it. The lock is held only while the stream opens, like the key shell.
     */
    fun stream(service: String): AdbStream {
        if (!connected && (!(everAllowed || paired) || !ensure())) throw IllegalStateException("ADB is not connected")
        if (!execLock.tryLock(15_000, TimeUnit.MILLISECONDS)) throw IllegalStateException("ADB is busy")
        return try { mgr.openStream(service) } finally { execLock.unlock() }
    }

    /** Binary output, for `exec:screencap -p`. */
    fun exec(service: String, timeoutMs: Long = 15_000, maxBytes: Int = 64 * 1024 * 1024): ByteArray {
        if (!execLock.tryLock(timeoutMs, TimeUnit.MILLISECONDS)) throw IllegalStateException("ADB is busy")
        try { return execLocked(service, timeoutMs, maxBytes) } finally { execLock.unlock() }
    }

    private fun execLocked(service: String, timeoutMs: Long, maxBytes: Int): ByteArray {
        if (!connected && (!(everAllowed || paired) || !ensure())) throw IllegalStateException("ADB is not connected")
        val stream: AdbStream = try { mgr.openStream(service) } catch (e: Exception) {
            // The connection went stale (TV slept, adbd restarted). Reconnect once.
            route = null
            if (!ensure()) throw IllegalStateException("ADB is not connected")
            mgr.openStream(service)
        }
        val f = io.submit<ByteArray> {
            stream.openInputStream().use { inp -> AdbOutput.read(inp, { stream.isClosed }, maxBytes) }
        }
        return try { f.get(timeoutMs, TimeUnit.MILLISECONDS) }
        catch (e: java.util.concurrent.ExecutionException) { throw (e.cause as? Exception) ?: e }
        catch (e: java.util.concurrent.TimeoutException) { f.cancel(true); throw IllegalStateException("ADB command timed out: ${service.take(60)}") }
        catch (e: InterruptedException) { f.cancel(true); Thread.currentThread().interrupt(); throw e }
        finally { runCatching { stream.close() }.onFailure { Log.w(TAG, "could not close command stream", it) } }
    }

    /**
     * Copies a file onto the TV over ADB's sync service (what `adb push` uses), as ADB's shell user, so
     * `pm install` can read it from /data/local/tmp. Throws with Android's own words when the TV says no
     * (short of space, say).
     */
    fun push(file: java.io.File, remote: String, timeoutMs: Long = 180_000) {
        val s = stream("sync:")
        val f = io.submit<Unit> {
            val out = s.openOutputStream()
            val inp = java.io.DataInputStream(s.openInputStream())
            fun head(id: String, n: Int) = java.nio.ByteBuffer.allocate(8).order(java.nio.ByteOrder.LITTLE_ENDIAN)
                .put(id.toByteArray(Charsets.US_ASCII)).putInt(n).array()
            // SEND "path,mode": a plain file, rw-r--r--
            val spec = "$remote,${0x8000 or 0x1a4}".toByteArray()
            out.write(head("SEND", spec.size) + spec)
            file.inputStream().use { fin ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = fin.read(buf)
                    if (n < 0) break
                    out.write(head("DATA", n)); out.write(buf, 0, n)
                }
            }
            out.write(head("DONE", (System.currentTimeMillis() / 1000).toInt()))
            out.flush()
            val id = ByteArray(4).also { inp.readFully(it) }.toString(Charsets.US_ASCII)
            val len = java.nio.ByteBuffer.wrap(ByteArray(4).also { inp.readFully(it) }).order(java.nio.ByteOrder.LITTLE_ENDIAN).int
            if (id != "OKAY") {
                val why = if (id == "FAIL" && len in 1..4096) ByteArray(len).also { inp.readFully(it) }.toString(Charsets.UTF_8) else id
                throw java.io.IOException("push failed: $why")
            }
            runCatching { out.write(head("QUIT", 0)); out.flush() }
        }
        try { f.get(timeoutMs, TimeUnit.MILLISECONDS) }
        catch (e: java.util.concurrent.ExecutionException) { throw (e.cause as? Exception) ?: e }
        catch (e: java.util.concurrent.TimeoutException) { f.cancel(true); throw java.io.IOException("push timed out") }
        finally { runCatching { s.close() } }
    }

    // A long-lived shell for key presses, so a press does not wait for a new stream and its output.
    @Volatile private var keyShell: Pair<AdbStream, OutputStream>? = null
    // Two presses at once must not open two key shells: each one starts its own KeyPump, which then lives until ADB drops.
    private val keyShellLock = Any()

    /** Fire and forget: writes a command into the persistent shell. */
    fun quick(cmd: String) {
        if (!connected && (!(everAllowed || paired) || !ensure())) throw IllegalStateException("ADB is not connected")
        for (attempt in 0..1) {
            try {
                val ks = keyShell ?: synchronized(keyShellLock) { keyShell ?: openKeyShell() }
                ks.second.write((cmd + "\n").toByteArray())
                ks.second.flush()
                return
            } catch (e: Exception) {
                keyShell = null
                if (attempt == 1) throw IllegalStateException("ADB shell failed: ${e.message}")
                // the connection may have gone stale (TV slept, adbd restarted): reconnect once
                route = null
                if (!ensure()) throw IllegalStateException("ADB is not connected")
            }
        }
    }

    private fun openKeyShell(): Pair<AdbStream, OutputStream> {
        execLock.lock()
        val s = try { mgr.openStream("shell:") } finally { execLock.unlock() }
        val out = s.openOutputStream()
        // drain the shell's output so it never blocks
        io.execute { runCatching { s.openInputStream().use { val b = ByteArray(4096); while (it.read(b) >= 0) { } } }; if (keyShell?.first === s) keyShell = null }
        // Start KeyPump once in this shell: it reads the same "input keyevent ..." lines and injects them
        // without starting a new `input` process per press (over a second each on a 1 GB TV). If it cannot
        // start or stops, the lines fall through to this shell and run as before.
        runCatching {
            val apk = ctx.applicationInfo.sourceDir.replace("'", "")
            out.write("CLASSPATH='$apk' app_process /system/bin dev.couchtv.ontv.KeyPump\n".toByteArray())
            out.flush()
        }
        return (s to out).also { keyShell = it }
    }

    // ---------------------------------------------------------------- key and certificate

    private class Manager(c: Context) : AbsAdbConnectionManager() {
        val key: PrivateKey
        val cert: Certificate

        init {
            setApi(Build.VERSION.SDK_INT)
            setThrowOnUnauthorised(false)   // wait for "Allow" on the TV instead of failing at once
            val dir = File(c.filesDir, "adb").apply { mkdirs() }
            val kf = File(dir, "key.pk8"); val cf = File(dir, "cert.der")
            if (kf.isFile && cf.isFile) {
                key = KeyFactory.getInstance("RSA").generatePrivate(PKCS8EncodedKeySpec(kf.readBytes()))
                cert = CertificateFactory.getInstance("X.509").generateCertificate(cf.inputStream())
            } else {
                val kpg = KeyPairGenerator.getInstance("RSA"); kpg.initialize(2048, SecureRandom())
                val kp = kpg.generateKeyPair()
                val name = X500Name("CN=couch-tv")
                val now = Date()
                val holder = JcaX509v3CertificateBuilder(name, BigInteger.valueOf(SecureRandom().nextLong() and Long.MAX_VALUE),
                    Date(now.time - 86_400_000L), Date(now.time + 20L * 365 * 86_400_000L), name, kp.public)
                    .build(JcaContentSignerBuilder("SHA256withRSA").build(kp.private))
                key = kp.private
                cert = JcaX509CertificateConverter().getCertificate(holder)
                kf.writeBytes(key.encoded)
                cf.writeBytes(cert.encoded)
            }
        }

        override fun getPrivateKey() = key
        override fun getCertificate() = cert
        override fun getDeviceName() = "couch-tv"
    }
}
