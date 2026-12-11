package dev.couchtv.ontv

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import android.os.Build
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * One saved problem report: what the TV kept when Couch TV closed by itself. [trace] is the exception and its
 * stack, or the main thread's stack for a freeze. [text] is the whole report, as the phone copies, saves and mails it.
 */
data class CrashReport(
    val id: Long, val time: Long, val kind: String, val app: String?, val summary: String,
    val device: String, val trace: String, val text: String,
) {
    /** The list row: no trace, so a list of five stays small. */
    fun brief(): JSONObject = JSONObject().put("id", id.toString()).put("time", time).put("kind", kind)
        .put("app", app ?: JSONObject.NULL).put("summary", summary).put("device", device)

    fun full(): JSONObject = brief().put("trace", trace).put("text", text)

    fun stored(): JSONObject = full()

    companion object {
        fun from(o: JSONObject): CrashReport? = try {
            CrashReport(o.getString("id").toLong(), o.getLong("time"), o.getString("kind"), if (o.isNull("app")) null else o.optString("app").ifEmpty { null },
                o.getString("summary"), o.optString("device"), o.optString("trace"), o.optString("text"))
        } catch (e: Exception) { null }
    }
}

/**
 * The plain rules for problem reports, with no Android in them, so CrashRulesTest checks them on a computer.
 *
 * What is kept: the time, the Couch TV version, the TV's model, the Android version, the exception and its
 * stack. What is never kept: photos, names, tokens, passwords, addresses, Wi-Fi details, design content.
 * A stack is code names and line numbers, so it is safe as it is. The words in an exception's message can carry
 * anything the app was holding, so [scrub] takes out quoted text, links, addresses, codes and long strings, and
 * some kinds of exception (JSON, files, network) lose their message altogether.
 */
object CrashRules {
    const val KEEP = 5                      // the last five reports; older ones are deleted
    const val TEXT_MAX = 6000               // one report's trace, in characters
    const val FRAMES = 30                   // stack lines kept for each exception in the chain
    const val CAUSES = 4                    // "Caused by" levels kept
    const val LINE_MAX = 220                // a message line, in characters
    const val ANR_LINES = 40                // the main thread's stack of a freeze
    const val NOTE_SECONDS = 8              // how long the TV home shows its note
    const val NOTE_RECENT_MS = 15 * 60_000L // the note is for a restart just now, not an old report
    const val LAUNCH_WINDOW_MS = 30_000L    // an app opened this recently is the one it "closed while opening"
    const val FIRST_RUN_DAYS = 3L           // on the first look at Android's exit list, only the last three days

    const val CRASH = "crash"
    const val FREEZE = "freeze"
    const val NATIVE = "native"

    // ---- ApplicationExitInfo.REASON_* (Android 11), as numbers so the rules need no Android
    private const val REASON_CRASH = 4
    private const val REASON_CRASH_NATIVE = 5
    private const val REASON_ANR = 6

    /** The kind of report an Android exit reason makes, or null when it is not a problem report. */
    fun exitKind(reason: Int): String? = when (reason) {
        REASON_ANR -> FREEZE
        REASON_CRASH_NATIVE -> NATIVE
        REASON_CRASH -> CRASH
        else -> null
    }

    /** Exceptions whose message holds data (what was being read, a file, a host): the message is dropped. */
    private val DATA_EXCEPTIONS = setOf(
        "JSONException", "UnknownHostException", "FileNotFoundException", "NoSuchFileException", "ConnectException",
        "SocketException", "SocketTimeoutException", "SSLException", "SSLHandshakeException", "SSLPeerUnverifiedException",
        "URISyntaxException", "MalformedURLException", "SQLiteException", "ProtocolException", "NumberFormatException",
        "InvalidKeyException", "CertificateException", "UnsupportedEncodingException", "ParseException",
    )

    fun dropsMessage(className: String): Boolean = className.substringAfterLast('.').substringAfterLast('$') in DATA_EXCEPTIONS

