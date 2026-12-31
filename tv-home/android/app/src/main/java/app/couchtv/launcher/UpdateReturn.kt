package app.couchtv.launcher

import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.util.Log

/**
 * The home comes back by itself after an update started in Home settings, Updates. Android stops an
 * app to replace it, so its screen closes and whatever was behind it shows: YouTube, on a Sony
 * Bravia with Android 9 that had it open in the background. [Updater] leaves a note just before it
 * hands the new version to Android's installer, and the new version reads it when Android says the
 * app was replaced (FireWatch.Restore).
 *
 * Only for an update the person started here, a few minutes ago, that really went in. Not after an
 * update from a computer (Setup and apply.sh open the home themselves), and not when the person
 * opened an app from the home while Android was still installing.
 *
 * Android 10 and newer only let an app open its own screen from behind with "Display over other
 * apps" (Couch TV Setup allows it) or while the Home button watch is running. Android binds that
 * watch again a moment after the update, so this looks a few times. With neither, the Home button
 * brings the home back, as before.
 */
object UpdateReturn {
    private const val TAG = "couchtv.update"
    private const val STORE = "update"
    private const val AT = "return_at"
    private const val FROM = "return_from"
    /** The person has to answer Android's "update this app?", and a slow TV takes a while to install. */
    const val WINDOW_MS = 10 * 60 * 1000L
    /** When to try, in ms after Android's word. The receiver has 10 s in all. */
    val TRIES_MS = longArrayOf(0, 1_500, 3_500, 6_000)

    /** Open the home? [from]: the version that started the update, [now]: the one running (versionCodes). */
    fun wanted(startedAt: Long, from: Int, now: Int, sinceMs: Long): Boolean =
        startedAt > 0 && now > from && sinceMs in 0..WINDOW_MS

    private fun store(c: Context) = c.applicationContext.getSharedPreferences(STORE, Context.MODE_PRIVATE)

    /** Android's installer is about to get the file. commit, not apply: this process is stopped soon. */
    fun expect(c: Context) {
        store(c).edit().putLong(AT, System.currentTimeMillis()).putInt(FROM, BuildConfig.VERSION_CODE).commit()
    }

    /** The update was refused or cancelled, or the person opened something else meanwhile. */
    fun forget(c: Context) {
        val s = store(c)
        if (s.contains(AT)) s.edit().remove(AT).remove(FROM).commit()
    }

    /** Android replaced the app. [done] is called once, when there is nothing more to try. */
    fun replaced(c: Context, done: () -> Unit) {
        val app = c.applicationContext
        val s = store(app)
        val at = s.getLong(AT, 0L)
        val go = wanted(at, s.getInt(FROM, Int.MAX_VALUE), BuildConfig.VERSION_CODE, System.currentTimeMillis() - at)
        forget(app)
        if (!go) { done(); return }
        attempt(app, Handler(Looper.getMainLooper()), 0, done)
    }

    private fun attempt(app: Context, main: Handler, n: Int, done: () -> Unit) {
        if (n >= TRIES_MS.size || MainActivity.isInFront() || CrashGuard.standingAside(app)) { done(); return }
        main.postDelayed({
            if (!MainActivity.isInFront()) {
                Log.i(TAG, "updated from Home settings: opening the home (try ${n + 1})")
                runCatching {
                    app.startActivity(Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        .putExtra(WakeRules.EXTRA_OWN_OPEN, true))
                }
            }
            attempt(app, main, n + 1, done)
        }, TRIES_MS[n] - (if (n > 0) TRIES_MS[n - 1] else 0L))
    }
}
