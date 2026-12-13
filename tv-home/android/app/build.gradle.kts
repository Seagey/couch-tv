import groovy.json.JsonOutput
import groovy.json.JsonSlurper

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    testOptions { unitTests.isIncludeAndroidResources = true }
    namespace = "app.couchtv.launcher"
    compileSdk = 34
    defaultConfig {
        applicationId = "app.couchtv.launcher"
        minSdk = 23          // Android 6.0 (older Mi TVs); Fire OS 6 (7.1) sticks install it too
        targetSdk = 34
        versionCode = 54
        versionName = "0.13.38"
        // Where the bridge might be: ./gradlew assembleRelease -PbridgeUrls=http://my-computer.local:5400
        // (comma separated, more than one is fine). The last one that answered is remembered on the TV.
        // Without it, apply.sh tells the app the address when it installs (the "bridge" extra), and
        // with no address at all (option A) the copy of the home built into the app is the home.
        val urls = (project.findProperty("bridgeUrls") as String? ?: "").split(",").map { it.trim() }.filter { it.isNotEmpty() }
        buildConfigField("String[]", "BRIDGES", "{" + urls.joinToString(", ") { "\"" + it + "\"" } + "}")
        // Whose GitHub releases Home settings, Updates offers: -PupdateRepo=owner/name for a fork
        // with releases of its own, -PupdateRepo= (empty) for none. Updater.kt checks the format.
        val updateRepo = (project.findProperty("updateRepo") as String? ?: "Seagey/couch-tv").trim()
        buildConfigField("String", "UPDATE_REPO", "\"" + updateRepo.filter { it.isLetterOrDigit() || it in "/._-" } + "\"")
        // Which releases it takes (ReleaseChannel.kt): "stable" for every build people download (never
        // a pre-release), "beta" only for a test build installed by hand: -PupdateChannel=beta.
        val channel = if ((project.findProperty("updateChannel") as String? ?: "").trim() == "beta") "beta" else "stable"
        buildConfigField("String", "UPDATE_CHANNEL", "\"" + channel + "\"")
        // Emulator tests only: -PstudioTestUrl=http://127.0.0.1:<port> (or an https address; reach the port with adb reverse) points a DEBUG build's TV inbox at a local site
        // (AccountLink.studio()). Release builds ignore it; empty by default.
        val studioTest = (project.findProperty("studioTestUrl") as String? ?: "").trim().filter { it.isLetterOrDigit() || it in ":/.-" }
        buildConfigField("String", "STUDIO_TEST", "\"" + studioTest + "\"")
        // Measuring builds only: -PwebDebug=true lets a computer inspect the page over ADB in a release build.
        buildConfigField("boolean", "WEB_DEBUG", if ((project.findProperty("webDebug") as String?) == "true") "true" else "false")
        // A beta build names its own version (-PbetaVersionCode=15 -PbetaVersionName=0.13-beta.1). Its
        // versionCode sits between this release and the next one, so the next stable release must use
        // a higher versionCode than any beta handed out (Android never steps a version down).
        if (channel == "beta") {
            (project.findProperty("betaVersionCode") as String?)?.toIntOrNull()?.let { versionCode = it }
            (project.findProperty("betaVersionName") as String?)?.trim()?.takeIf { Regex("[0-9][0-9.]*-beta\\.[0-9]+").matches(it) }?.let { versionName = it }
        }
    }
    buildFeatures { buildConfig = true }
    // Test builds: when COUCHTV_KEYSTORE names a keystore (a debug-style key, alias androiddebugkey,
    // password android), release builds are signed with it, so one test build can update the last (#4).
    val fixedKey = System.getenv("COUCHTV_KEYSTORE")?.let { file(it) }?.takeIf { it.isFile }
    signingConfigs {
        if (fixedKey != null) create("fixed") {
            storeFile = fixedKey
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("fixed") ?: signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    // One APK for every TV (couch-tv-home.apk), native libraries compressed, the same as the on-TV app:
    // nothing native here today, so this changes nothing until one comes (scripts/check-release-apks.py).
    packaging { jniLibs { useLegacyPackaging = true } }
    // Matter (MatterPage.kt): the on-TV app's controller code and library, shared, not copied
    // (on-tv/android/matter/README.md)
    sourceSets["main"].java.srcDir("../../../on-tv/android/app/src/main/java/dev/couchtv/ontv/matter")
    sourceSets["main"].jniLibs.srcDir("../../../on-tv/android/matter/jni")
    sourceSets["main"].assets.srcDir("../../../on-tv/android/matter/assets")
    // Smart home (Home Assistant, signing in from a phone): shared with the on-TV app (on-tv/android)
    sourceSets { getByName("main") { java.srcDir("../shared/java") }; getByName("test") { java.srcDir("../shared/test") } }
    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }
}

/**
 * Copies tv-home/web into the app as assets/www/tv, plus a config.js made from config.json, so the
 * home works with no computer at all (option A). The settings file is -PconfigJson=<path>, else
 * config.json in the repo root, else config.example.json. apply.sh can hand the TV newer settings
 * later without a rebuild. Only the parts the TV home shows are copied: people, weather, the
 * home's look and each TV's quick buttons. Never secrets.
 */
abstract class BundleTvWeb : DefaultTask() {
    @get:InputDirectory
    abstract val web: DirectoryProperty

    @get:InputFile
    abstract val configJson: RegularFileProperty

    /** on-tv/web: the phone's Home settings page (setup.html, shim.js), served by PhoneServer.kt with no computer. */
    @get:InputDirectory
    abstract val phonePage: DirectoryProperty

