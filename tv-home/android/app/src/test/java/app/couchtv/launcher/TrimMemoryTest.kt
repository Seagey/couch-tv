package app.couchtv.launcher

import android.app.Application
import android.content.ComponentCallbacks2.TRIM_MEMORY_BACKGROUND
import android.content.ComponentCallbacks2.TRIM_MEMORY_COMPLETE
import android.content.ComponentCallbacks2.TRIM_MEMORY_MODERATE
import android.content.ComponentCallbacks2.TRIM_MEMORY_RUNNING_CRITICAL
import android.content.ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW
import android.content.ComponentCallbacks2.TRIM_MEMORY_RUNNING_MODERATE
import android.content.ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN
import android.webkit.WebView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** What the home lets go of behind an app (#306), and that it never costs a new read of every app on the way back. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28, 34], application = Application::class)
class TrimMemoryTest {
    /** The activity before onCreate: only its fields are needed here, no page and no servers. */
    private val home: MainActivity = Robolectric.buildActivity(MainActivity::class.java).get()
    private val list = emptyList<Any>()
    private val web = WebView(home)

    private fun field(name: String) = MainActivity::class.java.getDeclaredField(name).apply { isAccessible = true }
    @Suppress("UNCHECKED_CAST") private fun pictures(name: String) = field(name).get(home) as MutableMap<String, ByteArray>
    private fun kept() = pictures("banners").size + pictures("icons").size

    private fun fill(inFront: Boolean) {
        field("appCache").set(home, list)
        field("web").set(home, web)
        field("resumed").set(home, inFront)
        pictures("banners")["com.example.app"] = ByteArray(8)
        pictures("icons")["com.example.app"] = ByteArray(8)
    }

    /** Every app opened sends UI_HIDDEN: nothing is let go, so the way back finds the app list ready (onResume reads it again when it is gone). */
    @Test fun openingAnAppKeepsTheAppList() {
        for (level in listOf(TRIM_MEMORY_UI_HIDDEN, TRIM_MEMORY_RUNNING_MODERATE)) {
            fill(inFront = false)
            home.onTrimMemory(level)
            assertSame("app list after level $level", list, field("appCache").get(home))
            assertEquals("pictures after level $level", 2, kept())
            assertEquals("web cache after level $level", false, shadowOf(web).wasClearCacheCalled())
        }
    }

    /** Short of memory behind an app: the pictures go (they are on disk), the small app list still stays. */
    @Test fun shortOfMemoryBehindAnAppLetsThePicturesGo() {
        for (level in listOf(TRIM_MEMORY_RUNNING_LOW, TRIM_MEMORY_RUNNING_CRITICAL, TRIM_MEMORY_BACKGROUND, TRIM_MEMORY_MODERATE, TRIM_MEMORY_COMPLETE)) {
            fill(inFront = false)
            home.onTrimMemory(level)
            assertEquals("pictures after level $level", 0, kept())
            assertSame("app list after level $level", list, field("appCache").get(home))
        }
        assertEquals(true, shadowOf(web).wasClearCacheCalled())
    }

    /** The list stays now, so an app picked by hand must not wait for the next restart. A new order of the same apps reads nothing. */
    @Test fun pickingAnAppReadsTheListAgain() {
        val io = field("io").get(home) as java.util.concurrent.ExecutorService
        val saved = MainActivity::class.java.getDeclaredMethod("choicesSaved").apply { isAccessible = true }
        /** Saves an app order. True when the list was read again: the marker put in its place is gone. */
        fun readsAgain(vararg pkgs: String): Boolean {
            val marker = ArrayList<Any>()
            field("appCache").set(home, marker)
            home.getSharedPreferences("page", 0).edit().putString("tvhome.order.tv", org.json.JSONObject().put("packages", org.json.JSONArray(pkgs)).toString()).commit()
            saved.invoke(home)
            io.submit {}.get()
            return field("appCache").get(home) !== marker
        }
        assertEquals("a new choice", true, readsAgain("com.example.a", "com.example.b"))
        assertEquals("the same choices in a new order", false, readsAgain("com.example.b", "com.example.a"))
        assertEquals("another choice", true, readsAgain("com.example.b", "com.example.a", "com.example.c"))
    }

    /** In front, the page is using them. */
    @Test fun nothingGoesWhileTheHomeIsInFront() {
        fill(inFront = true)
        home.onTrimMemory(TRIM_MEMORY_RUNNING_CRITICAL)
        assertEquals(2, kept())
        assertEquals(false, shadowOf(web).wasClearCacheCalled())
    }
}
