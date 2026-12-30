package app.couchtv.launcher

/**
 * Pure-Kotlin helper that evaluates measured frame durations (in ms) and decides
 * whether to recommend a lower render height (720p) or Lighter home when the TV
 * consistently drops below ~40 fps.
 */
object FrameRateAdvisor {
    /** Median frame time threshold (~36 fps) where compositing lag is noticeable. */
    const val SLOW_MEDIAN_MS = 28.0
    /** Mean frame time threshold (~40 fps). */
    const val SLOW_MEAN_MS = 25.0
    /** Below this refresh rate the frame times above say nothing about the TV's speed. */
    const val MIN_REFRESH_HZ = 45f
    /** Minimum number of sampled frames before recommending a fallback. */
    const val MIN_SAMPLES = 30
    /** Wait before sampling so the initial busy frames after resume don't trigger a false warning. */
    const val SETTLE_DELAY_MS = 3000L
    /** Display height above which 720p rendering is a meaningful fallback. */
    const val HD_1080_HEIGHT = 1080
    const val FALLBACK_HEIGHT = 720

    data class Recommendation(
        val slow: Boolean,
        val medianMs: Double,
        val meanMs: Double,
        val suggestedRenderHeight: Int?,
        val suggestLighterHome: Boolean,
    )

    fun evaluate(frameDurationsMs: List<Double>, displayHeight: Int, currentRenderHeight: Int): Recommendation {
        val valid = frameDurationsMs.filter { it.isFinite() && it > 0.0 }
        if (valid.size < MIN_SAMPLES) {
            return Recommendation(false, 0.0, 0.0, null, false)
        }
        val sorted = valid.sorted()
        val mid = sorted.size / 2
        val median = if (sorted.size % 2 == 0) (sorted[mid - 1] + sorted[mid]) / 2.0 else sorted[mid]
        val mean = valid.sum() / valid.size
        val slow = median >= SLOW_MEDIAN_MS || mean >= SLOW_MEAN_MS
        if (!slow) {
            return Recommendation(false, median, mean, null, false)
        }
        val canLower = currentRenderHeight <= 0 && displayHeight >= HD_1080_HEIGHT
        return Recommendation(
            slow = true,
            medianMs = median,
            meanMs = mean,
            suggestedRenderHeight = if (canLower) FALLBACK_HEIGHT else null,
            suggestLighterHome = true,
        )
    }
}
