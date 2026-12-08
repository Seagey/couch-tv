package dev.couchtv.ontv

/**
 * Quit app and Restart app from the home's hold-OK menu (issue #308): which apps may be force stopped.
 *
 * The same rules as the computer bridge (bridge/agentic.py h_quit_app: NEVER_UNINSTALL plus the home
 * packages plus app.couchtv.launcher). Keep the two in step. Pure, so it is unit tested.
 */
object AppStopRules {
    enum class Verdict { OK, INVALID, PROTECTED }

    /** The TV's own home screens, the store, Couch TV itself and its launcher. These always stay. */
    val PROTECTED = setOf(
        "com.android.vending",
        "dev.couchtv.ontv",
        "app.couchtv.launcher",
        "com.google.android.apps.tv.launcherx",
        "com.google.android.tvlauncher",
        "com.google.android.leanbacklauncher",
        // not in the bridge's list, added here because the on-TV app counts it as a home screen too (Apps.HOME_PACKAGES)
        "com.android.tv.launcher",
        // the TV's own system screens and setup wizard: stopping them can leave the TV with no picture or no setup
        "com.android.systemui",
        "com.google.android.tungsten.setupwraith",
        "com.amazon.tv.launcher",
    )

    // letters, digits, underscores and dots only (the bridge's PACKAGE_RE); never anything a shell would read
    private val NAME = Regex("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z0-9_]+)+")

    fun validName(pkg: String?): Boolean = pkg != null && pkg.length <= 200 && NAME.matches(pkg)

    fun check(pkg: String?): Verdict = when {
        !validName(pkg) -> Verdict.INVALID
        pkg in PROTECTED -> Verdict.PROTECTED
        else -> Verdict.OK
    }

    /** The one shell line that force stops [pkg], or null when the package is invalid or must stay. */
    fun forceStopCommand(pkg: String?): String? = if (check(pkg) == Verdict.OK) "am force-stop $pkg" else null
}