    @get:OutputDirectory
    abstract val outputDir: DirectoryProperty

    @TaskAction
    fun run() {
        val out = outputDir.get().asFile
        out.deleteRecursively()
        val dest = File(out, "www/tv")
        val src = web.get().asFile
        src.walkTopDown().filter { it.isFile }.forEach { f ->
            val rel = f.relativeTo(src).path
            // development only, or not part of the page
            if (rel == "mock.js" || rel.endsWith(".md") || f.name.startsWith(".")) return@forEach
            // the Loop look's footage (loop/, up to 80 MB, made by scripts/make-loop.sh) is streamed from the
            // bridge, never carried in the app: the same rule as the bridge's offline manifest, so the posters
            // (loop/*.jpg) still ship and a Loop home with no bridge shows a still
            if (rel.startsWith("loop/") && (!rel.endsWith(".jpg") || rel.contains("/."))) return@forEach   // and never a run's .staging-<pid>/
            f.copyTo(File(dest, rel), overwrite = true)
        }
        for (n in listOf("setup.html", "shim.js")) File(phonePage.get().asFile, n).copyTo(File(out, "www/ontv/" + n), overwrite = true)
        File(dest, "config.js").writeText("window.COUCH_CONFIG = " + JsonOutput.toJson(publicConfig(configJson.get().asFile)) + ";\n")
    }

    private fun slug(s: Any?, fallback: String): String =
        Regex("[^a-z0-9]+").replace(s.toString().lowercase(), "-").trim('-').take(32).ifEmpty { fallback }

    // an older home.twitch_live held the Twitch app key; it goes to the app on its own now (apply.sh,
    // "twitch_b64"), so it is never baked into the page's copy
    @Suppress("UNCHECKED_CAST")
    private fun home(h: Map<String, Any?>): Map<String, Any?> {
        val t = h["twitch_live"] as? Map<String, Any?> ?: return h
        return h + ("twitch_live" to (t - "client_id" - "client_secret"))
    }

    @Suppress("UNCHECKED_CAST")
    private fun publicConfig(file: File): Map<String, Any?> {
        val c = JsonSlurper().parse(file) as Map<String, Any?>
        val people = mutableListOf<Map<String, Any?>>()
        for (p in (c["people"] as? List<Any?>) ?: emptyList<Any?>()) {
            val m: Map<String, Any?> = when (p) {
                is String -> mapOf("name" to p)
                is Map<*, *> -> p as Map<String, Any?>
                else -> continue
            }
            val name = m["name"]?.toString()?.trim().orEmpty()
            if (name.isEmpty() || people.size >= 12) continue
            val item = linkedMapOf<String, Any?>("id" to ((m["id"] as? String) ?: slug(name, "person")), "name" to name)
            (m["colour"] as? String)?.let { item["colour"] = it }
            people.add(item)
        }
        val tvs = (c["tvs"] as? List<Map<String, Any?>> ?: emptyList()).map { t ->
            mapOf("id" to t["id"], "name" to t["name"], "quick" to (t["quick"] as? List<Any?> ?: listOf("sleep")),
                "picture_modes" to emptyList<String>())
        }
        return mapOf(
            "people" to people,
            // config.example.json's Sydney is only a sample: a build from it (the GitHub release) has no
            // place, so the home asks for the town (set from the phone page) instead of showing Sydney
            "weather" to (if (file.name == "config.example.json") null else c["weather"]),
            "home" to home(c["home"] as? Map<String, Any?> ?: emptyMap()),
            "tvs" to tvs,
            "default_tv" to (c["default_tv"] ?: tvs.firstOrNull()?.get("id")),
            "ask" to mapOf("enabled" to false),
            "phone_remote" to false,
        )
    }
}

dependencies {
    // Matter controller jars (Apache 2.0), the same build as the native library
    implementation(fileTree(mapOf("dir" to "../../../on-tv/android/matter/libs", "include" to listOf("*.jar"))))
    // The phone's Home settings page with no computer at home (PhoneServer.kt): the same small web server
    // as the on-TV app (BSD 3-clause)
    implementation("org.nanohttpd:nanohttpd:2.3.1")
    // Unit tests for the plain Kotlin rules (FireWatchTest), run with testDebugUnitTest (EPL 1.0).
    testImplementation("junit:junit:4.13.2")
    // The real org.json for the smart home tests (HaReadingsTest, HomeAssistantTest): android.jar only
    // has empty stand ins for it off a TV (public domain licence, test only, not in the app)
    testImplementation("org.json:json:20240303")
    // SetupLinkTest, FireWatchDeclinedTest: Android's own classes on a computer (MIT), the same version as the on-TV app's tests
    testImplementation("org.robolectric:robolectric:4.14.1")
}

val repoRoot = rootProject.projectDir.resolve("../..")
val configFile: File = (project.findProperty("configJson") as String?)?.let { file(it) }
    ?: repoRoot.resolve("config.json").takeIf { it.isFile }
    ?: repoRoot.resolve("config.example.json")

val bundleTvWeb = tasks.register<BundleTvWeb>("bundleTvWeb") {
    web.set(rootProject.layout.projectDirectory.dir("../web"))
    configJson.set(configFile)
    phonePage.set(rootProject.layout.projectDirectory.dir("../../on-tv/web"))
    outputDir.set(layout.buildDirectory.dir("generated/tvweb"))
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(bundleTvWeb, BundleTvWeb::outputDir)
    }
}
