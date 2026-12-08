package com.droidpath.companion.schedule

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.droidpath.companion.R
import androidx.core.content.edit
import com.droidpath.companion.daemon.DaemonLauncher
import com.droidpath.companion.daemon.DaemonLoopbackClient
import com.droidpath.companion.daemon.DaemonRecipeExecutor
import com.droidpath.companion.recipe.RecipeRunner
import com.droidpath.companion.recipe.RecipeStore
import com.droidpath.companion.recipe.RunResult
import com.droidpath.companion.standalone.DroidPathAccessibilityService
import java.io.File
import java.util.UUID

/**
 * External automation endpoint (Tasker, Home Assistant, Shortcuts):
 *
 * ```text
 * adb shell am broadcast -a com.droidpath.companion.RUN_RECIPE \
 *   --es token <token from Developer mode> --es recipe "Night Light"
 * ```
 *
 * Opt-in and token-gated: the receiver does nothing unless the user enabled
 * external automation and supplied the token shown in Developer mode.
 * Hazardous steps still stop at the same confirmation gate as manual runs.
 */
class ExternalRecipeReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION_RUN_RECIPE) return
        val prefs = context.getSharedPreferences("developer", Context.MODE_PRIVATE)
        if (!prefs.getBoolean(KEY_ALLOW_EXTERNAL, false)) return
        val expected = prefs.getString(KEY_EXTERNAL_TOKEN, null) ?: return
        if (intent.getStringExtra("token") != expected) return
        val recipeName = intent.getStringExtra("recipe") ?: return

        val pending = goAsync()
        val appContext = context.applicationContext
        Thread {
            try {
                run(appContext, recipeName)
            } finally {
                pending.finish()
            }
        }.start()
    }

    private fun run(context: Context, recipeName: String) {
        val recipe = RecipeStore(File(context.filesDir, "recipes.json"))
            .load()
            .firstOrNull { it.name.equals(recipeName, true) }
            ?: return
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
        ScheduleNotifications.notifyResult(
            context,
            RecipeSchedule(
                id = "external-$recipeName",
                recipeId = recipe.id,
                recipeName = recipe.name,
                hour = 0,
                minute = 0,
            ),
            result,
        )
    }

    companion object {
        const val ACTION_RUN_RECIPE = "com.droidpath.companion.RUN_RECIPE"
        const val KEY_ALLOW_EXTERNAL = "allow_external"
        const val KEY_EXTERNAL_TOKEN = "external_token"

        /** Returns the persisted token, creating it on first use. */
        fun token(prefs: android.content.SharedPreferences): String {
            val existing = prefs.getString(KEY_EXTERNAL_TOKEN, null)
            if (existing != null) return existing
            val created = UUID.randomUUID().toString()
            prefs.edit { putString(KEY_EXTERNAL_TOKEN, created) }
            return created
        }
    }
}
