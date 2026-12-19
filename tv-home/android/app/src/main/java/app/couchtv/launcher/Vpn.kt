package app.couchtv.launcher

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities

/**
 * The VPN widget (tv-home/web/widgets.js R.vpn): whether a VPN is on for this TV, from any VPN app
 * (OpenVPN, WireGuard, NordVPN, Proton VPN and the rest). Android tells every app holding
 * ACCESS_NETWORK_STATE (already in the manifest) whether its traffic goes through a VPN, so this asks
 * nothing new and changes nothing. Only "on", "off" or "" (could not tell) reaches the page: never the
 * VPN's name, its server or an address. The same as the on-TV app's Vpn.kt.
 */
object Vpn {
    fun state(ctx: Context): String = runCatching {
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return ""
        // the network this app's traffic uses now: a VPN that covers this app is that network
        val active = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) }
        if (active?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true) return "on"
        // a VPN that leaves this app out (split tunnelling) is still listed among the networks Android shows it
        @Suppress("DEPRECATION")
        val any = cm.allNetworks.any { n -> cm.getNetworkCapabilities(n)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true }
        if (any) "on" else "off"
    }.getOrDefault("")
}
