package app.couchtv.launcher

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import app.couchtv.capture.CaptureWeb

open class CaptureActivity : Activity() {
    private var web: WebView? = null
    private var afterStop: (() -> Unit)? = null
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        CaptureLink.ensure(this)
        val base = CaptureLink.base()
        if (base == null) {
            Toast.makeText(this, "Screenshots need your connected home computer. The home-only app cannot capture by itself.", Toast.LENGTH_LONG).show()
            finish(); return
        }
        val w = CaptureWeb.show(this, base, CaptureLink.tv(), CaptureLink.key(), CaptureLink.keys.Page(), Controls())
        web = w; setContentView(w)
    }
    inner class Controls {
        @JavascriptInterface fun key(): String = CaptureLink.key()
        @JavascriptInterface fun leave() { runOnUiThread { finish() } }
        @JavascriptInterface fun armed(expiresAt: Double) { CaptureLink.noteArmed(expiresAt.toLong()) }
        @JavascriptInterface fun learnShortcut() { runOnUiThread { CaptureLink.keys.showSetup(this@CaptureActivity) } }
        @JavascriptInterface fun captureNow(replace: String) {
            runOnUiThread {
                afterStop = deferredCapture(replace.ifEmpty { null })
                finish()
            }
        }
    }
    internal open fun deferredCapture(replace: String?): () -> Unit =
        { CaptureLink.captureAfterDismissal(replace) }

    override fun onStop() {
        super.onStop()
        afterStop?.let { action -> afterStop = null; Handler(Looper.getMainLooper()).postDelayed({ action() }, 450) }
    }
    override fun onDestroy() { web?.apply { stopLoading(); loadUrl("about:blank"); removeAllViews(); destroy() }; web = null; super.onDestroy() }
    companion object {
        fun open(c: Context): Boolean {
            CaptureLink.ensure(c)
            if (CaptureLink.base() == null) return false
            return try { c.startActivity(Intent(c, CaptureActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true }
            catch (e: Exception) {
                android.util.Log.w("couchtv.capture", "Could not open screenshot viewer", e)
                Toast.makeText(c, "The TV could not open the screenshot viewer.", Toast.LENGTH_LONG).show(); false
            }
        }
    }
}
