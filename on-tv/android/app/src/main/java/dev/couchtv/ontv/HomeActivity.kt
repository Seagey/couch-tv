package dev.couchtv.ontv

import android.app.Activity
import android.content.Intent
import android.content.pm.ResolveInfo
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.drawable.AdaptiveIconDrawable
import android.graphics.drawable.Drawable
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.DisplayMetrics
import android.view.KeyEvent
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ImageView
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.concurrent.ConcurrentHashMap

/**
 * The TV home screen: the same page as the computer-bridge mode (tv-home/web), served by this
 * app's own server at 127.0.0.1. It is the home screen only when "Use as home screen" is switched
 * on in setup (the HOME filter is on an alias that is off by default).
 */
class HomeActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val inboxBusy = java.util.concurrent.atomic.AtomicBoolean(false)   // one look at the account's TV inbox at a time
    private var web: WebView? = null
    private var ready = false
    private val banners = ConcurrentHashMap<String, ByteArray>()
    private val icons = ConcurrentHashMap<String, ByteArray>()
    private val base get() = "http://127.0.0.1:${Store.port}"

    // The phone code changed (used, 5 wrong tries, a new one): the QR and computer line in Home settings,
    // and Edit on your phone, draw it again so they never show a dead code (tv.phoneLink in app.js).
    private val pinListener: (String?) -> Unit = { main.post { js("window.tv && tv.phoneLink && tv.phoneLink()") } }

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        App.startService(this)
        runCatching { WakeReturn.noteStart(this, intent) }   // a start the person made is told apart from our own reopen
        Auth.onPin(pinListener)
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        CookieManager.getInstance().setCookie(base, "couchtv_token=${Auth.internalToken}; path=/")
        window.setFormat(android.graphics.PixelFormat.OPAQUE)   // nothing below the home ever shows through it
        root = FrameLayout(this).apply { setBackgroundColor(GROUND) }
        setContentView(root)
        val w = makeWeb()
        web = w
        shown = java.lang.ref.WeakReference(this)
        showPage(w)
        hideBars()
        registerScreenOn()
        load()
    }

    /**
     * Low-memory TVs (1 GB): BridgeService keeps this process important, so Android never reclaims
     * the home page while another app is in front. Only when Android says memory is critical, and
     * the page is out of sight, drop the WebView; onStart builds it again. No timer, so normal use
     * never pays for a rebuild. The activity stays, so Back still lands here.
     */
    private fun release() {
        val w = web ?: return
        if (front || isFinishing || isDestroyed) return
        web = null; ready = false
        banners.clear(); icons.clear()
        root.removeView(w)   // the picture of the home (cover) stays in its place
        w.stopLoading(); w.removeAllViews(); w.destroy()
        android.util.Log.i("couchtv.home", "home page released (memory critical)")
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        // Only the most severe states: RUNNING_CRITICAL (this process runs a service) or COMPLETE (cached).
        // On a 1 GB TV, RUNNING_LOW arrives every time YouTube or Netflix starts; releasing then made every
        // return take 3 to 7 seconds, so it is left alone, as are UI_HIDDEN and RUNNING_MODERATE.
        if (level == TRIM_MEMORY_RUNNING_CRITICAL || level >= TRIM_MEMORY_COMPLETE) release()
    }

    override fun onStart() { super.onStart(); stopped = false; rebuildIfReleased() }

    /** Also called from onResume: the page can be released while this activity is paused but not stopped
     *  (partly covered), and then onStart never runs again, so it would stay blank. */
    private fun rebuildIfReleased() {
        if (web != null || isFinishing || isDestroyed) return
        val w = makeWeb()
        web = w
        showPage(w)
        hideBars()
        load()
    }

    // ---------------------------------------------------------------- no coloured flash on the way back
    //
    // Coming back from an app, the page is not there at once: Chromium let its drawing go while the home was out of
    // sight, and on a TV short of memory the whole page was released (release) and loads again. What showed meanwhile
    // was the plain ground, a dark green, on every Home or Back. So a picture of the home is taken as it is left
    // and laid over the page while it is out of sight; back in front it is there from the first frame, and goes once
    // the live page has drawn under it.
    private lateinit var root: FrameLayout
    private var cover: ImageView? = null
    private var copy: Bitmap? = null
    private var stopped = false
    private var leaving = 0      // which leave a copy belongs to: a late one from an earlier leave is dropped
    private var coverGen = 0     // which return is waiting to uncover

    private fun showPage(w: WebView) = root.addView(w, 0, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))

    /** The home as it is on screen now ([copySize]). */
    private fun takeCopy() {
        copy = null
        val turn = ++leaving
        val v = window.decorView
        if (android.os.Build.VERSION.SDK_INT < 26 || !ready || cover != null || v.width <= 0 || v.height <= 0) return
        val (wide, low) = copySize(TvReport.memoryMb(this), v.width)
        runCatching {
            val b = Bitmap.createBitmap(wide, wide * v.height / v.width, if (low) Bitmap.Config.RGB_565 else Bitmap.Config.ARGB_8888)
            android.view.PixelCopy.request(window, b, { res ->
                if (res == android.view.PixelCopy.SUCCESS && turn == leaving && !front) { copy = b; if (stopped) layCover() } else b.recycle()
            }, main)
        }
    }

    /** Over the page while nobody sees it. Not when the screen went off: hours later its clock would be wrong. */
    private fun layCover() {
        val b = copy ?: return
        copy = null
        if (cover != null || (getSystemService(android.os.PowerManager::class.java))?.isInteractive == false) return
        val v = ImageView(this).apply {
            setImageBitmap(b); scaleType = ImageView.ScaleType.FIT_XY
            isFocusable = false; importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        root.addView(v, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        cover = v
    }

    private fun uncover() {
        val v = cover ?: return
        cover = null
        v.animate().alpha(0f).setDuration(120).withEndAction { root.removeView(v) }.start()
    }

    private var coverPressed = false   // the remote was used with the picture up
    /**
     * Back in front: the picture goes once the live page has drawn, and in any case after [COVER_MAX_MS]. The page answers
     * the remote before that, unseen, so the home seemed frozen: a press takes the picture away as soon as there is a page.
     */
    private fun uncoverWhenDrawn() {
        if (cover == null) return
        val gen = ++coverGen
        coverPressed = false
        val until = android.os.SystemClock.elapsedRealtime() + COVER_MAX_MS
        main.postDelayed({ if (gen == coverGen && front) uncover() }, COVER_MAX_MS)
        fun look() {
            if (gen != coverGen || !front || cover == null) return
            val again = { if (android.os.SystemClock.elapsedRealtime() < until) main.postDelayed({ look() }, 60) }
            val w = web
            if (w == null || !ready) { again(); return }
            // a page that loaded afresh is black until it has its photo and its apps (home-in.js): wait for that, and
            // skip its fade in from black, which the picture stands in for
            w.evaluateJavascript(pageShown(gen, coverPressed)) { r ->
                if (gen != coverGen || !front || web !== w) return@evaluateJavascript
                if (r != "1") { again(); return@evaluateJavascript }
                w.postVisualStateCallback(gen.toLong(), object : WebView.VisualStateCallback() {
                    override fun onComplete(id: Long) { main.postDelayed({ if (gen == coverGen && front) uncover() }, 50) }
                })
            }
        }
        look()
    }

    override fun onStop() { super.onStop(); stopped = true; layCover() }

    private fun makeWeb(): WebView = WebView(this).apply {
            setBackgroundColor(GROUND)
            isFocusable = true; isFocusableInTouchMode = true
            // no ring round the whole screen when the page has the focus (a thin line round the welcome on the
            // TCL, 23 Nov 2026): the page draws its own focus
            if (android.os.Build.VERSION.SDK_INT >= 26) defaultFocusHighlightEnabled = false
            overScrollMode = View.OVER_SCROLL_NEVER
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.textZoom = 100
            addJavascriptInterface(Native(), "TVOS")
            // Home settings, About, Update couch-tv: looks at GitHub's releases; with the app's own ADB link,
            // Update to installs one itself after the launcher's checks, else it shows the steps (Update.kt)
            addJavascriptInterface(Update.Page(this@HomeActivity, this, base), "TVUP")
            // Home settings, About, Make Home open Couch TV (HomeKey.kt)
            addJavascriptInterface(HomeKey.Page(this@HomeActivity, this, base), "TVHK")
            // Play: no Ask AI, so no Ask sheet and the Ask AI widget says so (PlayPage.kt, ask.js)
            if (!PlayRules.askAi(BuildConfig.FLAVOR)) addJavascriptInterface(PlayPage(), "TVPLAY")
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) { if (url.startsWith(base)) { ready = true; view.requestFocus(); sendWaitingAtHome() } }
                override fun onReceivedError(view: WebView, req: WebResourceRequest, err: WebResourceError) {
                    // The server may still be starting: try again shortly.
                    if (req.isForMainFrame) { ready = false; view.loadUrl("about:blank"); main.postDelayed({ load() }, 700) }
                }
                /**
                 * Android took the page's process away (memory, usually while the TV sleeps) or it crashed. Not handled,
                 * that ends the whole app. Drop the dead page; in front it is built again at once, else when the home shows.
                 */
                override fun onRenderProcessGone(view: WebView, detail: android.webkit.RenderProcessGoneDetail): Boolean {
                    android.util.Log.w("couchtv.home", "home page process gone (crashed=${detail.didCrash()})")
                    if (web === view) {
                        web = null; ready = false
                        banners.clear(); icons.clear()
                        root.removeView(view)
                        main.postDelayed({ if (front) rebuildIfReleased() }, 1000)
                    }
                    view.destroy()
                    return true
                }
                // Only the home page itself may load here: its restart() (a new look, scenes, timer)
                // reloads it with location.replace, which was cancelled along with everything else.
                override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest) = !req.url.toString().startsWith("$base/tv/")
                override fun shouldInterceptRequest(view: WebView, req: WebResourceRequest): WebResourceResponse? {
                    val u = req.url
                    if (u.host != "tvos.invalid") return null
                    // a Watch Next card's picture the page cannot load itself (WatchNext.art, #122)
                    // a photo sent from the phone's Home settings page (Photos.kt), as the home app's own photos are
                    if (u.pathSegments.firstOrNull() == "photo") {
                        val f = Photos.file(u.lastPathSegment ?: "") ?: return null
                        return WebResourceResponse("image/jpeg", null, f.inputStream())
                    }
                    if (u.pathSegments.firstOrNull() == "art") {
                        val b = WatchNext.art(u.lastPathSegment ?: "") ?: return null
                        return WebResourceResponse("image/jpeg", null, ByteArrayInputStream(b))
                    }
                    val pkg = u.lastPathSegment ?: return null
                    val isIcon = u.pathSegments.firstOrNull() == "icon"
                    val img = (if (isIcon) iconImage(pkg) else bannerImage(pkg)) ?: return null
                    return WebResourceResponse(if (isIcon) "image/png" else "image/jpeg", null, ByteArrayInputStream(img))
                }
            }
        }

    /**
     * After a cold start the home opens before the app's server listens, and the
     * WebView showed Chrome's "ERR_CONNECTION_REFUSED" page for ~10 s. Wait (on the plain ground
     * colour) until the port answers, up to 30 s, then load; onReceivedError still retries after that.
     */
    private fun load() {
        Thread {
            val until = System.currentTimeMillis() + 30_000
            while (System.currentTimeMillis() < until) {
                val up = runCatching {
                    java.net.Socket().use { it.connect(java.net.InetSocketAddress("127.0.0.1", Store.port), 300) }
                }.isSuccess
                if (up) break
                Thread.sleep(250)
            }
            main.post { web?.loadUrl("$base/tv/") }
        }.start()
    }

    override fun onResume() { super.onResume(); front = true; rebuildIfReleased(); hideBars(); if (ready) js("window.tv && tv.resume()"); uncoverWhenDrawn(); Update.resumed(this) }
    // the video background stops while an app is in front
    override fun onPause() { super.onPause(); front = false; takeCopy(); js("window.tv && tv.pause && tv.pause()") }
    @Volatile private var front = false

    /** Force a WebView redraw and clear away/idle state when the TV wakes from deep standby (#442). */
    private fun registerScreenOn() {
        val filter = android.content.IntentFilter(Intent.ACTION_SCREEN_ON)
        if (android.os.Build.VERSION.SDK_INT >= 33) registerReceiver(screenOnReceiver, filter, android.content.Context.RECEIVER_NOT_EXPORTED)
        else registerReceiver(screenOnReceiver, filter)
    }

    private val screenOnReceiver = object : android.content.BroadcastReceiver() {
        override fun onReceive(c: android.content.Context, i: Intent) {
            if (i.action != Intent.ACTION_SCREEN_ON || !front) return
            web?.resumeTimers()
            web?.onResume()
            web?.invalidate()
            js("window.couchAway && couchAway(false); window.tv && tv.resume && tv.resume()")
        }
    }
    override fun onNewIntent(i: Intent) {
        super.onNewIntent(i)
        // brought back over an app: the home is there at once, no fade through the window's ground
        @Suppress("DEPRECATION") if (!front) runCatching { overridePendingTransition(0, 0) }
        runCatching { WakeReturn.noteStart(this, i) }
        js("window.tv && tv.home()")
    }

    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        // The mic/search button: the TV's own assistant opens, the page never sees it (VoiceKeys)
        VoiceKeys.handle(this, e)?.let { return it }
        if (cover != null && front && e.action == KeyEvent.ACTION_DOWN && (!e.isSystem || e.keyCode == KeyEvent.KEYCODE_BACK)) coverPressed = true   // see uncoverWhenDrawn
        if (e.keyCode == KeyEvent.KEYCODE_BACK) { if (e.action == KeyEvent.ACTION_UP && ready) js("window.tv && tv.back()"); return true }
        // Long press MENU opens setup, so the home screen can always reach it. Android marks a long
        // press on the repeated key down while the button is held (repeat 1, FLAG_LONG_PRESS), never
        // on the key up, so the old check on the key up never matched. The page opens a card's menu
        // on a short MENU press, so the press is held back until it is known: held, setup opens and
        // the page sees nothing; let go before that, the page gets the whole press then.
        if (e.keyCode == KeyEvent.KEYCODE_MENU) {
            when {
                e.action == KeyEvent.ACTION_DOWN && e.repeatCount == 0 -> menuHeld = false
                e.action == KeyEvent.ACTION_DOWN -> if (!menuHeld) {
                    menuHeld = true
                    // Kids mode: a kids profile cannot reach setup; a parent switches profile with the PIN first
                    if (!Kids.isKid(Now.who)) startActivity(Intent(this, SetupActivity::class.java))
                }
                e.action == KeyEvent.ACTION_UP && !menuHeld -> {
                    super.dispatchKeyEvent(KeyEvent.changeAction(e, KeyEvent.ACTION_DOWN))
                    return super.dispatchKeyEvent(e)
                }
            }
            return true
        }
        return super.dispatchKeyEvent(e)
    }
    private var menuHeld = false

    private fun js(code: String) { web?.takeIf { ready }?.evaluateJavascript(code, null) }

    private fun hideBars() {
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.R) {
            window.decorView.windowInsetsController?.let {
                it.hide(WindowInsets.Type.systemBars()); it.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } else {
            // Android 9 and 10 (many Fire TV sticks and older Android TVs) only have the old flags
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or
                View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or
                View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
        }
    }

    // ---------------------------------------------------------------- what the page can ask for (window.TVOS)

    inner class Native {
        @JavascriptInterface fun apps(): String {
            val out = JSONArray()
            val apps = tvApps()
            val others = Tv.otherApps(apps.map { it.first.activityInfo.packageName })
            for ((ri, label) in apps) {
                val ai = ri.activityInfo
                out.put(JSONObject().put("package", ai.packageName).put("label", label)
                    .put("hasBanner", ai.banner != 0 || ai.applicationInfo.banner != 0)
                    .apply { if (ai.packageName in others) put("other", true) })
            }
            return out.toString()
        }
        /** This app can list apps not made for TV: the page shows the switch only then. */
        @JavascriptInterface fun otherApps(): Boolean = true
        @JavascriptInterface fun launch(pkg: String): Boolean {
            val i = Tv.launchIntent(pkg) ?: return false
            main.post { runCatching { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } }
            return true
        }
        @JavascriptInterface fun openUrl(url: String): Boolean {
            if (!url.startsWith("http://") && !url.startsWith("https://")) return false
            val uri = Uri.parse(url)
            if (uri.host.isNullOrEmpty()) return false
            // Play: no browser from a TV app (TV-WB); a QR code for the phone instead (LinkQrActivity)
            if (!PlayRules.opensBrowser(BuildConfig.FLAVOR)) { main.post { LinkQrActivity.show(this@HomeActivity, url) }; return true }
            val intent = Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (packageManager.resolveActivity(intent, 0) == null) return false
            main.post { runCatching { startActivity(intent) } }
            return true
        }
        @JavascriptInterface fun openSettings(): Boolean = runCatching { Tv.openSettings() }.isSuccess
        /**
         * The gear menu's Phone remote (launch audit, 24 Nov 2026: /get says "open Settings, then Phone remote", and the home's
         * gear had none): the setup screen's Settings, on Phone remote, with its QR and code. Back comes back to the home.
         */
        @JavascriptInterface fun openPhoneRemote(): Boolean {
            val i = Intent(this@HomeActivity, SetupActivity::class.java).putExtra(SetupActivity.PHONE_REMOTE, true)
            main.post { runCatching { startActivity(i) } }
            return true
        }
        /** A Keep watching card from Android's Watch Next rows (#122): the page opens it here, as the TV home app does. */
        @JavascriptInterface fun openWatchNext(id: String): Boolean = runCatching { WatchNext.open(id) }.getOrDefault(false)
        @JavascriptInterface fun version(): String = BuildConfig.VERSION_NAME
        /** Home settings, This TV, Running: is a computer with Couch TV Setup looking after this TV right now (couchtv_helper_seen is fresh) and the TV's own switch On? With the switch Off nothing opens Couch TV, so the row must not say it does. */
        @JavascriptInterface fun helperSeen(): Boolean = runCatching { WakeReturn.helperFresh(this@HomeActivity) && WakeReturn.enabled(this@HomeActivity) }.getOrDefault(false)
        /** The VPN widget (Vpn.kt): "on", "off" or "" when Android could not tell. */
        @JavascriptInterface fun vpn(): String = Vpn.state(this@HomeActivity)
        /** Total memory in MB (0 if unknown), sent with a design fetch only (design-code.js, TvReport.kt). */
        @JavascriptInterface fun memoryMb(): Int = TvReport.memoryMb(this@HomeActivity)
        /** The kind of TV (platform, sdk, memMb, res, model) as JSON, sent with a design fetch only (TvReport.profileJson). */
        @JavascriptInterface fun tvProfile(): String = TvReport.profileJson(this@HomeActivity)
        // Couch TV Setup's link to the account (AccountLink.kt): only whether there is one reaches the page
        @JavascriptInterface fun accountLinked(): Boolean = AccountLink.linked(AccountLink.kv(this@HomeActivity))
        @JavascriptInterface fun setupDesignCode(): String = AccountLink.pendingCode(AccountLink.kv(this@HomeActivity), System.currentTimeMillis()) ?: ""
        @JavascriptInterface fun setupDesignDone() = AccountLink.codeDone(AccountLink.kv(this@HomeActivity))
        @JavascriptInterface fun unlinkAccount(): Boolean {
            val kv = AccountLink.kv(this@HomeActivity)
            val had = AccountLink.token(kv)
            AccountLink.unlink(kv)
            had?.let { AccountLink.letGo(it) }
            return true
        }
        // the account's TV inbox, asked from Kotlin so the link never reaches the page (answer: tv.accountInbox)
        @JavascriptInterface fun accountInbox(): Boolean {
            val kv = AccountLink.kv(this@HomeActivity)
            if (!AccountLink.linked(kv) || !inboxBusy.compareAndSet(false, true)) return false
            Thread {
                val r = try { AccountLink.inbox(kv) } finally { inboxBusy.set(false) }
                main.post { js("window.tv && tv.accountInbox && tv.accountInbox(" + JSONObject.quote(r.toString()) + ")") }
            }.start()
            return true
        }
        // the pool's readings or a switch through the account (AccountLink.pool, lane C); the answer comes back through tv.accountPool
        @JavascriptInterface fun accountPool(arg: String?): Boolean {
            val kv = AccountLink.kv(this@HomeActivity)
            if (!AccountLink.linked(kv) || AccountLink.poolBody(arg) == null) return false
            Thread {
                val r = AccountLink.pool(kv, arg)
                main.post { js("window.tv && tv.accountPool && tv.accountPool(" + JSONObject.quote(r.toString()) + ")") }
            }.start()
            return true
        }
        @JavascriptInterface fun keep(key: String, value: String) { getSharedPreferences("page", MODE_PRIVATE).edit().putString(key, value).apply() }
        @JavascriptInterface fun kept(key: String): String? = getSharedPreferences("page", MODE_PRIVATE).getString(key, null)
        @JavascriptInterface fun setScreenOff(off: Boolean): Boolean {
            main.post {
                runCatching {
                    val lp = window.attributes
                    lp.screenBrightness = if (off) 0.0f else WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
                    window.attributes = lp
                }
            }
            return true
        }
        @JavascriptInterface fun powerOff(): Boolean {
            Thread { runCatching { Tv.powerOff() } }.start()
            return true
        }

        /** The TV's inputs and switching to one: the home's Input menu and pinned input tiles (Tv.inputs). */
        @JavascriptInterface fun tvInputs(): String = Tv.inputs().toString()
        @JavascriptInterface fun openInput(id: String): Boolean = Tv.openInput(id)
        @JavascriptInterface fun openInputs(): Boolean = Tv.openInputs()
        /** Home settings on the TV took off a photo that came from the phone: its file goes too (Photos.kt). */
        @JavascriptInterface fun removePhoto(file: String) { Photos.delete(file) }

        /** Holding OK on an app, "Uninstall": Android's own remove dialog (falls back to App info). */
        @JavascriptInterface fun uninstall(pkg: String): Boolean {
            if (pkg.isBlank() || pkg == packageName) return false
            main.post {
                val del = Intent(Intent.ACTION_DELETE, Uri.parse("package:$pkg")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                try {
                    startActivity(del)
                } catch (_: Exception) {
                    runCatching {
                        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg"))
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }
                }
            }
            return true
        }

        /** Holding OK on an app, "App info": Android's app details screen for that package. */
        @JavascriptInterface fun appInfo(pkg: String): Boolean {
            if (pkg.isBlank()) return false
            main.post {
                runCatching {
                    startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg"))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
            }
            return true
        }
    }

    /** At home changes a phone sent while the page was not there yet: handed over once it has loaded. */
    private fun sendWaitingAtHome() {
        if (!hasWaiting()) return
        // onPageFinished also comes after a failed load (the server still starting): only a page that
        // really is the home, with tv.atHomeEdit, gets the waiting changes; otherwise they keep waiting
        web?.evaluateJavascript(PageCode.CAN_TAKE_AT_HOME) { answer ->
            if (PageCode.isTrue(answer)) takeWaiting().forEach { js("window.tv && tv.atHomeEdit && tv.atHomeEdit(" + PageCode.json(it) + ")") }
        }
    }

    /** The apps with their labels, by label. Each label is read once: sorting on loadLabel read it again for every comparison. */
    private fun tvApps(): List<Pair<ResolveInfo, String>> = Tv.tvLaunchables().filter { it.activityInfo.packageName != packageName }
        .map { it to it.loadLabel(packageManager).toString() }.sortedBy { it.second.lowercase() }

    /** One of them, for its picture: the page asks for a banner and an icon per app, so never the whole list each time. */
    private fun tvApp(pkg: String): ResolveInfo? = if (pkg == packageName) null else Tv.tvLaunchables(pkg).firstOrNull()

    // ---------------------------------------------------------------- app tiles (same drawing as the computer-bridge launcher)

    private fun bannerImage(pkg: String): ByteArray? {
        banners[pkg]?.let { return it }
        val ri = tvApp(pkg) ?: return null
        val bmp = Bitmap.createBitmap(640, 360, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(FLAP)
        val banner = sharp(ri.activityInfo.packageName, ri.activityInfo.bannerResource) ?: ri.activityInfo.loadBanner(packageManager)
            ?: ri.activityInfo.applicationInfo.loadBanner(packageManager)
        if (banner != null) { banner.setBounds(0, 0, 640, 360); banner.draw(c) }
        else iconTile(sharp(ri.activityInfo.packageName, ri.activityInfo.iconResource) ?: ri.loadIcon(packageManager), c)
        val bytes = ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.JPEG, 90, it); bmp.recycle() }.toByteArray()
        banners[pkg] = bytes
        return bytes
    }

    private fun iconTile(icon: Drawable, c: Canvas) {
        val n = 432
        val sq = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888)
        val sc = Canvas(sq)
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O && icon is AdaptiveIconDrawable) {
            icon.background?.apply { setBounds(0, 0, n, n); draw(sc) }; icon.foreground?.apply { setBounds(0, 0, n, n); draw(sc) }
        } else { icon.setBounds(0, 0, n, n); icon.draw(sc) }
        val edge = sq.getPixel(2, n / 2)
        c.drawColor(edge)
        val size = 220
        c.drawBitmap(sq, null, android.graphics.Rect(320 - size / 2, 180 - size / 2, 320 + size / 2, 180 + size / 2), android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
        sq.recycle()
    }

    // The dock's app icons. Drawn at 256 px from the app's sharpest icon (xxxhdpi where it has one),
    // not the TV's own density: a TV runs at xhdpi, where most icons are 96 px, and those looked soft
    // stretched over a dock tile on a big 4K screen (issue #17).
    private fun iconImage(pkg: String): ByteArray? {
        icons[pkg]?.let { return it }
        val ri = tvApp(pkg)
        val d = ri?.let { sharp(pkg, it.activityInfo.iconResource) }
            ?: try { sharp(pkg, packageManager.getApplicationInfo(pkg, 0).icon) ?: packageManager.getApplicationIcon(pkg) } catch (e: Exception) { return null }
        val n = 256
        val bmp = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888)
        // A non-square icon (a wide wordmark) keeps its shape: fit it inside the square, centred (#181).
        val iw = d.intrinsicWidth; val ih = d.intrinsicHeight
        // Android 7.1 and older (Fire OS 6) have no AdaptiveIconDrawable class: an unguarded `is`
        // check there throws NoClassDefFoundError and the home crashes while drawing the dock.
        val adaptive = android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O && d is AdaptiveIconDrawable
        if (!adaptive && iw > 0 && ih > 0 && iw != ih) {
            val w = if (iw > ih) n else (n * iw / ih).coerceAtLeast(1)
            val h = if (ih > iw) n else (n * ih / iw).coerceAtLeast(1)
            d.setBounds((n - w) / 2, (n - h) / 2, (n + w) / 2, (n + h) / 2)
        } else d.setBounds(0, 0, n, n)
        d.draw(Canvas(bmp))
        val bytes = ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.PNG, 100, it); bmp.recycle() }.toByteArray()
        icons[pkg] = bytes
        return bytes
    }

    /** An app's drawable at the highest density it ships (null if it has none we can read). */
    private fun sharp(pkg: String, res: Int): Drawable? {
        if (res == 0) return null
        return try {
            packageManager.getResourcesForApplication(pkg).getDrawableForDensity(res, DisplayMetrics.DENSITY_XXXHIGH, null)
        } catch (e: Exception) { null }
    }

    override fun onDestroy() {
        Auth.offPin(pinListener)
        runCatching { unregisterReceiver(screenOnReceiver) }
        if (shown?.get() === this) shown = null
        web?.let { web = null; it.stopLoading(); it.destroy() }
        super.onDestroy()
    }

    companion object {
        /** Couch TV Setup left a design code (SetupLink.kt): the page, when it is up, gets the design now. */
        fun setupDesign() { shown?.get()?.let { a -> a.main.post { a.js("window.tv && tv.setupDesign && tv.setupDesign()") } } }
        @Volatile private var shown: java.lang.ref.WeakReference<HomeActivity>? = null

        /** True while the home is resumed (in front). FireHome checks this after a move to front on Android 10 (issue #202). */
        fun isInFront(): Boolean = shown?.get()?.front == true

        /**
         * Shows settings saved by a phone or a setup tool straight away (#96). The home page reads
         * them again only in tv.resume(), when it comes back on screen, so after a save from
         * another device the dock and weather stayed as they were until Home was pressed.
         * Only while the home is on screen: behind another app, tv.resume() would start the
         * background video under it, and onResume reads everything again anyway. Saves that come
         * close together (a phone saving several things) make one refresh, not one each.
         */
        fun refresh() {
            refresher.removeCallbacks(refreshNow)
            refresher.postDelayed(refreshNow, 400)
        }

        /** Words typed on the phone (Type on the TV) put straight into the home's open typing box, with no
         *  ADB: the home's own page takes them (app.js tv.typeText). True when the home is on screen. */
        fun typeText(t: String): Boolean {
            val a = shown?.get() ?: return false
            if (!a.front || a.isFinishing || a.isDestroyed) return false
            refresher.post { a.js("window.tv && tv.typeText && tv.typeText(" + PageCode.string(t) + ")") }
            return true
        }

        /**
         * At home (the note, lists, guest Wi-Fi, guide, calendar links) from the phone's Home settings page.
         * The home page keeps them in its own store on this TV (athome.js), so they are handed across the
         * way typeText hands words in: the page's tv.atHomeRead and tv.atHomeEdit, answered back here.
         * Works with the home behind an app too, as long as its page is loaded. Null: no page to ask now.
         */
        fun atHomeRead(): JSONObject? = ask("window.tv && tv.atHomeRead ? tv.atHomeRead() : null")

        /**
         * Null: the page is not loaded; the change waits on this TV (the app's own storage, kept across a
         * restart) and goes in when the page loads. Lists and the guide are sent whole, so they are only
         * taken while the page can say what is there now ("refused" otherwise), never queued blind.
         */
        fun atHomeEdit(edit: JSONObject): JSONObject? {
            val code = "window.tv && tv.atHomeEdit ? tv.atHomeEdit(" + PageCode.json(edit.toString()) + ") : null"
            ask(code)?.let { return it }
            if (live() != null) return JSONObject().put("ok", false).put("error", "The TV home did not answer. Try again.")
            if (edit.has("lists") || edit.has("guide"))
                return JSONObject().put("ok", false).put("refused", true).put("error", "Open the Couch TV home on the TV first, then save again.")
            synchronized(waitLock) {
                val list = waiting()
                if (list.length() >= WAIT_MAX) return JSONObject().put("ok", false).put("refused", true)
                    .put("error", "The TV is holding $WAIT_MAX changes already. Open the Couch TV home on the TV, then save again.")
                Store.putStr(WAIT_KEY, list.put(edit).toString())
            }
            return null
        }

        private const val WAIT_KEY = "athome_waiting"
        private const val WAIT_MAX = 20
        private val waitLock = Any()
        private fun waiting(): JSONArray = Store.str(WAIT_KEY)?.let { runCatching { JSONArray(it) }.getOrNull() } ?: JSONArray()
        private fun hasWaiting(): Boolean = waiting().length() > 0
        private fun takeWaiting(): List<String> = synchronized(waitLock) {
            val a = waiting(); Store.putStr(WAIT_KEY, null)
            (0 until a.length()).mapNotNull { a.optJSONObject(it)?.toString() }
        }


        private fun live(): HomeActivity? = shown?.get()?.takeIf { !it.isFinishing && !it.isDestroyed && it.ready && it.web != null }

        /** Runs code in the home page and waits up to 4 s for its answer (an object, as JSON). */
        private fun ask(code: String): JSONObject? {
            val a = live() ?: return null
            val got = java.util.concurrent.atomic.AtomicReference<String?>(null)
            val done = java.util.concurrent.CountDownLatch(1)
            refresher.post {
                val w = a.web
                if (w == null || !a.ready) done.countDown()
                else w.evaluateJavascript(code) { v -> got.set(v); done.countDown() }
            }
            if (!done.await(4, java.util.concurrent.TimeUnit.SECONDS)) return null
            val v = got.get()?.takeIf { it.startsWith("{") } ?: return null
            return runCatching { JSONObject(v) }.getOrNull()
        }

        /** A phone signed in to Home Assistant, saved its ticks or disconnected (app.couchtv.ha.HaPhone): the home reads smart home again. */
        fun smartChanged() {
            refresher.post { shown?.get()?.takeIf { !it.isFinishing && !it.isDestroyed }?.js("window.smartHome && smartHome.phoneChanged && smartHome.phoneChanged()") }
        }

        /** What onNewIntent does, for when the home came back without a new intent (FireHome.bringForward). */
        fun home() {
            refresher.post { shown?.get()?.takeIf { !it.isFinishing && !it.isDestroyed }?.js("window.tv && tv.home()") }
        }

        private val refresher = Handler(Looper.getMainLooper())
        private val refreshNow = Runnable {
            val a = shown?.get()
            if (a != null && a.front && !a.isFinishing && !a.isDestroyed) a.js("window.tv && tv.resume()")
        }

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
        private const val COVER_MAX_MS = 9_000L   // past the page's own 6 s start limit (home-in.js)
        private val GROUND = Color.BLACK
        private val FLAP = Color.parseColor("#131614")
    }
}
