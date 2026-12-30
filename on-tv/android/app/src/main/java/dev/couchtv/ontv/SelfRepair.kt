package dev.couchtv.ontv

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.util.Log

/**
 * The on-TV app looks after itself, like the TV home app's WatchRepair (AUTOSTART-1204 fix 5). About every 15
 * minutes, and at each start, even after the TV killed the app: re-checks the Home button watch and the
 * permissions that let Couch TV come back when the TV is switched on, and puts back what an update, a TCL
 * AUTO_START reset or an installed app took away. Everything it does uses grants the app already holds
 * (secure settings, or its own ADB link), changes nothing for the person to see, and never touches the TV's
 * own home. Not in the Play build (PlayRules.changesTvRules, switchesWatchOnItself).
 */
class SelfRepair : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        Thread {
            runCatching { repair(applicationContext) }.onFailure { Log.w(TAG, "repair failed: ${it.message}") }
            jobFinished(params, false)
        }.start()
        return true
    }
    override fun onStopJob(params: JobParameters): Boolean = true

    companion object {
        private const val TAG = "couchtv.selfrepair"
        private const val JOB_ID = 43018
        private const val EVERY_MS = 15 * 60_000L

        fun schedule(c: Context) {
            runCatching {
                val js = c.getSystemService(JobScheduler::class.java) ?: return
                if (js.getPendingJob(JOB_ID) == null) {
                    js.schedule(JobInfo.Builder(JOB_ID, ComponentName(c, SelfRepair::class.java)).setPeriodic(EVERY_MS).setPersisted(true).build())
                    Log.i(TAG, "scheduled the self check")
                }
            }.onFailure { Log.w(TAG, "could not schedule: ${it.message}") }
            // and once now, a little after the app starts
            Thread { Thread.sleep(8_000); runCatching { repair(c.applicationContext) } }.start()
        }

        /** The apps ops that let a background start, usage events and the watch through (nothing new is asked for). */
        private const val PREFS = "couchtv_selfrepair"
        private const val WAS_ON = "watch_was_on"
        private const val DECLINED = "watch_declined"
        private const val LAST_REPAIR_MS = "last_repair_ms"

        fun lastRepairMs(c: Context): Long =
            c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getLong(LAST_REPAIR_MS, 0L)

        fun brandTip(manufacturer: String?): String = when {
            manufacturer.equals("TCL", ignoreCase = true) ->
                "On TCL, check AUTO_START / APP_AUTO_START if the watch stops after a power cut."
            manufacturer.equals("Hisense", ignoreCase = true) ->
                "On Hisense, com.vt.hisensehook can clear self-launch rules after standby; run repair after reboot."
            manufacturer.equals("Amazon", ignoreCase = true) ->
                "On Fire TV, re-apply accessibility grants if Amazon clears enabled_accessibility_services."
            else -> ""
        }

        /** Pre-redacted Watch Health snapshot for Home settings and the phone remote. */
        fun health(c: Context): org.json.JSONObject {
            val maker = Build.MANUFACTURER ?: ""
            return org.json.JSONObject()
                .put("watch_listed", watchListed(c))
                .put("watch_connected", WatchService.connected)
                .put("watch_declined", declined(c))
                .put("has_watch", Variant.hasWatch)
                .put("adb_connected", Adb.connected)
                .put("home_enabled", App.homeEnabled(c))
                .put("home_role_held", HomeRole.held(c))
                .put("last_repair_ms", lastRepairMs(c))
                .put("manufacturer", maker)
                .put("brand_tip", brandTip(maker))
        }

        fun declined(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(DECLINED, false)

        /** The person turned the watch off (WatchService.onUnbind with the screen on, or Couch TV's own switch). */
        fun markDeclined(c: Context) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(DECLINED, true).apply() }

        /** The person switched Make Home open Couch TV on again: the watch is wanted again. */
        fun clearDeclined(c: Context) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(DECLINED, false).apply() }

        /** Is the watch in Android's list of switched on accessibility services? */
        fun watchListed(c: Context): Boolean = runCatching {
            val cur = android.provider.Settings.Secure.getString(c.contentResolver, "enabled_accessibility_services") ?: ""
            cur.split(':').any { it.startsWith(c.packageName + "/") && it.endsWith("WatchService") }
        }.getOrDefault(false)

        /** What the Helper's `watch_back` message is answered with: "declined" (the person turned it off), "on" (listed), or "off" (could not be put back here, for instance the build has no watch). */
        fun watchBackAnswer(declined: Boolean, listedAfter: Boolean, connected: Boolean): String = when { declined -> "declined"; listedAfter && connected -> "on"; else -> "off" }

        /** Couch TV Setup's Helper asks for the watch back through SetupLink (starts a stopped app with no screen). Never against the person's own off. */
        fun watchBack(c: Context): String {   // blocks about 6 s at most (a foreground broadcast has 10 s, cold start included): call it from a worker thread (SetupLink's goAsync)
            if (declined(c)) return watchBackAnswer(true, false, false)
            if (PlayRules.changesTvRules(BuildConfig.FLAVOR)) {
                val wasListed = watchListed(c)   // before switching it on: a watch we have just listed binds by itself, a listed one that is not bound is rebound
                FireHome.selfEnableWatchNow()
                var bound = waitConnected(3_000)
                if (shouldRebind(wasListed, Variant.hasWatch, bound)) { HisenseAllow.rebindWatch(c); bound = waitConnected(3_000) }   // about 6 s in total, then "off"
            }
            return watchBackAnswer(false, watchListed(c), WatchService.connected)
        }
        /** Rebind (take out and put back) only a watch that was already listed but is not bound: one we have just listed binds by itself, and emptying the list would undo it. */
        fun shouldRebind(wasListed: Boolean, hasWatch: Boolean, bound: Boolean): Boolean = !bound && wasListed && hasWatch

        private fun waitConnected(ms: Long): Boolean {
            val end = System.nanoTime() + ms * 1_000_000L   // real time, not the device clock
            while (!WatchService.connected && System.nanoTime() < end) Thread.sleep(150)
            return WatchService.connected
        }

        val OPS = listOf("SYSTEM_ALERT_WINDOW", "GET_USAGE_STATS", "ACCESS_RESTRICTED_SETTINGS")

        fun repair(c: Context) {
            WakeReturn.publishSwitchOn(c)   // the home may have moved to the other Couch TV app: say who opens at switch on
            if (!PlayRules.changesTvRules(BuildConfig.FLAVOR)) return
            // 1. the watch: switch it back on when it is gone (never against the person's choice), bind it again when it is listed but not running
            val listed = watchListed(c)
            val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val choice = FireHomeWindow.watchChoice(listed, p.getBoolean(WAS_ON, false), p.getBoolean(DECLINED, false), App.homeEnabled(c))
            p.edit().putBoolean(WAS_ON, choice.wasOn).putBoolean(DECLINED, choice.declined).putLong(LAST_REPAIR_MS, System.currentTimeMillis()).apply()
            if (choice.enable) FireHome.selfEnableWatchNow()
            if (Variant.hasWatch && listed && !WatchService.connected) HisenseAllow.rebindWatch(c)
            // 2. Hisense's allow list for starting at boot
            HisenseAllow.maintain(c)
            // 3. the permissions and the home, over the app's own ADB link, only while it is connected,
            //    and only while the home switch or the watch is on (never against a person who switched both off)
            if (!Adb.connected) return
            if (!App.homeEnabled(c) && !listed) return
            val me = c.packageName
            for (op in OPS) {
                if (op == "ACCESS_RESTRICTED_SETTINGS" && Build.VERSION.SDK_INT < 33) continue
                runCatching { Adb.shell("appops set $me $op allow", 8_000) }
            }
            if (Build.MANUFACTURER.equals("TCL", ignoreCase = true)) {
                runCatching { Adb.shell("appops set $me AUTO_START allow", 8_000) }
                runCatching { Adb.shell("appops set $me APP_AUTO_START allow", 8_000) }
            }
            if (App.homeEnabled(c) && !HomeRole.held(c)) {
                Log.i(TAG, "Couch TV is not the home any more: setting it again")
                runCatching { Adb.shell("cmd package set-home-activity $me/.HomeAlias", 8_000) }
            }
        }
    }
}
