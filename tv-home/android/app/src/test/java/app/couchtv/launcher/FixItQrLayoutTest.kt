package app.couchtv.launcher

import android.app.Application
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** The Get Couch TV Setup code on the Fix it card is a whole square 84 dp at a 1080p TV (960 x 540 dp), as on the on-TV app's card. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class)
class FixItQrLayoutTest {
    private fun find(v: View, tag: String): View? {
        if (tag == v.tag) return v
        if (v is ViewGroup) for (i in 0 until v.childCount) find(v.getChildAt(i), tag)?.let { return it }
        return null
    }
    private fun firstImage(v: View): ImageView? {
        if (v is ImageView) return v
        if (v is ViewGroup) for (i in 0 until v.childCount) firstImage(v.getChildAt(i))?.let { return it }
        return null
    }

    @Test @Config(qualifiers = "w960dp-h540dp-land-xhdpi")
    fun theCodeIsSquare84dpAndWholeAt1080p() {
        val a = Robolectric.buildActivity(FixItActivity::class.java).create().start().resume().visible().get()
        val root = a.window.decorView
        root.measure(View.MeasureSpec.makeMeasureSpec(1920, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY))
        root.layout(0, 0, 1920, 1080)
        val side = find(root, "get-setup")
        assertNotNull("the Get Couch TV Setup code is on the Fix it card", side)
        val img = firstImage(side!!)!!
        val want = (84 * a.resources.displayMetrics.density).toInt()
        assertEquals(img.width, img.height)
        assertEquals(want, img.width)
        var x = 0; var y = 0; var p: View? = img
        while (p != null && p !== root) { x += p.left; y += p.top; p = p.parent as? View }
        assertTrue("whole on the screen ($x, $y)", x >= 0 && y >= 0 && x + img.width <= 1920 && y + img.height <= 1080)
    }
}
