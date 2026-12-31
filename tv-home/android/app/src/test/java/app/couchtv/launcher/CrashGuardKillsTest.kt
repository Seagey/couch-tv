package app.couchtv.launcher

import android.app.ActivityManager
import android.app.Application
import android.app.ApplicationExitInfo
import android.content.Context
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowActivityManager.ApplicationExitInfoBuilder

/** CrashGuard: two starts that died unsettled stand couch-tv aside, unless Android itself ended those processes. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class CrashGuardKillsTest {
    private lateinit var c: Context
    private val now = System.currentTimeMillis()

    @Before fun setUp() { c = RuntimeEnvironment.getApplication() }

    /** Unsettled starts, as CrashGuard.started() writes them: wall-clock times, oldest first. */
    private fun starts(vararg agoMs: Long) {
        c.getSharedPreferences("crash_guard", Context.MODE_PRIVATE).edit()
            .putString("starts", agoMs.map { now - it }.joinToString(",")).commit()
    }

    /** One end of a process, as Android records it. */
    private fun ended(agoMs: Long, reason: Int, process: String = c.packageName) {
        shadowOf(c.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
            ApplicationExitInfoBuilder.newBuilder().setProcessName(process).setReason(reason).setTimestamp(now - agoMs).build())
    }

    @Test fun twoUnsettledStartsStandAside() {
        starts(60_000, 30_000)
        assertTrue(CrashGuard.standingAside(c))
    }

    @Test fun startsTheMemoryKillerEndedDoNotCount() {
        starts(60_000, 30_000)
        ended(50_000, ApplicationExitInfo.REASON_LOW_MEMORY)
        ended(20_000, ApplicationExitInfo.REASON_LOW_MEMORY)
        assertFalse(CrashGuard.standingAside(c))
    }

    @Test fun aForceStopAndASystemKillDoNotCount() {
        starts(60_000, 30_000)
        ended(50_000, ApplicationExitInfo.REASON_USER_REQUESTED)
        ended(20_000, ApplicationExitInfo.REASON_OTHER)
        assertFalse(CrashGuard.standingAside(c))
    }

    @Test fun crashesSignalsAndUnknownEndsStillCount() {
        for (pair in listOf(ApplicationExitInfo.REASON_CRASH to ApplicationExitInfo.REASON_CRASH_NATIVE,
                ApplicationExitInfo.REASON_SIGNALED to ApplicationExitInfo.REASON_UNKNOWN)) {
            setUp(); c.getSharedPreferences("crash_guard", Context.MODE_PRIVATE).edit().clear().commit()
            starts(60_000, 30_000)
            ended(50_000, pair.first)
            ended(20_000, pair.second)
            assertTrue("$pair", CrashGuard.standingAside(c))
        }
    }

    @Test fun aKillStrikesOffOnlyItsOwnProcessesStarts() {
        // crashed, killed for memory, crashed: the two crashes still stand couch-tv aside
        starts(90_000, 60_000, 30_000)
        ended(80_000, ApplicationExitInfo.REASON_CRASH)
        ended(50_000, ApplicationExitInfo.REASON_LOW_MEMORY)
        ended(20_000, ApplicationExitInfo.REASON_CRASH)
        assertTrue(CrashGuard.standingAside(c))
    }

    @Test fun anotherProcessOfTheAppIsNotTheHome() {
        starts(60_000, 30_000)
        ended(50_000, ApplicationExitInfo.REASON_LOW_MEMORY, process = c.packageName + ":other")
        ended(20_000, ApplicationExitInfo.REASON_LOW_MEMORY, process = c.packageName + ":other")
        assertTrue(CrashGuard.standingAside(c))
    }

    @Test fun eachEndIsReadOnce() {
        starts(60_000, 30_000)
        ended(50_000, ApplicationExitInfo.REASON_LOW_MEMORY)
        ended(20_000, ApplicationExitInfo.REASON_LOW_MEMORY)
        assertFalse(CrashGuard.standingAside(c))
        // two new starts after those ends died unsettled too, with no end recorded yet: they count
        starts(15_000, 5_000)
        assertTrue(CrashGuard.standingAside(c))
    }
}

/** Below Android 11 there is no record of why a process ended: every unsettled start counts, as before. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28], application = Application::class)
class CrashGuardKillsOldAndroidTest {
    @Test fun twoUnsettledStartsStandAside() {
        val c: Context = RuntimeEnvironment.getApplication()
        val now = System.currentTimeMillis()
        c.getSharedPreferences("crash_guard", Context.MODE_PRIVATE).edit()
            .putString("starts", "${now - 60_000},${now - 30_000}").commit()
        assertTrue(CrashGuard.standingAside(c))
    }
}
