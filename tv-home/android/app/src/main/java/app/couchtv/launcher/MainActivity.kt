package app.couchtv.launcher

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.content.pm.PackageManager
import android.content.pm.ResolveInfo
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.media.tv.TvContract
import android.media.tv.TvInputInfo
import android.media.tv.TvInputManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.DisplayMetrics
import android.provider.Settings
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewTreeObserver
import android.view.WindowManager
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.GridLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import app.couchtv.ha.HaPhone
import app.couchtv.ha.HomeAssistant

/**
 * The TV home screen. Shows the page the bridge serves at /tv/ full screen. If the bridge cannot be
 * reached, shows the saved copy of that page (scenes, clock, weather, apps), or the copy built
 * into the app, and keeps trying the bridge. With no bridge at all (option A) the built-in copy is
 * the home. A plain grid of the TV's apps is the last resort, so the TV is never stuck.
 */
class MainActivity : Activity() {

    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()
    private val inboxBusy = java.util.concurrent.atomic.AtomicBoolean(false)   // one look at the account's TV inbox at a time
    private val banners = ConcurrentHashMap<String, ByteArray>()
    private val icons = ConcurrentHashMap<String, ByteArray>()

    private lateinit var root: FrameLayout
    private var web: WebView? = null
    private var fallback: View? = null
    private var pageReady = false
        set(value) {
            field = value
            if (!value) wakeFrame = null
        }
    private var pageGone = false   // the page's process went while the home was not in front: onResume starts it again
    private var pageDrawn = false   // the page is on screen, its last pictures may still be loading (pageReady waits for those)
    private var webTurn = 0         // which showWeb a slow page's timer belongs to
    private var loadFailed = false
    private var probing = false
    private var offline = false   // showing the saved copy because the computer is off
    private var resumed = false
    // The page renews this every five seconds. Release it even if the renderer stalls.
    private val releaseMusicScreen = Runnable { web?.keepScreenOn = false }
    private class WakeFrame(val token: Any, val web: WebView) {
        var drawn = false
    }
    private var wakeFrame: WakeFrame? = null
    private var wakeFrameRequest = 0L
    @Volatile private var listeningSpeech = false   // #407: prevent overlapping speech intents
    private var waitingForNet = false   // just switched on, no Wi-Fi yet: the first load waits for it
    private val retry = Runnable { if (!pageReady || offline) connect() }

    private val prefs by lazy { getSharedPreferences("home", MODE_PRIVATE) }
    private val bingDailyPhoto by lazy { BingDailyPhoto(File(filesDir, "bing-daily-photo"), io) }
    private val spotifyPlayer by lazy { SpotifyPlayer(applicationContext) }
    private var spotifyPush: ((org.json.JSONObject) -> Unit)? = null   // this activity's SpotifyMediaListener callback
    private var savedMusicVolume: Int? = null
    private val fotMobScores by lazy { FotMobScores(io) }
    private val twitchLive by lazy { TwitchLive(Executors.newSingleThreadExecutor()) { TwitchKey.get(this) } }
    private val aerialServer by lazy { AerialServer(cacheDir) { aerialFolder() } }

    /**
     * `home.render_height` (config.json): draw the home this many pixels high in its own hardware layer and
     * scale that layer up to the screen. A weak GPU (a MediaTek projector's Mali-G52) cannot composite a
     * 1080p WebView at 60 fps but does at 720p. (FLAG_SCALED does nothing useful on Android 11: it only makes
     * a smaller window.) The density is lowered by the same factor, so the page still lays out on the same
     * dp canvas and only the pixels behind it are fewer. 0 or missing: the screen's own size.
     */
    private fun renderHeight(base: Context): Int = runCatching {
        val cfg = base.getSharedPreferences("home", MODE_PRIVATE).getString("config", null) ?: return 0
        JSONObject(cfg).optJSONObject("home")?.optInt("render_height", 0) ?: 0
    }.getOrDefault(0)

    private fun lighterOn(base: Context): Boolean = runCatching {
        val cfg = base.getSharedPreferences("home", MODE_PRIVATE).getString("config", null) ?: return false
        JSONObject(cfg).optJSONObject("home")?.optBoolean("lighter", false) ?: false
    }.getOrDefault(false)

    private var frameRateChecked = false
    private var frameRateRunning = false
    private var frameRateLastNanos = 0L
    private val frameRateSamples = ArrayList<Double>(FrameRateAdvisor.MIN_SAMPLES)
    private val frameRateCallback = object : android.view.Choreographer.FrameCallback {
        override fun doFrame(frameTimeNanos: Long) {
            if (!frameRateRunning || !resumed) return
            if (frameRateLastNanos != 0L) {
                val ms = (frameTimeNanos - frameRateLastNanos) / 1_000_000.0
                if (ms > 0.0 && ms.isFinite()) frameRateSamples.add(ms)
            }
            frameRateLastNanos = frameTimeNanos
            if (frameRateSamples.size >= FrameRateAdvisor.MIN_SAMPLES) {
                frameRateRunning = false
                frameRateChecked = true
                val displayHeight = resources.displayMetrics.heightPixels
                val rec = FrameRateAdvisor.evaluate(frameRateSamples, displayHeight, renderHeight(this@MainActivity))
                if (rec.slow && rec.suggestLighterHome) {
                    prefs.edit().putBoolean(PREF_SLOW_HOME_TIP_SHOWN, true).apply()
                    android.widget.Toast.makeText(
                        this@MainActivity,
                        getString(R.string.slow_home_tip),
                        android.widget.Toast.LENGTH_LONG,
                    ).show()
                }
                return
            }
            android.view.Choreographer.getInstance().postFrameCallback(this)
        }
    }
    private val frameRateStartRunnable = Runnable {
        if (!resumed || frameRateChecked || frameRateRunning) return@Runnable
        if (prefs.getBoolean(PREF_SLOW_HOME_TIP_SHOWN, false)) {
            frameRateChecked = true
            return@Runnable
        }
        // Nothing to suggest with Lighter home on, and a 24 or 30 Hz picture would always look slow.
        @Suppress("DEPRECATION")
        val refresh = windowManager.defaultDisplay.refreshRate
        if (lighterOn(this) || refresh < FrameRateAdvisor.MIN_REFRESH_HZ) return@Runnable
        frameRateRunning = true
        frameRateLastNanos = 0L
        frameRateSamples.clear()
        android.view.Choreographer.getInstance().postFrameCallback(frameRateCallback)
    }

    private fun startFrameRateCheck() {
        if (frameRateChecked || frameRateRunning) return
        if (prefs.getBoolean(PREF_SLOW_HOME_TIP_SHOWN, false)) {
            frameRateChecked = true
            return
        }
        main.removeCallbacks(frameRateStartRunnable)
        main.postDelayed(frameRateStartRunnable, FrameRateAdvisor.SETTLE_DELAY_MS)
    }

    private fun stopFrameRateCheck() {
        main.removeCallbacks(frameRateStartRunnable)
        if (!frameRateRunning) return
        frameRateRunning = false
        android.view.Choreographer.getInstance().removeFrameCallback(frameRateCallback)
    }

