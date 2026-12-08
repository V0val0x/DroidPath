package com.droidpath.companion

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Debug-only trigger for [DebugSelfCheck], so the check can run while the app
 * stays in the foreground:
 *
 * ```text
 * adb shell am broadcast -a com.droidpath.companion.DEBUG_SELF_CHECK \
 *   --es self_check probe --ei port 27289 --es targets "History,Clear"
 * ```
 */
class DebugSelfCheckReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION) return
        android.util.Log.i(
            "DroidPathSelfCheck",
            "receiver got self_check=${intent.getStringExtra("self_check")}",
        )
        DebugSelfCheck.maybeRun(context.applicationContext, intent)
    }

    companion object {
        const val ACTION = "com.droidpath.companion.DEBUG_SELF_CHECK"
    }
}
