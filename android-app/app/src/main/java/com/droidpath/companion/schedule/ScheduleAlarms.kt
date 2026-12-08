package com.droidpath.companion.schedule

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import java.util.Calendar

/** Registers the one-shot daily alarms that back [RecipeSchedule]. */
object ScheduleAlarms {

    const val ACTION_RUN = "com.droidpath.companion.action.RUN_SCHEDULE"
    const val EXTRA_ID = "schedule_id"

    /**
     * Next occurrence of [hour]:[minute] strictly after [now].
     *
     * Pure so the rollover logic is unit-testable: today if the time is still
     * ahead, otherwise tomorrow.
     */
    fun nextTrigger(hour: Int, minute: Int, now: Long = System.currentTimeMillis()): Long {
        val calendar = Calendar.getInstance().apply {
            timeInMillis = now
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        if (calendar.timeInMillis <= now) {
            calendar.add(Calendar.DAY_OF_YEAR, 1)
        }
        return calendar.timeInMillis
    }

    fun ensureScheduled(context: Context, schedule: RecipeSchedule) {
        if (!schedule.enabled) {
            cancel(context, schedule.id)
            return
        }
        val alarmManager = context.getSystemService(AlarmManager::class.java) ?: return
        val pendingIntent = pendingIntent(context, schedule.id)
        val triggerAt = nextTrigger(schedule.hour, schedule.minute)
        val exactAllowed = Build.VERSION.SDK_INT < Build.VERSION_CODES.S ||
            alarmManager.canScheduleExactAlarms()
        if (exactAllowed) {
            alarmManager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pendingIntent)
        } else {
            // Without the exact-alarm grant Android may batch the alarm; the
            // run still happens, just not to the minute.
            alarmManager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pendingIntent)
        }
    }

    fun cancel(context: Context, id: String) {
        val alarmManager = context.getSystemService(AlarmManager::class.java) ?: return
        alarmManager.cancel(pendingIntent(context, id))
    }

    fun rescheduleAll(context: Context, store: ScheduleStore) {
        store.load().forEach { ensureScheduled(context, it) }
    }

    private fun pendingIntent(context: Context, id: String): PendingIntent {
        val intent = Intent(context, ScheduleReceiver::class.java)
            .setAction(ACTION_RUN)
            .putExtra(EXTRA_ID, id)
        return PendingIntent.getBroadcast(
            context,
            id.hashCode(),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }
}
