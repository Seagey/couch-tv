package app.couchtv.capture

import android.app.Activity
import android.app.AlertDialog
import android.net.Uri
import android.view.View
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.JsResult
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL

/** The shared viewer, with the owner's key inserted before scripts run and never in a URL or disk cache. */
object CaptureWeb {
    fun trustedBase(raw: String?): String? = try {
        val u = URI(raw ?: "")
        val h = u.host?.lowercase() ?: ""
        val labels = h.split('.')
        // Never drop hostname labels or accept octets that a browser could interpret as octal.
        val p = if (labels.size == 4 && labels.all {
            it.length in 1..3 && it.all { c -> c in '0'..'9' } && (it.length == 1 || it[0] != '0')
        }) labels.map { it.toInt() } else emptyList()
        val local = h == "localhost" || h == "::1" || h.endsWith(".local") || h.endsWith(".lan") || h.endsWith(".home.arpa") ||
            (p.size == 4 && p.all { it in 0..255 } && (p[0] == 10 || p[0] == 127 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && p[1] in 16..31) || (p[0] == 169 && p[1] == 254)))
        if (u.scheme !in setOf("http", "https") || !local || u.rawUserInfo != null || u.rawQuery != null || u.rawFragment != null ||
            u.path !in listOf("", "/") || u.port !in -1..65535 || u.port == 0) null else raw!!.trimEnd('/')
    } catch (e: Exception) { null }

    fun show(a: Activity, base: String, tv: String, key: String, native: Any, controls: Any): WebView {
        require(trustedBase(base) != null)
        val target = "$base/capture?tv=${Uri.encode(tv)}&tvui=1"
        val origin = Uri.parse(base)
        fun own(url: String?): Boolean {
            val u = Uri.parse(url.orEmpty())
            return u.scheme == origin.scheme && u.host == origin.host && u.port == origin.port
        }
        return WebView(a).apply {
            setBackgroundColor(android.graphics.Color.BLACK)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = false
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.cacheMode = android.webkit.WebSettings.LOAD_NO_CACHE
            isFocusableInTouchMode = true
            addJavascriptInterface(native, "TVOS")
            addJavascriptInterface(controls, "CaptureNative")
            var confirmation: AlertDialog? = null
            webChromeClient = object : WebChromeClient() {
                override fun onJsConfirm(view: WebView, url: String?, message: String?, result: JsResult): Boolean {
                    if (!own(url) || Uri.parse(url.orEmpty()).path != "/capture" || a.isFinishing || a.isDestroyed) {
                        result.cancel()
                        return true
                    }
                    confirmation?.dismiss()
                    var answered = false
                    fun answer(accept: Boolean) {
                        if (answered) return
                        answered = true
                        if (accept) result.confirm() else result.cancel()
                    }
                    val dialog = AlertDialog.Builder(a)
                        .setMessage(message)
                        .setPositiveButton(android.R.string.ok) { _, _ -> answer(true) }
                        .setNegativeButton(android.R.string.cancel) { _, _ -> answer(false) }
                        .setOnCancelListener { answer(false) }
                        .create()
                    dialog.setOnDismissListener {
                        answer(false)
                        if (confirmation === dialog) confirmation = null
                    }
                    confirmation = dialog
                    dialog.show()
                    return true
                }
            }
            addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
                override fun onViewAttachedToWindow(view: View) {}
                override fun onViewDetachedFromWindow(view: View) { confirmation?.dismiss() }
            })
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, r: WebResourceRequest) = !own(r.url.toString()) || r.url.path != "/capture"
                override fun shouldInterceptRequest(view: WebView, r: WebResourceRequest): WebResourceResponse? {
                    val path = r.url.path ?: ""
                    if (!own(r.url.toString()) || (path != "/capture" && path !in setOf("/tv/capture.js", "/tv/capture.css", "/tv/buttons.css", "/tv/qr.js", "/tv/i18n.js") && !path.startsWith("/api/captures")))
                        return WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden", emptyMap(), ByteArrayInputStream(ByteArray(0)))
                    if (path != "/capture") return null
                    return try {
                        val c = URL(target).openConnection() as HttpURLConnection
                        c.connectTimeout = 5000; c.readTimeout = 5000; c.instanceFollowRedirects = false
                        try {
                            if (c.responseCode != 200) throw java.io.IOException("Viewer returned HTTP ${c.responseCode}")
                            val bytes = c.inputStream.use { it.readBytesBounded(512 * 1024) }
                            val html = bytes.toString(Charsets.UTF_8)
                            val script = "<script>window.COUCH_CAPTURE_KEY=${JSONObject.quote(key).replace("<", "\\u003c")};</script>"
                            val out = if (html.contains("<head>")) html.replaceFirst("<head>", "<head>$script") else script + html
                            WebResourceResponse("text/html", "UTF-8", 200, "OK",
                                mapOf("Cache-Control" to "no-store", "Referrer-Policy" to "no-referrer"), ByteArrayInputStream(out.toByteArray()))
                        } finally { c.disconnect() }
                    } catch (e: Exception) {
                        android.util.Log.w("couchtv.capture", "Could not load capture viewer", e)
                        a.runOnUiThread { Toast.makeText(a, "Could not open screenshot viewer. Check the home computer or TV connection.", Toast.LENGTH_LONG).show() }
                        WebResourceResponse("text/plain", "UTF-8", 503, "Unavailable", emptyMap(),
                            ByteArrayInputStream("Screenshot viewer unavailable. Press Back to return.".toByteArray()))
                    }
                }
                override fun onPageFinished(view: WebView, url: String) { view.requestFocus() }
            }
            systemUiVisibility = View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
            loadUrl(target)
        }
    }

    fun java.io.InputStream.readBytesBounded(limit: Int): ByteArray {
        val out = java.io.ByteArrayOutputStream(); val buf = ByteArray(16384)
        while (true) {
            val n = read(buf); if (n < 0) break
            if (out.size() + n > limit) throw java.io.IOException("Response too large")
            out.write(buf, 0, n)
        }
        return out.toByteArray()
    }
}