    private val PATH = Regex("/(?:data/(?:user/\\d+|data)|storage|sdcard|mnt)/[^\\s:,)\\]\"']*")
    private val URL = Regex("\\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\\s\"')]+")
    private val EMAIL = Regex("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}")
    private val MAC = Regex("\\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\\b")
    private val IPV4 = Regex("\\b\\d{1,3}(?:\\.\\d{1,3}){3}(?::\\d+)?\\b")
    private val IPV6 = Regex("\\[?\\b(?:[0-9A-Fa-f]{0,4}:){3,7}[0-9A-Fa-f]{0,4}\\b\\]?")
    private val DESIGN = Regex("\\b[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}\\b|\\bCTV1-[A-Za-z0-9_-]+", RegexOption.IGNORE_CASE)
    private val SECRET = Regex("(?i)\\b(token|password|passwd|pwd|pass|passcode|pin|secret|key|auth\\w*|ssid|bssid|psk|wifi|email|name|user\\w*|code|cookie|session|address|phone)\\b(\\s*[=:]\\s*)\\S+")
    private val DQUOTE = Regex("\"[^\"\\n]*\"")
    private val SQUOTE = Regex("'[^'\\n]*'")
    private val LONG = Regex("\\b[A-Za-z0-9+/_=-]{28,}\\b")
    private val BIGNUM = Regex("\\b\\d{10,}\\b")

    /**
     * One line with the things that can identify a person, a home or a design taken out. [quotes] also blanks
     * quoted text: for an exception's message, not for a stack's own lines (a thread's name is quoted there).
     * [frame] is a line of code names (a stack frame): long names and numbers there are code, not secrets, so they stay.
     */
    fun scrubLine(line: String, quotes: Boolean, frame: Boolean = false): String {
        var s = line
        s = PATH.replace(s, "[file]")
        s = URL.replace(s, "[link]")
        s = EMAIL.replace(s, "[email]")
        s = MAC.replace(s, "[address]")
        s = IPV4.replace(s, "[address]")
        s = IPV6.replace(s, "[address]")
        s = DESIGN.replace(s, "[code]")
        s = SECRET.replace(s) { "${it.groupValues[1]}${it.groupValues[2]}[removed]" }
        if (quotes) { s = DQUOTE.replace(s, "\"…\""); s = SQUOTE.replace(s, "'…'") }
        if (!frame) { s = LONG.replace(s, "[removed]"); s = BIGNUM.replace(s, "[number]") }
        return s
    }

    private val FRAME = Regex("^\\s*(at |\\.\\.\\. \\d+ more|- |\\| |native: |#\\d+ )")

    /** A whole text (a stack or the freeze report) through [scrubLine]; stack lines keep their quotes, other lines lose theirs. */
    fun scrub(raw: String): String = raw.lines().joinToString("\n") { line ->
        val frame = FRAME.containsMatchIn(line)
        val clean = scrubLine(line, quotes = !frame && !line.trimStart().startsWith("\""), frame = frame)
        if (!frame && clean.length > LINE_MAX) clean.take(LINE_MAX) + "…" else clean
    }.trim()

    /** "java.lang.IllegalStateException: the message" (or only the class when its message holds data), cleaned. */
    fun header(className: String, message: String?): String {
        if (message.isNullOrBlank() || dropsMessage(className)) return className
        return scrubLine("$className: ${message.trim()}", quotes = true).let { if (it.length > LINE_MAX) it.take(LINE_MAX) + "…" else it }
    }

    /** The exception, its stack and its causes as plain text, scrubbed and cut to [TEXT_MAX]. */
    fun traceOf(t: Throwable): String {
        val sb = StringBuilder()
        val seen = java.util.Collections.newSetFromMap(java.util.IdentityHashMap<Throwable, Boolean>())
        var cur: Throwable? = t
        var depth = 0
        while (cur != null && depth <= CAUSES && seen.add(cur)) {
            if (depth > 0) sb.append("Caused by: ")
            sb.append(header(cur.javaClass.name, cur.message)).append('\n')
            val frames = cur.stackTrace
            for (f in frames.take(FRAMES)) sb.append("\tat ").append(f.toString()).append('\n')
            if (frames.size > FRAMES) sb.append("\t... ").append(frames.size - FRAMES).append(" more\n")
            cur = cur.cause
            depth++
        }
        return scrub(sb.toString()).take(TEXT_MAX)
    }

    /** The main thread's block from an Android freeze (ANR) trace, scrubbed, at most [ANR_LINES] lines; empty if there is none. */
    fun mainThreadBlock(anr: String): String {
        val lines = anr.lines()
        val start = lines.indexOfFirst { it.trimStart().startsWith("\"main\" prio=") }
        if (start < 0) return ""
        val block = lines.drop(start).takeWhile { it.isNotBlank() }.take(ANR_LINES)
        return scrub(block.joinToString("\n")).take(TEXT_MAX)
    }

