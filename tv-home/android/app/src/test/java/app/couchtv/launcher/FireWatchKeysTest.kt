package app.couchtv.launcher

import android.app.Application
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowBuild

/**
 * The Home button watch's keys on a Sony BRAVIA (Raihan, 16 Dec 2026): a held volume key is never taken, Home still is,
 * and key filtering is asked for only while couch-tv or the TV's own home is in front (see FireWatch.keyFilterWanted).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class FireWatchKeysTest {
    private fun watch(maker: String): FireWatch {
        ShadowBuild.setManufacturer(maker)
        ShadowBuild.setModel("BRAVIA_CT1_BR23_M_A")
        return Robolectric.setupService(FireWatch::class.java)
    }

    private fun key(code: Int, action: Int, repeat: Int) = KeyEvent(1_000L, 1_000L + repeat * 50L, action, code, repeat)

    private fun window(pkg: String, cls: String) = AccessibilityEvent(AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED).apply {
        packageName = pkg; className = cls
    }

    /** A held volume key on Sony: the first press, ten repeats (repeatCount 1 to 10) and the release all go on to Android. */
    @Test fun heldVolumeIsNeverConsumedOnSony() {
        val w = watch("Sony")
        for (code in listOf(KeyEvent.KEYCODE_VOLUME_UP, KeyEvent.KEYCODE_VOLUME_DOWN, KeyEvent.KEYCODE_VOLUME_MUTE)) {
            assertFalse("first press of $code", w.onKeyEvent(key(code, KeyEvent.ACTION_DOWN, 0)))
            for (r in 1..10) assertFalse("repeat $r of $code", w.onKeyEvent(key(code, KeyEvent.ACTION_DOWN, r)))
            assertFalse("release of $code", w.onKeyEvent(key(code, KeyEvent.ACTION_UP, 0)))
        }
        assertEquals("a volume key starts nothing", null, shadowOf(w).nextStartedActivity)
    }

    /** Home on Sony is still caught: the press and the release are taken, and the release brings couch-tv back. */
    @Test fun homeIsStillCaughtOnSony() {
        val w = watch("Sony")
        assertTrue("Home press taken", w.onKeyEvent(key(KeyEvent.KEYCODE_HOME, KeyEvent.ACTION_DOWN, 0)))
        assertTrue("Home release taken", w.onKeyEvent(key(KeyEvent.KEYCODE_HOME, KeyEvent.ACTION_UP, 0)))
        val started = shadowOf(w).nextStartedActivity
        assertEquals("couch-tv is brought back", MainActivity::class.java.name, started?.component?.className)
    }

    /** The volume keys are passed on whatever the TV, and a TV outside the Home key list never takes Home either. */
    @Test fun otherTvsLeaveVolumeAndHomeAlone() {
        val w = watch("Google")
        assertFalse(w.onKeyEvent(key(KeyEvent.KEYCODE_VOLUME_UP, KeyEvent.ACTION_DOWN, 3)))
        assertFalse(w.onKeyEvent(key(KeyEvent.KEYCODE_HOME, KeyEvent.ACTION_UP, 0)))
    }

    /** On Sony the filter follows the window in front: off in Netflix, on at the Google TV home and in couch-tv. */
    @Test fun sonyAsksForKeyFilteringOnlyAtHome() {
        val w = watch("Sony")
        w.onAccessibilityEvent(window("com.netflix.ninja", "com.netflix.ninja.MainActivity"))
        assertFalse("off in an app", w.keyFilterAsked)
        w.onAccessibilityEvent(window(FireWatch.GOOGLE_TV_HOME, "${FireWatch.GOOGLE_TV_HOME}.home.HomeActivity"))
        assertTrue("on at the TV's own home", w.keyFilterAsked)
        w.onAccessibilityEvent(window("com.google.android.youtube.tv", "com.google.android.apps.youtube.tv.activity.ShellActivity"))
        assertFalse("off again in YouTube", w.keyFilterAsked)
        w.onAccessibilityEvent(window(w.packageName, MainActivity::class.java.name))
        assertTrue("on in couch-tv", w.keyFilterAsked)
        // The Google TV side panel lives in the home's package but is not the home: off, as in any app.
        w.onAccessibilityEvent(window(FireWatch.GOOGLE_TV_HOME, "${FireWatch.GOOGLE_TV_HOME}.dashboard.DashboardHandler"))
        assertFalse("off on the side panel", w.keyFilterAsked)
    }

    /** Every other TV that catches Home (Xiaomi here) is untouched by window changes: its filter is never switched off. */
    @Test fun xiaomiFilterIsNotSwitchedByWindows() {
        val w = watch("Xiaomi")
        w.onAccessibilityEvent(window(FireWatch.GOOGLE_TV_HOME, "${FireWatch.GOOGLE_TV_HOME}.home.HomeActivity"))
        w.onAccessibilityEvent(window("com.netflix.ninja", "com.netflix.ninja.MainActivity"))
        assertFalse("window changes never call for a change on Xiaomi", w.keyFilterAsked)
        assertTrue("and Xiaomi still takes Home", w.onKeyEvent(key(KeyEvent.KEYCODE_HOME, KeyEvent.ACTION_DOWN, 0)))
    }
}
