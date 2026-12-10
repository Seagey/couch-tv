package dev.couchtv.ontv

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RestrictedSettingsTest {
    @Test fun allowMeansNotDenied() {
        assertFalse(SelfRepair.restrictedSettingsDenied("ACCESS_RESTRICTED_SETTINGS: allow"))
    }
    @Test fun denyMeansDenied() {
        assertTrue(SelfRepair.restrictedSettingsDenied("ACCESS_RESTRICTED_SETTINGS: deny"))
    }
    @Test fun nothingMeansDenied() {
        assertTrue(SelfRepair.restrictedSettingsDenied(null))
        assertTrue(SelfRepair.restrictedSettingsDenied(""))
    }
    @Test fun caseInsensitive() {
        assertFalse(SelfRepair.restrictedSettingsDenied("access_restricted_settings: ALLOW"))
        assertTrue(SelfRepair.restrictedSettingsDenied("ACCESS_RESTRICTED_SETTINGS: DENY"))
    }
}