    /** The plain line the list shows. [app] is the app Couch TV was opening, when it is known. */
    fun summary(kind: String, app: String?): String {
        val a = app?.trim()?.takeIf { it.isNotEmpty() }
        return when (kind) {
            FREEZE -> if (a != null) "Froze while opening $a, then restarted" else "Froze on the home, then restarted"
            NATIVE -> if (a != null) "Stopped suddenly while opening $a, then restarted" else "Stopped suddenly, then restarted"
            else -> if (a != null) "Closed while opening $a" else "Closed by itself"
        }
    }

    /** The app Couch TV opened just before [at], or null if it opened none in the last [LAUNCH_WINDOW_MS]. */
    fun appFor(launchApp: String?, launchAt: Long, at: Long): String? =
        launchApp?.takeIf { it.isNotBlank() && at >= launchAt && at - launchAt <= LAUNCH_WINDOW_MS }

    /** "TCL 55C645 · Android 11 · Couch TV 0.13.38" */
    fun deviceLine(maker: String?, model: String?, androidRelease: String?, version: String): String {
        val m = TvReport.model(model)
        val mk = TvReport.model(maker)
        val tv = when {
            m == null -> mk
            mk == null || m.startsWith(mk, ignoreCase = true) -> m
            else -> "$mk $m"
        }
        val parts = ArrayList<String>()
        tv?.let { parts.add(it) }
        TvReport.model(androidRelease)?.let { parts.add("Android $it") }
        parts.add("Couch TV $version")
        return parts.joinToString(" · ")
    }

    /** The whole report as text: a few plain lines, then the trace. */
    fun fullText(time: Long, summary: String, device: String, sdk: Int, flavour: String, trace: String): String {
        val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm:ss Z", Locale.US).format(Date(time))
        return buildString {
            append("Couch TV problem report\n")
            append("Time: ").append(stamp).append('\n')
            append("What happened: ").append(summary).append('\n')
            append("Device: ").append(device).append('\n')
            append("Android API level: ").append(sdk).append('\n')
            append("Build: ").append(flavour).append('\n')
            if (trace.isNotBlank()) append('\n').append(trace).append('\n')
        }
    }

    /** True when the TV home should say "Couch TV restarted": a report newer than the last one it said so for, from the last few minutes. */
    fun shouldNote(newest: Long?, noted: Long, now: Long): Boolean =
        newest != null && newest > noted && now - newest <= NOTE_RECENT_MS && newest - now <= 60_000L

    /** The report ids to delete so only the newest [keep] stay. */
    fun toDelete(ids: List<Long>, keep: Int = KEEP): List<Long> = ids.sortedDescending().drop(keep)

    /** A report id from a request path: digits only, so a path can never name another file. */
    fun validId(raw: String): Long? = raw.takeIf { it.length in 1..16 && it.all { c -> c in '0'..'9' } }?.toLongOrNull()
}

/**
 * Problem reports (Settings, nothing to switch on): when Couch TV closes by itself, the TV keeps a short report
 * in the app's own private folder and the phone remote reads it (More, Problem reports). Nothing is sent anywhere
 * by the TV. The person reads the report on the phone and sends it themselves, from their own mail app.
 *
 * Three ways in: the uncaught exception handler (a crash, saved before Android ends the app, then the normal
 * crash goes on), and on Android 11 and newer Android's own list of why the app's earlier processes ended
 * (a freeze, a crash inside native code) read when the app starts.
 */
object CrashReports {
    private const val TAG = "couchtv.crash"
    private const val DIR = "crash-reports"
    private const val PREFS = "couchtv_crash"
    private lateinit var app: Context
    @Volatile private var saving = false

    private val prefs get() = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val dir get() = File(app.filesDir, DIR)

