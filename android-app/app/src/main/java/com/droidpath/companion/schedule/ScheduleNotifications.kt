package com.droidpath.companion.schedule

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import com.droidpath.companion.R
import androidx.core.app.NotificationCompat
import com.droidpath.companion.recipe.RunResult

/** Result notifications for scheduled runs. */
object ScheduleNotifications {

    private const val CHANNEL_ID = "schedules"

    fun notifyResult(context: Context, schedule: RecipeSchedule, result: RunResult) {
        ensureChannel(context)
        val ok = result is RunResult.Completed
        val title = if (ok) {
            context.getString(R.string.notif_finished, schedule.recipeName)
        } else {
            context.getString(R.string.notif_failed, schedule.recipeName)
        }
        val detail = when (result) {
            is RunResult.Completed -> context.getString(R.string.notif_steps, result.steps.size)
            is RunResult.Failed -> context.getString(R.string.notif_step, result.failedStep + 1, result.summary)
            is RunResult.NeedsConfirmation -> context.getString(R.string.notif_needs_confirmation, result.label)
        }
        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_menu_manage)
            .setContentTitle(title)
            .setContentText(detail)
            .setStyle(NotificationCompat.BigTextStyle().bigText(detail))
            .setAutoCancel(true)
            .build()
        context.getSystemService(NotificationManager::class.java)
            ?.notify(schedule.id.hashCode(), notification)
    }

    fun notifySkipped(context: Context, schedule: RecipeSchedule, reason: String) {
        ensureChannel(context)
        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_menu_manage)
            .setContentTitle(context.getString(R.string.notif_skipped, schedule.recipeName))
            .setContentText(reason)
            .setAutoCancel(true)
            .build()
        context.getSystemService(NotificationManager::class.java)
            ?.notify(schedule.id.hashCode(), notification)
    }

    private fun ensureChannel(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        if (manager.getNotificationChannel(CHANNEL_ID) != null) return
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                context.getString(R.string.notif_channel),
                NotificationManager.IMPORTANCE_DEFAULT,
            ).apply {
                description = context.getString(R.string.notif_channel_desc)
            },
        )
    }
}
