package dev.couchtv.ontv

import org.junit.Assert.*
import org.junit.Test

/** SelfRepair: brand-specific Watch Health tips shown to the user. */
class SelfRepairHealthTest {
    @Test fun brandTipMatchesKnownMakers() {
        assertTrue(SelfRepair.brandTip("TCL").contains("AUTO_START"))
        assertTrue(SelfRepair.brandTip("tcl").contains("AUTO_START"))
        assertTrue(SelfRepair.brandTip("Hisense").contains("hisensehook"))
        assertTrue(SelfRepair.brandTip("Amazon").contains("Fire TV"))
    }

    @Test fun brandTipEmptyForUnknownOrNullMaker() {
        assertEquals("", SelfRepair.brandTip("Sony"))
        assertEquals("", SelfRepair.brandTip(null))
    }
}