    /** Called first in App.onCreate: remembers the context, hooks the crash handler, reads Android's exit list. */
    fun install(a: Context) {
        app = a.applicationContext
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, e ->
            runCatching { saveCrash(thread, e) }
            // then the normal crash goes on, exactly as without this
            if (previous != null) previous.uncaughtException(thread, e) else { android.os.Process.killProcess(android.os.Process.myPid()); System.exit(10) }
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) Thread { runCatching { readExitReasons() }.onFailure { Log.w(TAG, "exit reasons: ${it.message}") } }.start()
    }

    /** Couch TV is about to open this app (a tile or the phone remote): a crash in the next seconds is "while opening" it. */
    fun noteLaunch(pkg: String) {
        runCatching {
            val name = Apps.BY_PACKAGE[pkg]?.name
                ?: app.packageManager.getApplicationLabel(app.packageManager.getApplicationInfo(pkg, 0)).toString()
            noteLaunchName(name)
        }
    }

    fun noteLaunchName(name: String) {
        val clean = TvReport.model(name)?.take(40) ?: return
        prefs.edit().putString("launch_app", clean).putLong("launch_at", System.currentTimeMillis()).apply()
    }

    private fun appAt(at: Long): String? = CrashRules.appFor(prefs.getString("launch_app", null), prefs.getLong("launch_at", 0L), at)

    /** What the uncaught exception handler does (also called by the tests). */
    internal fun saveCrash(thread: Thread, e: Throwable) {
        if (saving) return   // a crash while saving a crash: let it go
        saving = true
        try {
            val now = System.currentTimeMillis()
            val trace = "Thread: ${TvReport.model(thread.name) ?: "unknown"}\n" + CrashRules.traceOf(e)
            save(now, CrashRules.CRASH, appAt(now), trace)
        } finally { saving = false }
    }

    private fun save(time: Long, kind: String, appName: String?, trace: String): CrashReport? {
        val summary = CrashRules.summary(kind, appName)
        val device = CrashRules.deviceLine(Build.MANUFACTURER, Build.MODEL, Build.VERSION.RELEASE, BuildConfig.VERSION_NAME)
        val text = CrashRules.fullText(time, summary, device, Build.VERSION.SDK_INT, BuildConfig.FLAVOR, trace)
        val d = dir.apply { mkdirs() }
        var id = time
        while (File(d, "$id.json").exists()) id++
        val r = CrashReport(id, time, kind, appName, summary, device, trace, text)
        val tmp = File(d, "$id.tmp")
        tmp.writeText(r.stored().toString())
        tmp.renameTo(File(d, "$id.json"))
        prune()
        return r
    }

    private fun ids(): List<Long> = dir.listFiles { f -> f.isFile && f.name.endsWith(".json") }
        ?.mapNotNull { it.name.removeSuffix(".json").toLongOrNull() }.orEmpty()

    private fun prune() { for (id in CrashRules.toDelete(ids())) File(dir, "$id.json").delete() }

    /** Every saved report, newest first. */
    fun list(): List<CrashReport> = ids().sortedDescending().mapNotNull { get(it) }

    fun get(id: Long): CrashReport? = runCatching { CrashReport.from(JSONObject(File(dir, "$id.json").readText())) }.getOrNull()

    fun count(): Int = ids().size

    /** Deletes every report; the count it removed. */
    fun deleteAll(): Int {
        val all = ids()
        for (id in all) File(dir, "$id.json").delete()
        return all.size
    }

    /**
     * True once for a report the TV home has not told the person about yet, and only for a restart just now.
     * HomeActivity.Native.crashNote asks when the page opens.
     */
    @Synchronized fun takeNote(now: Long = System.currentTimeMillis()): Boolean {
        val newest = ids().maxOrNull()?.let { get(it)?.time }
        val noted = prefs.getLong("noted", 0L)
        if (!CrashRules.shouldNote(newest, noted, now)) return false
        prefs.edit().putLong("noted", newest!!).apply()
        return true
    }

    /** Android 11 and newer: freezes and native crashes (and a crash the handler could not save) since the last look. */
    private fun readExitReasons() {
        val am = app.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        val exits = am.getHistoricalProcessExitReasons(app.packageName, 0, 10)
        val now = System.currentTimeMillis()
        val firstRun = !prefs.contains("exit_seen")
        val seen = if (firstRun) now - CrashRules.FIRST_RUN_DAYS * 86_400_000L else prefs.getLong("exit_seen", 0L)
        var newest = if (firstRun) now else seen
        val known = list().map { it.time }
        for (x in exits.sortedBy { it.timestamp }) {
            if (x.timestamp <= seen) continue
            newest = maxOf(newest, x.timestamp)
            val kind = CrashRules.exitKind(x.reason) ?: continue
            // an ordinary crash the handler already saved (within two minutes) is not saved twice
            if (kind == CrashRules.CRASH && known.any { kotlin.math.abs(it - x.timestamp) < 120_000L }) continue
            val body = StringBuilder()
            body.append("Android says: ").append(CrashRules.scrub(x.description.orEmpty()).take(CrashRules.LINE_MAX).ifEmpty { "no reason given" }).append('\n')
            if (x.reason == ApplicationExitInfo.REASON_ANR) {
                val main = runCatching { x.traceInputStream?.bufferedReader()?.use { it.readText().take(200_000) } }.getOrNull().orEmpty()
                CrashRules.mainThreadBlock(main).takeIf { it.isNotEmpty() }?.let { body.append('\n').append(it).append('\n') }
            }
            save(x.timestamp, kind, appAt(x.timestamp), body.toString().trim())
        }
        prefs.edit().putLong("exit_seen", newest).apply()
    }
}
