package dev.couchtv.ontv

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * The account link from a computer over ADB (tv-home FromComputer.kt says why this is the only way in): behind
 * android.permission.DUMP, which ADB's shell holds and no TV app does. Answers "couchtv-link ok <first 16 of the
 * link's sha256>" only once the link is really kept.
 */
class SetupLink : BroadcastReceiver() {
    companion object {
        /** A watch message from the Helper, and not an account link (the account link keeps its own answer). */
        fun isWatchMessage(i: Intent): Boolean = !i.hasExtra("account_link") && (i.getBooleanExtra("watch_back", false) || i.getBooleanExtra("watch_own_change", false))

        /** Acts on a watch message; [answer] gets "couchtv-watch declined|on|off|own" (from a worker thread when the watch is asked for back, which waits for it to bind). */
        fun watchMessage(ctx: Context, i: Intent, answer: (String) -> Unit) {
            val own = i.getBooleanExtra("watch_own_change", false)
            if (own) WatchService.ownChange()
            if (i.getBooleanExtra("watch_back", false)) {
                val app = ctx.applicationContext
                Thread { answer("couchtv-watch " + runCatching { SelfRepair.watchBack(app) }.getOrDefault("off")) }.start()
            } else if (own) answer("couchtv-watch own")
        }
    }

    override fun onReceive(ctx: Context, i: Intent) {
        // The Helper's watch messages (never together with an account link): `--ez watch_back true` asks for the Home button watch back
        // (Android drops it when the app is force stopped; this also starts a stopped app with no screen), `--ez watch_own_change true`
        // says "the list rewrite you are about to see is me", so it is never taken for the person's off.
        if (isWatchMessage(i)) {
            val pr = if (isOrderedBroadcast) goAsync() else null   // the process may have just started: answer once the watch is bound
            watchMessage(ctx, i) { a -> pr?.setResult(1, a, null); pr?.finish() }
            return
        }
        val kept = AccountLink.readExtras(ctx, i)
        val held = AccountLink.token(AccountLink.kv(ctx))
        val sent = AccountLink.cleanLink(i.getStringExtra("account_link")?.trim())
        if (kept) HomeActivity.setupDesign()
        if (!isOrderedBroadcast) return
        if (sent != null && held == sent) setResult(1, "couchtv-link ok " + AccountLink.proof(sent), null)
        else setResult(2, "couchtv-link no", null)
    }
}
