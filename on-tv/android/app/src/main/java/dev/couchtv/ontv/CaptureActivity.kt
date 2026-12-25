package dev.couchtv.ontv

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.webkit.WebView
import android.webkit.JavascriptInterface
import android.widget.Toast
import app.couchtv.capture.CaptureWeb

open class CaptureActivity : Activity() {
    private var web: WebView? = null
    private var afterStop: (() -> Unit)? = null
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        if (!PlayRules.screenshots(BuildConfig.FLAVOR)) { finish(); return }
        val w = CaptureWeb.show(this, "http://127.0.0.1:${Store.port}", Store.TV_ID, Auth.internalToken, Captures.keys.Page(), Controls())
        web = w; setContentView(w)
    }
    inner class Controls {
        @JavascriptInterface fun key(): String = Auth.internalToken
        @JavascriptInterface fun leave() { runOnUiThread { finish() } }
        // The on-TV host already owns the arm. This hook intentionally cannot arm it by itself.
        @JavascriptInterface fun armed(expiresAt: Double) { Captures.host?.state?.armed() }
        @JavascriptInterface fun learnShortcut() { runOnUiThread { Captures.keys.showSetup(this@CaptureActivity) } }
        @JavascriptInterface fun captureNow(replace: String) {
            runOnUiThread {
                afterStop = deferredCapture(replace.ifEmpty { null })
                finish()
            }
        }
    }
    internal open fun deferredCapture(replace: String?): () -> Unit {
        val host = Captures.host
        return {
            if (host == null || Captures.host !== host) {
                Toast.makeText(applicationContext, "The capture host stopped. Open Couch TV again.", Toast.LENGTH_LONG).show()
            } else host.captureAfterDismissal(replace)
        }
    }

    override fun onStop() {
        super.onStop()
        afterStop?.let { action ->
            afterStop = null
            android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({ action() }, 450)
        }
    }
    override fun onDestroy() { web?.apply { stopLoading(); loadUrl("about:blank"); removeAllViews(); destroy() }; web = null; super.onDestroy() }
    companion object {
        fun open(c: Context): Boolean {
            if (!PlayRules.screenshots(BuildConfig.FLAVOR)) return false
            return try { c.startActivity(Intent(c, CaptureActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true }
            catch (e: Exception) {
                android.util.Log.w("couchtv.capture", "Could not open screenshot viewer", e)
                Toast.makeText(c, "The TV could not open the screenshot viewer.", Toast.LENGTH_LONG).show(); false
            }
        }
    }
}
