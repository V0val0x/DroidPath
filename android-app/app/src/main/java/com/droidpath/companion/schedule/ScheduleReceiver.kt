package com.droidpath.companion.schedule

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.droidpath.companion.R
import com.droidpath.companion.daemon.DaemonLauncher
import com.droidpath.companion.daemon.DaemonLoopbackClient
import com.droidpath.companion.daemon.DaemonRecipeExecutor
import com.droidpath.companion.recipe.RecipeRunner
import com.droidpath.companion.recipe.RecipeStore
import com.droidpath.companion.recipe.RunResult
import com.droidpath.companion.standalone.DroidPathAccessibilityService
import java.io.File

/**
 * Runs one scheduled recipe, then re-arms tomorrow's alarm.
 *
 * The alarm is one-shot so a failed run never silently disables the schedule;
 * re-arming happens before the recipe starts.
 */
class ScheduleReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ScheduleAlarms.ACTION_RUN) return
        val id = intent.getStringExtra(ScheduleAlarms.EXTRA_ID) ?: return
        val pending = goAsync()
        val appContext = context.applicationContext
        Thread {
            try {
                run(appContext, id)
            } finally {
                pending.finish()
            }
        }.start()
    }

    private fun run(context: Context, id: String) {
        val schedules = ScheduleStore(File(context.filesDir, "schedules.json"))
        val schedule = schedules.find(id) ?: return
        ScheduleAlarms.ensureScheduled(context, schedule)
        if (!schedule.enabled) return

        val recipe = RecipeStore(File(context.filesDir, "recipes.json"))
            .load()
            .firstOrNull { it.id == schedule.recipeId }
        if (recipe == null) {
            ScheduleNotifications.notifySkipped(context, schedule, context.getString(R.string.notif_deleted_reason))
            return
        }
        val port = if (DroidPathAccessibilityService.isRunning) {
            DroidPathAccessibilityService.PORT
        } else {
            DaemonLauncher.DEFAULT_PORT
        }
        val client = DaemonLoopbackClient(port = port)
        val result = try {
            client.connect()
            RecipeRunner(executor = DaemonRecipeExecutor(client)).run(recipe)
        } catch (error: Exception) {
            RunResult.Failed(emptyList(), 0, "${context.getString(R.string.notice_daemon_unreachable)}: ${error.message}")
        } finally {
            client.close()
        }
        ScheduleNotifications.notifyResult(context, schedule, result)
    }
}
