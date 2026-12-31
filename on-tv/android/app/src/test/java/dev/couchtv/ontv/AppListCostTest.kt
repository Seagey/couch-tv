package dev.couchtv.ontv

import android.app.Application
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.ResolveInfo
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadows.ShadowApplicationPackageManager

/**
 * What the home asks Android for its apps. The page asks for the list on every return to the home and waits for it, and for a
 * banner and an icon per app each time it loads, so none of these may grow with the number of apps in the saved order.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28, 34], application = Application::class, shadows = [AppListCostTest.CountingPackageManager::class])
class AppListCostTest {
    /** Counts the questions, each a call to another process on a TV, and the labels read. */
    @Implements(className = "android.app.ApplicationPackageManager", isInAndroidSdk = false)
    class CountingPackageManager : ShadowApplicationPackageManager() {
        @Implementation public override fun queryIntentActivities(intent: Intent, flags: Int): List<ResolveInfo> {
            queries++
            return super.queryIntentActivities(intent, flags)
        }
        companion object { var queries = 0 }
    }

    /** ResolveInfo.loadLabel ends in this CharSequence's toString, once per read. */
    private class Label(val name: String) : CharSequence by name {
        override fun toString(): String { reads++; return name }
        companion object { var reads = 0 }
    }

    private val app = RuntimeEnvironment.getApplication()
    private val home: HomeActivity by lazy { Robolectric.buildActivity(HomeActivity::class.java).get() }   // before onCreate: no page, no server

    private fun install(pkg: String, label: String, vararg categories: String) {
        val info = ResolveInfo().apply {
            nonLocalizedLabel = Label(label)
            activityInfo = ActivityInfo().apply {
                packageName = pkg; name = "$pkg.Main"; exported = true
                applicationInfo = ApplicationInfo().apply { packageName = pkg; flags = ApplicationInfo.FLAG_INSTALLED }
            }
        }
        for (c in categories) for (only in listOf(null, pkg))
            shadowOf(app.packageManager).addResolveInfoForIntent(Intent(Intent.ACTION_MAIN).addCategory(c).setPackage(only), info)
    }

    private fun order(pkgs: List<String>) {
        java.io.File(app.filesDir, "data/app-order.json").delete()   // Windows does not rename over a file, as Store does on a TV
        Store.writeJson("app-order.json", JSONObject().put("order", JSONArray(pkgs)).put("line", 5))
    }
    private fun picture(kind: String, pkg: String) =
        HomeActivity::class.java.getDeclaredMethod(kind, String::class.java).apply { isAccessible = true }.invoke(home, pkg)
    private fun listed() = JSONArray(home.Native().apps()).let { a -> (0 until a.length()).map { a.getJSONObject(it).getString("label") } }

    private val tv = (1..30).map { "com.example.tv$it" }

    @Before fun setUp() {
        Store.init(app); Tv.init(app)
        for (p in tv) install(p, "App " + p.takeLast(2), Intent.CATEGORY_LEANBACK_LAUNCHER, Intent.CATEGORY_LAUNCHER)
        install("com.amazon.venezia", "Appstore", Intent.CATEGORY_LAUNCHER)      // Fire TV: only LAUNCHER, always shown
        install("com.example.phoneonly", "zebra", Intent.CATEGORY_LAUNCHER)       // only LAUNCHER, shown once it is in the order
        CountingPackageManager.queries = 0; Label.reads = 0
    }

    @Test fun theListDoesNotAskPerAppInTheSavedOrder() {
        order(tv + "com.example.phoneonly")
        val names = listed()
        assertEquals(2, CountingPackageManager.queries)
        assertEquals(32, names.size)
        assertEquals("each label is read once", 32, Label.reads)
    }

    @Test fun onePictureAsksForOneApp() {
        order(tv)
        assertNotNull(picture("bannerImage", tv[0]))
        assertEquals(2, CountingPackageManager.queries)
        picture("iconImage", tv[0])   // null here: the stand-in app has no icon to draw
        assertEquals(4, CountingPackageManager.queries)
        assertEquals("a picture needs no label", 0, Label.reads)
    }

    /** The same apps as before, in the same places: launcher-only ones when they are Fire TV's own or in the order. */
    @Test fun theSameAppsShowSortedByName() {
        order(tv)
        assertEquals(listOf("App 10", "App 11"), listed().take(2))
        assertEquals("Appstore", listed().last())
        assertNull("not in the order: no tile, no banner", picture("bannerImage", "com.example.phoneonly"))
        order(tv + "com.example.phoneonly")
        assertEquals("zebra", listed().last())
        assertNotNull(picture("bannerImage", "com.example.phoneonly"))
        assertNotNull(picture("bannerImage", "com.amazon.venezia"))
    }

    private fun otherApps(on: Boolean) = app.getSharedPreferences("page", android.content.Context.MODE_PRIVATE).edit()
        .putString("tvhome.settings", if (on) "{\"s\":{\"other_apps\":true},\"pending\":true}" else "{\"s\":{}}").commit()
    private fun others() = JSONArray(home.Native().apps()).let { a -> (0 until a.length()).map { a.getJSONObject(it) }.filter { it.optBoolean("other") }.map { it.getString("package") } }

    /** Home settings, Apps, Show apps not made for TV: off by default, and off again gives the same list back. */
    @Test fun appsNotMadeForTvShowOnlyWhenAsked() {
        order(tv)
        val before = listed()
        assertTrue("zebra" !in before)
        otherApps(true)
        assertEquals(before + "zebra", listed())
        assertEquals("only the app with no TV entry is marked, never the Appstore", listOf("com.example.phoneonly"), others())
        assertNotNull(picture("bannerImage", "com.example.phoneonly"))
        otherApps(false)
        assertEquals(before, listed())
        assertEquals(emptyList<String>(), others())
    }

    /** A screen private to its app, or behind a permission we do not hold, would not open: no tile. */
    @Test fun appsWeCannotOpenAreNotListed() {
        val ai = android.content.pm.ActivityInfo().apply { packageName = "com.example.x"; name = "X"; exported = true }
        assertTrue(OtherApps.opens(app, ai))
        assertTrue(!OtherApps.opens(app, android.content.pm.ActivityInfo(ai).apply { exported = false }))
        assertTrue(!OtherApps.opens(app, android.content.pm.ActivityInfo(ai).apply { permission = "com.example.NOT_OURS" }))
        assertTrue(!OtherApps.on(null)); assertTrue(!OtherApps.on("junk other_apps")); assertTrue(!OtherApps.on("{\"s\":{\"other_apps\":\"yes\"}}"))
    }

    @Test fun theHomeNeverListsItself() {
        install(app.packageName, "Couch TV", Intent.CATEGORY_LEANBACK_LAUNCHER)
        order(tv)
        assertEquals(31, listed().size)
        assertNull(picture("bannerImage", app.packageName))
    }
}
