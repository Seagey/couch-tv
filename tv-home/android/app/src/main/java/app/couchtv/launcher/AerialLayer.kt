package app.couchtv.launcher

import android.content.Context
import android.graphics.SurfaceTexture
import android.media.MediaPlayer
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.view.Choreographer
import android.view.Surface
import android.view.SurfaceHolder
import android.view.SurfaceView
import org.json.JSONArray
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * The aerial clips (home.aerials) played natively, under the page.
 *
 * In the page, a playing clip made Chromium composite the whole home again for every video frame: on a Shield
 * about 80% of one core (the app's GPU and compositor threads and the renderer) for as long as the home was on
 * screen, with the focus moves fighting it for frames. Here the clip is decoded by Android's own player into a
 * texture and drawn by OpenGL into a SurfaceView behind the WebView, which is see-through over it. The page then
 * draws only when something on it changes (measured on a Shield: 96% of a core down to about 30%).
 *
 * The frost under the glass panels (app.js frostTick, once a backdrop-filter on one shaped layer) is drawn here
 * too, from the same frame: the panels' outlines come from the page (frost()), the frame is shrunk to a quarter,
 * blurred (the CSS blur(1.75rem), 28 px at 1080) and saturated (saturate(170%)) inside them.
 *
 * What the page's player needed workarounds for is simply not there: no grey first frames (nothing is drawn until
 * a frame has come), no decoder to hand over or copy of the frame to make on the way to an app (the frame stays in
 * the texture), and the way back shows that frame at once and goes on from it. While the home is away the player
 * is paused; after [AWAY_RELEASE_MS] it lets go of the decoder, keeping a copy of its frame, and comes back from
 * exactly that frame.
 *
 * Everything here runs on one thread ("aerial"); the public calls post to it. Any failure to set up OpenGL or to
 * play five clips in a row is reported (Listener.failed) and the page plays the clips itself, as before.
 */
