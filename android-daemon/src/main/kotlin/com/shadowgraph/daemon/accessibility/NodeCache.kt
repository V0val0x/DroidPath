package com.shadowgraph.daemon.accessibility

import android.app.UiAutomation
import android.os.Build

/** Drops the accessibility nodes Android cached for this connection, so the next read is live. */
object NodeCache {
    fun clear(uia: UiAutomation) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                uia.clearCache()
            } else {
                // Before API 34 there is no public call; setting the service info clears the same cache.
                uia.serviceInfo = uia.serviceInfo
            }
        } catch (t: Throwable) {
            System.err.println("[ShadowGraph] Node cache not cleared: ${t.javaClass.simpleName}")
        }
    }
}
