package com.droidpath.companion.schedule

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import androidx.core.app.NotificationCompat
import com.droidpath.companion.recipe.RunResult

/** Result notifications for scheduled runs. */
object ScheduleNotifications {

    private const val CHANNEL_ID = "schedules"

    fun notifyResult(context: Context, schedule: RecipeSchedule, result: RunResult) {
        ensureChannel(context)
        val ok = result is RunResult.Completed
        val title = if (ok) {
            "Scheduled recipe finished: ${schedule.recipeName}"
        } else {
            "Scheduled recipe failed: ${schedule.recipeName}"
        }
        val detail = when (result) {
            is RunResult.Completed -> "${result.steps.size} steps completed"
            is RunResult.Failed -> "Step ${result.failedStep + 1}: ${result.summary}"
            is RunResult.NeedsConfirmation -> "Needs confirmation at '${result.label}'"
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
            .setContentTitle("Scheduled recipe skipped: ${schedule.recipeName}")
            .setContentText(reason)
            .setAutoCancel(true)
            .build()
        context.getSystemService(NotificationManager::class.java)
            ?.notify(schedule.id.hashCode(), notification)
    }

    private fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        if (manager.getNotificationChannel(CHANNEL_ID) != null) return
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                "Scheduled recipes",
                NotificationManager.IMPORTANCE_DEFAULT,
            ).apply {
                description = "Results of recipes that ran on a schedule"
            },
        )
    }
}