internal class AerialLayer(private val context: Context, private val folder: String, private val listener: Listener) :
    SurfaceHolder.Callback {

    interface Listener {
        /** A clip is fading in ([name], its [title]): the page shows the caption. Called on the aerial thread. */
        fun shown(name: String, title: String)
        /** The layer cannot play: the page goes back to its own players. Called on the aerial thread. */
        fun failed(why: String)
    }

    private class Clip(val name: String, val title: String, val night: Boolean)

    val view = SurfaceView(context)
    private val thread = HandlerThread("aerial").also { it.start() }
    private val h = Handler(thread.looper)
    private val mainH = Handler(android.os.Looper.getMainLooper())
    private var screenOn = false

    // ---- state, aerial thread only ----
    private var dead = false
    private var nightFrom = 19
    private var dayFrom = 6
    private var clips: List<Clip> = emptyList()
    private val queue = ArrayList<Clip>()
    private var queueNight: Boolean? = null
    private var started = false
    private var player: MediaPlayer? = null
    private var playerReady = false
    private var cur: Clip? = null
    private var resumeAtMs = 0          // where the clip goes on from after the player was let go
    private var failedInRow = 0
    private var framesSinceStart = 0    // frames of the current player seen (it shows from the 2nd)
    private var showingHeld = false     // the frame on screen is the held copy, not the live texture
    private var hasFrame = false        // the live texture holds a frame of the current clip
    private var away = false            // the activity is paused
    private var awaySince = 0L
    private val holds = HashSet<String>()
    // alpha of the clip over black, faded in and out
    private var alpha = 0f
    private var fadeFrom = 0f
    private var fadeTo = 0f
    private var fadeStart = 0L
    private var fadeMs = 0L
    private var fadingOut = false
    private var frost = FloatArray(0)   // x, y, w, h, r per panel, in the view's pixels
    private var surfW = 0
    private var surfH = 0

    // ---- GL ----
    private var eglDisplay: EGLDisplay = EGL14.EGL_NO_DISPLAY
    private var eglContext: EGLContext = EGL14.EGL_NO_CONTEXT
    private var eglConfig: EGLConfig? = null
    private var pbuffer: EGLSurface = EGL14.EGL_NO_SURFACE
    private var window: EGLSurface = EGL14.EGL_NO_SURFACE
    private var oesTex = 0
    private var st: SurfaceTexture? = null
    private var stSurface: Surface? = null
    private val texMatrix = FloatArray(16)
    private var progOes = 0
    private var progTex = 0
    private var progBlur = 0
    private var progFrost = 0
    private var quad: FloatBuffer? = null
    // the quarter size copy and its blur (ping pong), the held copy of a frame at full size, and a spare for
    // carrying the held copy over to a new screen size
    private val fbo = IntArray(4)
    private val fboTex = IntArray(4)
    private var smallW = 0
    private var smallH = 0
    private var heldW = 0
    private var heldH = 0
    private var heldValid = false

    init {
        view.holder.addCallback(this)
        h.post { if (!setUpGl()) fail("OpenGL could not start") }
    }

    // ---------------- public, any thread ----------------

    /** Start the clips with the page's settings (home.aerials): {night_from, day_from}. Again: nothing new. */
    fun start(cfg: String) = h.post {
        if (dead) return@post
        runCatching { org.json.JSONObject(cfg) }.getOrNull()?.let {
            nightFrom = it.optInt("night_from", 19); dayFrom = it.optInt("day_from", 6)
        }
        if (started) { cur?.let { c -> if (alpha > 0f || fadeTo > 0f) listener.shown(c.name, c.title) }; return@post }
        clips = readClips()
        if (clips.isEmpty()) { fail("no clips"); return@post }
        started = true
        next()
    }

    /** The home is in front (true) or another app, the screensaver or standby is (false). */
    fun setResumed(resumed: Boolean) = h.post {
        if (dead) return@post
        away = !resumed
        if (away) awaySince = SystemClock.elapsedRealtime()
        update()
        if (away) h.postDelayed(letGoIfStillAway, AWAY_RELEASE_MS)
    }

    /** The page holds the clip for a reason of its own (a dark screen, the ambient clock), or lets it go on. */
    fun hold(why: String, on: Boolean) = h.post {
        if (dead) return@post
        if (on) holds.add(why) else holds.remove(why)
        update()
    }

    /** The glass panels' outlines: "x,y,w,h,r;..." in the view's pixels ("" for none). */
    fun frost(rects: String) {
        val parts = rects.split(';').filter { it.isNotBlank() }
        val out = FloatArray(parts.size * 5)
        var n = 0
        for (p in parts) {
            val v = p.split(',')
            if (v.size != 5) continue
            for (k in 0 until 5) out[n * 5 + k] = v[k].toFloatOrNull() ?: 0f
            n++
        }
        val a = if (n * 5 == out.size) out else out.copyOf(n * 5)
        h.post { if (!dead && !a.contentEquals(frost)) { frost = a; requestDraw() } }
    }

    /** The frost fades to [to] (0..1) over [ms]: the aerial screensaver takes the panels and their glass away. */
    fun frostFade(to: Float, ms: Long) = h.post {
        if (dead) return@post
        frostFrom = frostA; frostTo = to.coerceIn(0f, 1f); frostStart = SystemClock.uptimeMillis(); frostMs = ms.coerceAtLeast(0L)
        if (frostMs == 0L) frostA = frostTo
        h.removeCallbacks(frostTick); h.post(frostTick)
    }
    private var frostA = 1f
    private var frostFrom = 1f
    private var frostTo = 1f
    private var frostStart = 0L
    private var frostMs = 0L
    private fun stepFrost() {
        if (frostMs <= 0L) { frostA = frostTo; return }
        val t = ((SystemClock.uptimeMillis() - frostStart).toFloat() / frostMs).coerceIn(0f, 1f)
        frostA = frostFrom + (frostTo - frostFrom) * (t * t * (3f - 2f * t))
        if (t >= 1f) frostMs = 0L
    }
    private val frostTick: Runnable = Runnable { requestDraw() }

    /** Measuring builds only (MainActivity.Native.aerialDebug): "end" jumps to 3 s before the clip's end; "state". */
    fun debug(cmd: String): String {
        val out = arrayOf("")
        val done = CountDownLatch(1)
        h.post {
            val p = player
            if (cmd == "end" && p != null && playerReady) runCatching { p.seekTo(p.duration - 3000) }
            if (cmd == "fail") fail("asked to (debug)")
            if (cmd.startsWith("mode=")) { dbgMode = cmd.removePrefix("mode="); dbgUpd = 0; dbgDraw = 0; dbgN = 0 }
            if (cmd.startsWith("play=")) { val n = cmd.removePrefix("play="); open(Clip(n, n, false), 0, fadeIn = true) }
            if (cmd.startsWith("direct=")) {
                // straight to the SurfaceView (no GL): what the overlay alone costs
                val n = cmd.removePrefix("direct=")
                freePlayer(); dropWindow()
                val f = java.io.File(folder, n)
                player = MediaPlayer().apply { setDataSource(f.path); setDisplay(view.holder); isLooping = true; setVolume(0f, 0f); setOnPreparedListener { it.start() }; prepareAsync() }
                dbgMode = "nodraw"
            }
            out[0] = "clip=${cur?.name} player=${p != null} ready=$playerReady alpha=$alpha held=$showingHeld/$heldValid away=$away holds=$holds " +
                "frames=$framesSinceStart upd=${dbgUpd / 1000 / dbgN.coerceAtLeast(1)}us draw=${dbgDraw / 1000 / dbgN.coerceAtLeast(1)}us n=$dbgN pos=${runCatching { p?.currentPosition }.getOrNull()} frost=${frost.size / 5} frostA=$frostA dead=$dead"
            done.countDown()
        }
        done.await(1, TimeUnit.SECONDS)
        return out[0]
    }

    fun release() {
        h.post {
            dead = true
            h.removeCallbacksAndMessages(null)
            freePlayer()
            pending?.let { runCatching { it.p.release() } }; pending = null
            runCatching { st?.release() }; runCatching { stSurface?.release() }
            if (eglDisplay != EGL14.EGL_NO_DISPLAY) {
                EGL14.eglMakeCurrent(eglDisplay, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
                if (window != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(eglDisplay, window)
                if (pbuffer != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(eglDisplay, pbuffer)
                EGL14.eglDestroyContext(eglDisplay, eglContext)
                EGL14.eglTerminate(eglDisplay)
            }
            thread.quitSafely()
        }
    }

    // ---------------- SurfaceHolder.Callback (main thread) ----------------

    override fun surfaceCreated(holder: SurfaceHolder) {}

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
        val s = holder.surface
        h.post {
            if (dead || eglDisplay == EGL14.EGL_NO_DISPLAY) return@post
            dropWindow()
            window = EGL14.eglCreateWindowSurface(eglDisplay, eglConfig, s, intArrayOf(EGL14.EGL_NONE), 0)
            if (window == EGL14.EGL_NO_SURFACE) return@post
            surfW = width; surfH = height
            makeCurrent()
            sizeTargets(width, height)
            draw()
        }
    }

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        // the surface must not be drawn to once this returns
        val done = CountDownLatch(1)
        h.post { dropWindow(); done.countDown() }
        done.await(500, TimeUnit.MILLISECONDS)
    }

    // ---------------- playback ----------------

    private fun readClips(): List<Clip> = runCatching {
        val a = JSONArray(Aerials.list(folder))
        (0 until a.length()).map { i -> a.getJSONObject(i).let { Clip(it.getString("name"), it.optString("title"), it.optBoolean("night")) } }
    }.getOrDefault(emptyList())

    private fun isNight(): Boolean {
        val hr = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY)
        return if (nightFrom > dayFrom) hr >= nightFrom || hr < dayFrom else hr in nightFrom until dayFrom
    }

    /** A shuffled run of the day clips by day and the night ones by night, never the same one twice in a row. */
    private fun pick(): Clip? {
        val night = isNight()
        if (queue.isEmpty() || queueNight != night) {
            // the folder read again for each new run: clips added or taken away since show up (or stop) without a restart
            readClips().takeIf { it.isNotEmpty() }?.let { clips = it }
            var pool = clips.filter { it.night == night }
            if (pool.isEmpty()) pool = clips
            queue.clear(); queue.addAll(pool.shuffled()); queueNight = night
            if (queue.size > 1 && queue[0].name == cur?.name) queue.add(queue.removeAt(0))
        }
        return if (queue.isEmpty()) null else queue.removeAt(0)
    }

    /** A player opened ahead (during the fade to black), so the next clip is ready the moment it is dark. */
    private class Pending(val clip: Clip, val p: MediaPlayer) { var ready = false; var want = -1 }
    private var pending: Pending? = null

    private fun next() {
        val pd = pending?.also { pending = null } ?: pick()?.let { makePlayer(it) } ?: run { if (clips.isEmpty()) fail("no clip") else clipFailed(); return }
        attach(pd, 0, fadeIn = true)
    }

    private fun open(c: Clip, atMs: Int, fadeIn: Boolean) {
        val pd = makePlayer(c) ?: run { clipFailed(); return }
        attach(pd, atMs, fadeIn)
    }

    /** Opens [c] in a player of its own (no picture yet): prepared in the background, attached later. */
    private fun makePlayer(c: Clip): Pending? {
        val f = Aerials.file(folder, c.name) ?: java.io.File(folder, c.name).takeIf { dbgMode.isNotEmpty() && it.isFile } ?: return null
        val p = MediaPlayer()
        val pd = Pending(c, p)
        return try {
            p.setDataSource(f.path)
            p.setVolume(0f, 0f)
            p.setOnPreparedListener { pd.ready = true; if (pd.want >= 0 && player === it) attach(pd, pd.want, fadeIn = false, again = true) }
            p.setOnErrorListener { mp, what, extra ->
                android.util.Log.w(TAG, "clip ${c.name} failed: $what/$extra")
                if (player === mp) clipFailed() else if (pending === pd) { pending = null; runCatching { mp.release() } }
                true
            }
            p.setOnCompletionListener { if (player === it) { freePlayer(); next() } }
            p.prepareAsync()
            pd
        } catch (e: Exception) {
            android.util.Log.w(TAG, "clip ${c.name} would not open: $e")
            runCatching { p.release() }
            null
        }
    }

    /** [pd] becomes the clip on screen, from [atMs]; it plays (or waits to be prepared) and shows from its 2nd frame. */
    private fun attach(pd: Pending, atMs: Int, fadeIn: Boolean, again: Boolean = false) {
        if (!again) {
            if (player !== pd.p) freePlayer()
            cur = pd.clip
            resumeAtMs = atMs
            framesSinceStart = 0
            hasFrame = false
            if (fadeIn) { alpha = 0f; fadeTo = 0f; fadeMs = 0L; showingHeld = false }
            fadingOut = false
            player = pd.p
            playerReady = false
        }
        if (!pd.ready) { pd.want = atMs; return }
        try {
            pd.p.setSurface(stSurface)
            if (atMs > 0) {
                // back from a let go player: the exact frame it was on, then on (the held copy shows meanwhile)
                if (android.os.Build.VERSION.SDK_INT >= 26) pd.p.seekTo(atMs.toLong(), MediaPlayer.SEEK_CLOSEST) else pd.p.seekTo(atMs)
            }
        } catch (e: Exception) { clipFailed(); return }
        playerReady = true
        update()
    }

    private fun clipFailed() {
        freePlayer()
        if (++failedInRow >= 5) { fail("five clips in a row would not play"); return }
        h.postDelayed({ if (!dead) next() }, 200)
    }

    private fun freePlayer() {
        h.removeCallbacks(watchEnd)
        player?.let { p -> player = null; runCatching { p.setSurface(null) }; runCatching { p.release() } }
        playerReady = false
    }

    private fun playing() = !away && holds.isEmpty()

    /** The player follows the home: playing while it is in front and nothing holds it, paused otherwise. */
    private fun update() {
        // a playing clip keeps the screen on, as the page's playing video did (the home's own screensaver,
        // home.aerials.saver_minutes, takes over; Android's comes only while the clip is held)
        // The page's ambient clock (black over the home) holds the clip but not the screen: the clip playing under
        // it kept the screen on before, and the clock is meant to stay up.
        val on = !away && started && holds.all { it == "ambient" }
        if (on != screenOn) { screenOn = on; mainH.post { view.keepScreenOn = on } }
        val p = player
        if (p == null) {
            // let go while away: back, the same clip from the same frame
            val c = cur
            if (playing() && started && c != null && heldValid) open(c, resumeAtMs, fadeIn = false)
            return
        }
        if (!playerReady) return
        try {
            if (playing()) { if (!p.isPlaying) p.start(); h.removeCallbacks(watchEnd); h.postDelayed(watchEnd, 250) }
            else if (p.isPlaying) p.pause()
        } catch (_: IllegalStateException) {}
        draw()
    }

    /** 1.7 s before the end the clip fades to black (1.5 s), then the next one starts. */
    private val watchEnd: Runnable = object : Runnable {
        override fun run() {
            val p = player ?: return
            if (!playerReady) return
            try {
                if (!p.isPlaying) return
                val left = p.duration - p.currentPosition
                if (!fadingOut && p.duration > 0 && left < 1700) {
                    fadingOut = true
                    fade(0f, FADE_MS)
                    if (pending == null) pick()?.let { pending = makePlayer(it) }
                    h.postDelayed({ if (!dead && fadingOut && player === p) { freePlayer(); next() } }, FADE_MS)
                }
            } catch (_: IllegalStateException) { return }
            h.postDelayed(this, 250)
        }
    }

    /** Away for a while: the player lets go of the decoder; its frame is kept, and the clip goes on from it later. */
    private val letGoIfStillAway = Runnable {
        val p = player ?: return@Runnable
        if (!away || SystemClock.elapsedRealtime() - awaySince < AWAY_RELEASE_MS - 50) return@Runnable
        if (!hasFrame || fadingOut || alpha < 1f) return@Runnable   // mid fade: let the next clip start fresh later
        resumeAtMs = runCatching { p.currentPosition }.getOrDefault(0)
        holdFrame()
        freePlayer()
    }

    private fun fade(to: Float, ms: Long) {
        fadeFrom = alpha; fadeTo = to; fadeStart = SystemClock.uptimeMillis(); fadeMs = ms
        h.removeCallbacks(fadeTick); h.post(fadeTick)
    }

    // a fade asks for frames until it is done (drawFrame asks again while fadeMs or frostMs runs)
    private val fadeTick: Runnable = Runnable { requestDraw() }

    private fun stepFade() {
        if (fadeMs <= 0L) return
        val t = ((SystemClock.uptimeMillis() - fadeStart).toFloat() / fadeMs).coerceIn(0f, 1f)
        val e = t * t * (3f - 2f * t)   // ease in and out
        alpha = fadeFrom + (fadeTo - fadeFrom) * e
        if (t >= 1f) { alpha = fadeTo; fadeMs = 0L }
    }

    private fun frameArrived() {
        val s = st ?: return
        val t0 = SystemClock.elapsedRealtimeNanos()
        runCatching { s.updateTexImage(); s.getTransformMatrix(texMatrix) }
        // Wait here, on this thread, for the decoder to finish writing the frame. Left to the GPU (the wait that
        // updateTexImage queues), the wait held the GPU in this context while the page needed it: every focus move
        // over a playing clip dropped 3 or 4 frames on a Shield; with both waits here (and the one before the swap), 1 in 5.
        if (!dbgMode.contains("nofinish")) GLES20.glFinish()
        dbgUpd += SystemClock.elapsedRealtimeNanos() - t0
        if (player == null) return
        framesSinceStart++
        frameSeq++
        if (framesSinceStart < 2) return   // the first frame handed over can still be the decoder warming up
        if (!hasFrame) {
            hasFrame = true
            failedInRow = 0
            if (showingHeld) {
                showingHeld = false   // back from a let go player: the live frame replaces the copy of itself
            } else {
                fade(1f, FADE_MS)
                cur?.let { listener.shown(it.name, it.title) }
            }
        }
        requestDraw()
    }

    /* Drawing is paced by the display: everything that changes the picture (a clip's frame, the glass moving with
     * the page, a fade) asks for the next vsync, and one frame is drawn there for all of them. Drawn as each came,
     * a focus move over a playing clip drew up to 90 frames a second (the clip's 30 and the glass's 60), each a
     * full screen and a GPU wait, beside the page drawing its own. */
    private var drawPending = false
    private var choreographer: Choreographer? = null
    private val frameCb = Choreographer.FrameCallback {
        drawPending = false
        stepFade(); stepFrost()   // here too: with no window to draw in, a fade still ends on time
        draw()
        if (fadeMs > 0L || frostMs > 0L) { if (window != EGL14.EGL_NO_SURFACE) requestDraw() else h.postDelayed(fadeTick, 100) }
    }
    private fun requestDraw() {
        if (drawPending || dead) return
        val c = choreographer ?: Choreographer.getInstance().also { choreographer = it }
        drawPending = true
        c.postFrameCallback(frameCb)
    }

    // ---------------- GL ----------------

    private fun fail(why: String) {
        if (dead) return
        android.util.Log.w(TAG, "native aerials off: $why")
        dead = true
        freePlayer()
        listener.failed(why)
    }

    private fun setUpGl(): Boolean = try {
        eglDisplay = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        val ver = IntArray(2)
        check(EGL14.eglInitialize(eglDisplay, ver, 0, ver, 1))
        val attrs = intArrayOf(EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
            EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT, EGL14.EGL_NONE)
        val cfgs = arrayOfNulls<EGLConfig>(1); val n = IntArray(1)
        check(EGL14.eglChooseConfig(eglDisplay, attrs, 0, cfgs, 0, 1, n, 0) && n[0] > 0)
        eglConfig = cfgs[0]
        // A low priority context where the driver offers one: the page's own drawing (the WebView, the app's
        // RenderThread) goes first on the GPU, and the clip waits a moment instead of a focus move dropping frames.
        val exts = EGL14.eglQueryString(eglDisplay, EGL14.EGL_EXTENSIONS) ?: ""
        val prio = if (exts.contains("EGL_IMG_context_priority")) intArrayOf(EGL_CONTEXT_PRIORITY_LEVEL_IMG, EGL_CONTEXT_PRIORITY_LOW_IMG) else IntArray(0)
        eglContext = EGL14.eglCreateContext(eglDisplay, eglConfig, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2) + prio + intArrayOf(EGL14.EGL_NONE), 0)
        if (eglContext == EGL14.EGL_NO_CONTEXT && prio.isNotEmpty())
            eglContext = EGL14.eglCreateContext(eglDisplay, eglConfig, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
        check(eglContext != EGL14.EGL_NO_CONTEXT)
        pbuffer = EGL14.eglCreatePbufferSurface(eglDisplay, eglConfig, intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
        check(EGL14.eglMakeCurrent(eglDisplay, pbuffer, pbuffer, eglContext))
        val t = IntArray(1)
        GLES20.glGenTextures(1, t, 0); oesTex = t[0]
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        st = SurfaceTexture(oesTex).also { it.setOnFrameAvailableListener({ frameArrived() }, h) }
        stSurface = Surface(st)
        android.opengl.Matrix.setIdentityM(texMatrix, 0)
        progOes = program(VS, FS_OES)
        progTex = program(VS, FS_TEX)
        progBlur = program(VS, FS_BLUR)
        progFrost = program(VS_FROST, FS_FROST)
        quad = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).asFloatBuffer().apply {
            put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)); position(0)
        }
        GLES20.glGenFramebuffers(4, fbo, 0)
        GLES20.glGenTextures(4, fboTex, 0)
        true
    } catch (e: Throwable) {
        android.util.Log.w(TAG, "GL set up failed: $e")
        false
    }

    private fun makeCurrent() {
        val s = if (window != EGL14.EGL_NO_SURFACE) window else pbuffer
        EGL14.eglMakeCurrent(eglDisplay, s, s, eglContext)
    }

    private fun dropWindow() {
        if (window == EGL14.EGL_NO_SURFACE) return
        EGL14.eglMakeCurrent(eglDisplay, pbuffer, pbuffer, eglContext)
        EGL14.eglDestroySurface(eglDisplay, window)
        window = EGL14.EGL_NO_SURFACE
    }

    private fun texTarget(i: Int, w: Int, hh: Int) {
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, fboTex[i])
        GLES20.glTexImage2D(GLES20.GL_TEXTURE_2D, 0, GLES20.GL_RGBA, w, hh, 0, GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, null)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, fbo[i])
        GLES20.glFramebufferTexture2D(GLES20.GL_FRAMEBUFFER, GLES20.GL_COLOR_ATTACHMENT0, GLES20.GL_TEXTURE_2D, fboTex[i], 0)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
    }

    private fun sizeTargets(w: Int, hh: Int) {
        val sw = (w / 4).coerceAtLeast(1); val sh = (hh / 4).coerceAtLeast(1)
        if (sw != smallW || sh != smallH) { smallW = sw; smallH = sh; texTarget(0, sw, sh); texTarget(1, sw, sh); blurKey = Long.MIN_VALUE }   // new targets, nothing blurred in them yet
        if (w == heldW && hh == heldH) return
        if (heldValid) {
            // the screen size changed with a frame held (the TV switching modes while an app was in front): the
            // held frame is drawn into a target of the new size, so it still shows at once and the blur follows
            texTarget(3, w, hh)
            GLES20.glDisable(GLES20.GL_BLEND)
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, fbo[3])
            GLES20.glViewport(0, 0, w, hh)
            drawSource(1f, live = false)
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
            fbo[2] = fbo[3].also { fbo[3] = fbo[2] }
            fboTex[2] = fboTex[3].also { fboTex[3] = fboTex[2] }
            texTarget(3, 1, 1)   // the old size's memory goes back
            blurKey = Long.MIN_VALUE
        } else texTarget(2, w, hh)
        heldW = w; heldH = hh
    }

    /** Copies the frame on screen at full size, for when the player has let go. */
    private fun holdFrame() {
        if (!hasFrame || heldW == 0) return
        makeCurrent()
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, fbo[2])
        GLES20.glViewport(0, 0, heldW, heldH)
        drawSource(1f, live = true)
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        GLES20.glFinish()
        heldValid = true
        blurKey = Long.MIN_VALUE   // a new picture in the held copy
        showingHeld = true
    }

    private fun drawSource(a: Float, live: Boolean) {
        if (live) {
            GLES20.glUseProgram(progOes)
            GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
            GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex)
            GLES20.glUniformMatrix4fv(GLES20.glGetUniformLocation(progOes, "uTex"), 1, false, texMatrix, 0)
            GLES20.glUniform1f(GLES20.glGetUniformLocation(progOes, "uA"), a)
            GLES20.glUniform2f(GLES20.glGetUniformLocation(progOes, "uStep"), 0f, 0f)
            drawQuad(progOes)
        } else {
            GLES20.glUseProgram(progTex)
            GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, fboTex[2])
            GLES20.glUniform1f(GLES20.glGetUniformLocation(progTex, "uA"), a)
            drawQuad(progTex)
        }
    }

    private fun drawQuad(prog: Int) {
        val loc = GLES20.glGetAttribLocation(prog, "aPos")
        GLES20.glEnableVertexAttribArray(loc)
        GLES20.glVertexAttribPointer(loc, 2, GLES20.GL_FLOAT, false, 0, quad)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
    }

    private var frameSeq = 0L
    private var blurKey = Long.MIN_VALUE
    private var blurW = 0
    private var dbgMode = ""
    private var dbgUpd = 0L
    private var dbgDraw = 0L
    private var dbgN = 0
    private fun draw() {
        val t0 = SystemClock.elapsedRealtimeNanos()
        drawInner()
        dbgDraw += SystemClock.elapsedRealtimeNanos() - t0; dbgN++
    }
    private fun drawInner() {
        if (dead || window == EGL14.EGL_NO_SURFACE || surfW == 0) return
        if (dbgMode == "nodraw") return
        stepFade()
        makeCurrent()
        val live = hasFrame && !showingHeld
        val src = live || (showingHeld && heldValid)
        GLES20.glDisable(GLES20.GL_BLEND)
        stepFrost()
        val frosted = frost.isNotEmpty() && frostA > 0.002f && dbgMode != "noblur"
        // the blur only changes with the picture under it: the glass moving over the same frame reuses it
        val key = if (live) frameSeq else -1L - (if (heldValid) 1 else 0)
        if (src && alpha > 0.002f && frosted && (key != blurKey || smallW != blurW)) {
            blurKey = key; blurW = smallW
            // the quarter size copy, then the blur across and down
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, fbo[0])
            GLES20.glViewport(0, 0, smallW, smallH)
            if (live) {
                GLES20.glUseProgram(progOes)
                GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
                GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, oesTex)
                GLES20.glUniformMatrix4fv(GLES20.glGetUniformLocation(progOes, "uTex"), 1, false, texMatrix, 0)
                GLES20.glUniform1f(GLES20.glGetUniformLocation(progOes, "uA"), 1f)
                // four taps a quarter of a big pixel apart: the shrink averages the frame instead of skipping it
                GLES20.glUniform2f(GLES20.glGetUniformLocation(progOes, "uStep"), 1f / surfW, 1f / surfH)
                drawQuad(progOes)
            } else drawSource(1f, live = false)
            blurPass(fboTex[0], fbo[1], 1f / smallW, 0f)
            blurPass(fboTex[1], fbo[0], 0f, 1f / smallH)
        }
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        GLES20.glViewport(0, 0, surfW, surfH)
        GLES20.glClearColor(0f, 0f, 0f, 1f)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
        if (src && alpha > 0.002f) {
            drawSource(alpha, live)
            if (frosted) drawFrost()
        }
        if (!dbgMode.contains("nofinish")) GLES20.glFinish()   // this frame's GPU work done before it is handed on
        EGL14.eglSwapBuffers(eglDisplay, window)
    }

    private fun blurPass(srcTex: Int, dstFbo: Int, dx: Float, dy: Float) {
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, dstFbo)
        GLES20.glViewport(0, 0, smallW, smallH)
        GLES20.glUseProgram(progBlur)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, srcTex)
        GLES20.glUniform2f(GLES20.glGetUniformLocation(progBlur, "uDir"), dx, dy)
        drawQuad(progBlur)
    }

    private fun drawFrost() {
        GLES20.glEnable(GLES20.GL_BLEND)
        GLES20.glBlendFunc(GLES20.GL_ONE, GLES20.GL_ONE_MINUS_SRC_ALPHA)
        GLES20.glUseProgram(progFrost)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, fboTex[0])
        val uRect = GLES20.glGetUniformLocation(progFrost, "uRect")
        val uR = GLES20.glGetUniformLocation(progFrost, "uR")
        GLES20.glUniform2f(GLES20.glGetUniformLocation(progFrost, "uView"), surfW.toFloat(), surfH.toFloat())
        GLES20.glUniform1f(GLES20.glGetUniformLocation(progFrost, "uA"), alpha)
        GLES20.glUniform1f(GLES20.glGetUniformLocation(progFrost, "uF"), frostA)
        val loc = GLES20.glGetAttribLocation(progFrost, "aPos")
        GLES20.glEnableVertexAttribArray(loc)
        GLES20.glVertexAttribPointer(loc, 2, GLES20.GL_FLOAT, false, 0, quad)
        var i = 0
        while (i + 4 < frost.size) {
            GLES20.glUniform4f(uRect, frost[i], frost[i + 1], frost[i + 2], frost[i + 3])
            GLES20.glUniform1f(uR, frost[i + 4])
            GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
            i += 5
        }
        GLES20.glDisable(GLES20.GL_BLEND)
    }

    private fun program(vs: String, fs: String): Int {
        fun shader(type: Int, src: String): Int {
            val s = GLES20.glCreateShader(type)
            GLES20.glShaderSource(s, src); GLES20.glCompileShader(s)
            val ok = IntArray(1); GLES20.glGetShaderiv(s, GLES20.GL_COMPILE_STATUS, ok, 0)
            check(ok[0] != 0) { "shader: " + GLES20.glGetShaderInfoLog(s) }
            return s
        }
        val p = GLES20.glCreateProgram()
        GLES20.glAttachShader(p, shader(GLES20.GL_VERTEX_SHADER, vs))
        GLES20.glAttachShader(p, shader(GLES20.GL_FRAGMENT_SHADER, fs))
        GLES20.glLinkProgram(p)
        val ok = IntArray(1); GLES20.glGetProgramiv(p, GLES20.GL_LINK_STATUS, ok, 0)
        check(ok[0] != 0) { "link: " + GLES20.glGetProgramInfoLog(p) }
        GLES20.glUseProgram(p)
        GLES20.glUniform1i(GLES20.glGetUniformLocation(p, "uS"), 0)
        return p
    }

    companion object {
        private const val TAG = "couchtv.aerial"
        private const val EGL_CONTEXT_PRIORITY_LEVEL_IMG = 0x3100
        private const val EGL_CONTEXT_PRIORITY_LOW_IMG = 0x3103
        private const val FADE_MS = 1500L
        /** How long the home can be away before the paused player lets go of the decoder (its frame is kept). */
        private const val AWAY_RELEASE_MS = 30_000L

        private const val VS = """
attribute vec2 aPos;
varying vec2 vUv;
void main() { vUv = aPos * 0.5 + 0.5; gl_Position = vec4(aPos, 0.0, 1.0); }
"""
        private const val FS_OES = """
#extension GL_OES_EGL_image_external : require
precision mediump float;
uniform samplerExternalOES uS;
uniform mat4 uTex;
uniform float uA;
uniform vec2 uStep;
varying vec2 vUv;
vec3 at(vec2 o) { return texture2D(uS, (uTex * vec4(vUv + o, 0.0, 1.0)).xy).rgb; }
void main() {
  vec3 c = uStep.x > 0.0 ? 0.25 * (at(vec2(-uStep.x, -uStep.y)) + at(vec2(uStep.x, -uStep.y)) + at(vec2(-uStep.x, uStep.y)) + at(uStep)) : at(vec2(0.0));
  gl_FragColor = vec4(c * uA, 1.0);
}
"""
        private const val FS_TEX = """
precision mediump float;
uniform sampler2D uS;
uniform float uA;
varying vec2 vUv;
void main() { gl_FragColor = vec4(texture2D(uS, vUv).rgb * uA, 1.0); }
"""
        // Gaussian, sigma 3.5 at a quarter size (the CSS blur's 28 px at full size), 7 linear taps for 13 texels
        private const val FS_BLUR = """
precision mediump float;
uniform sampler2D uS;
uniform vec2 uDir;
varying vec2 vUv;
void main() {
  vec3 c = texture2D(uS, vUv).rgb * 0.1143;
  c += (texture2D(uS, vUv + uDir * 1.4694).rgb + texture2D(uS, vUv - uDir * 1.4694).rgb) * 0.2068;
  c += (texture2D(uS, vUv + uDir * 3.4291).rgb + texture2D(uS, vUv - uDir * 3.4291).rgb) * 0.1386;
  c += (texture2D(uS, vUv + uDir * 5.3896).rgb + texture2D(uS, vUv - uDir * 5.3896).rgb) * 0.0675;
  c += (texture2D(uS, vUv + uDir * 7.3515).rgb + texture2D(uS, vUv - uDir * 7.3515).rgb) * 0.0239;
  c += (texture2D(uS, vUv + uDir * 9.3153).rgb + texture2D(uS, vUv - uDir * 9.3153).rgb) * 0.0061;
  gl_FragColor = vec4(c, 1.0);
}
"""
        // one panel: a quad over its box, the rounded outline smoothed over a pixel; the blurred frame saturated as CSS's saturate(170%)
        private const val VS_FROST = """
attribute vec2 aPos;
uniform vec4 uRect;
uniform vec2 uView;
varying vec2 vPx;
void main() {
  vec2 px = uRect.xy - 1.0 + (aPos * 0.5 + 0.5) * (uRect.zw + 2.0);
  vPx = px;
  gl_Position = vec4(px.x / uView.x * 2.0 - 1.0, 1.0 - px.y / uView.y * 2.0, 0.0, 1.0);
}
"""
        private const val FS_FROST = """
precision mediump float;
uniform sampler2D uS;
uniform vec4 uRect;
uniform float uR;
uniform vec2 uView;
uniform float uA;
uniform float uF;
varying vec2 vPx;
void main() {
  vec2 half = uRect.zw * 0.5;
  vec2 q = abs(vPx - (uRect.xy + half)) - (half - vec2(uR));
  float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - uR;
  float cover = clamp(0.5 - d, 0.0, 1.0);
  vec3 c = texture2D(uS, vec2(vPx.x / uView.x, 1.0 - vPx.y / uView.y)).rgb;
  mat3 sat = mat3(0.213 + 0.787 * 1.7, 0.213 - 0.213 * 1.7, 0.213 - 0.213 * 1.7,
                  0.715 - 0.715 * 1.7, 0.715 + 0.285 * 1.7, 0.715 - 0.715 * 1.7,
                  0.072 - 0.072 * 1.7, 0.072 - 0.072 * 1.7, 0.072 + 0.928 * 1.7);
  c = clamp(sat * c, 0.0, 1.0) * uA;
  gl_FragColor = vec4(c, 1.0) * (cover * uF);
}
"""
    }
}