    override fun attachBaseContext(base: Context) {
        val h = renderHeight(base)
        val screen = base.resources.displayMetrics.heightPixels
        if (h in 360 until screen) {
            val c = Configuration(base.resources.configuration)
            c.densityDpi = Math.round(c.densityDpi * h.toFloat() / screen)
            super.attachBaseContext(base.createConfigurationContext(c))
        } else super.attachBaseContext(base)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        shown = java.lang.ref.WeakReference(this)
        runCatching { WakeReturn.noteStart(this, intent) }   // a start the person made (Home, a launcher, am start) is told apart from our own reopen
        CrashGuard.install(this)
        restoreTimeout()   // a press left the screen timeout short: put it back
        // apply.sh starting the home on purpose (new settings) is always a fresh try.
        val start = startOf(intent, savedInstanceState != null)
        if (start != null && start.second == StartRules.Do.TAKE && StartRules.hasSettings(start.first)) CrashGuard.reset(this)
        // Crashed twice in the last few minutes: stand aside for the TV's own home rather than
        // crash again, so the TV is never stuck going round (CrashGuard.kt). It tries again later.
        if (CrashGuard.standingAside(this) && CrashGuard.openStockHome(this)) {
            finish()
            return
        }
        CrashGuard.started(this)
        main.postDelayed({ CrashGuard.settled(this) }, CrashGuard.SETTLE_MS)
        // Lets a computer inspect the page over ADB (chrome://inspect). Only reachable with ADB access.
        // Right after power on the TV's WebView can still be getting ready: never crash over it.
        runCatching { WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG || BuildConfig.WEB_DEBUG) }
        CrashGuard.install(this)   // the WebView puts its own crash handler in front: ours goes first again
        root = FrameLayout(this).apply { setBackgroundColor(ground()) }
        window.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(ground()))
        // An opaque window: Android's picture of the home, shown on the way back from an app, kept the window's
        // see-through pixels, and the app closing underneath (Stremio's grey launch screen and logo) showed
        // through it for most of a second. Nothing on the home needs to see through to what is below it.
        window.setFormat(android.graphics.PixelFormat.OPAQUE)
        val screenSize = android.graphics.Point().also { runCatching { @Suppress("DEPRECATION") windowManager.defaultDisplay.getRealSize(it) } }
        val renderH = renderHeight(this)
        if (renderH in 360 until screenSize.y) {
            // The whole home is laid out and drawn at renderH pixels high in its own hardware layer, and that
            // layer is scaled up to the screen: the page rasterises at the lower size, the GPU only blits it.
            val k = screenSize.y.toFloat() / renderH
            setContentView(root, android.view.ViewGroup.LayoutParams(Math.round(screenSize.x / k), renderH))
            root.pivotX = 0f; root.pivotY = 0f; root.scaleX = k; root.scaleY = k
            root.setLayerType(View.LAYER_TYPE_HARDWARE, null)
        } else setContentView(root)
        showStartBar()
        hideSystemBars()
        // smart home (app.couchtv.ha): a new or removed doorbell restarts its watch; a phone that signed
        // in or saved (HaPhone.kt) makes the page read what is set up again, at once
        HomeAssistant.changed = { c -> Doorbell.start(c) }
        HaPhone.onChange = { main.post { js("window.smartHome && smartHome.reload && smartHome.reload(); window.smartHome && smartHome.phoneChanged && smartHome.phoneChanged()") } }
        if (start?.second == StartRules.Do.TAKE) take(start.first, starting = true)
        else if (start?.second == StartRules.Do.ASK) main.post { ask(start.first) }
        startPhonePage()   // option A only: the phone's Home settings page, from this TV (PhoneServer.kt)
        io.execute { warmApps() }
        io.execute { runCatching { PrivateDns.recover(this) } }   // a Private DNS switch whose check the app never finished
        // The aerial stills were kept in filesDir before they moved to cacheDir (made again whenever missing)
        io.execute { java.io.File(filesDir, "aerial-posters").deleteRecursively(); java.io.File(filesDir, "aerial-frames").deleteRecursively() }
        // An app installed, removed or renamed (or the TV's language changed): the list is read again,
        // in the background, instead of on every return to the home.
        listenForChanges(android.content.IntentFilter().apply {
            addAction(Intent.ACTION_PACKAGE_ADDED); addAction(Intent.ACTION_PACKAGE_REMOVED)
            addAction(Intent.ACTION_PACKAGE_REPLACED); addAction(Intent.ACTION_PACKAGE_CHANGED)
            addDataScheme("package")
        })
        listenForChanges(android.content.IntentFilter(Intent.ACTION_LOCALE_CHANGED))
        runCatching { contentResolver.registerContentObserver(WATCH_NEXT, true, watchNextChanged) }
        registerScreenOn()
        askWatchNextPermission()
        Doorbell.start(this)   // smart home (optional): nothing happens unless a doorbell is set up
        FireWatch.ensure(this)   // Fire TV only, and only once a computer has switched it on
        main.postDelayed({ FireWatch.rebindIfUnbound(applicationContext) }, 10_000L)   // listed but not bound after a force-stop
        // the listener is static and lives longer than this activity: hold it weakly, and clear it in onDestroy
        val self = java.lang.ref.WeakReference(this)
        spotifyPush = { json -> self.get()?.js("window.tv && tv.spotifyUpdate && tv.spotifyUpdate($json)") }
        SpotifyMediaListener.onStateChangedListener = spotifyPush
        // At power-on the page is often asked for before Wi-Fi is up: try again the moment it is.
        val netBack = object : android.net.ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: android.net.Network) {
                main.post { if (waitingForNet) firstLoad.run() else if (loadFailed || offline) connect() }
            }
        }
        val cm = getSystemService(android.net.ConnectivityManager::class.java)
        // No network yet (the TV just switched on): wait for Wi-Fi a moment before the first try,
        // rather than flash "the bridge isn't answering" for the few seconds Wi-Fi takes.
        if (!alone() && !online(cm)) {
            waitingForNet = true
            main.postDelayed(firstLoadLater, NET_WAIT_MS)
        }
        if (Build.VERSION.SDK_INT >= 24) cm?.registerDefaultNetworkCallback(netBack)
        else cm?.registerNetworkCallback(   // Android 6: no "default network" call, ask for any network with internet
            android.net.NetworkRequest.Builder().addCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), netBack)
        if (!waitingForNet) firstLoad.run()
    }

    // Load the last bridge that worked straight away; only probe the others if it fails.
    private val firstLoad: Runnable = Runnable {
        waitingForNet = false
        main.removeCallbacks(firstLoadLater)
        val saved = prefs.getString("bridge", null)
        if (saved != null) showWeb(saved) else connect()
    }
    private val firstLoadLater: Runnable = Runnable { if (waitingForNet) firstLoad.run() }

    /** A network that says it reaches the internet (or no way to tell, with no ConnectivityManager). */
    private fun online(cm: android.net.ConnectivityManager?): Boolean {
        if (cm == null) return true
        val n = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(n) ?: return false
        return caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // Brought back over an app: no closing animation (see FireWatch.startHome), however it was started
        // (FireWatch's own start carries its grow-in animation: kept)
        if (!resumed && !intent.getBooleanExtra(EXTRA_ANIMATED, false)) runCatching { overridePendingTransition(0, 0) }
        runCatching { WakeReturn.noteStart(this, intent) }
        startOf(intent, null)?.let { (i, act) ->
            if (act == StartRules.Do.TAKE) take(i, starting = false) else if (act == StartRules.Do.ASK) ask(i)
            return
        }
        // tv-home/tools/app-icons.sh after it copies your own app icons: the page afresh, so they
        // show (the same as Home settings, About, Restart home, and no force-stop for the Home watch)
        if (intent.getBooleanExtra("restart", false)) {
            restartPage()
            return
        }
        // The remote's gear button, caught by KeyWatch: open the gear menu (a moment's wait in case
        // we were just brought forward from another app and the page is still settling).
        if (intent.getBooleanExtra("gear", false)) {
            main.postDelayed({ js("window.tv && tv.settingsKey && tv.settingsKey()") }, 250)
            return
        }
        // HOME pressed in an app (FireWatch): the home as it was left, the outline on what was opened
        if (!resumed && intent.getBooleanExtra(EXTRA_ANIMATED, false)) { js("window.tv && (tv.fromApp ? tv.fromApp() : tv.home())"); return }
        // HOME pressed while we are already in front: back to the first tile.
        js("window.tv && tv.home()")
    }

    override fun onResume() {
        super.onResume()
        resumed = true
        aerialLayer?.setResumed(true)
        // the page was dropped while another app was in front (onRenderProcessGone): start it before the cover comes off
        if (pageGone) { pageGone = false; connect() }
        uncoverWhenDrawn()
        WakeReturn.oursResumed(this)
        WakeMask.homeChanged()
        (web as? HomeWebView)?.apply { aerials = aerialFolder() != null; checkTree() }   // new settings, a service switched on
        // the page's timers and script were paused while another app or the screensaver was in front
        web?.resumeTimers(); web?.onResume()
        js("window.couchAway && couchAway(false)")   // the page sees the home in view again (away.js)
        restoreTimeout(resume = true)   // back in front: the normal screen timeout goes back (not for the first moments of a press, see ambientAt)
        hideSystemBars()
        // Back within a moment of opening a channel card: the app crashed on the way in (see
        // openWatchNextItem). Open it once more; this time it starts cold.
        channelOpened?.let { (at, i) ->
            channelOpened = null
            if (android.os.SystemClock.elapsedRealtime() - at < CHANNEL_RETRY_MS) start(i)
        }
        startFrameRateCheck()
        // Whatever copy is showing was told to pause (onPause): tell it the home is back. Option B's
        // saved copy (offline, the computer away) took the connect() branch below without a resume,
        // which left the page's own pause flag set and its clock stopped for good.
        if (pageReady) js("window.tv && tv.resume()")
        if (pageReady && offline && alone()) {
            // option A: the built-in copy is the home, nothing to look for
        } else if (pageReady && !offline) {
            // the computer may have gone off while the page was open: then the saved copy takes over. After a wake the
            // TV's Wi-Fi can take some seconds to come back, so keep looking for a while first (WakeRules.reachableWithin)
            val base = prefs.getString("bridge", null)
            // its own thread: up to 15 s of looking must not hold up the io queue (apps, Watch Next, the inbox)
            if (base != null && hasOffline()) Thread {
                val there = WakeRules.reachableWithin({ reachable(base) }, { Thread.sleep(it) }, { android.os.SystemClock.elapsedRealtime() },
                    { resumed && !offline })
                if (!there) main.post { if (resumed && !offline) { showOffline(); later(WakeRules.OFFLINE_SOON_MS) } }
            }.start()
        } else if (offline || fallback != null) connect()
        if (appCache == null) io.execute { warmApps() }   // otherwise the package receiver below keeps the list fresh
        io.execute { watchNextCache = readWatchNext().toString() }   // off the page's thread: TV.watchNext() answers from here
        Updater.resumed(this)   // the daily look for a new release (Home settings, Updates)
        // Some TVs (a Hisense Google TV) stop the on-TV app (option C) in standby and refuse
        // to restart it by themselves. Its BootReceiver is exported and starts its server on any
        // intent, so poke it whenever the home comes forward. Harmless when it is not installed.
        runCatching {
            sendBroadcast(Intent("dev.couchtv.WAKE").setComponent(android.content.ComponentName("dev.couchtv.ontv", "dev.couchtv.ontv.BootReceiver")))
        }
    }

    override fun onDestroy() {
        if (SpotifyMediaListener.onStateChangedListener === spotifyPush) SpotifyMediaListener.onStateChangedListener = null
        spotifyPush = null
        aerialLayer?.release(); aerialLayer = null
        runCatching { unregisterReceiver(packageChanged) }
        main.removeCallbacks(rewarm)
        runCatching { unregisterReceiver(screenOnReceiver) }
        runCatching { contentResolver.unregisterContentObserver(watchNextChanged) }
        super.onDestroy()
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        // The app list stays: it is small, and reading it again on the way back held the page for seconds (see warmApps).
        // The tiles' pictures are what takes room, and both kinds are kept on disk too.
        if (resumed || !memoryIsShort(level)) return
        banners.clear(); icons.clear()
        web?.clearCache(false)
    }

    override fun onStart() { super.onStart(); stopped = false }

    override fun onStop() { super.onStop(); stopped = true; layLeft() }

    override fun onPause() {
        super.onPause()
        resumed = false
        main.removeCallbacks(releaseMusicScreen)
        releaseMusicScreen.run()
        stopFrameRateCheck()
        copyLeft()
        aerialLayer?.setResumed(false)
        WakeReturn.oursPaused(this)
        wakeFrame = null
        try {
            val lp = window.attributes
            if (lp.screenBrightness == 0.0f) {
                lp.screenBrightness = WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
                window.attributes = lp
            }
        } catch (_: Exception) {}
        restoreTimeout(dream = true)   // the screensaver covered the home: timeout goes back
        js("window.tv && tv.pause && tv.pause()")   // the video background stops while an app is in front
        // Nothing of the home can be seen now: stop the page's timers (its clock, its polls of the
        // bridge, scene changes) and its script until onResume. On a Fire TV Cube (2 GB) the page
        // kept polling the bridge every 3 and 5 s behind Netflix and under the screensaver, each
        // music poll costing the TV a dumpsys. evaluateJavascript (tv.home, tv.pause) still runs.
        // Not while the page is still loading (the TV's own home flashes up at boot): a paused load
        // would only show the app grid.
        // With the aerial clips on, the WebView itself is not paused (WebView.onPause) and not told its window went
        // away (HomeWebView): either made Chromium throw away everything it had drawn, and the way back drew the
        // whole home again before the clip could move. The page is told instead (away.js): document.hidden and
        // visibilitychange follow it as they followed the WebView. With the clips off, paused as before.
        if (pageReady) {
            if ((web as? HomeWebView)?.aerials == true) { web?.pauseTimers(); js("window.couchAway && couchAway(true)") }
            else { web?.onPause(); web?.pauseTimers() }
        }
    }

    private fun wakeContentReady(token: Any, ownDialog: Boolean): Boolean {
        if (!resumed || isFinishing || isDestroyed) return false
        if (ownDialog || fallback?.isShown == true) return true
        val w = web ?: return false
        if (!pageReady || !w.isShown) return false
        val frame = wakeFrame
        if (frame?.token !== token || frame.web !== w) {
            requestWakeFrame(WakeFrame(token, w))
            return false
        }
        return frame.drawn
    }

    /** A loaded page can still be a frame behind after resume, even when it never lost focus in standby. */
    private fun requestWakeFrame(frame: WakeFrame) {
        val w = frame.web
        wakeFrame = frame
        val request = ++wakeFrameRequest
        fun stillShowing() = wakeFrame === frame && resumed &&
            pageReady && web === w && w.isShown && !isFinishing && !isDestroyed
        val drawn = Runnable {
            if (stillShowing()) {
                frame.drawn = true
                WakeMask.homeChanged()
            } else if (wakeFrame === frame) wakeFrame = null
        }
        w.postVisualStateCallback(request, object : WebView.VisualStateCallback() {
            override fun onComplete(requestId: Long) {
                if (!stillShowing()) {
                    if (wakeFrame === frame) wakeFrame = null
                    return
                }
                // The visual-state callback runs before the draw. Wait for that frame to be submitted.
                val observer = w.viewTreeObserver
                if (Build.VERSION.SDK_INT >= 29 && w.isHardwareAccelerated) {
                    observer.registerFrameCommitCallback { main.post(drawn) }
                } else {
                    observer.addOnDrawListener(object : ViewTreeObserver.OnDrawListener {
                        override fun onDraw() {
                            main.post {
                                if (observer.isAlive) observer.removeOnDrawListener(this)
                                drawn.run()
                            }
                        }
                    })
                }
                w.invalidate()
            }
        })
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        // Every kind of remote: game controller A, Select and the number pad's Enter count as OK,
        // controller B and Escape as BACK. The page then only has to know OK and BACK.
        val same = when (event.keyCode) {
            KeyEvent.KEYCODE_BUTTON_A, KeyEvent.KEYCODE_BUTTON_SELECT, KeyEvent.KEYCODE_NUMPAD_ENTER -> KeyEvent.KEYCODE_DPAD_CENTER
            KeyEvent.KEYCODE_BUTTON_B, KeyEvent.KEYCODE_ESCAPE -> KeyEvent.KEYCODE_BACK
            else -> null
        }
        if (same != null) {
            return dispatchKeyEvent(KeyEvent(event.downTime, event.eventTime, event.action, same, event.repeatCount,
                event.metaState, event.deviceId, event.scanCode, event.flags, event.source))
        }
        if (coverLeft && resumed && event.action == KeyEvent.ACTION_DOWN && (!event.isSystem || event.keyCode == KeyEvent.KEYCODE_BACK)) coverPressed = true   // see uncoverWhenShown
        // The remote's Settings/gear key: couch-tv's own gear menu (Home settings or TV settings).
        // The WebView does not pass KEYCODE_SETTINGS on to the page, so it is caught here.
        if (event.keyCode == KeyEvent.KEYCODE_SETTINGS) {
            if (event.action == KeyEvent.ACTION_UP && event.repeatCount == 0 && pageReady) js("window.tv && tv.settingsKey && tv.settingsKey()")
            return true
        }
        // The mic/search button: the TV's own assistant opens, the page never sees it (VoiceKeys)
        VoiceKeys.handle(this, event)?.let { return it }
        // The TV's own keys (TV/channels, guide, channel up and down, last channel, input): the home
        // uses none of them, and the WebView would swallow them. Hand them back unhandled so the TV's
        // own system gets them (Philips handles TV as an unhandled key fallback), for #90.
        when (event.keyCode) {
            KeyEvent.KEYCODE_TV, KeyEvent.KEYCODE_GUIDE, KeyEvent.KEYCODE_CHANNEL_UP,
            KeyEvent.KEYCODE_CHANNEL_DOWN, KeyEvent.KEYCODE_LAST_CHANNEL, KeyEvent.KEYCODE_TV_INPUT -> return false
        }
        // The home screen never exits on BACK; the page decides what BACK means.
        if (event.keyCode == KeyEvent.KEYCODE_BACK) {
            if (event.action == KeyEvent.ACTION_UP && pageReady) js("window.tv && tv.back()")
            // held: a design's way out (Back held about 5 s switches it off), so the page hears the repeats
            else if (event.action == KeyEvent.ACTION_DOWN && event.repeatCount > 0 && pageReady) js("window.CouchDesign && CouchDesign.backHeld && CouchDesign.backHeld()")
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    // ---- settings and the account link from outside (FromComputer.kt says who may send them) ----

    /**
     * What a start carries and what to do with it; null when it carries nothing. [again]: what onCreate knows about
     * being started again (null in onNewIntent, which is never repeated).
     */
    private fun startOf(i: Intent?, again: Boolean?): Pair<Intent, StartRules.Do>? {
        if (i == null) return null
        if (i.hasExtra(FromComputer.EXTRA)) return Handed.take(i.getStringExtra(FromComputer.EXTRA))?.let { it to StartRules.Do.TAKE }
        if (!StartRules.has(i)) return null
        val replay = again != null && (again || i.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0 ||
            StartRules.seen(AccountLink.kv(this), StartRules.startId((StartRules.SETTINGS + StartRules.LINK).associateWith { i.getStringExtra(it) }, taskId,
                if (Build.VERSION.SDK_INT >= 24) Settings.Global.getInt(contentResolver, Settings.Global.BOOT_COUNT, 0) else 0)))
        val installed = runCatching { packageManager.getPackageInfo(packageName, 0).firstInstallTime }.getOrDefault(0L)
        val setUp = StartRules.setUp(prefs.contains("config") || prefs.contains("bridge") || prefs.contains("pairing_key"),
            AccountLink.linked(AccountLink.kv(this)), System.currentTimeMillis() - installed)
        return i to StartRules.decide(StartRules.who(Build.VERSION.SDK_INT, startedBy()), replay, StartRules.hasLink(i), setUp)
    }

    /** The package Android says started this, never what the intent says about itself (EXTRA_REFERRER). */
    private fun startedBy(): String? {
        val mine = intent
        return try { setIntent(Intent()); referrer?.takeIf { it.scheme == "android-app" }?.host } catch (e: Exception) { null } finally { setIntent(mine) }
    }

    private fun take(i: Intent, starting: Boolean) {
        val settings = StartRules.hasSettings(i)
        // only a start with settings changes settings
        if (settings) { readExtras(i); (web as? HomeWebView)?.aerials = aerialFolder() != null }
        else AccountLink.readExtras(this, i)
        if (starting) return
        if (settings) {
            startPhonePage()   // a computer added: its own page from now on, this one stops (none: it starts)
            pageReady = false
            offline = false
            connect()
        } else if (StartRules.hasLink(i)) setupDesign()
    }

    /** Nobody can say who sent it, and it would change what this TV has: the person at the TV decides. Not now is No. */
    private var asking = false
    private fun ask(i: Intent) {
        if (asking || isFinishing || isDestroyed) return
        asking = true
        runCatching {
            val d = android.app.AlertDialog.Builder(this)
                .setTitle(if (StartRules.hasLink(i)) "Link this TV to a Couch TV account?" else "Change this TV's Couch TV settings?")
                .setMessage("Only press Yes if you are doing this from your computer now.")
                .setPositiveButton("Yes") { _, _ -> take(i, starting = false) }
                .setNegativeButton("No", null)
                .setOnDismissListener { asking = false }
                .create()
            d.show()
            d.getButton(android.app.AlertDialog.BUTTON_NEGATIVE)?.requestFocus()
        }.onFailure { asking = false }
    }

    /**
     * What apply.sh tells the app: "bridge" (the bridge's address, or "none" for option A, no
     * computer), "config_b64" (the home's settings from config.json, base64 JSON, for the built-in
     * copy) and "tv" (which TV this is, for a house with more than one; none = the default TV).
     */
    private fun readExtras(i: Intent) {
        val e = prefs.edit()
        i.getStringExtra("bridge")?.trim()?.let {
            if (it.isEmpty() || it == "none") e.remove("bridge") else e.putString("bridge", it.trimEnd('/'))
        }
        i.getStringExtra("config_b64")?.let {
            try {
                val json = String(android.util.Base64.decode(it, android.util.Base64.DEFAULT), Charsets.UTF_8)
                // only keep it if it is real JSON, and keep org.json's own rewrite of it rather than
                // the text as sent, so nothing its lenient parser lets through reaches the page script
                e.putString("config", JSONObject(json).toString())
            } catch (x: Exception) {
                // a broken value keeps the settings the app already had
            }
        }
        i.getStringExtra("tv")?.trim()?.let {
            if (it.isEmpty()) e.remove("tv") else if (TV_NAME.matches(it)) e.putString("tv", it)
        }
        i.getStringExtra("key")?.trim()?.let {
            if (it.isEmpty()) e.remove("pairing_key") else e.putString("pairing_key", it)
        }
        e.apply()
        choicesSaved()
        HomeAssistant.readExtras(this, i)   // smart home ("ha_b64"), kept apart from the page's settings
        TwitchKey.readExtras(this, i)       // Live now's Twitch app key ("twitch_b64"), kept apart too
        AccountLink.readExtras(this, i)     // Couch TV Setup: "account_link" and "design_code", kept apart too
    }

    // ---------------------------------------------------------------- finding the bridge

    /** No bridge anywhere (option A): the built-in copy is the home, and nothing to look for. */
    private fun alone() = prefs.getString("bridge", null) == null && BuildConfig.BRIDGES.isEmpty()

    // ---------------------------------------------------------------- the phone's Home settings page

    /**
     * With no computer at home (option A), this TV serves the phone's Home settings page itself
     * (PhoneServer.kt) on the home Wi-Fi, port 5400 (5401 if that is taken). With a computer, the computer
     * serves it (bridge/phonepage.py), so nothing listens here. One server for the life of the app. It also
     * answers smart home set up from a phone (/ha, PhoneHost.ha), so HaServer.kt does not start beside it.
     * It listens on every interface on purpose: with Ethernet and Wi-Fi, Wi-Fi Direct while casting or a VPN,
     * one picked address can differ from the one the QR names, and the Wi-Fi can change under it. The Host
     * check, the key and the pairing guard it instead.
     */
    private fun startPhonePage() {
        // a computer was added (apply.sh with BRIDGE_URL): the computer serves the page now, nothing listens here
        if (!alone()) { phone?.let { runCatching { it.stop() } }; phone = null; return }
        if (phone != null) return
        val store = object : PhoneAuth.Store {
            private val sp = applicationContext.getSharedPreferences("phonepage", MODE_PRIVATE)
            override fun get(key: String): String? = sp.getString(key, null)
            override fun put(key: String, value: String?) { sp.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply() }
        }
        val auth = PhoneAuth(store)
        for (port in listOf(PhoneServer.PORT, PhoneServer.PORT + 1)) {
            val srv = PhoneServer(PhoneHost(applicationContext), auth, port)
            if (runCatching { srv.start(fi.iki.elonen.NanoHTTPD.SOCKET_READ_TIMEOUT, true) }.isSuccess) { phone = srv; return }
        }
    }

    /** What the phone's page needs from Android: this app's files, and the home page through evaluateJavascript. */
    private class PhoneHost(private val app: android.content.Context) : PhoneServer.Host {
        override fun asset(path: String): java.io.InputStream? = runCatching { app.assets.open(path) }.getOrNull()
        override fun page(code: String): JSONObject? {
            val a = shown?.get()?.takeIf { !it.isFinishing && !it.isDestroyed && it.pageReady && it.web != null } ?: return null
            val got = java.util.concurrent.atomic.AtomicReference<String?>(null)
            val done = java.util.concurrent.CountDownLatch(1)
            a.main.post {
                val w = a.web
                if (w == null || !a.pageReady) done.countDown() else w.evaluateJavascript(code) { v -> got.set(v); done.countDown() }
            }
            if (!done.await(4, java.util.concurrent.TimeUnit.SECONDS)) return null
            val v = got.get()?.takeIf { it.startsWith("{") } ?: return null
            return runCatching { JSONObject(v) }.getOrNull()
        }
        override fun addPhoto(file: java.io.File): String? = shown?.get()?.copyPhoto(android.net.Uri.fromFile(file))
        // an installed app's icon for the phone page's apps card (the same 256 px picture the home draws)
        override fun appIcon(pkg: String): ByteArray? = shown?.get()?.let { a -> runCatching { a.iconImage(pkg) }.getOrNull() }
        override fun photo(name: String): java.io.File? {
            if (!Regex("[A-Za-z0-9_-]{1,64}\\.jpg").matches(name)) return null
            return java.io.File(java.io.File(app.filesDir, "photos"), name).takeIf { it.isFile }
        }
        override fun deletePhoto(name: String) { photo(name)?.delete() }
        override fun homeState(): JSONObject = JSONObject().put("on", true).put("held", HomeRole.held(app))
        // the code was used or thrown away: Home settings' QR (and Edit on your phone) ask for the new one at once
        override fun codeChanged() {
            val a = shown?.get() ?: return
            a.main.post { a.js("window.tv && tv.phoneLink && tv.phoneLink()") }
        }
        override fun showCode(code: String) {
            val a = shown?.get() ?: return
            a.main.post { a.js("window.tv && tv.phonePage && tv.phonePage('code', " + JSONObject.quote(code) + ")") }
        }
        override fun tmpDir(): java.io.File = app.cacheDir
        // smart home set up from a phone on this same server (HaPhone.kt): no second server, no second port
        override fun ha(method: String, path: String, query: Map<String, String>, body: String, hostHeader: String?, port: Int) =
            HaPhone.handle(app, method, path, query, body, hostHeader, port) { name ->
                runCatching { app.assets.open("www/tv/" + name).use { it.readBytes() } }.getOrNull()
            }
    }

    private fun connect() {
        if (probing) return
        if (alone()) {
            if (!offline || web == null) showOffline()
            return
        }
        probing = true
        val saved = prefs.getString("bridge", null)
        val candidates = (listOfNotNull(saved) + BuildConfig.BRIDGES).distinct()
        io.execute {
            val found = candidates.firstOrNull { reachable(it) }
            main.post {
                probing = false
                if (found != null) {
                    prefs.edit().putString("bridge", found).apply()
                    // back from the saved copy only while the home is on screen, never during a show
                    if (offline && !resumed) return@post
                    showWeb(found)
                } else if (hasOffline()) {
                    if (!offline) showOffline()
                    later(OFFLINE_RETRY_MS)
                } else {
                    showFallback()
                    later(RETRY_MS)
                }
            }
        }
    }

    private fun later(ms: Long) {
        main.removeCallbacks(retry)
        main.postDelayed(retry, ms)
    }

    private fun reachable(base: String): Boolean = try {
        val c = URL("$base/api/health").openConnection() as HttpURLConnection
        c.connectTimeout = 1200
        c.readTimeout = 1500
        val ok = c.responseCode in 200..299
        c.disconnect()
        ok
    } catch (e: Exception) {
        false
    }

    // ---------------------------------------------------------------- the page

    /** The page's WebView, or null while the TV's WebView cannot start (then the app grid shows). */
    private fun webView(): WebView? = web ?: try {
        makeWebView().also { web = it; root.addView(it, 0, MATCH); CrashGuard.install(this) }
    } catch (e: Throwable) {
        android.util.Log.w("couchtv", "WebView not ready, showing the app grid: ${e.message}")
        showFallback()
        later(RETRY_MS)
        null
    }

    private fun showWeb(base: String) {
        val w = webView() ?: return
        loadFailed = false
        offline = false
        pageReady = false
        val tv = prefs.getString("tv", null)
        val key = prefs.getString("pairing_key", null)
        val q = mutableListOf<String>()
        if (!tv.isNullOrEmpty()) q.add("tv=$tv")
        if (!key.isNullOrEmpty()) q.add("key=$key")
        val qs = if (q.isEmpty()) "" else "?" + q.joinToString("&")
        w.loadUrl("$base/tv/$qs")
        // A TV that has just started can take many seconds to draw its first page. The plain app grid used to come up
        // after 2.5 s, also over a home that was already drawn and only waiting for its last pictures. Now a page that
        // is on screen is left alone; one that is still not there after SLOW_MS makes way for the home's own saved
        // copy, and the bridge is tried again from there. The grid is only for a home with no copy at all.
        pageDrawn = false
        val turn = ++webTurn
        main.postDelayed({ if (turn == webTurn && !pageReady && !pageDrawn && !loadFailed && !offline && fallback == null) showStarting() }, STARTING_MS)
        main.postDelayed({
            if (turn != webTurn || pageReady || pageDrawn || loadFailed || offline) return@postDelayed
            if (hasOffline()) { showOffline(); later(OFFLINE_RETRY_MS) } else showFallback()
        }, SLOW_MS)
    }

    /**
     * The home's WebView. With the aerial clips on (home.aerials) it is never told that its window went out of sight
     * (an app in front, the screensaver, the screen off). Told that, Chromium dropped its drawing (every tile and
     * decoded picture) and the aerial clip's decoder, and the way back from an app drew the whole home again before
     * the clip could move (on a Shield, Home to the clip fading in: 672 ms before, 388 ms kept; back from 4K playback
     * 1029 ms before, 619 ms kept). Android draws nothing of a window that is out of sight anyway, the page's timers are
     * held (pauseTimers), and the page is told it is away (away.js). What it costs while an app is in front, measured:
     * about 24 MB more graphics memory, the paused clip's decoder kept (the Shield's HEVC decoder takes 32 at once; a
     * 4K HEVC film played beside it without a dropped frame), and Chromium's frame clock ticking on the main thread
     * (about 1% of one core). Under memory pressure the WebView still lets its drawing go (its onTrimMemory). With the
     * clips off there is no clip to win back and the memory matters more on a 1 or 2 GB box, so the WebView is told
     * and paused as it always was.
     */
    private class HomeWebView(context: Context) : WebView(context) {
        /** home.aerials is on: MainActivity sets it when the WebView is made, on new settings and on every resume. */
        var aerials = false
            set(v) { if (field != v) { field = v; checkTree() } }

        override fun onWindowVisibilityChanged(visibility: Int) { super.onWindowVisibilityChanged(if (aerials) View.VISIBLE else visibility) }

        /* The Home button watch (KeyWatch, FireWatch) is an accessibility service, so Android asks every window for
         * its accessibility tree and Chromium then keeps one for the whole page, rebuilt in every frame something
         * changes (4 ms of the frame a key press draws, on a Shield, where the aerial clip leaves little to spare).
         * So with the clips on and no accessibility service on but our own, the page gives no tree. Any other
         * service (TalkBack, Switch Access, ...) gets the page's tree as before, and with the clips off it is always
         * there. Asked often, so the answer is kept and worked out again when a service or the setting changes. */
        private val am = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as? android.view.accessibility.AccessibilityManager
        @Volatile private var noTree = false
        private val stateChanged = android.view.accessibility.AccessibilityManager.AccessibilityStateChangeListener { checkTree() }
        private val touchChanged = android.view.accessibility.AccessibilityManager.TouchExplorationStateChangeListener { checkTree() }
        private val servicesChanged: Any? = if (Build.VERSION.SDK_INT >= 33)
            android.view.accessibility.AccessibilityManager.AccessibilityServicesStateChangeListener { checkTree() } else null

        /** Works out again whether the page gives its tree; also on every resume, as a service switched on in the
         *  TV's settings before Android 13 says nothing while another one (ours) is already on. */
        fun checkTree() {
            val m = am
            noTree = aerials && m != null && runCatching {
                m.getEnabledAccessibilityServiceList(android.accessibilityservice.AccessibilityServiceInfo.FEEDBACK_ALL_MASK)
                    .all { it.resolveInfo?.serviceInfo?.packageName == context.packageName }
            }.getOrDefault(false)
        }

        override fun onAttachedToWindow() {
            super.onAttachedToWindow()
            am?.addAccessibilityStateChangeListener(stateChanged)
            am?.addTouchExplorationStateChangeListener(touchChanged)
            if (Build.VERSION.SDK_INT >= 33) am?.addAccessibilityServicesStateChangeListener(
                context.mainExecutor, servicesChanged as android.view.accessibility.AccessibilityManager.AccessibilityServicesStateChangeListener)
            checkTree()
        }

        override fun onDetachedFromWindow() {
            am?.removeAccessibilityStateChangeListener(stateChanged)
            am?.removeTouchExplorationStateChangeListener(touchChanged)
            if (Build.VERSION.SDK_INT >= 33) am?.removeAccessibilityServicesStateChangeListener(
                servicesChanged as android.view.accessibility.AccessibilityManager.AccessibilityServicesStateChangeListener)
            super.onDetachedFromWindow()
        }

        override fun getAccessibilityNodeProvider(): android.view.accessibility.AccessibilityNodeProvider? =
            if (noTree) null else super.getAccessibilityNodeProvider()
    }

    private fun makeWebView(): WebView = HomeWebView(this).apply {
        aerials = aerialFolder() != null
        setBackgroundColor(if (aerialLayer != null) Color.TRANSPARENT else ground())
        if (resumed) resumeTimers()   // a WebView made while the last one's pause is still in force (a renderer crash while covered)
        isFocusable = true
        isFocusableInTouchMode = true
        // no ring round the whole screen when the page has the focus (a thin line round the welcome on a TCL,
        // 23 Nov 2026): the page draws its own focus
        if (Build.VERSION.SDK_INT >= 26) defaultFocusHighlightEnabled = false
        overScrollMode = View.OVER_SCROLL_NEVER
        isVerticalScrollBarEnabled = false
        isHorizontalScrollBarEnabled = false
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.mediaPlaybackRequiresUserGesture = false
        settings.cacheMode = WebSettings.LOAD_DEFAULT
        settings.textZoom = 100
        // A video with no picture yet (a wallpaper clip starting again or let go, back from an app) showed the
        // WebView's own placeholder for a moment: a grey screen with a round play button. Nothing instead.
        // JavaScript's dialogs stay off, as they were with no client.
        webChromeClient = object : android.webkit.WebChromeClient() {
            override fun getDefaultVideoPoster(): Bitmap = Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888)
            override fun onJsAlert(view: WebView, url: String?, message: String?, result: android.webkit.JsResult): Boolean { result.cancel(); return true }
            override fun onJsConfirm(view: WebView, url: String?, message: String?, result: android.webkit.JsResult): Boolean { result.cancel(); return true }
            override fun onJsPrompt(view: WebView, url: String?, message: String?, defaultValue: String?, result: android.webkit.JsPromptResult): Boolean { result.cancel(); return true }
            override fun onJsBeforeUnload(view: WebView, url: String?, message: String?, result: android.webkit.JsResult): Boolean { result.confirm(); return true }
        }
        // a bridge served over https (#403): without this the WebView blocks the page's http://tvos.invalid
        // pictures (app icons, Keep watching, photos) before shouldInterceptRequest can answer them
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        addJavascriptInterface(Native(), "TVOS")
        addJavascriptInterface(HaPage(this@MainActivity, this), "TVHA")   // smart home, see HaPage.kt
        addJavascriptInterface(MatterPage(this@MainActivity, this), "TVMATTER")   // Matter devices, see MatterPage.kt
        addJavascriptInterface(Updater.Page(this@MainActivity, this), "TVUP")   // updates from GitHub releases, see Updater.kt
        webViewClient = object : WebViewClient() {
            override fun onPageCommitVisible(view: WebView, url: String) {
                if (loadFailed || !url.startsWith("http")) return
                pageDrawn = true
                removeStarting()
                removeFallback()
                view.visibility = View.VISIBLE
            }

            override fun onPageFinished(view: WebView, url: String) {
                if (!loadFailed && url.startsWith("http")) {
                    pageReady = true
                    removeStarting()
                    if (!resumed && (view as? HomeWebView)?.aerials == true) js("window.couchAway && couchAway(true)")   // loaded behind an app, the clips on (away.js)
                    removeFallback()
                    view.visibility = View.VISIBLE
                    view.requestFocus()
                    WakeMask.homeChanged()
                    // the live page is up: bring the saved copy up to date if the page changed
                    if (!offline) prefs.getString("bridge", null)?.let { b -> io.execute { syncOffline(b) } }
                }
            }

            override fun onReceivedError(view: WebView, req: WebResourceRequest, err: WebResourceError) {
                if (req.isForMainFrame) pageFailed()
            }

            override fun onReceivedHttpError(view: WebView, req: WebResourceRequest, res: WebResourceResponse) {
                if (req.isForMainFrame && res.statusCode >= 500) pageFailed()
            }

            // Only the home page itself may navigate (its restart() after a look or Home settings
            // change, #185); anything on another host or path is refused.
            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                val here = view.url?.let { Uri.parse(it) } ?: return true
                return !(req.isForMainFrame && req.url.host == here.host && req.url.port == here.port &&
                    req.url.path?.startsWith("/tv/") == true)
            }

            override fun shouldInterceptRequest(view: WebView, req: WebResourceRequest): WebResourceResponse? {
                val u = req.url
                if (u.host == OFFLINE_HOST) return offlineFile(u.path ?: "")
                if (u.host != "tvos.invalid") return null
                if (u.pathSegments.firstOrNull() == "webdata") {
                    // the web widgets' relay (WebData.kt): news feeds and share prices, by id only
                    val (code, body) = WebData.answer(u)
                    return WebResourceResponse("application/json", "utf-8", code, if (code == 200) "OK" else "Error",
                        mapOf("Cache-Control" to "no-store", "Access-Control-Allow-Origin" to "*"), ByteArrayInputStream(body.toByteArray(Charsets.UTF_8)))
                }
                if (u.pathSegments.firstOrNull() == "photo") {
                    // the household's own photos (Home settings), copied in by the file picker
                    val f = photoFile(u.lastPathSegment ?: "") ?: return null
                    return WebResourceResponse("image/jpeg", null, f.inputStream()).apply {
                        responseHeaders = mapOf("Cache-Control" to "max-age=86400")
                    }
                }
                if (u.pathSegments.firstOrNull() == "bing-daily-photo") {
                    val image = bingDailyPhoto.open(u.lastPathSegment.orEmpty()) ?: return null
                    return WebResourceResponse("image/jpeg", null, image).apply {
                        responseHeaders = mapOf("Cache-Control" to "max-age=86400")
                    }
                }
                if (u.pathSegments.firstOrNull() == "art") {
                    // ?w=: the width the page draws it at, twice over (app.js artFor); else ART_MAX_W
                    val w = Regex("[?&]w=(\\d{2,4})").find(u.toString())?.groupValues?.get(1)?.toIntOrNull()?.coerceIn(160, ART_MAX_W) ?: ART_MAX_W
                    val b = watchNextArt(u.lastPathSegment ?: "", w) ?: return null
                    return WebResourceResponse("image/jpeg", null, ByteArrayInputStream(b)).apply {
                        responseHeaders = mapOf("Cache-Control" to "max-age=86400")
                    }
                }
                val pkg = u.lastPathSegment ?: return null
                val isIcon = u.pathSegments.firstOrNull() == "icon"
                // your own picture for this app, when app-icons.sh put one there (CustomArt.kt); no-cache,
                // so a new picture shows the next time the page loads
                CustomArt.find(getExternalFilesDir("custom"), if (isIcon) "icons" else "banners", pkg)?.let { f ->
                    return WebResourceResponse(CustomArt.mime(f), null, f.inputStream()).apply {
                        responseHeaders = mapOf("Cache-Control" to "no-cache", "Access-Control-Allow-Origin" to "*")
                    }
                }
                val img = (if (isIcon) iconImage(pkg) else bannerImage(pkg)) ?: return null
                return WebResourceResponse(if (isIcon) "image/png" else "image/jpeg", null, ByteArrayInputStream(img)).apply {
                    // CORS: the page cuts each icon's glyph out on a canvas for Glass app icons
                    // (clearicon.js), and the page is served from another host
                    responseHeaders = mapOf("Cache-Control" to "max-age=86400", "Access-Control-Allow-Origin" to "*")
                }
            }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                // The page crashed or was killed for memory. Drop it, and start it again once the home is in
                // front: started behind another app, a new page takes its 64 to 97 MB back (#292) just when
                // Android is short of memory. onResume starts it.
                root.removeView(view)
                view.destroy()
                web = null
                pageReady = false
                if (resumed) connect() else pageGone = true
                return true
            }
        }
    }

    private fun pageFailed() {
        if (loadFailed) return
        loadFailed = true
        pageReady = false
        web?.visibility = View.INVISIBLE
        web?.stopLoading()
        if (!offline && hasOffline()) main.post { showOffline() } else showFallback()
        later(3000)
    }

    /**
     * A new WebView, the bridge looked for again and the page loaded from scratch, with nothing kept
     * from the old one (its cache included), so changes on the computer show without a force-stop.
     */
    private fun restartPage() {
        main.removeCallbacks(retry)
        web?.let { root.removeView(it); it.clearCache(true); it.destroy() }
        web = null
        pageReady = false
        loadFailed = false
        offline = false
        connect()
    }

    // ---------------------------------------------------------------- the saved copy 

    private val offlineDir get() = java.io.File(filesDir, "offline/web")

    private fun hasSynced() = java.io.File(offlineDir, "index.html").isFile

    /** The copy of the home built into the app (assets/www/tv, from tv-home/web at build time). */
    private val hasBundled by lazy {
        try { assets.list(BUNDLED)?.contains("index.html") == true } catch (e: Exception) { false }
    }

    private fun hasOffline() = hasSynced() || hasBundled

    /** The bridge's latest copy when there is a bridge, else the one built into the app. */
    private fun useSynced() = !alone() && hasSynced()

    /**
     * The home page with no computer: the copy last taken from the bridge (option B with the
     * computer off), or the copy built into the app (option A, or B before the bridge first answered).
     */
    private fun showOffline() {
        if (!hasOffline()) { showFallback(); return }
        val w = webView() ?: return
        loadFailed = false
        offline = true
        val tv = prefs.getString("tv", null)
        w.loadUrl("http://$OFFLINE_HOST/tv/index.html?offline=1" + (if (alone()) "&alone=1" else "") +
            if (tv.isNullOrEmpty()) "" else "&tv=$tv")
    }

    /** Copies the bridge's home page files when they changed (the bridge's fingerprint says so). */
    private fun syncOffline(base: String) {
        try {
            val m = JSONObject(fetchText("$base/tv/manifest.json"))
            val version = m.getString("version")
            // looked at again after an app update too: the copy leans on the pictures built into the app (inApp)
            if (version == prefs.getString("offline_version", null) && prefs.getInt("offline_app", 0) == BuildConfig.VERSION_CODE && hasSynced()) return
            val tmp = java.io.File(filesDir, "offline/new").apply { deleteRecursively(); mkdirs() }
            val files = m.getJSONArray("files")
            for (i in 0 until files.length()) {
                val rel = files.getJSONObject(i).getString("path")
                if (rel.contains("..")) continue
                if (inApp(rel, files.getJSONObject(i).optLong("size", -1L))) continue
                val out = java.io.File(tmp, rel).apply { parentFile?.mkdirs() }
                val c = URL("$base/tv/$rel").openConnection() as HttpURLConnection
                c.connectTimeout = 3000
                c.readTimeout = 15000
                try {
                    if (c.responseCode !in 200..299) return   // half a copy is no copy: keep the old one
                    c.inputStream.use { inp -> out.outputStream().use { inp.copyTo(it) } }
                } finally {
                    c.disconnect()
                }
            }
            offlineDir.deleteRecursively()
            if (tmp.renameTo(offlineDir)) prefs.edit().putString("offline_version", version).putInt("offline_app", BuildConfig.VERSION_CODE).apply()
        } catch (e: Exception) {
            // try again the next time the live page loads
        }
    }

    /**
     * A picture, clip or font of the bridge's home that this app already has inside it, the same name and size: not kept a
     * second time (about 30 of the copy's 36 MB, and as much less to fetch each time the home changes). offlineFileRaw
     * takes it from the app. Never for the page's own code and settings, which are always the bridge's.
     */
    private fun inApp(rel: String, size: Long): Boolean {
        if (size <= 0 || rel.substringAfterLast('.', "").lowercase() !in setOf("jpg", "jpeg", "png", "webp", "mp4", "woff2")) return false
        return try { assets.open("$BUNDLED/$rel").use { it.available().toLong() == size } } catch (e: Exception) { false }
    }

    private fun fetchText(url: String): String {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 3000
        c.readTimeout = 8000
        try {
            return c.inputStream.bufferedReader().readText()
        } finally {
            c.disconnect()
        }
    }

    // a debug build made with -PstudioTestUrl points the page's design_store at the same test site (AccountLink.testStoreBase)
    private fun offlineFile(path: String): WebResourceResponse {
        val r = offlineFileRaw(path)
        val line = AccountLink.testStoreLine(AccountLink.testStoreBase())
        if (line.isEmpty() || path.removePrefix("/tv/") != "config.js" || r.statusCode != 200) return r
        val text = r.data.bufferedReader().readText() + line
        return WebResourceResponse("application/javascript", "utf-8", ByteArrayInputStream(text.toByteArray()))
    }

    private fun offlineFileRaw(path: String): WebResourceResponse {
        val rel = path.removePrefix("/tv/").ifEmpty { "index.html" }
        val notFound = { WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), ByteArrayInputStream(ByteArray(0))) }
        if (rel.contains("..")) return notFound()
        val synced = useSynced()
        // The settings: the bridge's (in its copy) when there is a bridge, else what apply.sh
        // passed from config.json, else the defaults built into the app.
        val given = prefs.getString("config", null)
        if (rel == "config.js" && given != null && (!synced || !java.io.File(offlineDir, rel).isFile)) {
            val js = "window.COUCH_CONFIG = $given;\n".toByteArray()
            return WebResourceResponse("application/javascript", "utf-8", ByteArrayInputStream(js))
        }
        val type = mimeFor(rel.substringAfterLast('.', ""))
        val text = type.startsWith("text/") || type.endsWith("javascript") || type.endsWith("json")
        if (!synced) {
            return try {
                WebResourceResponse(type, if (text) "utf-8" else null, assets.open("$BUNDLED/$rel"))
            } catch (e: Exception) {
                notFound()
            }
        }
        val f = java.io.File(offlineDir, rel)
        // not in the copy: a picture the app has itself (inApp)
        if (!f.isFile) return if (text) notFound() else try { WebResourceResponse(type, null, assets.open("$BUNDLED/$rel")) } catch (e: Exception) { notFound() }
        return WebResourceResponse(type, if (text) "utf-8" else null, f.inputStream())
    }

    private fun mimeFor(ext: String): String {
        val type = when (ext.lowercase()) {
            "html" -> "text/html"
            "js" -> "application/javascript"
            "css" -> "text/css"
            "json" -> "application/json"
            "jpg", "jpeg" -> "image/jpeg"
            "png" -> "image/png"
            "webp" -> "image/webp"
            "mp4" -> "video/mp4"   // a scene's own clip (home.my_scenes[].video), a design's loop (background.video)
            "webm" -> "video/webm"
            "svg" -> "image/svg+xml"
            "woff2" -> "font/woff2"
            else -> "application/octet-stream"
        }
        return type
    }

    private fun js(code: String) {
        web?.takeIf { pageReady }?.evaluateJavascript(code, null)
    }

    // ---------------------------------------------------------------- what the page can ask for

    inner class Native {
        /** Whether the aerial clips can be played natively under the page (AerialLayer.kt). */
        @JavascriptInterface
        fun aerialNative(): Boolean = !aerialNativeOff && aerialFolder() != null && Build.VERSION.SDK_INT >= 26
        @JavascriptInterface
        fun aerialNativeStart(cfg: String) { main.post { startNativeAerials(cfg) } }
        /** The page holds the native clip (a dark screen, the ambient clock) or lets it go on. */
        @JavascriptInterface
        fun aerialNativeHold(why: String, on: Boolean) { aerialLayer?.hold(why, on) }
        /** The glass panels' outlines for the native frost: "x,y,w,h,r;..." in the page's device pixels. */
        @JavascriptInterface
        fun aerialFrost(rects: String) { aerialLayer?.frost(rects) }
        @JavascriptInterface
        fun aerialDebug(cmd: String): String = if (BuildConfig.WEB_DEBUG) aerialLayer?.debug(cmd) ?: "none" else ""
        @JavascriptInterface
        fun aerialFrostFade(to: Float, ms: Int) { aerialLayer?.frostFade(to, ms.toLong()) }
        @JavascriptInterface
        fun fotmobScores(): String = fotMobScores.current()
        /** Live now (home.twitch_live): which of the household's Twitch channels are streaming. */
        @JavascriptInterface
        fun twitchLive(settings: String): String = twitchLive.current(settings)
        /** Aerial backgrounds (home.aerials): the clips in the folder the settings name, as JSON ([] when off or unreadable). */
        @JavascriptInterface
        fun aerials(): String = aerialFolder()?.let { Aerials.list(it) } ?: "[]"
        /** Aerial backgrounds: where the page reads the clips (AerialServer, this TV only), or "" when off. */
        @JavascriptInterface
        fun aerialBase(): String = if (aerialFolder() == null) "" else aerialServer.base() ?: ""
        /** Live now: open a link in an app started afresh on its own home, so Back from the stream lands there. */
        @JavascriptInterface
        fun openLinkOverApp(uri: String, pkg: String): Boolean = openOverApp(uri, pkg)
        @JavascriptInterface
        fun spotifyMusic(): String = spotifyPlayer.current()

        @JavascriptInterface
        fun spotifyKey(command: String): Boolean = spotifyPlayer.key(command)

        /** Media session access given (Couch TV Setup grants it from the computer): Now playing for any music app, no computer after. */
        @JavascriptInterface
        fun musicAccess(): Boolean = spotifyPlayer.access()

        @JavascriptInterface
        fun dailyBingPhoto(): String = bingDailyPhoto.current()
        @JavascriptInterface
        fun apps(): String {
            val out = JSONArray()
            for ((ri, label) in appList()) {
                val ai = ri.activityInfo
                out.put(JSONObject().apply {
                    put("package", ai.packageName)
                    put("label", label)
                    put("hasBanner", ai.banner != 0 || ai.applicationInfo.banner != 0)
                    if (ai.packageName in otherPkgs) put("other", true)
                })
            }
            return out.toString()
        }

        /** This app can list apps not made for TV: the page shows the switch only then. */
        @JavascriptInterface
        fun otherApps(): Boolean = true

        @JavascriptInterface
        fun launch(pkg: String): Boolean = launchPackage(pkg)

        /** The aerial clip is let go as an app opens: the still of its frame (Aerials.poster) for the copy of the
         *  home laid over the page (copyHomeThen), or "" when its still is not ready (black there instead). */
        @JavascriptInterface
        fun aerialStill(name: String) {
            val dir = aerialFolder() ?: return
            stillOn = true
            val gen = ++groundGen
            // no still ready for this clip (it has only just started): the copy is laid over the home all the
            // same, black where the page's background is (without it, the app closing behind showed through)
            if (name.isEmpty()) { stillBmp = null; return }
            // until a copy of the home itself is taken (postLaunch), the still, dimmed about as the page dims it
            Thread {
                val src = runCatching { Aerials.poster(dir, name, cacheDir)?.let { android.graphics.BitmapFactory.decodeFile(it.path) } }.getOrNull()
                    ?: return@Thread
                val bmp = src.copy(Bitmap.Config.ARGB_8888, true).also { src.recycle() }
                Canvas(bmp).drawColor(Color.argb(70, 0, 0, 0))
                // kept for the copy (copyHomeThen); swapping the window's background here, as the app opened,
                // showed one flat grey frame on a Shield
                main.post { if (gen == groundGen) stillBmp = bmp }
            }.start()
        }

        /**
         * An app is about to open over a playing clip, paused on the frame it is on (app.js aerialLeaveOnFrame): the
         * app opens at once, and the copy of the home for the way back is made over that frame meanwhile
         * (copyUiThen). "" when nothing opened after all.
         */
        @JavascriptInterface
        fun leaveOnFrame(name: String, atSec: Double) { leaveFrame = if (name.isEmpty()) null else name to atSec }

        /** The next app start waits this long (up to 250 ms): see launchHoldMs. */
        @JavascriptInterface
        fun holdLaunch(ms: Int) { launchHoldMs = ms.toLong() }

        /** Back from an app, the aerial clip is fading in (app.js aerialReveal): the page has been drawing steadily for a
         *  few frames by then, so the copy of the home laid over it (coverWith) can go now rather than hide the clip's
         *  first moments of motion; otherwise it goes as before, a moment after the page first draws (uncoverWhenDrawn). */
        @JavascriptInterface
        fun aerialShown() { main.post { if (resumed) uncover() } }

        /** This launcher relays the web widgets' sources (WebData.kt, http://tvos.invalid/webdata). */
        @JavascriptInterface
        fun webData(): Boolean = true

        /** The phone's Home settings page on this TV with no computer (PhoneServer.kt): its address with a
         *  pairing code, for Home settings' QR and Hold OK, Edit on your phone. "null": no page here. */
        @JavascriptInterface
        fun phoneLink(): String = phone?.link(PhoneServer.lanAddress())?.toString() ?: "null"

        /** Opens an http(s) web link in the TV's browser (used by custom cards with a url). */
        @JavascriptInterface
        fun openUrl(url: String): Boolean {
            if (!url.startsWith("http://") && !url.startsWith("https://")) return false
            return try {
                val uri = Uri.parse(url)
                if (uri.host.isNullOrEmpty()) return false
                val intent = Intent(Intent.ACTION_VIEW, uri).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                if (intent.resolveActivity(packageManager) == null) false else start(intent)
            } catch (e: Exception) {
                false
            }
        }

        /** The TV's own 12 or 24 hour setting (System, Date and time), so the clock follows it until Home settings picks one (#221). */
        @JavascriptInterface
        fun is24Hour(): Boolean = android.text.format.DateFormat.is24HourFormat(this@MainActivity)

        /** Is the TV saving power (Android's power save mode)? A design's video background then keeps its still picture (bg-video.js). */
        @JavascriptInterface
        fun powerSave(): Boolean = try {
            getSystemService(android.os.PowerManager::class.java)?.isPowerSaveMode ?: false
        } catch (e: Exception) {
            false
        }

        /** Is couch-tv the home? "held", "google_tv" (explain the Home button watch) or "ask" (HomeRole.kt, #98). */
        @JavascriptInterface
        fun homeState(): String = HomeRole.state(this@MainActivity)

        /** Step 1's plain "When you switch the TV on" line (WakeRules.switchOnLine): what this TV will really do. */
        @JavascriptInterface
        fun switchOnLine(): String = try {
            val google = runCatching { packageManager.getPackageInfo(WakeRules.GOOGLE_TV_HOME, 0); true }.getOrDefault(false)
            WakeRules.switchOnLine(WakeReturn.means(this@MainActivity), google, WakeReturn.enabled(this@MainActivity))
        } catch (e: Exception) { "" }

        /** Home settings, Open Couch TV when the TV comes on (WakeReturn): is it on? */
        @JavascriptInterface
        fun wakeOn(): Boolean = WakeReturn.enabled(this@MainActivity)

        /** Home settings, This TV, Running: is a computer with Couch TV Setup looking after this TV right now (couchtv_helper_seen is fresh) and the TV's own switch On? With the switch Off nothing opens Couch TV, so the row must not say it does. */
        @JavascriptInterface
        fun helperSeen(): Boolean = runCatching { WakeReturn.helperFresh(this@MainActivity) && WakeReturn.enabled(this@MainActivity) }.getOrDefault(false)

        @JavascriptInterface
        fun setWakeOn(on: Boolean): Boolean {
            WakeReturn.setEnabled(this@MainActivity, on)
            if (on) runCatching { FireWatch.clearDeclined(this@MainActivity) }   // asked for again: the watch is wanted again (row 24)
            return on
        }

        /** Home settings, Keep debugging on (KeepDebugging): null-safe "on", "off", or "" where a computer never granted it. */
        @JavascriptInterface
        fun debugKeep(): String = runCatching {
            if (!KeepDebugging.granted(this@MainActivity)) "" else if (KeepDebugging.wanted(this@MainActivity)) "on" else "off"
        }.getOrDefault("")

        @JavascriptInterface
        fun setDebugKeep(on: Boolean): Boolean { KeepDebugging.setWanted(this@MainActivity, on); return on }

        /** Home settings, Private DNS (PrivateDns): the row's state as JSON, or "" where a computer never granted it. */
        @JavascriptInterface
        fun privateDns(): String = runCatching { PrivateDns.status(this@MainActivity) }.getOrDefault("")

        /** Someone's pick on the TV: "off", "adguard", "controld" or a hostname. Answers "", "bad", "same" or "checking" (PrivateDns.request). */
        @JavascriptInterface
        fun setPrivateDns(value: String?): String = runCatching { PrivateDns.request(this@MainActivity, value) }.getOrDefault("")

        /** Asks Android to make couch-tv the home (its own chooser). False when this TV has none. */
        @JavascriptInterface
        fun requestHome(): Boolean {
            main.post { if (!HomeRole.request(this@MainActivity)) js("window.tv && tv.homeAnswered && tv.homeAnswered(false)") }
            return true
        }

        /** Android's Watch Next list (what each app says you are in the middle of), as JSON. */
        @JavascriptInterface
        fun watchNext(): String = watchNextCache ?: readWatchNext().toString().also { watchNextCache = it }   // the first ask reads; later ones answer at once

        /** The recommendation cards apps post as notifications (AppPicks), as JSON. Empty until notification access is granted. */
        @JavascriptInterface
        fun appPicks(): String = readAppPicks().toString()

        /** Opens one Watch Next item (its row id) in the app that owns it. */
        @JavascriptInterface
        fun openWatchNext(id: String): Boolean = openWatchNextItem(id)

        /** Kids mode with no computer (docs/CONFIG.md): open a show's own link (an intent:// or app
         *  link that home-config.py looked up) in the app it belongs to, and only that app. False if
         *  the app is not on this TV or will not take the link; the page then opens the app itself. */
        @JavascriptInterface
        fun openLink(uri: String, pkg: String): Boolean = openShowLink(uri, pkg)

        /** Hide a Watch Next card on this TV only: its id and package|title are remembered, the app's own row is never touched. */
        @JavascriptInterface
        fun dismissWatchNext(id: String, pkg: String, title: String): Boolean =
            dismissWatchNextItem(id, pkg, title)

        @JavascriptInterface
        fun canSleep(): Boolean = true

        @JavascriptInterface
        fun setSleepTimer(minutes: Int): Boolean = setNativeSleepTimer(minutes)

        @JavascriptInterface
        fun getSleepRemainingMinutes(): Int = getNativeSleepMinutes()

        @JavascriptInterface
        fun openSettings(): Boolean = startSettings(tvSettingsIntent())

        /** Holding OK on an app, "Uninstall": Android's own remove dialog. Never ourselves.
         *  On TVs with no remove dialog, falls back to the app's details screen (it has Uninstall).
         *  startActivity runs here with its own try/catch (start() posts async and can't report a
         *  miss), so a missing remove dialog falls back cleanly instead of throwing on the main thread. */
        @JavascriptInterface
        fun uninstall(pkg: String): Boolean {
            if (pkg.isBlank() || pkg == packageName) return false
            main.post {
                val del = Intent(Intent.ACTION_DELETE, Uri.parse("package:$pkg")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                try {
                    startActivity(del)
                } catch (e: Exception) {
                    try {
                        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg"))
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    } catch (e2: Exception) {}
                }
            }
            return true
        }

        /** The navigation "tick": Android's own system sound effect, the same call other TV
         *  launchers make (AudioManager.playSoundEffect, Effect_Tick.ogg on most TVs).
         *  It follows the TV's "system sounds" switch. dir: 1 up, 2 down, 3 left, 4 right, 0 OK. */
        @JavascriptInterface
        fun tick(dir: Int): Boolean = try {
            val am = getSystemService(AUDIO_SERVICE) as android.media.AudioManager
            am.playSoundEffect(when (dir) {
                1 -> android.media.AudioManager.FX_FOCUS_NAVIGATION_UP
                2 -> android.media.AudioManager.FX_FOCUS_NAVIGATION_DOWN
                3 -> android.media.AudioManager.FX_FOCUS_NAVIGATION_LEFT
                4 -> android.media.AudioManager.FX_FOCUS_NAVIGATION_RIGHT
                else -> android.media.AudioManager.FX_KEY_CLICK
            })
            true
        } catch (e: Exception) {
            false
        }

        /** Holding OK on an app, "App info": Android's app details screen for that package. */
        @JavascriptInterface
        fun appInfo(pkg: String): Boolean {
            if (pkg.isBlank()) return false
            return start(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg")))
        }

        @JavascriptInterface
        fun version(): String = BuildConfig.VERSION_NAME

        /** Total memory in MB (0 if unknown), sent with a design fetch only (design-code.js, TvReport.kt). */
        @JavascriptInterface
        fun memoryMb(): Int = TvReport.memoryMb(this@MainActivity)

        /** The kind of TV (platform, sdk, memMb, res, model) as JSON, sent with a design fetch only (TvReport.profileJson). */
        @JavascriptInterface
        fun tvProfile(): String = TvReport.profileJson(this@MainActivity)

        // Couch TV Setup's link to the account (AccountLink.kt). The page only learns whether there is one,
        // never the link itself; the design code Setup brought is handed over until the page says it is done.
        @JavascriptInterface
        fun accountLinked(): Boolean = AccountLink.linked(AccountLink.kv(this@MainActivity))

        @JavascriptInterface
        fun setupDesignCode(): String = AccountLink.pendingCode(AccountLink.kv(this@MainActivity), System.currentTimeMillis()) ?: ""

        @JavascriptInterface
        fun setupDesignDone() = AccountLink.codeDone(AccountLink.kv(this@MainActivity))

        @JavascriptInterface
        fun unlinkAccount(): Boolean {
            val kv = AccountLink.kv(this@MainActivity)
            val had = AccountLink.token(kv)
            AccountLink.unlink(kv)
            had?.let { AccountLink.letGo(it) }
            return true
        }

        // Setup asked for a look while this page was not ready: true once, then false
        @JavascriptInterface
        fun checkInboxPending(): Boolean = takeCheckPending()

        // The account's TV inbox, asked from here so the link never reaches the page: the answer (a checked
        // code and title, or a state) comes back through tv.accountInbox. False: no link, or a look is running.
        @JavascriptInterface
        fun accountInbox(): Boolean {
            val kv = AccountLink.kv(this@MainActivity)
            if (!AccountLink.linked(kv) || !inboxBusy.compareAndSet(false, true)) return false
            io.execute {
                val r = try { AccountLink.inbox(kv) } finally { inboxBusy.set(false) }
                main.post { js("window.tv && tv.accountInbox && tv.accountInbox(" + JSONObject.quote(r.toString()) + ")") }
            }
            return true
        }

        // The pool's readings or a switch, through the account (AccountLink.pool, lane C). The link never reaches the page;
        // the answer comes back through tv.accountPool. False: no link, or the page asked for something else.
        @JavascriptInterface
        fun accountPool(arg: String?): Boolean {
            val kv = AccountLink.kv(this@MainActivity)
            if (!AccountLink.linked(kv) || AccountLink.poolBody(arg) == null) return false
            io.execute {
                val r = AccountLink.pool(kv, arg)
                main.post { js("window.tv && tv.accountPool && tv.accountPool(" + JSONObject.quote(r.toString()) + ")") }
            }
            return true
        }

        /** Home settings, About, Restart home: what a force-stop and Home would do, from the remote. */
        @JavascriptInterface
        fun restartHome() {
            main.post { restartPage() }
        }

        // The TV's own input list (HDMI and the rest), for the Input quick button when there is no
        // bridge to press the TV_INPUT key. Only where the TV has a screen for it.
        @JavascriptInterface
        fun canOpenInputs(): Boolean = inputsIntent() != null || passthroughInputs().isNotEmpty()

        @JavascriptInterface
        fun openInputs(): Boolean = inputsIntent()?.let { start(it) } ?: false

        // Screen off / Audio-only mode: drops window backlight override to 0f on Android TV
        // while soundscapes, Spotify or background media continue playing.
        @JavascriptInterface
        fun setScreenOff(off: Boolean): Boolean {
            main.post {
                try {
                    val lp = window.attributes
                    lp.screenBrightness = if (off) 0.0f else WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
                    window.attributes = lp
                } catch (e: Exception) {
                    android.util.Log.w("couch-tv", "setScreenOff failed: $e")
                }
            }
            return true
        }

        // The TV's screensaver: Google TV's Ambient mode, where the source and the Google Photos
        // albums are chosen. The dream service only lets the system start a dream, so the TV is
        // asked to nap in a few seconds instead and brings its own screensaver up.
        @JavascriptInterface
        fun canStartScreensaver(): Boolean = screensaverReady()

        @JavascriptInterface
        fun startScreensaver(): Boolean = startAmbientNow() || openAmbientSettings()

        /** Google TV's Ambient mode settings: the source, and the Google Photos albums. */
        @JavascriptInterface
        fun openAmbientSettings(): Boolean {
            val i = Intent(AMBIENT_SETTINGS)
            if (packageManager.resolveActivity(i, 0) == null) return false
            return start(i)
        }

        /**
         * The TV's own inputs for couch-tv's Input menu (#30): every HDMI port and other passthrough
         * input Android lists, with the TV's own name for it (a renamed port, or "HDMI 3 (eARC)" where
         * the maker labels it so) and, behind it, the devices HDMI-CEC found (a console's name). Android
         * has no public way to read ARC or eARC, so that shows only where the TV's own label says it.
         * JSON: [{id, label, type, devices: [..]}]. An empty list means the TV lists none.
         */
        @JavascriptInterface
        fun tvInputs(): String {
            val out = JSONArray()
            val all = passthroughInputs()
            val ports = all.filter { it.parentId == null }
            for (p in ports) {
                val devices = JSONArray()
                all.filter { it.parentId == p.id }.forEach { c -> inputLabel(c)?.let { devices.put(it) } }
                out.put(JSONObject().apply {
                    put("id", p.id)
                    put("label", inputLabel(p) ?: "")
                    put("type", when (p.type) {
                        TvInputInfo.TYPE_HDMI -> "hdmi"
                        TvInputInfo.TYPE_COMPONENT -> "component"
                        TvInputInfo.TYPE_COMPOSITE -> "composite"
                        TvInputInfo.TYPE_DISPLAY_PORT -> "displayport"
                        TvInputInfo.TYPE_VGA -> "vga"
                        TvInputInfo.TYPE_SVIDEO -> "svideo"
                        TvInputInfo.TYPE_SCART -> "scart"
                        TvInputInfo.TYPE_DVI -> "dvi"
                        else -> "other"
                    })
                    put("devices", devices)
                })
            }
            return out.toString()
        }

        /**
         * Switch the TV to one input: Android's passthrough channel for it, which the TV's own input
         * app plays. On Fire TV, try scoping the passthrough intent to the input's own package first
         * so Amazon's Live TV app does not swallow it (#265). If nothing on this TV takes that, its
         * input list screen instead (false: neither).
         */
        @JavascriptInterface
        fun openInput(id: String): Boolean {
            if (id.isBlank()) return false
            val uri = TvContract.buildChannelUriForPassthroughInput(id)
            if (FireWatch.connected && id.contains('/')) {
                val inputPkg = id.substringBefore('/')
                if (inputPkg.isNotBlank()) {
                    val direct = Intent(Intent.ACTION_VIEW, uri).setPackage(inputPkg)
                    if (packageManager.resolveActivity(direct, 0) != null && start(direct)) return true
                }
            }
            val view = Intent(Intent.ACTION_VIEW, uri)
            val handler = packageManager.resolveActivity(view, 0)
            // Fire OS: only Amazon's Live TV answers the passthrough link, and it opens its channel
            // settings (the scan) instead of the HDMI port. Say no, so the page asks the bridge, which
            // presses the TV's HDMI key over ADB (bridge/agentic.py, fire_hdmi_key).
            if (handler?.activityInfo?.packageName == FIRE_LIVE_TV) return false
            if (handler != null) return start(view)
            return inputsIntent()?.let { start(it) } ?: false
        }

        /** The TV's Bluetooth or network settings, for the Input menu (falls back to all Settings). */
        @JavascriptInterface
        fun openSettingsScreen(which: String): Boolean {
            // Google TV has no Bluetooth settings action: open its Remotes and accessories screen instead,
            // which only opens for an app with the secure settings grant apply.sh gives.
            if (which == "bluetooth" && !FireWatch.connected &&
                packageManager.resolveActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS), 0) == null &&
                checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") == PackageManager.PERMISSION_GRANTED) {
                val acc = Intent("android.settings.SLICE_SETTINGS")
                    .putExtra("slice_uri", "content://com.android.tv.settings.accessories.sliceprovider/general")
                    .putExtra("slice_title", "Remotes and accessories")
                if (packageManager.resolveActivity(acc, 0) != null && startSettings(acc)) return true
            }
            val actions = when (which) {
                "bluetooth" -> listOf(Settings.ACTION_BLUETOOTH_SETTINGS)
                "network" -> listOf(Settings.ACTION_WIFI_SETTINGS, Settings.ACTION_WIRELESS_SETTINGS)
                else -> emptyList()
            } + Settings.ACTION_SETTINGS
            // Fire OS: every Settings action goes through Amazon's home, which the Home button watch puts
            // couch-tv back over (#75). With the watch on, open Fire OS's own Settings screen by name.
            val fire = if (FireWatch.connected) FireWatch.amazonSettings(packageManager) else null
            val i = fire ?: actions.asSequence().map { Intent(it) }.firstOrNull { packageManager.resolveActivity(it, 0) != null }
            return i?.let { startSettings(it) } ?: false
        }

        // The saved copy has its own web storage, so the page keeps what it needs offline here.
        @JavascriptInterface
        fun keep(key: String, value: String) {
            getSharedPreferences("page", MODE_PRIVATE).edit().putString(key, value).apply()
            if (key == "tvhome.order.tv" || key == OtherApps.SETTINGS_KEY) choicesSaved()
        }

        @JavascriptInterface
        fun kept(key: String): String? = getSharedPreferences("page", MODE_PRIVATE).getString(key, null)

        // couch-tv Studio's Batteries widget (Batteries.kt): the paired remotes and controllers and their charge
        @JavascriptInterface
        fun batteries(): String = Batteries.read(this@MainActivity)

        // couch-tv Studio's VPN widget (Vpn.kt): "on", "off" or "" when Android could not tell
        @JavascriptInterface
        fun vpn(): String = Vpn.state(this@MainActivity)

        // Android 12 and newer: Android's own "Nearby devices" question, once, from the widget's OK
        @JavascriptInterface
        fun askBatteries(): Boolean {
            if (Batteries.allowed(this@MainActivity)) return true
            runOnUiThread { try { requestPermissions(arrayOf(android.Manifest.permission.BLUETOOTH_CONNECT), 78) } catch (e: Exception) {} }
            return false
        }

        // couch-tv Studio's home widgets (AtHome.kt): the things typed at home go in their own store,
        // left out of Android's backups, never in the page's storage
        @JavascriptInterface
        fun keepPrivate(key: String, value: String) {
            AtHome.prefs(this@MainActivity).edit().putString(key, value).apply()
        }

        @JavascriptInterface
        fun keptPrivate(key: String): String? = AtHome.prefs(this@MainActivity).getString(key, null)

        // the Agenda's calendar, read off the page's thread and answered through tv.calendarText
        @JavascriptInterface
        fun calendar(url: String, id: String) {
            if (!Regex("[A-Za-z0-9]{1,40}").matches(id)) return
            Thread {
                val (ok, text) = AtHome.calendar(url)
                main.post { js("window.tv && tv.calendarText && tv.calendarText(" + JSONObject.quote(id) + "," + ok + "," + JSONObject.quote(text) + ")") }
            }.start()
        }

        // today's screen time (Android's usage numbers), once usage access is allowed
        @JavascriptInterface
        fun screenTime(): String = AtHome.screenTime(this@MainActivity) { pkg ->
            try { packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString() } catch (e: Exception) { pkg }
        }

        @JavascriptInterface
        fun openUsageAccess(): Boolean = AtHome.usageAccessIntent(this@MainActivity)?.let { start(it) } ?: false

        // Home settings, "Your photos": the TV's own file picker, where it has one. Many Android TV
        // and Google TV builds ship without one, and then the page offers a web address instead.
        @JavascriptInterface
        fun canPickPhotos(): Boolean = pickIntent() != null

        @JavascriptInterface
        fun pickPhotos(): Boolean {
            val i = pickIntent() ?: return false
            main.post {
                try {
                    startActivityForResult(i, PICK_PHOTOS)
                } catch (e: Exception) {
                    js("window.tv && tv.photosAdded('[]')")
                }
            }
            return true
        }

        @JavascriptInterface
        fun removePhoto(name: String) {
            photoFile(name)?.delete()
        }

        // An account photo (Couch TV Studio, Phase 2): the page hands over the photo's id and the store's short lived link; this
        // copies the file into the TV's own photo folder as acc_<id>.jpg, so it keeps showing after the link runs out. Only our
        // store's private photo path over https, no redirects, a JPEG of at most 2 MB. Answers tv.accountPhotoFetched(id, ok).
        @JavascriptInterface
        fun fetchAccountPhoto(id: String, url: String) {
            if (!Regex("[0-9a-f]{24}").matches(id)) return
            if (!Regex("https://[a-z0-9-]{8,40}\\.supabase\\.co/storage/v1/object/sign/tvd-photos/[0-9a-f-]{36}/[0-9a-f]{24}\\.jpg\\?token=[A-Za-z0-9._-]+").matches(url)) return
            Thread {
                var ok = false
                val name = "acc_$id.jpg"
                val tmp = java.io.File(photoDir, "acc_$id.part")
                try {
                    val c = java.net.URL(url).openConnection() as java.net.HttpURLConnection
                    c.connectTimeout = 15000
                    c.readTimeout = 30000
                    c.instanceFollowRedirects = false
                    if (c.responseCode == 200) {
                        val max = 2 * 1024 * 1024
                        var total = 0
                        var first = ByteArray(0)
                        c.inputStream.use { input ->
                            tmp.outputStream().use { out ->
                                val buf = ByteArray(16 * 1024)
                                while (true) {
                                    val n = input.read(buf)
                                    if (n < 0) break
                                    if (total == 0) first = buf.copyOf(minOf(n, 3))
                                    total += n
                                    if (total > max) { total = -1; break }
                                    out.write(buf, 0, n)
                                }
                            }
                        }
                        val jpeg = first.size == 3 && first[0] == 0xFF.toByte() && first[1] == 0xD8.toByte() && first[2] == 0xFF.toByte()
                        if (total > 0 && jpeg) ok = tmp.renameTo(java.io.File(photoDir, name))
                    }
                } catch (e: Exception) {
                    ok = false
                }
                if (!ok) tmp.delete()
                main.post { js("window.tv && tv.accountPhotoFetched && tv.accountPhotoFetched('" + id + "', " + ok + ")") }
            }.start()
        }

        // ---------------- Spotify local media session ----------------
        @JavascriptInterface
        fun musicPlaying(playing: Boolean) {
            main.post {
                main.removeCallbacks(releaseMusicScreen)
                val keep = resumed && playing
                web?.keepScreenOn = keep
                if (keep) main.postDelayed(releaseMusicScreen, 20_000L)
            }
        }

        @JavascriptInterface
        fun spotifyState(): String {
            val listener = SpotifyMediaListener.instance
            listener?.lookAgain()
            return listener?.currentStateJson()?.toString() ?: JSONObject().apply {
                put("available", false)
                put("package", JSONObject.NULL)
                put("state", "stopped")
                put("has_permission", SpotifyMediaListener.hasNotificationAccess(this@MainActivity))
                put("listener_connected", SpotifyMediaListener.isListenerConnected())
            }.toString()
        }

        @JavascriptInterface
        fun spotifyControl(action: String, param: Long): Boolean {
            return SpotifyMediaListener.instance?.executeControl(action, param) ?: false
        }

        @JavascriptInterface
        fun spotifyHasPermission(): Boolean {
            return SpotifyMediaListener.hasNotificationAccess(this@MainActivity)
        }

        @JavascriptInterface
        fun spotifyOpenApp(): Boolean {
            return SpotifyMediaListener.instance?.openSessionApp(this@MainActivity) ?: false
        }

        @JavascriptInterface
        fun audioOutputInfo(): String {
            return try {
                val am = getSystemService(AUDIO_SERVICE) as android.media.AudioManager
                val devs = am.getDevices(android.media.AudioManager.GET_DEVICES_OUTPUTS)
                // Priority: Bluetooth -> HDMI/ARC -> USB/Wired -> Built-in speaker
                val bt = devs.firstOrNull {
                    it.type == android.media.AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ||
                    it.type == android.media.AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                    (Build.VERSION.SDK_INT >= 31 && (it.type == 26 || it.type == 27)) // BLE_HEADSET / BLE_SPEAKER
                }
                val hdmi = devs.firstOrNull {
                    it.type == android.media.AudioDeviceInfo.TYPE_HDMI ||
                    it.type == android.media.AudioDeviceInfo.TYPE_HDMI_ARC ||
                    (Build.VERSION.SDK_INT >= 31 && it.type == 29) // TYPE_HDMI_EARC
                }
                val wired = devs.firstOrNull {
                    it.type == android.media.AudioDeviceInfo.TYPE_WIRED_HEADSET ||
                    it.type == android.media.AudioDeviceInfo.TYPE_WIRED_HEADPHONES ||
                    it.type == android.media.AudioDeviceInfo.TYPE_USB_DEVICE ||
                    it.type == android.media.AudioDeviceInfo.TYPE_USB_HEADSET ||
                    it.type == android.media.AudioDeviceInfo.TYPE_LINE_DIGITAL
                }
                val chosen = bt ?: hdmi ?: wired ?: devs.firstOrNull {
                    it.type == android.media.AudioDeviceInfo.TYPE_BUILTIN_SPEAKER
                }
                val type = when {
                    bt != null -> "bluetooth"
                    hdmi != null -> "hdmi"
                    wired != null -> "wired"
                    else -> "speaker"
                }
                val name = chosen?.productName?.toString()?.trim()?.takeIf { it.isNotEmpty() } ?: ""
                JSONObject().apply {
                    put("type", type)
                    put("name", name)
                }.toString()
            } catch (e: Exception) {
                """{"type":"speaker","name":""}"""
            }
        }

        @JavascriptInterface
        fun openAudioOutput(): Boolean {
            return openSettingsScreen("bluetooth") || startSettings(Intent(Settings.ACTION_SOUND_SETTINGS))
        }

        @JavascriptInterface
        fun musicFadeStart(): Boolean {
            return try {
                val am = getSystemService(AUDIO_SERVICE) as android.media.AudioManager
                savedMusicVolume = am.getStreamVolume(android.media.AudioManager.STREAM_MUSIC)
                true
            } catch (e: Exception) {
                false
            }
        }

        @JavascriptInterface
        fun musicFadeStep(fraction: Float): Boolean {
            return try {
                val am = getSystemService(AUDIO_SERVICE) as android.media.AudioManager
                val base = savedMusicVolume ?: am.getStreamVolume(android.media.AudioManager.STREAM_MUSIC).also {
                    savedMusicVolume = it
                }
                val target = (base * fraction.coerceIn(0f, 1f)).toInt()
                am.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, target, 0)
                true
            } catch (e: Exception) {
                false
            }
        }

        @JavascriptInterface
        fun musicFadeRestore(): Boolean {
            return try {
                val orig = savedMusicVolume ?: return true
                savedMusicVolume = null
                val am = getSystemService(AUDIO_SERVICE) as android.media.AudioManager
                am.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, orig, 0)
                true
            } catch (e: Exception) {
                false
            }
        }

        // Reminders (reminders.js): Android's own speech screen (Google's "Speak now" on Google TV),
        // which listens through the remote's mic and hands back what was said as text. The words go
        // to the TV's voice service only; the page gets them through tv.heard().
        @JavascriptInterface
        fun canListen(): Boolean = packageManager.resolveActivity(speechIntent(""), 0) != null

        @JavascriptInterface
        fun listen(prompt: String): Boolean {
            if (listeningSpeech) return true   // already waiting on the speech screen (#407)
            val i = speechIntent(prompt)
            if (packageManager.resolveActivity(i, 0) == null) return false
            listeningSpeech = true
            main.post {
                try {
                    startActivityForResult(i, LISTEN)
                } catch (e: Exception) {
                    listeningSpeech = false
                    js("window.tv && tv.heard && tv.heard(null)")
                }
            }
            return true
        }
    }

    private fun speechIntent(prompt: String): Intent =
        Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(android.speech.RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            .putExtra(android.speech.RecognizerIntent.EXTRA_CALLING_PACKAGE, packageName)
            .apply { if (prompt.isNotBlank()) putExtra(android.speech.RecognizerIntent.EXTRA_PROMPT, prompt.take(80)) }

    // ---------------------------------------------------------------- the household's own photos

    /** Android's "open a document" screen, else any app that hands out pictures. Null: none. */
    private fun pickIntent(): Intent? {
        val open = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/*")
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
            .putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("image/jpeg", "image/png", "image/webp"))
        val get = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/*")
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        return withRealPicker(open) ?: withRealPicker(get)
    }

    /** The intent, if something other than a placeholder answers it (#382). With a placeholder beside one real
     *  picker, that picker is named, so Android does not ask which of the two to use. */
    private fun withRealPicker(i: Intent): Intent? {
        val all = packageManager.queryIntentActivities(i, 0).map { it.activityInfo }
        val real = all.filterNot { isPlaceholderPicker(it.packageName) }
        if (real.isEmpty()) return null
        if (real.size == 1 && all.size > 1) i.setClassName(real[0].packageName, real[0].name)
        return i
    }

    private val photoDir get() = java.io.File(filesDir, "photos").apply { mkdirs() }

    /** Only names this app made (letters, numbers, dashes, .jpg), so a page cannot reach other files. */
    private fun photoFile(name: String): java.io.File? {
        if (!Regex("[A-Za-z0-9_-]{1,64}\\.jpg").matches(name)) return null
        return java.io.File(photoDir, name).takeIf { it.isFile }
    }

    // The framework's own result callback (this app has no AndroidX, so no result API).
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == HomeRole.REQUEST) { js("window.tv && tv.homeAnswered && tv.homeAnswered(" + HomeRole.held(this) + ")"); return }
        if (requestCode == LISTEN) {
            listeningSpeech = false
            val said = if (resultCode == RESULT_OK) data?.getStringArrayListExtra(android.speech.RecognizerIntent.EXTRA_RESULTS)?.firstOrNull() else null
            js("window.tv && tv.heard && tv.heard(" + (said?.let { JSONObject.quote(it.take(300)) } ?: "null") + ")")
            return
        }
        if (requestCode != PICK_PHOTOS) return
        val uris = mutableListOf<android.net.Uri>()
        if (resultCode == RESULT_OK && data != null) {
            data.clipData?.let { c -> for (k in 0 until c.itemCount) uris.add(c.getItemAt(k).uri) }
            if (uris.isEmpty()) data.data?.let { uris.add(it) }
        }
        io.execute {
            val names = JSONArray()
            for (u in uris.take(MAX_PHOTOS)) copyPhoto(u)?.let { names.put(it) }
            main.post { js("window.tv && tv.photosAdded(" + JSONObject.quote(names.toString()) + ")") }
        }
    }

    /**
     * One chosen photo, copied into the app: turned the right way up (the camera's EXIF note) and made
     * no bigger than it needs to be to fill a 1920x1080 screen, as a JPEG. Returns its file name.
     */
    private fun copyPhoto(uri: android.net.Uri): String? {
        try {
            val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
            contentResolver.openInputStream(uri)?.use { android.graphics.BitmapFactory.decodeStream(it, null, bounds) }
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
            var sample = 1
            while (bounds.outWidth / (sample * 2) >= 1920 && bounds.outHeight / (sample * 2) >= 1080) sample *= 2
            val opts = android.graphics.BitmapFactory.Options().apply { inSampleSize = sample }
            val raw = contentResolver.openInputStream(uri)?.use { android.graphics.BitmapFactory.decodeStream(it, null, opts) } ?: return null
            var taken = ""
            val turn = try {
                contentResolver.openInputStream(uri)?.use {
                    val exif = if (Build.VERSION.SDK_INT >= 24) android.media.ExifInterface(it) else {
                        // Android 6: ExifInterface only reads a file path, so use a short lived copy
                        val tmp = java.io.File.createTempFile("exif", ".jpg", cacheDir)
                        try { tmp.outputStream().use { o -> it.copyTo(o) }; android.media.ExifInterface(tmp.path) } finally { tmp.delete() }
                    }
                    // the day it was taken goes in its name, for On this day (athome.js nameDate)
                    taken = AtHome.takenNote(exif.getAttribute(android.media.ExifInterface.TAG_DATETIME_ORIGINAL) ?: exif.getAttribute(android.media.ExifInterface.TAG_DATETIME))
                    when (exif.getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1)) {
                        6 -> 90f; 3 -> 180f; 8 -> 270f; else -> 0f
                    }
                } ?: 0f
            } catch (e: Exception) { 0f }
            val w = if (turn == 90f || turn == 270f) raw.height else raw.width
            val h = if (turn == 90f || turn == 270f) raw.width else raw.height
            val scale = minOf(1f, maxOf(1920f / w, 1080f / h))
            val m = android.graphics.Matrix().apply { postRotate(turn); postScale(scale, scale) }
            val bmp = Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, m, true)
            val name = "p" + System.currentTimeMillis().toString(36) + "-" + (1000 + (Math.random() * 9000).toInt()) + taken + ".jpg"
            java.io.File(photoDir, name).outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 88, it) }
            if (bmp !== raw) bmp.recycle()
            raw.recycle()
            return name
        } catch (e: Exception) {
            return null   // not a picture, or the drive went away: skipped
        }
    }

    /**
     * An input list screen, if this TV has one. Makers name it differently, so each guess is checked
     * with resolveActivity: a wrong guess is skipped and, with none left, the Input button is hidden.
     * CVTE TVs (StarSat and other Droidlogic builds) have no list, only their own player on the last
     * used input: its action, then the TifLauncher app, which has no TV launcher entry (#320).
     */
    private fun inputsIntent(): Intent? = INPUT_ACTIONS.asSequence()
        .map { Intent(it) }
        .firstOrNull { packageManager.resolveActivity(it, 0) != null }
        ?: try { packageManager.getLaunchIntentForPackage(CVTE_TIF_LAUNCHER) } catch (e: Exception) { null }

    /** HDMI and the other passthrough inputs Android lists, minus any the TV's owner hid. */
    private fun passthroughInputs(): List<TvInputInfo> = try {
        val tim = getSystemService(TV_INPUT_SERVICE) as? TvInputManager
        tim?.tvInputList.orEmpty().filter { it.isPassthroughInput && (Build.VERSION.SDK_INT < 24 || !it.isHidden(this)) }
    } catch (e: Exception) {
        emptyList()
    }

    /** The name the TV gives an input: the one its owner set, else the TV's own. */
    private fun inputLabel(i: TvInputInfo): String? = try {
        ((if (Build.VERSION.SDK_INT >= 24) i.loadCustomLabel(this) else null) ?: i.loadLabel(this))?.toString()?.trim()?.takeIf { it.isNotEmpty() }
    } catch (e: Exception) {
        null
    }


    /**
     * Resets the TV's idle timer, so the short screen timeout just set is the one that counts: the
     * power manager only re-reads it when user activity comes in. userActivity() is hidden from
     * the SDK, so it is called by reflection.
     */
    private fun resetIdleTimer() {
        val pm = getSystemService(android.os.PowerManager::class.java) ?: return
        try {
            pm.javaClass.getMethod("userActivity", java.lang.Long.TYPE, java.lang.Boolean.TYPE)
                .invoke(pm, android.os.SystemClock.uptimeMillis(), false)
        } catch (e: Exception) {
            android.util.Log.w("couch-tv", "userActivity refused: " + e)
        }
    }

    /**
     * Whether the button can work here: apply.sh granted "modify system settings", and the TV has a
     * screensaver switched on whose app is installed and enabled. Without one, a short timeout
     * only puts the TV to sleep (apply.sh switches Google TV's ambient mode off unless KEEP_AMBIENT=1).
     */
    private fun screensaverReady(): Boolean {
        if (!Settings.System.canWrite(this)) return false
        val cr = contentResolver
        if (Settings.Secure.getInt(cr, "screensaver_enabled", 1) == 0) return false
        val dream = Settings.Secure.getString(cr, "screensaver_components")
            ?.split(",")?.firstOrNull()?.let { android.content.ComponentName.unflattenFromString(it) }
            ?: return false
        return try {
            packageManager.getApplicationInfo(dream.packageName, 0).enabled
        } catch (e: Exception) {
            false
        }
    }

    /**
     * Asks the TV to start its own screensaver. Only the system may start a dream on this build
     * (WRITE_DREAM_STATE is signature only, and even `cmd dreams` wants root), so the screen
     * timeout is cut to a few seconds for a moment and the idle timer reset again and again: the
     * TV then naps by itself and Ambient mode (the Google Photos albums) comes up. The timeout goes
     * back the moment this activity pauses, which is what the screensaver covering it does.
     *
     * The timeout kept to put back is the one the TV had before the first press: a second press
     * while the TV is already napping must never save the five seconds it is set to, or the TV
     * would keep five seconds for good (seen on a Thomson).
     */
    private fun startAmbientNow(): Boolean {
        val now = try {
            Settings.System.getInt(contentResolver, Settings.System.SCREEN_OFF_TIMEOUT)
        } catch (e: Exception) {
            return false
        }
        pressPending = true
        if (prefs.getInt("timeout_saved", -1) <= 0) {
            prefs.edit().putInt("timeout_saved", if (now > SHORT_MS) now else AMBIENT_RESTORE_MS).apply()
        }
        return try {
            Settings.System.putInt(contentResolver, Settings.System.SCREEN_OFF_TIMEOUT, AMBIENT_DELAY_MS)
            android.util.Log.i("couch-tv", "screensaver: timeout " + now + " -> " + AMBIENT_DELAY_MS)
            main.removeCallbacks(idleTick)
            idleShots = 0
            main.postDelayed(idleTick, 700)
            ambientAt = android.os.SystemClock.elapsedRealtime()
            main.removeCallbacks(ambientDeadline)   // a deadline left by an earlier press must not cut this one short
            main.postDelayed(ambientDeadline, AMBIENT_WINDOW_MS)
            true
        } catch (e: Exception) {
            android.util.Log.w("couch-tv", "screensaver refused: " + e)
            restoreTimeout()
            false
        }
    }

    /** Puts back the screen timeout the TV had before the screensaver button shortened it. */
    private fun restoreTimeout(dream: Boolean = false, resume: Boolean = false) {
        val saved = prefs.getInt("timeout_saved", -1)
        if (saved <= 0) return
        // Some TVs (a Philips 43PUS8546, #146) bring this activity back to the front a moment after the
        // timeout is cut, which used to put it straight back (about 0.5 s in) and report the TV as
        // refusing. A resume that early is not the screensaver ending, so it is left alone: the
        // screensaver ending (onPause), the deadline and a restart still restore it, so a TV is never
        // left on five seconds.
        if (resume && ambientAt > 0 && android.os.SystemClock.elapsedRealtime() - ambientAt < AMBIENT_EARLY_MS) {
            android.util.Log.i("couch-tv", "screensaver: resume too soon after the press, timeout kept")
            return
        }
        val pressed = pressPending
        pressPending = false
        prefs.edit().remove("timeout_saved").apply()
        main.removeCallbacks(idleTick)
        val back = if (saved > SHORT_MS) saved else AMBIENT_RESTORE_MS
        android.util.Log.i("couch-tv", "screensaver: timeout back to " + back + (if (dream) " (dream up)" else " (deadline)"))
        if (pressed && !dream) js("window.tv && window.tv.noDream && window.tv.noDream()")   // the TV refused
        try { Settings.System.putInt(contentResolver, Settings.System.SCREEN_OFF_TIMEOUT, back) } catch (e: Exception) {}
    }

    // Holds the short timeout in place and nudges the idle timer until the TV naps by itself: the
    // power manager may keep the old value for a moment, and it only re-reads it on user activity.
    private var pressPending = false
    private var ambientAt = 0L   // when the last press cut the timeout (elapsedRealtime), 0 for none
    private val ambientDeadline = Runnable { restoreTimeout() }
    private var idleShots = 0
    private val idleTick = object : Runnable {
        override fun run() {
            if (prefs.getInt("timeout_saved", -1) <= 0) return
            try {
                if (Settings.System.getInt(contentResolver, Settings.System.SCREEN_OFF_TIMEOUT) != AMBIENT_DELAY_MS) {
                    Settings.System.putInt(contentResolver, Settings.System.SCREEN_OFF_TIMEOUT, AMBIENT_DELAY_MS)
                }
            } catch (e: Exception) {}
            resetIdleTimer()
            if (++idleShots < 40) main.postDelayed(this, 600)
        }
    }

    @Volatile private var appCache: List<Pair<ResolveInfo, String>>? = null
    /** System broadcasts only; Android 13 and newer insist on saying whether other apps may send them (they may not). */
    private fun listenForChanges(filter: android.content.IntentFilter) {
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(packageChanged, filter, android.content.Context.RECEIVER_NOT_EXPORTED)
        else registerReceiver(packageChanged, filter)
    }

    /** Force a WebView redraw and clear away/idle state when the TV wakes from deep standby (#442). */
    private fun registerScreenOn() {
        val filter = android.content.IntentFilter(Intent.ACTION_SCREEN_ON)
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(screenOnReceiver, filter, android.content.Context.RECEIVER_NOT_EXPORTED)
        else registerReceiver(screenOnReceiver, filter)
    }

    private val screenOnReceiver = object : android.content.BroadcastReceiver() {
        override fun onReceive(c: android.content.Context, i: Intent) {
            if (i.action != Intent.ACTION_SCREEN_ON || !resumed) return
            web?.resumeTimers()
            web?.onResume()
            web?.invalidate()
            js("window.couchAway && couchAway(false); window.tv && tv.resume && tv.resume()")
        }
    }
    private val packageChanged = object : android.content.BroadcastReceiver() {
        override fun onReceive(c: android.content.Context, i: Intent) {
            // an updated app's pictures are drawn again: the copies in memory stayed until a restart
            i.data?.schemeSpecificPart?.let { banners.remove(it); icons.remove(it) }
            // one app update sends REMOVED, ADDED and REPLACED: the apps are read once, after the last of them
            main.removeCallbacks(rewarm)
            main.postDelayed(rewarm, REWARM_MS)
        }
    }
    private val rewarm = Runnable { io.execute { warmApps() } }
    /** Android's Watch Next rows as the page last asked for them (JSON), kept up to date off the page's thread. */
    @Volatile private var watchNextCache: String? = null
    private val watchNextChanged = object : android.database.ContentObserver(main) {
        override fun onChange(selfChange: Boolean) { io.execute { watchNextCache = readWatchNext().toString() } }
    }

    /** The TV's apps with their labels. Cached: reading labels for 30 apps is slow on this TV. */
    private fun tvApps(): List<ResolveInfo> = appList().map { it.first }

    private fun appList(): List<Pair<ResolveInfo, String>> = appCache ?: synchronized(this) { appCache ?: buildAppList().also { appCache = it } }

    /** The Fire TV defaults and home.show_packages: listed with only a LAUNCHER entry, whatever the switch and the order say. */
    private fun alwaysShown(): Set<String> {
            val pkgs = mutableSetOf("com.amazon.venezia", "com.audible.application.firetv")
            val shown = runCatching {
                prefs.getString("config", null)?.let { JSONObject(it).optJSONObject("home")?.optJSONArray("show_packages") }
            }.getOrNull()
            if (shown != null) for (i in 0 until shown.length()) shown.optString(i).takeIf { it.isNotEmpty() }?.let(pkgs::add)
            return pkgs
    }

    /** Some apps declare only LAUNCHER: add the Fire TV defaults and the user's explicit choices. */
    private fun launcherOnlyApps(): Set<String> {
            val launcherPkgs = alwaysShown().toMutableSet()
            val savedOrder = runCatching {
                val raw = getSharedPreferences("page", MODE_PRIVATE).getString("tvhome.order.tv", null)
                raw?.let { org.json.JSONObject(it).optJSONArray("packages") }
            }.getOrNull()
            if (savedOrder != null) for (i in 0 until savedOrder.length()) savedOrder.optString(i).takeIf { it.isNotEmpty() }?.let(launcherPkgs::add)
            return launcherPkgs
    }

    /** Home settings, Apps, Show apps not made for TV (ST.other_apps, off unless switched on): the page's own copy of its settings. */
    private fun otherAppsOn(): Boolean = OtherApps.on(getSharedPreferences("page", MODE_PRIVATE).getString(OtherApps.SETTINGS_KEY, null))

    /** The choices the app list was read with. */
    @Volatile private var listedChoices: Set<String>? = null
    @Volatile private var listedOthers = false
    /** The packages in the list only because of that switch: the page keeps them out of the dock and off the New dots. */
    @Volatile private var otherPkgs: Set<String> = emptySet()

    /** The app order or the settings were saved: read the apps again if an app was picked that the list was not read with. */
    private fun choicesSaved() {
        io.execute {
            if (appCache == null) return@execute
            val switched = otherAppsOn() != listedOthers
            if (switched || launcherOnlyApps() != listedChoices) warmApps(tellPage = switched)
        }
    }

    /** Reads the installed apps and their labels: slow (30 apps on a Fire TV take a while), so never on the page's thread while a copy exists. */
    private fun buildAppList(): List<Pair<ResolveInfo, String>> = run {
            val q = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LEANBACK_LAUNCHER)
            val launcherPkgs = launcherOnlyApps()
            val others = otherAppsOn()
            listedChoices = launcherPkgs
            listedOthers = others
            val tv = packageManager.queryIntentActivities(q, 0)
            val phone = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
            val extra = if (others) packageManager.queryIntentActivities(phone, 0)
                .filter { it.activityInfo.packageName in launcherPkgs || OtherApps.opens(this, it.activityInfo) }
            else launcherPkgs.flatMap { packageManager.queryIntentActivities(Intent(phone).setPackage(it), 0) }
            otherPkgs = if (others) OtherApps.added(tv.map { it.activityInfo.packageName }, extra.map { it.activityInfo.packageName }, alwaysShown()) else emptySet()
            (tv + extra)
                .filter { it.activityInfo.packageName != packageName }
                .distinctBy { it.activityInfo.packageName }
                .map { it to it.loadLabel(packageManager).toString() }
                .sortedBy { it.second.lowercase() }
    }

    /** Builds the app list and every banner ahead of time, so the page never waits for them. */
    private fun warmApps(tellPage: Boolean = false) {
        // The fresh list replaces the old one in a single step: emptying the cache first made the page's
        // synchronous TV.apps() wait for the whole rescan, and on a Fire TV Cube that held the page for
        // seconds right after every return to the home (a Chromium trace showed 6 s key latency).
        val fresh = buildAppList()
        appCache = fresh
        if (tellPage) main.post { js("window.tv && tv.appsChanged && tv.appsChanged()") }
        fresh.forEach { bannerImage(it.first.activityInfo.packageName) }
        // only each listed app's banner for its installed version stays: older versions and removed apps' banners go
        runCatching { DrawnArt.sweep(java.io.File(filesDir, "banners"), fresh.map { bannerFile(it.first.activityInfo.packageName).name }.toSet()) }
    }

    /** Where the app's banner is kept, by the app's update time, so an update draws it again. */
    private fun bannerFile(pkg: String): java.io.File {
        val version = try { packageManager.getPackageInfo(pkg, 0).lastUpdateTime } catch (e: Exception) { 0L }
        return java.io.File(java.io.File(filesDir, "banners").apply { mkdirs() }, "$pkg-$version-v4.jpg")
    }

    /** The app's TV banner as a JPEG: memory, then disk, then drawn fresh. */
    private fun bannerImage(pkg: String): ByteArray? {
        banners[pkg]?.let { return it }
        val ri = tvApps().firstOrNull { it.activityInfo.packageName == pkg } ?: return null
        val file = bannerFile(pkg)
        val bytes = DrawnArt.read(file) ?: bannerBytes(ri)?.also { b -> runCatching { DrawnArt.write(file, pkg, b) } }
        if (bytes != null) banners[pkg] = bytes
        return bytes
    }

    // ------------------------------------------------------------ Watch Next (keep watching with no computer)

    private val WATCH_NEXT = android.net.Uri.parse("content://android.media.tv/watch_next_program")
    private val READ_TV = "android.permission.READ_TV_LISTINGS"
    /** The picture addresses the Watch Next list gave us: the only ones the art route will fetch. */
    private val watchNextArtSeen = java.util.Collections.synchronizedSet(HashSet<String>())

    /** A Keep watching picture as the page asks for it: through the art route, which fetches only addresses seen here. */
    private fun artRoute(art: String): String = "http://tvos.invalid/art/" + android.util.Base64.encodeToString(
        art.toByteArray(), android.util.Base64.URL_SAFE or android.util.Base64.NO_WRAP or android.util.Base64.NO_PADDING)

    // Apps that put nothing in Watch Next but publish what you are part way through as a home screen
    // channel of their own (Android TV's preview channels): package to that channel's internal
    // provider id, which does not change with the TV's language. Stremio (com.stremio.one) keeps a
    // "Continue Watching" channel. Read the same way as Watch Next: the TV provider, READ_TV_LISTINGS,
    // read only, no account. Their cards have ids "ch:<the app's own id for the item>".
    // Stremio's other builds (com.stremio.one.hdr, the HDR build) keep the same channel: any com.stremio.one*
    // package's channel whose id mentions "continue" counts too (continueChannels).
    private val CONTINUE_CHANNELS = mapOf("com.stremio.one" to "continue_watching_channel", "com.stremio.one.hdr" to "continue_watching_channel")
    private val TV_CHANNELS = android.net.Uri.parse("content://android.media.tv/channel")
    private val PREVIEW_PROGRAMS = android.net.Uri.parse("content://android.media.tv/preview_program")
    private val CHANNEL_CARD = "ch:"
    /** The app's own id for a channel item (Stremio: the IMDb id), as a card id carries it. */
    private val CHANNEL_ITEM = Regex("[A-Za-z0-9._-]{1,100}")
    /** The channel card opened last and when, for one retry if the app crashes on the way in. */
    @Volatile private var channelOpened: Pair<Long, Intent>? = null
    private val CHANNEL_RETRY_MS = 3000L

    /** Asks once. Without it Android answers the Watch Next query with nothing. */
    private fun askWatchNextPermission() {
        if (checkSelfPermission(READ_TV) == PackageManager.PERMISSION_GRANTED) return
        if (prefs.getBoolean("askedWatchNext", false)) return
        prefs.edit().putBoolean("askedWatchNext", true).apply()
        try { requestPermissions(arrayOf(READ_TV), 77) } catch (e: Exception) {}
    }

    private fun readWatchNext(): JSONArray {
        val out = JSONArray()
        if (checkSelfPermission(READ_TV) != PackageManager.PERMISSION_GRANTED) return out
        try {
            val homeCfg = try {
                val raw = prefs.getString("config", null)
                if (raw != null) JSONObject(raw).optJSONObject("home") else null
            } catch (e: Exception) {
                null
            }
            val skipSet = HashSet<String>().apply {
                homeCfg?.optJSONArray("skip_watch_next")?.let { arr ->
                    for (i in 0 until arr.length()) {
                        val p = arr.optString(i)?.trim()
                        if (!p.isNullOrEmpty()) add(p)
                    }
                }
            }
            val perAppLimit = (homeCfg?.optInt("watch_next_per_app", 5) ?: 5).coerceIn(1, 20)
            val hiddenIds = prefs.getStringSet("hidden_watch_next_ids", emptySet()) ?: emptySet()

            val cols = arrayOf("_id", "package_name", "title", "episode_title", "season_display_number",
                "episode_display_number", "poster_art_uri", "thumbnail_uri", "last_playback_position_millis",
                "duration_millis", "last_engagement_time_utc_millis")
            contentResolver.query(WATCH_NEXT, cols, null, null, "last_engagement_time_utc_millis DESC")?.use { c ->
                val perApp = HashMap<String, Int>()
                while (c.moveToNext() && out.length() < 20) {
                    val rowId = c.getLong(0).toString()
                    val pkg = c.getString(1) ?: continue
                    val label = try {
                        packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
                    } catch (e: Exception) { pkg }
                    val rawTitle = c.getString(2) ?: ""
                    val effectiveTitle = if (rawTitle.isNotBlank()) rawTitle else label
                    if (rowId in hiddenIds || "$pkg|$effectiveTitle" in hiddenIds || (rawTitle.isNotBlank() && "$pkg|$rawTitle" in hiddenIds)) continue
                    // Spotify lists a podcast nobody played on this TV: never a show to keep watching
                    if (pkg == packageName || pkg in skipSet || pkg in SpotifyMediaListener.SPOTIFY_PACKAGES) continue
                    val n = (perApp[pkg] ?: 0) + 1
                    if (n > perAppLimit) continue
                    perApp[pkg] = n
                    val art = c.getString(7)?.takeIf { it.isNotBlank() } ?: c.getString(6)?.takeIf { it.isNotBlank() }
                    if (art != null) watchNextArtSeen.add(art)
                    val pos = c.getLong(8)
                    val dur = c.getLong(9)
                    out.put(JSONObject().apply {
                        put("id", c.getLong(0).toString())
                        put("wn", true)
                        put("title", c.getString(2) ?: label)
                        put("episode_title", c.getString(3) ?: "")
                        put("season", c.getString(4) ?: "")
                        put("episode", c.getString(5) ?: "")
                        if (art != null) put("backdrop", artRoute(art))
                        if (dur > 0 && pos > 0) put("progress", (pos.toDouble() / dur).coerceIn(0.0, 1.0))
                        put("app", JSONObject().put("package", pkg).put("name", label))
                        // for the bridge (POST /api/watch-next): which app, and when it was last watched,
                        // to name a play the app itself gave no title for (Netflix, issue #23)
                        put("package", pkg)
                        put("engaged", c.getLong(10))
                    })
                }
            }
            // and the apps whose Continue Watching is a home screen channel (Stremio), newest first together
            val channel = channelCards(skipSet, perAppLimit, hiddenIds)
            if (channel.isNotEmpty()) {
                val all = (0 until out.length()).map { out.getJSONObject(it) } + channel
                return JSONArray().apply { all.sortedByDescending { it.optLong("engaged") }.take(20).forEach { put(it) } }
            }
        } catch (e: Exception) {
            // no provider or no permission: an empty row, never a crash
        }
        return out
    }

    /** The channels of the apps in CONTINUE_CHANNELS that are on this TV: channel id to its app. */
    private fun continueChannels(): Map<Long, String> {
        val out = LinkedHashMap<Long, String>()
        if (Build.VERSION.SDK_INT < 26) return out   // preview channels came with Android 8
        contentResolver.query(TV_CHANNELS, arrayOf("_id", "package_name", "internal_provider_id"), null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val pkg = c.getString(1) ?: continue
                val id = c.getString(2)
                if (CONTINUE_CHANNELS[pkg] == id || (pkg.startsWith("com.stremio.one") && id?.contains("continue", ignoreCase = true) == true)) out[c.getLong(0)] = pkg
            }
        }
        return out
    }

    private fun programsOf(channel: Long) =
        PREVIEW_PROGRAMS.buildUpon().appendQueryParameter("channel", channel.toString()).build()

    /**
     * Keep watching cards from the apps in CONTINUE_CHANNELS: the programs of their own channel, in
     * the app's order. A card's id is the app's own id for the item ("ch:tt0238784"), because the
     * app rewrites its channel whenever it changes, with new program ids. A channel program has no
     * "last watched" time, so the time a card was first seen as it is now (its episode and how far
     * in) stands in for one, to place the row among the Watch Next cards: what was just watched
     * moves the row to the front. Inside the row the app's own order wins.
     */
    private fun channelCards(skip: Set<String>, perAppLimit: Int, hidden: Set<String>): List<JSONObject> {
        val channels = continueChannels().filterValues { it !in skip }
        if (channels.isEmpty()) return emptyList()
        val before = prefs.getString("channel_cards_seen", null)
        val seen = try { JSONObject(before ?: "{}") } catch (e: Exception) { JSONObject() }
        val now = System.currentTimeMillis()
        val kept = JSONObject()
        val out = ArrayList<JSONObject>()
        val cols = arrayOf("title", "episode_title", "season_display_number", "episode_display_number",
            "poster_art_uri", "thumbnail_uri", "last_playback_position_millis", "duration_millis", "internal_provider_id")
        for ((channel, pkg) in channels) {
            val label = try {
                packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
            } catch (e: Exception) { pkg }
            contentResolver.query(programsOf(channel), cols, null, null, "_id ASC")?.use { c ->
                var place = 0
                var shown = 0
                var newer = Long.MAX_VALUE   // the app's own order wins inside its row
                while (c.moveToNext()) {
                    val title = c.getString(0)?.takeIf { it.isNotBlank() } ?: continue
                    val item = c.getString(8)?.takeIf { CHANNEL_ITEM.matches(it) } ?: continue
                    val key = "$pkg|$item"
                    val state = listOf(c.getString(2), c.getString(3), c.getLong(6)).joinToString(":")
                    val was = seen.optJSONObject(key)
                    val first = if (was != null && was.optString("state") == state) was.optLong("t") else now - place
                    place++
                    kept.put(key, JSONObject().put("state", state).put("t", first))
                    val engaged = minOf(first, newer - 1)
                    newer = engaged
                    val id = CHANNEL_CARD + item
                    if (id in hidden || "$pkg|$title" in hidden || ++shown > perAppLimit) continue
                    val art = c.getString(5)?.takeIf { it.isNotBlank() } ?: c.getString(4)?.takeIf { it.isNotBlank() }
                    if (art != null) watchNextArtSeen.add(art)
                    val pos = c.getLong(6)
                    val dur = c.getLong(7)
                    out.add(JSONObject().apply {
                        put("id", id)
                        put("wn", true)
                        put("title", title)
                        put("episode_title", c.getString(1) ?: "")
                        put("season", c.getString(2) ?: "")
                        put("episode", c.getString(3) ?: "")
                        if (art != null) put("backdrop", artRoute(art))
                        if (dur > 0 && pos > 0) put("progress", (pos.toDouble() / dur).coerceIn(0.0, 1.0))
                        put("app", JSONObject().put("package", pkg).put("name", label))
                        put("package", pkg)
                        put("engaged", engaged)
                    })
                }
            }
        }
        val after = kept.toString()
        if (after != before) prefs.edit().putString("channel_cards_seen", after).apply()
        return out
    }

    /** The apps' notification picks as cards (AppPicks): at most watch_next_per_app from each app, newest first. */
    private fun readAppPicks(): JSONArray {
        val perApp = try {
            prefs.getString("config", null)?.let { JSONObject(it).optJSONObject("home")?.optInt("watch_next_per_app", 5) } ?: 5
        } catch (e: Exception) { 5 }.coerceIn(1, 20)
        val hidden = prefs.getStringSet("hidden_watch_next_ids", emptySet()) ?: emptySet()
        val shown = AppPicks.snapshot().filter { it.id !in hidden && "${it.pkg}|${it.title}" !in hidden }
        return AppPicks.cards(shown, perApp,
            label = { pkg -> try { packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString() } catch (e: Exception) { pkg } },
            art = { p -> "pick:${p.id}".also { watchNextArtSeen.add(it) }.let { artRoute(it) } })
    }

    /** A pick card opens the app's own notification link, else the app. */
    private fun openPick(id: String): Boolean {
        val pkg = AppPicks.pkgOf(id) ?: return false
        try { AppPicks.intent(id)?.let { it.send(); return true } } catch (e: Exception) {}
        return launchPackage(pkg)
    }

    private fun openWatchNextItem(id: String): Boolean {
        if (id.startsWith(AppPicks.PREFIX)) return openPick(id)
        try {
            // a card from an app's own Continue Watching channel (channelCards), or a Watch Next row
            val fromChannel = id.startsWith(CHANNEL_CARD)
            val (pkg, raw) = (if (fromChannel) channelItem(id.removePrefix(CHANNEL_CARD)) else watchNextRow(id)) ?: return false
            if (raw != null) {
                try {
                    val i = Intent.parseUri(raw, Intent.URI_INTENT_SCHEME)
                    // only ever open something in the app that owns the item
                    if (i.component != null && i.component!!.packageName != pkg) i.component = null
                    i.`package` = pkg
                    i.selector = null
                    // A channel card opens in a fresh task, and is remembered for one retry: Stremio
                    // already running with a show open swaps its old screen out for a link, and on
                    // an onn 4K Pro (Android 14, with the Home button watch on) that swap can crash
                    // it in Android's accessibility code, which lands back here at once. Its next
                    // start is a cold one, which opens the link cleanly (onResume).
                    if (fromChannel) i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                    if (i.resolveActivity(packageManager) != null && start(i)) {
                        if (fromChannel) channelOpened = android.os.SystemClock.elapsedRealtime() to Intent(i)
                        return true
                    }
                } catch (e: Exception) {}
            }
            return launchPackage(pkg)
        } catch (e: Exception) {}
        return false
    }

    /** A Watch Next row's app and link, by its row id. */
    private fun watchNextRow(id: String): Pair<String, String?>? {
        if (!Regex("[0-9]{1,18}").matches(id)) return null
        val uri = android.content.ContentUris.withAppendedId(WATCH_NEXT, id.toLong())
        contentResolver.query(uri, arrayOf("package_name", "intent_uri"), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0)?.let { return it to c.getString(1) }
        }
        return null
    }

    /**
     * A channel card's app and link, by the app's own id for the item. The app rewrites its channel
     * whenever it changes, so the item is looked up again as it opens, and the link is the app's
     * current one for it (Stremio's resumes the episode where it stopped).
     */
    private fun channelItem(item: String): Pair<String, String?>? {
        if (!CHANNEL_ITEM.matches(item)) return null
        // only the channels the cards were taken from (channelCards): Stremio and Stremio HDR list the same
        // items under the same ids, and the first match opened the card in the old Stremio the household skips
        val skip = try {
            prefs.getString("config", null)?.let { JSONObject(it).optJSONObject("home")?.optJSONArray("skip_watch_next") }
                ?.let { a -> (0 until a.length()).mapNotNull { a.optString(it)?.trim()?.takeIf { s -> s.isNotEmpty() } }.toSet() }
        } catch (_: Exception) { null } ?: emptySet()
        for ((channel, pkg) in continueChannels().filterValues { it !in skip }) {
            contentResolver.query(programsOf(channel), arrayOf("internal_provider_id", "intent_uri"), null, null, null)?.use { c ->
                while (c.moveToNext()) if (c.getString(0) == item) return pkg to c.getString(1)
            }
        }
        return null
    }

    private var nativeSleepTimer: Runnable? = null
    private var nativeSleepEndMs: Long = 0L

    private fun dismissWatchNextItem(id: String, pkg: String, title: String): Boolean {
        if (id.isBlank() && pkg.isBlank()) return false
        return try {
            val hidden = prefs.getStringSet("hidden_watch_next_ids", emptySet())?.toMutableSet() ?: mutableSetOf()
            if (id.isNotBlank()) hidden.add(id)
            if (pkg.isNotBlank() && title.isNotBlank()) hidden.add("$pkg|$title")
            prefs.edit().putStringSet("hidden_watch_next_ids", hidden).apply()
            true
        } catch (e: Exception) {
            false
        }
    }

    private fun setNativeSleepTimer(minutes: Int): Boolean {
        nativeSleepTimer?.let { main.removeCallbacks(it) }
        nativeSleepTimer = null
        if (minutes <= 0) {
            nativeSleepEndMs = 0L
            return true
        }
        nativeSleepEndMs = System.currentTimeMillis() + (minutes * 60 * 1000L)
        val runnable = Runnable {
            nativeSleepEndMs = 0L
            main.post {
                if (!startAmbientNow()) {
                    val i = Intent(AMBIENT_SETTINGS)
                    if (packageManager.resolveActivity(i, 0) != null) start(i)
                }
            }
        }
        nativeSleepTimer = runnable
        main.postDelayed(runnable, minutes * 60 * 1000L)
        return true
    }

    private fun getNativeSleepMinutes(): Int {
        if (nativeSleepEndMs <= 0L) return 0
        val diff = nativeSleepEndMs - System.currentTimeMillis()
        if (diff <= 0L) return 0
        return ((diff + 59999L) / 60000L).toInt()
    }

    /** The picture behind a Watch Next card: a web address or a content address the page cannot read itself. */
    private fun watchNextArt(token: String, maxW: Int = ART_MAX_W): ByteArray? {
        artSmall["$maxW/$token"]?.let { return it }
        return try {
            val raw = String(android.util.Base64.decode(token, android.util.Base64.URL_SAFE))
            if (raw !in watchNextArtSeen) return null
            if (raw.startsWith("pick:")) return AppPicks.picture(raw.removePrefix("pick:"))?.let { artShrunk(it, maxW) }   // held in memory by AppPicks, never cached here: a new picture can come for the same id
            val disk = artDiskFile("$maxW/$raw")
            artDiskGet(disk, raw)?.let { artSmall["$maxW/$token"] = it; return it }
            val u = android.net.Uri.parse(raw)
            val b = when (u.scheme) {
                "http", "https" -> {
                    val c = URL(raw).openConnection() as HttpURLConnection
                    c.connectTimeout = 6000; c.readTimeout = 8000
                    c.inputStream.use { it.readBytes() }
                }
                "content", "android.resource" -> contentResolver.openInputStream(u)?.use { it.readBytes() }
                else -> null
            } ?: return null
            artShrunk(b, maxW).also { artSmall["$maxW/$token"] = it; artDiskPut(disk, it) }
        } catch (e: Exception) { null }
    }

    /* The shrunk pictures are kept on disk too (cacheDir/art, a day for a content address, a week for a web one).
     * Only in memory, a home started afresh (after Android let it go for a big app, or a restart) fetched and
     * shrank every card's picture again, six at once, while it drew its first frame: about 0.8 s of the four
     * cores on a Shield, and the home a second later on screen. */
    private val artDir by lazy { java.io.File(cacheDir, "art").apply { mkdirs() } }
    private fun artDiskFile(key: String): java.io.File {
        val h = java.security.MessageDigest.getInstance("SHA-1").digest(key.toByteArray())
        return java.io.File(artDir, h.joinToString("") { "%02x".format(it) } + ".jpg")
    }
    private fun artDiskGet(f: java.io.File, raw: String): ByteArray? {
        val maxAge = if (raw.startsWith("http")) 7 * 86_400_000L else 86_400_000L
        if (!f.isFile || System.currentTimeMillis() - f.lastModified() > maxAge) return null
        return runCatching { f.readBytes() }.getOrNull()?.takeIf { it.isNotEmpty() }
    }
    private fun artDiskPut(f: java.io.File, b: ByteArray) {
        runCatching {
            val tmp = java.io.File(f.path + ".tmp")
            tmp.writeBytes(b)
            if (!tmp.renameTo(f)) tmp.delete()
            val all = artDir.listFiles() ?: return@runCatching
            if (all.size > 200) all.sortedBy { it.lastModified() }.take(all.size - 150).forEach { it.delete() }
        }
    }
    // The cards' pictures as the page gets them (artShrunk), by token: a few dozen KB each
    private val artSmall = object : java.util.LinkedHashMap<String, ByteArray>(32, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, ByteArray>?) = size > 48
    }.let { java.util.Collections.synchronizedMap(it) }
    /**
     * A card's picture no wider than maxW (ART_MAX_W, or the width the page asks for). Stremio hands over 1920x1080 backdrops for a card drawn about 170 px
     * wide (520 at the most, the Spotify row's full card), and the WebView throws its decoded pictures away while
     * the home is hidden: back from an app it decoded all ten again, 25 to 140 ms each, one after another, before
     * it drew a frame (an 800 ms freeze on a Shield, the aerial clip held back with it). Scaled down here once, they
     * look the same and decode in a few ms. A picture with transparency, or one already small, is passed on as it is.
     */
    private fun artShrunk(b: ByteArray, maxW: Int = ART_MAX_W): ByteArray = try {
        val o = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
        android.graphics.BitmapFactory.decodeByteArray(b, 0, b.size, o)
        if (o.outWidth <= maxW || o.outHeight <= 0) b else {
            var sample = 1
            while (o.outWidth / (sample * 2) >= maxW) sample *= 2
            val d = android.graphics.BitmapFactory.decodeByteArray(b, 0, b.size, android.graphics.BitmapFactory.Options().apply { inSampleSize = sample })
            if (d == null || d.hasAlpha()) { d?.recycle(); b } else {
                val s = if (d.width > maxW) Bitmap.createScaledBitmap(d, maxW, Math.max(1, Math.round(d.height * maxW / d.width.toFloat())), true) else d
                val out = java.io.ByteArrayOutputStream()
                s.compress(Bitmap.CompressFormat.JPEG, 90, out)
                if (s !== d) s.recycle(); d.recycle()
                out.toByteArray()
            }
        }
    } catch (_: Throwable) { b }

    private fun openShowLink(uri: String, pkg: String): Boolean {
        if (pkg.isBlank() || uri.length > 2000 || pkg == packageName) return false
        try {
            packageManager.getPackageInfo(pkg, 0)
        } catch (e: Exception) {
            return false
        }
        return try {
            val i = if (uri.startsWith("intent:")) Intent.parseUri(uri, Intent.URI_INTENT_SCHEME)
                    else Intent(Intent.ACTION_VIEW, Uri.parse(uri))
            // the link opens in the app named for it, never anywhere else
            if (i.component != null && i.component!!.packageName != pkg) i.component = null
            i.`package` = pkg
            i.selector = null
            if (i.resolveActivity(packageManager) == null) false else start(i)
        } catch (e: Exception) {
            false
        }
    }

    /** What is under the page. With the aerial clips on, black, the page's own ground: coming back from an app,
     *  Android fades its picture of the home out to this colour before the page draws again, and the green showed
     *  as a short glow over the black (seen on a Shield). */
    private fun ground(): Int = if (aerialFolder() != null) Color.BLACK else GROUND

    /** The folder of aerial clips from the settings apply.sh handed over (home.aerials.folder), or null when off. */
    /** The aerial clips played natively under the page (AerialLayer.kt), once the page asks for them. */
    @Volatile private var aerialLayer: AerialLayer? = null
    @Volatile private var aerialNativeOff = false
    private fun startNativeAerials(cfg: String) {
        if (aerialNativeOff || isFinishing || isDestroyed) return
        val folder = aerialFolder() ?: return
        val layer = aerialLayer ?: AerialLayer(this, folder, object : AerialLayer.Listener {
            override fun shown(name: String, title: String) {
                main.post { js("window.tv && tv.aerialShown && tv.aerialShown(" + JSONObject.quote(name) + "," + JSONObject.quote(title) + ")") }
            }
            override fun failed(why: String) {
                main.post { stopNativeAerials(); js("window.tv && tv.aerialNativeFailed && tv.aerialNativeFailed()") }
            }
        }).also { l ->
            aerialLayer = l
            root.addView(l.view, 0, FrameLayout.LayoutParams(MATCH_W, MATCH_W))
            // the page is see-through over the clip
            web?.setBackgroundColor(Color.TRANSPARENT)
            root.setBackgroundColor(Color.TRANSPARENT)
            l.setResumed(resumed)
        }
        layer.start(cfg)
    }
    private fun stopNativeAerials() {
        aerialNativeOff = true
        val l = aerialLayer ?: return
        aerialLayer = null
        l.release()
        root.removeView(l.view)
        web?.setBackgroundColor(ground()); root.setBackgroundColor(ground())
    }

    private fun aerialFolder(): String? = try {
        val a = prefs.getString("config", null)?.let { JSONObject(it).optJSONObject("home")?.optJSONObject("aerials") }
        a?.takeIf { it.optBoolean("enabled", true) }?.optString("folder")?.takeIf { it.startsWith("/") && !it.contains("..") }
    } catch (_: Exception) {
        null
    }

    // The app's own home first, then the link on top, in a task of their own started afresh: the link
    // always reaches a new screen (S0undTV ignores one sent to a player already open), and Back from it
    // goes to the app's home rather than straight out to ours.
    private fun openOverApp(uri: String, pkg: String): Boolean {
        if (pkg.isBlank() || pkg == packageName || uri.length > 2000 || uri.startsWith("intent:")) return false
        return try {
            packageManager.getPackageInfo(pkg, 0)
            val home = packageManager.getLeanbackLaunchIntentForPackage(pkg)
                ?: packageManager.getLaunchIntentForPackage(pkg)
                ?: return openShowLink(uri, pkg)
            home.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
            val view = Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage(pkg)
            if (view.resolveActivity(packageManager) == null) return false
            postLaunch { startActivities(arrayOf(home, view), openAnim()) }
            true
        } catch (_: Exception) {
            false
        }
    }

    private fun launchPackage(pkg: String): Boolean {
        // The Settings tile: on Fire OS the Settings app (com.amazon.tv.settings*) starts through
        // Amazon's home, which the Home button watch puts couch-tv back over (#123). Open Fire OS's own
        // Settings screen by name instead, and tell the watch it is us.
        if (pkg == "com.android.tv.settings" || pkg.startsWith(FireWatch.AMAZON_SETTINGS_PKG)) {
            FireWatch.amazonSettings(packageManager)?.let { return startSettings(it) }
        }
        val store = Intent("com.amazon.venezia.ade.FEATURED_LAUNCH").setPackage(pkg)
            .takeIf { pkg == "com.amazon.venezia" && packageManager.resolveActivity(it, 0) != null }
        val launch = store ?: packageManager.getLeanbackLaunchIntentForPackage(pkg)
            ?: packageManager.getLaunchIntentForPackage(pkg)
        // The Appstore with no storefront link (Fire OS 8.1.8.6): its own start fails there, so Amazon's Appstore page by
        // its id (#300). A TV with the storefront link keeps it, and a page start that fails falls back to the store's own start.
        if (pkg == "com.amazon.venezia" && store == null) FireWatch.amazonAppstore(packageManager)?.let { return startStore(it, launch) }
        val i = launch ?: return false
        // Bell's Fibe app is the home on a Bell Streamer and also its live TV: opened on purpose, it stays (#168).
        if (pkg == FireWatch.BELL_FIBE_HOME) FireWatch.fibeOpenedNow()
        if (pkg == "com.android.tv.settings") return startSettings(i)
        return start(i)
    }

    /** The TV's Settings: Fire OS's own screen by name on a Fire TV (it stays open under the Home button watch, #75), else Android's Settings action. */
    private fun tvSettingsIntent(): Intent = FireWatch.amazonSettings(packageManager) ?: Intent(Settings.ACTION_SETTINGS)

    /** Starts a Settings screen and lets the Home button watch know it was asked for (#123). The
     *  Settings app keeps one task, so it is cleared: TV settings opens on its main menu and Bluetooth
     *  on Bluetooth, not on whichever settings page was left open last time (Network, say). */
    private fun startSettings(i: Intent): Boolean {
        FireWatch.allowSettingsNow()
        return start(i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TASK))
    }

    /** Amazon's Appstore page, or the Appstore's own start if Fire OS refuses the page. The watch leaves the page alone until the next Home press. */
    private fun startStore(page: Intent, fallback: Intent?): Boolean = try {
        UpdateReturn.forget(this)   // as in [start]: an app opened while an update goes in stays in front
        FireWatch.storeOpenedNow()
        postLaunch {
            try { startActivity(page.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), openAnim()) }
            catch (e: Exception) {
                android.util.Log.w("couchtv", "Amazon's Appstore page did not open (${e.javaClass.simpleName}): using the Appstore's own start")
                FireWatch.storeDone()
                fallback?.let { startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), openAnim()) }
            }
        }
        true
    } catch (e: Exception) {
        FireWatch.storeDone()
        false
    }

    /** How long the next app start waits (TV.holdLaunch): the aerial clip lets go just before an app opens,
     *  and the page needs a frame or two to draw the plain black that takes its place. Android keeps the
     *  page's last frame and shows it again on the way back; with the clip still in that frame, coming
     *  back went clip, then black, then the clip again. Used once, then back to 0. */
    @Volatile private var launchHoldMs = 0L
    private fun postLaunch(r: () -> Unit) {
        val hold = launchHoldMs.coerceIn(0L, 250L); launchHoldMs = 0L
        val go = { try { r() } catch (_: Exception) { } }
        main.postDelayed({
            val lf = leaveFrame; leaveFrame = null
            if (lf != null) copyUiThen(lf.first, lf.second, go) else if (stillOn) copyHomeThen(go) else go()
        }, hold)
    }

    /** An app opening from the home grows in over it (res/anim/app_open_enter, home_open_exit): the mirror of the
     *  way back (FireWatch.startHome), so the app's own start is hidden in the motion. */
    private fun openAnim(): android.os.Bundle? =
        runCatching { android.app.ActivityOptions.makeCustomAnimation(this, R.anim.app_open_enter, R.anim.home_open_exit).toBundle() }.getOrNull()

    // The clip paused as an app opens (leaveOnFrame): its name and where it is.
    @Volatile private var leaveFrame: Pair<String, Double>? = null
    private var leaveToken = 0
    /**
     * An app opens over a paused clip. Swapping in the clip's 10 s still first, a different and often brighter picture,
     * looked like a white flash and a frozen screen; decoding the frame on screen first held the app back a second.
     * So the app opens at once, over the paused clip (Android's picture of the home keeps it), and meanwhile the key
     * frame the clip is on (Aerials.grabFrame, at most 2 s back) goes under a copy of the home's own drawing (the
     * window's copy has a hole where the clip is), laid over the page for the way back. Then the page lets its clip go
     * (tv.aerialFrameLeft) and goes on from that frame when the home is back.
     */
    private fun copyUiThen(name: String, atSec: Double, go: () -> Unit) {
        stillOn = false
        val v = window.decorView
        var done = false
        val once = { if (!done) { done = true; go() } }
        val dir = aerialFolder()
        val token = ++leaveToken
        fun after(ui: Bitmap?) = Thread {
            val fr = dir?.let { d -> runCatching { Aerials.grabFrame(d, name, atSec) }.getOrNull() }
            val src = fr?.bmp ?: dir?.let { d -> runCatching { Aerials.poster(d, name, cacheDir)?.let { android.graphics.BitmapFactory.decodeFile(it.path) } }.getOrNull() }
            val full = if (ui != null && src != null) Bitmap.createBitmap(ui.width, ui.height, Bitmap.Config.ARGB_8888).also { out ->
                val c = Canvas(out)
                c.drawBitmap(src, null, android.graphics.Rect(0, 0, out.width, out.height), android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
                c.drawColor(Color.argb(70, 0, 0, 0))
                c.drawBitmap(ui, 0f, 0f, null)
            } else null
            ui?.recycle()
            if (fr == null) src?.recycle()
            val at = fr?.let { it.atUs / 1e6 } ?: -1.0
            main.post {
                if (token != leaveToken) return@post
                // back already (the app closed at once): the paused clip just plays on
                if (resumed) { js("window.tv && tv.aerialFrameLeft && tv.aerialFrameLeft(" + org.json.JSONObject.quote(name) + ", -2)"); return@post }
                if (full != null) coverWith(full)
                js("window.tv && tv.aerialFrameLeft && tv.aerialFrameLeft(" + org.json.JSONObject.quote(name) + ", " + at + ")")
            }
        }.start()
        if (Build.VERSION.SDK_INT < 26 || v.width <= 0 || v.height <= 0) { go(); after(null); return }
        try {
            val k = Math.max(1, Math.ceil(v.width / 1920.0).toInt())
            val bmp = Bitmap.createBitmap(v.width / k, v.height / k, Bitmap.Config.ARGB_8888)
            android.view.PixelCopy.request(window, bmp, { res ->
                once()
                after(if (res == android.view.PixelCopy.SUCCESS) bmp else { bmp.recycle(); null })
            }, main)
            main.postDelayed(once, 150)   // never hold an app back for a copy that does not come
        } catch (_: Throwable) { once(); after(null) }
    }

    // What is under the page while the aerial still shows (TV.aerialStill). Coming back from an app, Android
    // shows the picture it kept of the home and fades it out to the window's background before the page draws
    // again: black there was a dip to black, the bare still a flash brighter. A copy of the home as it is on
    // screen just before the app opens is the same picture, so that fade shows nothing.
    @Volatile private var stillOn = false
    private var stillBmp: Bitmap? = null
    private var groundGen = 0
    private fun setGround(bmp: Bitmap) {
        window.setBackgroundDrawable(android.graphics.drawable.BitmapDrawable(resources, bmp))
        root.background = android.graphics.drawable.BitmapDrawable(resources, bmp)
    }
    // A copy of the home laid over the page while an app is open. Android keeps a picture of the home to show
    // on the way back; taken of the page itself, the WebView had let its full screen layers go by then, and the
    // picture had a hole where the background was, with the app closing behind showing through it (Stremio's
    // grey launch screen and logo). Back in front, the page draws again under the copy, which then fades away.
    private var cover: android.widget.ImageView? = null
    /** The progress bar over the black start (StartBar.kt), only while the app starts: it goes when the page shows the
     *  home, when another screen takes its place, or after [START_BAR_MAX_MS] whatever happens. */
    private var startBar: StartBar? = null
    private fun showStartBar() {
        val b = StartBar(this)
        startBar = b
        val dm = resources.displayMetrics
        root.addView(b, FrameLayout.LayoutParams((dm.widthPixels * 0.24f).toInt(), (dm.heightPixels / 180).coerceAtLeast(3), android.view.Gravity.CENTER))
        main.postDelayed({ if (startBar === b) dropStartBar() }, START_BAR_MAX_MS)
        fun look() {
            if (startBar !== b || isDestroyed) return
            val w = web
            if (w == null) { main.postDelayed({ look() }, 200); return }
            w.evaluateJavascript(StartBar.HOW_FAR) { r ->
                if (startBar !== b) return@evaluateJavascript
                val n = r?.toIntOrNull() ?: 0
                if (n >= 4) b.finish { if (startBar === b) dropStartBar() }
                else { b.step(n); main.postDelayed({ look() }, 200) }
            }
        }
        look()
    }
    private fun dropStartBar() { startBar?.let { root.removeView(it) }; startBar = null }
    private fun coverWith(bmp: Bitmap, left: Boolean = false) {
        uncover(now = true)
        coverLeft = left
        val v = android.widget.ImageView(this).apply {
            setImageBitmap(bmp); scaleType = android.widget.ImageView.ScaleType.FIT_XY
            isFocusable = false; importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        root.addView(v, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        cover = v
        if (!left) main.postDelayed({ if (resumed && cover === v) uncover() }, 2500)   // no app came in front after all
    }
    /**
     * The same for a home without the aerial clips (those make their own copy as an app opens, with the clip's frame in
     * it): a picture of the home as it is left, laid over the page once it is out of sight. Without it the plain
     * ground showed on the way back from an app until the page had drawn again (a dark green before 0.13.39, black since).
     */
    private var stopped = false
    private var left: Bitmap? = null
    private var leaving = 0
    private fun copyLeft() {
        left = null
        val turn = ++leaving
        val v = window.decorView
        if (Build.VERSION.SDK_INT < 26 || aerialFolder() != null || !pageReady || cover != null || v.width <= 0 || v.height <= 0) return
        val (wide, low) = copySize(TvReport.memoryMb(this), v.width)
        runCatching {
            val b = Bitmap.createBitmap(wide, wide * v.height / v.width, if (low) Bitmap.Config.RGB_565 else Bitmap.Config.ARGB_8888)
            android.view.PixelCopy.request(window, b, { res ->
                if (res == android.view.PixelCopy.SUCCESS && turn == leaving && !resumed) { left = b; if (stopped) layLeft() } else b.recycle()
            }, main)
        }
    }
    /** Not when the screen went off: hours later the picture's clock would be wrong. */
    private fun layLeft() {
        val b = left ?: return
        left = null
        if (cover != null || getSystemService(android.os.PowerManager::class.java)?.isInteractive == false) return
        coverWith(b, left = true)
    }
    private var coverLeft = false   // the cover is that picture, not the aerial clips' copy
    private var shownTurn = 0
    private var coverPressed = false   // the remote was used with that picture up
    /**
     * Back in front with that picture up: it goes once the page has its photos and has drawn, at most [COVER_MAX_MS]. The page
     * answers the remote before that, unseen, so the home seemed frozen: a press takes the picture away as soon as there is a page.
     */
    private fun uncoverWhenShown(v: View) {
        val turn = ++shownTurn
        coverPressed = false
        val until = android.os.SystemClock.elapsedRealtime() + COVER_MAX_MS
        main.postDelayed({ if (turn == shownTurn && resumed && cover === v) uncover() }, COVER_MAX_MS)
        fun look() {
            if (turn != shownTurn || !resumed || cover !== v) return
            val again = { if (android.os.SystemClock.elapsedRealtime() < until) main.postDelayed({ look() }, 60) }
            val w = web
            if (w == null || !pageReady) { again(); return }
            w.evaluateJavascript(pageShown(turn, coverPressed)) { r ->
                if (turn != shownTurn || !resumed || web !== w) return@evaluateJavascript
                if (r != "1") { again(); return@evaluateJavascript }
                w.postVisualStateCallback(turn.toLong(), object : WebView.VisualStateCallback() {
                    override fun onComplete(id: Long) { main.postDelayed({ if (turn == shownTurn && resumed && cover === v) uncover() }, 50) }
                })
            }
        }
        look()
    }

    private fun uncover(now: Boolean = false) {
        val v = cover ?: return
        cover = null
        coverLeft = false
        if (now) { root.removeView(v); return }
        v.animate().alpha(0f).setDuration(220).withEndAction { root.removeView(v) }.start()
    }
    /** Back in front: the copy goes once the page has drawn under it. */
    private fun uncoverWhenDrawn() {
        val v = cover ?: return
        if (coverLeft) { uncoverWhenShown(v); return }
        val w = web ?: run { uncover(); return }
        try {
            w.postVisualStateCallback(1L, object : WebView.VisualStateCallback() {
                override fun onComplete(requestId: Long) { main.postDelayed({ if (cover === v) uncover() }, 250) }
            })
        } catch (_: Throwable) { }
        main.postDelayed({ if (cover === v) uncover() }, 1800)
    }

    private fun copyHomeThen(go: () -> Unit) {
        stillOn = false
        val v = window.decorView
        if (Build.VERSION.SDK_INT < 26 || v.width <= 0 || v.height <= 0) { go(); return }
        var done = false
        val once = { if (!done) { done = true; go() } }
        try {
            // at most 1920 wide: on a 4K Shield the window is 3840x2160, a 33 MB picture to copy, compose,
            // upload and fade (a hitch of up to 0.4 s on the way back); it shows for a second or so, scaled up
            val k = Math.max(1, Math.ceil(v.width / 1920.0).toInt())
            val bmp = Bitmap.createBitmap(v.width / k, v.height / k, Bitmap.Config.ARGB_8888)
            android.view.PixelCopy.request(window, bmp, { res ->
                if (res == android.view.PixelCopy.SUCCESS) {
                    // The window's own picture has a hole where the page's background is (the WebView draws a
                    // full screen layer of its own there): the clip's still goes under it, dimmed like the page.
                    val st = stillBmp
                    val full = Bitmap.createBitmap(bmp.width, bmp.height, Bitmap.Config.ARGB_8888).also { out ->
                        val c = Canvas(out)
                        if (st != null) c.drawBitmap(st, null, android.graphics.Rect(0, 0, out.width, out.height), android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
                        else c.drawColor(Color.BLACK)
                        c.drawBitmap(bmp, 0f, 0f, null)
                    }
                    bmp.recycle()
                    // laid over the page only: swapping the window's background as well showed one flat grey
                    // frame on a Shield as the app opened
                    groundGen++
                    coverWith(full)
                }
                once()
            }, main)
            main.postDelayed(once, 150)   // never hold an app back for a copy that does not come
        } catch (_: Throwable) { once() }
    }

    private fun start(i: Intent): Boolean = try {
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        UpdateReturn.forget(this)   // an app opened while an update goes in stays in front
        postLaunch { startActivity(i, openAnim()) }
        true
    } catch (e: Exception) {
        false
    }

    /** An app's drawable at the highest density it ships (null if it has none we can read). */
    private fun sharp(pkg: String, res: Int): android.graphics.drawable.Drawable? {
        if (res == 0) return null
        return try {
            packageManager.getResourcesForApplication(pkg).getDrawableForDensity(res, DisplayMetrics.DENSITY_XXXHIGH, null)
        } catch (e: Exception) { null }
    }

    private fun bannerBytes(ri: ResolveInfo): ByteArray? {
        val banner = sharp(ri.activityInfo.packageName, ri.activityInfo.bannerResource)
            ?: ri.activityInfo.loadBanner(packageManager)
            ?: ri.activityInfo.applicationInfo.loadBanner(packageManager)
        val bmp = Bitmap.createBitmap(640, 360, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(FLAP)
        if (banner != null) {
            drawBanner(banner, c)
        } else {
            iconTile(sharp(ri.activityInfo.packageName, ri.activityInfo.iconResource) ?: ri.loadIcon(packageManager), c)
        }
        return ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.JPEG, 90, it); bmp.recycle() }.toByteArray()
    }

    /**
     * A TV banner is meant to be 16:9, and almost all are. One that is another shape (Prime Video on a
     * Fire TV Stick looked squeezed, issue #181) keeps its proportions: it is fitted inside the tile
     * and the gap is filled with its own edge colour, never stretched.
     */
    private fun drawBanner(banner: Drawable, c: Canvas) {
        val w = banner.intrinsicWidth
        val h = banner.intrinsicHeight
        val ratio = if (w > 0 && h > 0) w.toFloat() / h else 16f / 9f
        if (Math.abs(ratio - 16f / 9f) < 0.05f) {
            banner.setBounds(0, 0, 640, 360)
            banner.draw(c)
            return
        }
        val tw = if (ratio >= 16f / 9f) 640 else (360 * ratio).toInt().coerceAtLeast(1)
        val th = if (ratio >= 16f / 9f) (640 / ratio).toInt().coerceAtLeast(1) else 360
        val src = Bitmap.createBitmap(tw, th, Bitmap.Config.ARGB_8888)
        banner.setBounds(0, 0, tw, th)
        banner.draw(Canvas(src))
        c.drawColor(src.getPixel(1, th / 2))
        c.drawBitmap(src, ((640 - tw) / 2).toFloat(), ((360 - th) / 2).toFloat(), android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
        src.recycle()
    }

    /**
     * Apps with no TV banner still get a full-bleed tile, so the grid reads as one design: the
     * icon's own background fills the tile and its logo sits in the middle.
     */
    private fun iconTile(icon: Drawable, c: Canvas) {
        // the icon as a plain square, without the launcher's round mask
        val n = 432
        val sq = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888)
        val sc = Canvas(sq)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && icon is android.graphics.drawable.AdaptiveIconDrawable) {
            icon.background?.apply { setBounds(0, 0, n, n); draw(sc) }
            icon.foreground?.apply { setBounds(0, 0, n, n); draw(sc) }
        } else {
            icon.setBounds(0, 0, n, n)
            icon.draw(sc)
        }
        // find the logo: everything that differs from the icon's edge colour
        val edge = sq.getPixel(2, n / 2)
        var l = n; var t = n; var r = 0; var b = 0
        for (y in 0 until n step 2) for (x in 0 until n step 2) {
            val px = sq.getPixel(x, y)
            val d = Math.abs(Color.red(px) - Color.red(edge)) + Math.abs(Color.green(px) - Color.green(edge)) +
                Math.abs(Color.blue(px) - Color.blue(edge))
            if (d > 60 && Color.alpha(px) > 128) { l = minOf(l, x); t = minOf(t, y); r = maxOf(r, x); b = maxOf(b, y) }
        }
        if (r <= l || b <= t) { l = n / 4; t = n / 4; r = n * 3 / 4; b = n * 3 / 4 }
        // every logo about the same size: 150 px tall at most, 440 px wide at most
        val s = minOf(150f / (b - t), 440f / (r - l)).coerceIn(0.5f, 3f)
        val size = (n * s).toInt()
        val left = (320 - (l + r) / 2f * s).toInt()
        val top = (180 - (t + b) / 2f * s).toInt()
        // fill any gap with the icon's own edge colour, stretched, so the tile has no join
        c.drawColor(edge)
        val p = android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG)
        val rect = { a: Int, bb: Int, cc: Int, dd: Int -> android.graphics.Rect(a, bb, cc, dd) }
        if (left > 0) c.drawBitmap(sq, rect(1, 0, 2, n), rect(0, top, left, top + size), p)
        if (left + size < 640) c.drawBitmap(sq, rect(n - 2, 0, n - 1, n), rect(left + size, top, 640, top + size), p)
        if (top > 0) c.drawBitmap(sq, rect(0, 1, n, 2), rect(left, 0, left + size, top), p)
        if (top + size < 360) c.drawBitmap(sq, rect(0, n - 2, n, n - 1), rect(left, top + size, left + size, 360), p)
        c.drawBitmap(sq, null, rect(left, top, left + size, top + size), p)
        sq.recycle()
    }

    /** The app's square icon as a PNG, for the small badge on Keep watching tiles. */
    private fun iconImage(pkg: String): ByteArray? {
        icons[pkg]?.let { return it }
        // kept on disk like the banners (by the app's update time): drawn and packed as a PNG afresh, every icon
        // cost the first frame of a home started again tens of ms of a busy CPU
        val version = try { packageManager.getPackageInfo(pkg, 0).lastUpdateTime } catch (e: Exception) { 0L }
        val file = java.io.File(java.io.File(filesDir, "icons").apply { mkdirs() }, "$pkg-$version-v1.png")
        DrawnArt.read(file)?.let { icons[pkg] = it; return it }
        return iconDrawn(pkg)?.also { b -> runCatching { DrawnArt.write(file, pkg, b) } }
    }

    private fun iconDrawn(pkg: String): ByteArray? {
        val ri = tvApps().firstOrNull { it.activityInfo.packageName == pkg }
        // At 256 px from the sharpest icon the app ships: at the TV's own xhdpi most icons are 96 px
        // and looked soft on a big 4K screen (issue #17).
        val d = ri?.let { sharp(pkg, it.activityInfo.iconResource) } ?: ri?.loadIcon(packageManager)
            ?: try { packageManager.getApplicationIcon(pkg) } catch (e: Exception) { return null }
        val bmp = Bitmap.createBitmap(256, 256, Bitmap.Config.ARGB_8888)
        d.setBounds(0, 0, 256, 256)
        d.draw(Canvas(bmp))
        val bytes = ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.PNG, 100, it); bmp.recycle() }.toByteArray()
        icons[pkg] = bytes
        return bytes
    }

    // ---------------------------------------------------------------- never stuck: the native grid

    /** A line on the plain ground while the first page is on its way, so a slow start does not look like a TV that is off. */
    private var starting: View? = null
    private fun showStarting() {
        if (starting != null) return
        dropStartBar()
        val v = TextView(this).apply { text = "Starting Couch TV"; setTextColor(CREAM_2); textSize = 20f; gravity = android.view.Gravity.CENTER; isFocusable = false }
        root.addView(v, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        starting = v
    }
    private fun removeStarting() { starting?.let { root.removeView(it) }; starting = null }

    private fun showFallback() {
        removeStarting()
        dropStartBar()
        if (fallback != null) return
        val dp = resources.displayMetrics.density
        fun px(v: Int) = (v * dp).toInt()

        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(px(48), px(28), px(48), px(28))
        }
        column.addView(TextView(this).apply {
            text = "Home"
            setTextColor(CREAM)
            textSize = 34f
            typeface = Typeface.create("sans-serif-condensed", Typeface.BOLD)
        })
        column.addView(TextView(this).apply {
            text = "The bridge isn't answering, so shows and picks are hidden. Your apps still work."
            setTextColor(CREAM_2)
            textSize = 17f
            setPadding(0, px(4), 0, px(18))
        })
        val grid = GridLayout(this).apply { columnCount = 5 }
        val tiles = tvApps().map { ri -> ri.activityInfo.packageName to ri } + listOf("settings" to null)
        for ((pkg, ri) in tiles) {
            val tile = FrameLayout(this).apply {
                isFocusable = true
                isClickable = true
                background = GradientDrawable().apply { setColor(FLAP); cornerRadius = px(4).toFloat() }
                foreground = GradientDrawable().apply { cornerRadius = px(6).toFloat() }
                setOnFocusChangeListener { v, has ->
                    v.animate().scaleX(if (has) 1.08f else 1f).scaleY(if (has) 1.08f else 1f).setDuration(150).start()
                    (v.foreground as GradientDrawable).setStroke(if (has) px(3) else 0, AMBER)
                    v.elevation = if (has) px(8).toFloat() else 0f
                }
                setOnClickListener { if (ri == null) startSettings(tvSettingsIntent()) else launchPackage(pkg) }
            }
            if (ri != null) {
                tile.addView(ImageView(this).apply {
                    val ai = ri.activityInfo
                    val b = ai.loadBanner(packageManager) ?: ai.applicationInfo.loadBanner(packageManager)
                    if (b != null) {
                        setImageDrawable(b); scaleType = ImageView.ScaleType.CENTER_CROP
                    } else {
                        setImageDrawable(ri.loadIcon(packageManager)); scaleType = ImageView.ScaleType.CENTER_INSIDE
                        setPadding(px(30), px(18), px(30), px(30))
                    }
                }, MATCH)
                if (ri.activityInfo.loadBanner(packageManager) == null && ri.activityInfo.applicationInfo.loadBanner(packageManager) == null) {
                    tile.addView(label(ri.loadLabel(packageManager).toString(), px(8)))
                }
            } else {
                tile.addView(label("Settings", px(8)))
            }
            grid.addView(tile, GridLayout.LayoutParams().apply {
                width = px(160); height = px(90)
                setMargins(px(9), px(9), px(9), px(9))
            })
        }
        column.addView(grid)
        val scroll = ScrollView(this).apply { isFillViewport = true; addView(column) }
        fallback = scroll
        root.addView(scroll, MATCH)
        grid.getChildAt(0)?.requestFocus()
        WakeMask.homeChanged()
    }

    private fun label(text: String, pad: Int) = TextView(this).apply {
        this.text = text
        setTextColor(CREAM)
        textSize = 15f
        gravity = Gravity.BOTTOM or Gravity.START
        setPadding(pad, pad, pad, pad)
        layoutParams = FrameLayout.LayoutParams(MATCH_W, MATCH_W)
    }

    private fun removeFallback() {
        fallback?.let { root.removeView(it) }
        fallback = null
    }

    private fun hideSystemBars() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.decorView.windowInsetsController?.let {
                it.hide(WindowInsets.Type.systemBars())
                it.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } else {
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility = (
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or
                View.SYSTEM_UI_FLAG_FULLSCREEN or
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE or
                View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or
                View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
            )
        }
    }

    companion object {
        /** On FireWatch's start of the home: it carries its own animation, which onNewIntent leaves in place. */
        const val EXTRA_ANIMATED = "couchtv.animated"
        /** The widest a Keep watching picture reaches the page (artShrunk): the widest card draws it about 520 px. */
        private const val ART_MAX_W = 640
        private const val PREF_SLOW_HOME_TIP_SHOWN = "slow_home_tip_shown"
        @Volatile private var shown:java.lang.ref.WeakReference<MainActivity>? = null
        /** The phone's Home settings page with no computer (option A), started once for the app's life. */
        @Volatile private var phone: PhoneServer? = null

        /** The port of the phone's Home settings page server while it runs (it serves /ha too), else null. */
        fun phonePagePort(): Int? = phone?.takeIf { it.isAlive }?.listeningPort?.takeIf { it > 0 }

        /**
         * Does this onTrimMemory level say the TV is short of memory? TRIM_MEMORY_UI_HIDDEN (20) does not: it only says
         * the home went out of sight, on every app opened. RUNNING_LOW (10) and RUNNING_CRITICAL (15) do, though their
         * numbers are lower: they are for a process Android keeps running, as it does while a service of ours is bound.
         */
        @Suppress("DEPRECATION")
        internal fun memoryIsShort(level: Int): Boolean =
            level >= android.content.ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW && level != android.content.ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN

        /** True while the home is resumed (in front). FireWatch checks this after a move to front on Android 10 (issue #202). */
        fun isInFront(): Boolean = shown?.get()?.resumed == true

        /**
         * Home pressed while the home is already in front (FireWatch): the page goes back to its first tile
         * without the activity being started again. A start, even of the activity already in front, has
         * Android pause and resume it around onNewIntent, and a pause lets go of the aerial clip: the old
         * photo flashed up and the clip loaded again, freezing the home for a moment on every press.
         */
        fun homeInFront(): Boolean {
            val a = shown?.get()?.takeIf { it.resumed } ?: return false
            a.main.post { a.js("window.tv && tv.home()") }
            return true
        }

        internal fun wakeContentReady(token: Any, ownDialog: Boolean): Boolean =
            shown?.get()?.wakeContentReady(token, ownDialog) == true

        /** What onNewIntent does for a Home press, for when FireWatch brought the home back without a new intent. */
        fun backToFirstTile() {
            val a = shown?.get() ?: return
            a.main.post { if (!a.isFinishing && !a.isDestroyed) a.js("window.tv && tv.home()") }
        }

        /** A TV's name, as apply.sh passes it: small letters, digits and dashes. */
        /** Couch TV Setup left a design code: the page, when it is up, gets the design now. */
        fun setupDesign() { shown?.get()?.let { a -> a.main.post { a.js("window.tv && tv.setupDesign && tv.setupDesign()") } } }

        /** Couch TV Setup says a design is waiting in the account's inbox: the page, when it is up, looks now. When it is not up yet (a cold
         *  start), the ask is kept in [checkPending] and the page takes it as soon as it is ready ([checkInboxPending]). */
        @Volatile private var checkPending = false
        fun checkInbox(): Boolean {
            val a = shown?.get()
            if (a == null) { checkPending = true; return true }
            a.main.post { a.js("window.tv && tv.checkInboxNow && tv.checkInboxNow()") }
            return true
        }
        fun isShowing(): Boolean = shown?.get() != null
        fun takeCheckPending(): Boolean { val p = checkPending; checkPending = false; return p }
        private val TV_NAME = Regex("[a-z0-9-]{1,32}")

        private val INPUT_ACTIONS = listOf(
            "android.settings.TV_INPUT_SETTINGS",           // some Android TV builds
            "com.android.tv.action.VIEW_INPUTS",            // the Live Channels input picker
            "com.google.android.tv.action.VIEW_INPUTS",
            "android.media.tv.action.SETUP_INPUTS",         // the system list of TV inputs
            "com.cvte.intent.ACTION_TIF_PLAYER"             // CVTE's input player, on the last input (#320)
        )
        private const val CVTE_TIF_LAUNCHER = "com.cvte.tiflauncher"
        /** Amazon's Live TV app, the only handler of the passthrough link on Fire OS (openInput). */
        private const val FIRE_LIVE_TV = "com.amazon.tv.livetv"
        private const val MAX_PHOTOS = 50   // same as MAX_PHOTOS in tv-home/web/app.js and bridge/server.py
        private const val RETRY_MS = 15_000L
        private const val REWARM_MS = 1_500L   // app changes this close together are read as one
        private const val OFFLINE_RETRY_MS = 60_000L   // looking for the bridge while the saved copy shows
        private const val OFFLINE_HOST = "home.tvos.invalid"
        private const val BUNDLED = "www/tv"   // the built-in copy, in the app's assets
        private const val SLOW_MS = 15_000L
        private const val STARTING_MS = 2_500L
        private const val NET_WAIT_MS = 15_000L   // at power-on, how long the first load waits for Wi-Fi
        private const val PICK_PHOTOS = 41
        private const val LISTEN = 43   // reminders: Android's speech screen
        // The screensaver: Google TV's Ambient mode settings (source and the Google Photos albums),
        // the short screen timeout the home sets for a moment, and what to put back afterwards.
        private const val AMBIENT_SETTINGS = "dreamx.two.panel.SETTINGS"
        private const val AMBIENT_DELAY_MS = 5000
        private const val SHORT_MS = 15_000
        private const val AMBIENT_RESTORE_MS = 600_000
        private const val AMBIENT_WINDOW_MS = 25_000L
        private const val AMBIENT_EARLY_MS = 4_000L   // a resume inside this long after a press is not the screensaver ending
        private const val MATCH_W = ViewGroup.LayoutParams.MATCH_PARENT
        private val MATCH = FrameLayout.LayoutParams(MATCH_W, MATCH_W)
        /**
         * 1 once the page can be looked at: its start cover gone, the scene showing done with its own fade in, and that
         * scene's photos decoded again and drawn. Chromium lets decoded photos go while the home is out of sight, and on
         * a TV with 2 GB (living room, 24 Dec 2026) the page was plain dark for 1.7 s until they were back. The Keep watching
         * pictures in view are waited for the same way, or they blinked as the picture went; one not loaded yet is not.
         * [pressed]: the remote was used, so a page that is there will do, its photos in or not.
         */
        private fun pageShown(turn: Int, pressed: Boolean) = "(function(){var d=document,w=window,c=d.documentElement.classList;if(c.contains('home-wait'))return 0;c.remove('home-in');if($pressed)return 1;" +
            "var s=d.querySelector('#scenes .scene.on');if(s&&+getComputedStyle(s).opacity<0.98)return 0;" +
            "var k=w.__cover;if(!k||k.t!==$turn){k=w.__cover={t:$turn,ok:0};var a=s?[].slice.call(s.querySelectorAll('img')):[];" +
            "a=a.concat([].filter.call(d.querySelectorAll('#shelf img'),function(i){var r=i.getBoundingClientRect();return i.complete&&i.naturalWidth&&r.left<w.innerWidth&&r.right>0}));" +
            "Promise.all(a.map(function(i){return i.getAttribute('src')&&i.decode?i.decode().then(null,function(){}):0}))" +
            ".then(function(){requestAnimationFrame(function(){requestAnimationFrame(function(){k.ok=1})})})}return k.ok})()"
        /**
         * The picture of the home that stands in for the page on the way back: how wide, and whether in 16 bit. It can stay up
         * for a second or more while the page gets ready, so it is as sharp as the screen (1920 at most): at 960 wide, as it
         * was on a 2 GB TV, the home looked blurred until it went. 8 MB, 4 MB on a 2 GB TV, 2 MB on a 1 GB one.
         */
        internal fun copySize(memoryMb: Int, screenWide: Int): Pair<Int, Boolean> =
            minOf(if (memoryMb in 1..1300) 1280 else 1920, screenWide) to (memoryMb in 1..2100)
        private const val START_BAR_MAX_MS = 20_000L
        private const val COVER_MAX_MS = 9_000L   // past the page's own 6 s start limit (home-in.js)
        private val GROUND = Color.parseColor("#000000")
        private val FLAP = Color.parseColor("#131614")
        private val CREAM = Color.parseColor("#F2EAD8")
        private val CREAM_2 = Color.parseColor("#BDB6A7")
        private val AMBER = Color.parseColor("#FFB52E")
    }
}
