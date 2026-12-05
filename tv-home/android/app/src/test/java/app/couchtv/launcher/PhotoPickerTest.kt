package app.couchtv.launcher

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PhotoPickerTest {
    @Test fun placeholdersAreNotPickers() {
        assertTrue(isPlaceholderPicker("com.android.tv.frameworkpackagestubs"))
        assertTrue(isPlaceholderPicker("com.google.android.tv.frameworkpackagestubs"))
    }

    @Test fun realPickersStay() {
        assertFalse(isPlaceholderPicker("com.android.providers.media.module"))
        assertFalse(isPlaceholderPicker("com.android.documentsui"))
    }
}
