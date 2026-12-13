package dev.couchtv.ontv

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.ContextThemeWrapper
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * The Get Couch TV Setup code (mockup 6) on Step 1 and the Fix it card: always a whole square of GET_SETUP_CODE_DP, at a 1080p TV and a 720p TV
 * (both 960 x 540 dp), whatever the row beside it holds. It was squeezed to 70 dp on the Google TV emulator, and then a phone could not read it.
 * With -PsetupShots=<folder> the screens are also saved as PNGs, so the code can be decoded.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class)
class SetupQrLayoutTest {
    private val out = System.getProperty("setupShots").orEmpty()
    private fun ctx() = ContextThemeWrapper(RuntimeEnvironment.getApplication(), android.R.style.Theme_DeviceDefault_NoActionBar)
    private fun means(watchBuild: Boolean = false) = WakeRules.Means(false, false, watchBuild, false, 34, false, true, true, true)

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

    private fun layout(root: View, w: Int, h: Int) {
        root.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
        root.layout(0, 0, w, h)
    }

    private fun save(name: String, root: View, w: Int, h: Int) {
        if (out.isEmpty()) return
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        root.draw(Canvas(bmp))
        File(out).mkdirs()
        File(out, "$name.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** The code view is square, exactly 84 dp, and wholly inside the screen. */
    private fun assertCode(name: String, root: View, w: Int, h: Int) {
        val side = find(root, SetupScreens.GET_SETUP_TAG)
        assertNotNull("$name: the Get Couch TV Setup code is on the screen", side)
        val img = firstImage(side!!)!!
        val want = SetupLook(ctx()).px(SetupScreens.GET_SETUP_CODE_DP)
        assertEquals("$name: the code is square", img.width, img.height)
        assertEquals("$name: the code keeps its full 84 dp", want, img.width)
        var x = 0; var y = 0; var p: View? = img
        while (p != null && p !== root) { x += p.left; y += p.top; p = p.parent as? View }
        assertTrue("$name: the code is whole on the screen ($x, $y)", x >= 0 && y >= 0 && x + img.width <= w && y + img.height <= h)
        // the code and its words sit inside the card, never hanging out of its right edge (the row is the card's child)
        val row = side.parent as View; val card = row.parent as View
        assertTrue("$name: the words are inside the card (${row.left + side.right} of ${card.width})", row.left + side.right <= card.width)
    }

    private fun step1(variant: String, step: SetupSteps.HomeStep, second: String?, kind: SetupLook.Kind, w: Int, h: Int, suffix: String) {
        val look = SetupLook(ctx()); val screens = SetupScreens(look)
        val extra = LinearLayout(look.c).apply { orientation = LinearLayout.VERTICAL }
        extra.addView(look.line(WakeRules.switchOnLine(means(), true), 20f), LinearLayout.LayoutParams(-1, -2).apply { topMargin = look.px(14) })
        val s = screens.step(1, SetupWords.HOME_TITLE, SetupWords.homeStepLine(step), SetupWords.homeStepButton(step), {}, second = second, secondKind = kind,
            extra = extra, side = screens.getSetupSide(), settings = {})
        layout(s.root, w, h)
        assertCode("$variant$suffix", s.root, w, h)
        save("step1-qr-$variant$suffix", s.root, w, h)
    }

    private fun all(w: Int, h: Int, suffix: String) {
        step1("ask", SetupSteps.HomeStep.ASK, SetupWords.SKIP, SetupLook.Kind.GHOST, w, h, suffix)
        step1("key", SetupSteps.HomeStep.KEY, SetupWords.homeStepSecond(SetupSteps.HomeStep.KEY), SetupLook.Kind.GHOST, w, h, suffix)
        step1("explain", SetupSteps.HomeStep.EXPLAIN, SetupWords.MORE_HELP, SetupLook.Kind.LINK, w, h, suffix)
        step1("switch", SetupSteps.HomeStep.SWITCH, null, SetupLook.Kind.GHOST, w, h, suffix)
    }

    @Test @Config(qualifiers = "w960dp-h540dp-land-xhdpi")
    fun step1CodeIsSquare84dpAt1080p() = all(1920, 1080, "-1080")

    @Test @Config(qualifiers = "w960dp-h540dp-land-tvdpi")
    fun step1CodeIsSquare84dpAt720p() = all(1280, 720, "-720")

    /** The Play build's step 1 has the Home button watch line and the code: everything keeps its height inside the card (10 Dec 2026, the buttons were squashed flat). */
    private fun playStep1(step: SetupSteps.HomeStep, w: Int, h: Int, suffix: String, consent: Boolean = false) {
        val look = SetupLook(ctx()); val screens = SetupScreens(look)
        val m = WakeRules.Means(false, false, true, false, 34, play = true)
        val lines = listOfNotNull(WakeRules.switchOnLine(m, true), if (consent) null else WakeRules.watchStepLine(m))
        assertEquals(if (consent) 1 else 2, lines.size)
        val second = SetupWords.homeStepSecond(step)
        val s = screens.step(1, SetupWords.HOME_TITLE, if (consent) PlayRules.STEP_LINE else SetupWords.homeStepLine(step), SetupWords.homeStepButton(step), {}, second = second,
            secondKind = if (step == SetupSteps.HomeStep.EXPLAIN) SetupLook.Kind.LINK else SetupLook.Kind.GHOST,
            extra = screens.wakeLines(lines, true), side = screens.getSetupSide(), settings = {}, full = true)
        layout(s.root, w, h)
        val name = "play-${if (consent) "consent" else step.name.lowercase()}$suffix"
        save("step1-qr-$name", s.root, w, h)
        assertCode(name, s.root, w, h)
        val row = s.primary.parent as ViewGroup; val card = row.parent as View
        assertTrue("$name: the buttons and the code end inside the card (${row.bottom} of ${card.height - card.paddingBottom})", row.bottom <= card.height - card.paddingBottom)
        for (i in 0 until row.childCount) {
            val c = row.getChildAt(i)
            assertTrue("$name: child $i is inside the row (${c.top} to ${c.bottom} of ${row.height})", c.top >= 0 && c.bottom <= row.height)
        }
        assertTrue("$name: the button keeps its height (${s.primary.height})", s.primary.height >= s.primary.layout.height + s.primary.paddingTop + s.primary.paddingBottom)
    }
    private fun playAll(w: Int, h: Int, suffix: String) = listOf(SetupSteps.HomeStep.ASK, SetupSteps.HomeStep.KEY, SetupSteps.HomeStep.EXPLAIN, SetupSteps.HomeStep.SWITCH).forEach { playStep1(it, w, h, suffix) }
        .also { playStep1(SetupSteps.HomeStep.KEY, w, h, suffix, consent = true) }

    @Test @Config(qualifiers = "w960dp-h540dp-land-xhdpi")
    fun playStep1FitsTheCardAt1080p() = playAll(1920, 1080, "-1080")

    @Test @Config(qualifiers = "w960dp-h540dp-land-tvdpi")
    fun playStep1FitsTheCardAt720p() = playAll(1280, 720, "-720")

    @Test @Config(qualifiers = "w960dp-h540dp-land-xhdpi")
    fun theCodeKeepsItsSizeEvenInARowWithNoRoomForWords() {
        val look = SetupLook(ctx()); val screens = SetupScreens(look)
        val side = screens.getSetupSide()!!
        val row = LinearLayout(look.c).apply { orientation = LinearLayout.HORIZONTAL }
        row.addView(View(look.c), LinearLayout.LayoutParams(look.px(400), 10))
        row.addView(side)
        row.measure(View.MeasureSpec.makeMeasureSpec(look.px(520), View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED))
        row.layout(0, 0, row.measuredWidth, row.measuredHeight)
        val img = firstImage(side)!!
        assertEquals(look.px(84), img.width); assertEquals(look.px(84), img.height)
        // 120 dp left is the box (104) and not enough for the words beside it: the line drops under the code, which keeps its size
        assertTrue(side.measuredWidth <= look.px(520) - look.px(400))
        assertTrue(side.measuredHeight > img.height)
    }

    @Test @Config(qualifiers = "w960dp-h540dp-land-xhdpi")
    fun fixItCardShowsTheCodeWholeWhenNoComputerIsLookingAfterTheTv() {
        Store.init(RuntimeEnvironment.getApplication()); Tv.init(RuntimeEnvironment.getApplication())   // what App.onCreate does first
        val a = Robolectric.buildActivity(FixItActivity::class.java).create().start().resume().visible().get()
        val root = a.window.decorView
        layout(root, 1920, 1080)
        assertCode("fixit", root, 1920, 1080)
        save("fixit-qr-1080", root, 1920, 1080)
    }
}
