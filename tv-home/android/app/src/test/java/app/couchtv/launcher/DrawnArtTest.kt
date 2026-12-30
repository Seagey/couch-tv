package app.couchtv.launcher

import java.io.File
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The home's own drawn app pictures on disk: one per app, written whole, and removed apps' pictures deleted. */
class DrawnArtTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun put(name: String, text: String = "x"): File = File(tmp.root, name).apply { writeText(text) }
    private fun names(): Set<String> = tmp.root.list()!!.toSet()

    @Test fun aMissingFileIsNotAPicture() {
        assertNull(DrawnArt.read(File(tmp.root, "com.netflix.ninja-100-v4.jpg")))
    }

    @Test fun anEmptyFileIsNotAPicture() {
        assertNull(DrawnArt.read(put("com.netflix.ninja-100-v4.jpg", "")))
    }

    @Test fun aWrittenPictureReadsBack() {
        val f = File(tmp.root, "com.netflix.ninja-200-v4.jpg")
        DrawnArt.write(f, "com.netflix.ninja", byteArrayOf(1, 2, 3))
        assertArrayEquals(byteArrayOf(1, 2, 3), DrawnArt.read(f))
        assertEquals(setOf("com.netflix.ninja-200-v4.jpg"), names())   // no .tmp left behind
    }

    @Test fun writingDeletesTheAppsOlderPicturesOnly() {
        put("com.netflix.ninja-100-v4.jpg")        // before the update
        put("com.netflix.ninja-100-v3.jpg")        // an older format
        put("com.netflix.ninja.beta-100-v4.jpg")   // another app whose name starts the same way
        put("com.stremio.one-100-v4.jpg")
        DrawnArt.write(File(tmp.root, "com.netflix.ninja-200-v4.jpg"), "com.netflix.ninja", byteArrayOf(1))
        assertEquals(setOf("com.netflix.ninja-200-v4.jpg", "com.netflix.ninja.beta-100-v4.jpg", "com.stremio.one-100-v4.jpg"), names())
    }

    @Test fun sweepKeepsOnlyTheInstalledVersionsOfListedApps() {
        put("com.netflix.ninja-100-v4.jpg")       // before the update
        put("com.netflix.ninja-200-v4.jpg")       // the installed version
        put("com.netflix.ninja-200-v3.jpg")       // an older format
        put("com.stremio.one-100-v4.jpg")         // a removed app
        put("com.stremio.one-100-v4.jpg.tmp")     // a write that was cut short
        DrawnArt.sweep(tmp.root, setOf("com.netflix.ninja-200-v4.jpg"))
        assertEquals(setOf("com.netflix.ninja-200-v4.jpg"), names())
    }

    @Test fun sweepWithAnEmptyListDeletesNothing() {
        put("com.netflix.ninja-100-v4.jpg")
        DrawnArt.sweep(tmp.root, emptySet())
        assertEquals(setOf("com.netflix.ninja-100-v4.jpg"), names())
    }
}
