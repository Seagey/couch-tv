package app.couchtv.launcher

import org.junit.Assert.*
import org.junit.Test

/** FrameRateAdvisor: recommends 720p / Lighter home when frame times stay slow. */
class FrameRateAdvisorTest {
    @Test fun tooFewSamplesDoesNotRecommend() {
        val rec = FrameRateAdvisor.evaluate(List(FrameRateAdvisor.MIN_SAMPLES - 1) { 40.0 }, 1080, 0)
        assertFalse(rec.slow)
        assertNull(rec.suggestedRenderHeight)
        assertFalse(rec.suggestLighterHome)
        assertEquals("", rec.message)
    }

    @Test fun fastFramesDoNotRecommend() {
        val rec = FrameRateAdvisor.evaluate(List(FrameRateAdvisor.MIN_SAMPLES) { 16.6 }, 1080, 0)
        assertFalse(rec.slow)
        assertNull(rec.suggestedRenderHeight)
        assertFalse(rec.suggestLighterHome)
    }

    @Test fun slowFramesOn1080pSuggest720pAndLighterHome() {
        val rec = FrameRateAdvisor.evaluate(List(FrameRateAdvisor.MIN_SAMPLES) { 33.3 }, 1080, 0)
        assertTrue(rec.slow)
        assertEquals(FrameRateAdvisor.FALLBACK_HEIGHT, rec.suggestedRenderHeight)
        assertTrue(rec.suggestLighterHome)
        assertTrue(rec.message.contains("render_height"))
    }

    @Test fun slowFramesAlreadyAt720pSuggestOnlyLighterHome() {
        val rec = FrameRateAdvisor.evaluate(List(FrameRateAdvisor.MIN_SAMPLES) { 33.3 }, 1080, 720)
        assertTrue(rec.slow)
        assertNull(rec.suggestedRenderHeight)
        assertTrue(rec.suggestLighterHome)
        assertFalse(rec.message.contains("render_height"))
    }
}
