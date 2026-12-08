package com.droidpath.companion.schedule

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import java.io.File

/**
 * Re-arms every schedule after a reboot or an app update: Android clears
 * alarms when the process dies, so this is what keeps daily schedules alive.
 */
class BootReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            -> ScheduleAlarms.rescheduleAll(
                context.applicationContext,
                ScheduleStore(File(context.filesDir, "schedules.json")),
            )
        }
    }
}
