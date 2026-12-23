package com.droidpath.companion

import android.content.Context
import androidx.core.content.edit
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.core.content.edit
import androidx.core.net.toUri
import androidx.compose.runtime.setValue
import com.droidpath.companion.daemon.DaemonJson
import com.droidpath.companion.daemon.DaemonLoopbackClient
import com.droidpath.companion.daemon.DaemonProbe
import com.droidpath.companion.daemon.DaemonRecipeExecutor
import com.droidpath.companion.daemon.SnapshotNode
import com.droidpath.companion.recipe.AuditEntry
import com.droidpath.companion.recipe.AuditLog
import com.droidpath.companion.recipe.Recipe
import com.droidpath.companion.recipe.RecipeRunner
import com.droidpath.companion.recipe.RecipeStore
import com.droidpath.companion.recipe.RecipeStep
import com.droidpath.companion.recipe.RunResult
import com.droidpath.companion.relay.RelaySettings
import com.droidpath.companion.schedule.ExternalRecipeReceiver
import com.droidpath.companion.schedule.RecipeSchedule
import com.droidpath.companion.schedule.ScheduleAlarms
import com.droidpath.companion.schedule.ScheduleStore
import com.droidpath.companion.task.TaskInterpreter
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

sealed interface Screen {
    data object Home : Screen
    data object Live : Screen
    data object Plan : Screen
    data object Run : Screen
    data object Recipes : Screen
    data object Developer : Screen
    data object History : Screen
    data object Onboarding : Screen
}

data class UiState(
    val screen: Screen = Screen.Home,
    val daemon: DaemonProbe? = null,
    val shizuku: String = "unknown",
    val taskText: String = "",
    val plan: Recipe? = null,
    val unsupported: List<String> = emptyList(),
    val runResult: RunResult? = null,
    val running: Boolean = false,
    val recipes: List<Recipe> = emptyList(),
    val history: List<AuditEntry> = emptyList(),
    val nodes: List<SnapshotNode> = emptyList(),
    val relay: RelaySettings.Config = RelaySettings.Config(),
    val notice: String? = null,
    val navigateTarget: String = "",
    val navigationResult: String? = null,
    val navigating: Boolean = false,
    val graphStats: String = "",
    val schedules: List<RecipeSchedule> = emptyList(),
    val recording: Boolean = false,
    val recordedSteps: List<RecipeStep> = emptyList(),
)

/**
 * Holds the Companion state and all device work, so the Compose screens stay
 * declarative and the daemon calls never touch the main thread.
 */
class AppController(context: Context, private val scope: CoroutineScope) {

    private val appContext = context.applicationContext
    private val recipeStore = RecipeStore(File(appContext.filesDir, "recipes.json"))
    private val auditLog = AuditLog(File(appContext.filesDir, "audit.jsonl"))
    private val relaySettings = RelaySettings(appContext)
    private val graphStore =
        com.droidpath.companion.graph.SpatialGraphStore(File(appContext.filesDir, "shadow_graph.json"))
    private val scheduleStore = ScheduleStore(File(appContext.filesDir, "schedules.json"))
    private val developerPrefs =
        appContext.getSharedPreferences("developer", Context.MODE_PRIVATE)
    private val onboardingPrefs =
        appContext.getSharedPreferences("onboarding", Context.MODE_PRIVATE)

    @Volatile
    private var cancelRequested = false

    // Status polling runs every 2 s. A full NDJSON handshake each time would
    // spam the daemon, so keep the last good probe for a short window and use
    // a cheap TCP check for liveness in between.
    @Volatile
    private var lastProbe: DaemonProbe? = null
    @Volatile
    private var lastProbeAtMs: Long = 0

    var state by mutableStateOf(
        UiState(
            recipes = recipeStore.load(),
            history = auditLog.entries(),
            relay = relaySettings.load(),
            schedules = scheduleStore.load(),
        ),
    )
        private set

    init {
        if (isOnboardingNeeded()) {
            state = state.copy(screen = Screen.Onboarding)
        }
    }

    fun isOnboardingNeeded(): Boolean =
        !onboardingPrefs.getBoolean(KEY_ONBOARDED, false)

    fun finishOnboarding() {
        onboardingPrefs.edit { putBoolean(KEY_ONBOARDED, true) }
        if (state.screen == Screen.Onboarding) {
            state = state.copy(screen = Screen.Home)
        }
        refresh()
    }

    fun refresh() {
        scope.launch {
            val probe = withContext(Dispatchers.IO) { probeDaemon() }
            val shizuku = shizukuLabel()
            state = state.copy(daemon = probe, shizuku = shizuku)
        }
    }

    fun open(screen: Screen) {
        state = state.copy(screen = screen, notice = null)
        when (screen) {
            Screen.Home -> refresh()
            Screen.Live -> loadNodes()
            Screen.History -> state = state.copy(history = auditLog.entries())
            Screen.Developer -> state = state.copy(relay = relaySettings.load())
            else -> Unit
        }
    }

    fun setTaskText(text: String) {
        state = state.copy(taskText = text)
    }

    fun submitTask() {
        val parsed = TaskInterpreter.interpret(state.taskText)
        val recipe = parsed.toRecipe()
        if (recipe == null) {
            state = state.copy(unsupported = parsed.unsupported, notice = appContext.getString(R.string.notice_nothing_runnable))
            return
        }
        state = state.copy(plan = recipe, unsupported = parsed.unsupported, screen = Screen.Plan, notice = null)
    }

    fun runPlan() {
        state.plan?.let(::run)
    }

    fun run(recipe: Recipe) {
        cancelRequested = false
        state = state.copy(screen = Screen.Run, runResult = null, running = true, notice = null)
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                val client = DaemonLoopbackClient(port = activePort())
                try {
                    client.connect()
                    RecipeRunner(
                        executor = DaemonRecipeExecutor(client),
                        shouldStop = { cancelRequested },
                    ).run(recipe)
                } catch (error: Exception) {
                    RunResult.Failed(emptyList(), 0, error.message ?: "daemon error")
                } finally {
                    client.close()
                }
            }
            withContext(Dispatchers.IO) { auditLog.appendRun(recipe.name, result) }
            state = state.copy(
                running = false,
                runResult = result,
                history = auditLog.entries(),
            )
        }
    }

    fun cancelRun() {
        cancelRequested = true
    }

    fun clearHistory() {
        auditLog.clear()
        state = state.copy(history = emptyList())
    }

    fun savePlan(name: String) {
        val plan = state.plan ?: return
        val saved = plan.copy(id = "user-" + UUID.randomUUID(), name = name.ifBlank { plan.name })
        state = state.copy(recipes = recipeStore.add(saved), notice = appContext.getString(R.string.notice_saved, saved.name))
    }

    fun deleteRecipe(id: String) {
        state = state.copy(recipes = recipeStore.remove(id))
    }

    /** Standalone mode (accessibility service) status, for the UI. */
    fun standaloneStatus(): String =
        if (com.droidpath.companion.standalone.DroidPathAccessibilityService.isRunning) {
            "running on 127.0.0.1:${com.droidpath.companion.standalone.DroidPathAccessibilityService.PORT}"
        } else {
            "off"
        }

    /** Opens the system accessibility settings where the service is enabled. */
    fun openAccessibilitySettings() {
        val intent = android.content.Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)
            .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        appContext.startActivity(intent)
    }

    /**
     * Standalone mode is preferred when enabled: it needs no Shizuku. The
     * Shizuku daemon remains the fallback.
     */
    private fun activePort(): Int =
        if (com.droidpath.companion.standalone.DroidPathAccessibilityService.isRunning) {
            com.droidpath.companion.standalone.DroidPathAccessibilityService.PORT
        } else {
            com.droidpath.companion.daemon.DaemonLauncher.DEFAULT_PORT
        }

    fun startDaemon() {
        com.droidpath.companion.daemon.ShizukuDaemonController.ensurePermission()
        com.droidpath.companion.daemon.DaemonService.start(appContext)
        state = state.copy(notice = appContext.getString(R.string.notice_daemon_start))
    }

    fun stopDaemon() {
        com.droidpath.companion.daemon.DaemonService.stop(appContext)
        state = state.copy(notice = appContext.getString(R.string.notice_daemon_stop))
    }

    fun loadNodes() {
        scope.launch {
            val (nodes, stats) = withContext(Dispatchers.IO) {
                val loaded = try {
                    val client = DaemonLoopbackClient(port = activePort())
                    try {
                        client.connect()
                        client.snapshotNodes()
                    } finally {
                        client.close()
                    }
                } catch (error: Exception) {
                    emptyList()
                }
                loaded to graphStats()
            }
            state = state.copy(
                nodes = nodes,
                graphStats = stats,
                notice = if (nodes.isEmpty()) appContext.getString(R.string.notice_daemon_unreachable) else null,
            )
        }
    }

    fun tapNode(node: SnapshotNode) {
        scope.launch {
            val ok = withContext(Dispatchers.IO) {
                val client = DaemonLoopbackClient(port = activePort())
                try {
                    client.connect()
                    client.tap(node.centerX, node.centerY)
                } catch (error: Exception) {
                    false
                } finally {
                    client.close()
                }
            }
            state = state.copy(notice = if (ok) appContext.getString(R.string.notice_tapped, node.label) else appContext.getString(R.string.notice_tap_failed))
            if (ok && state.recording) {
                val step = if (node.label.isNotEmpty() && !node.isTextField) {
                    RecipeStep(RecipeStep.Action.TAP_TEXT, target = node.label)
                } else {
                    RecipeStep(RecipeStep.Action.TAP_XY, x = node.centerX, y = node.centerY)
                }
                state = state.copy(recordedSteps = state.recordedSteps + step)
            }
            loadNodes()
        }
    }

    /** Exercises the real JNI A* call on the device with the bundled fixture. */
    fun testNativeAStar() {
        val result = try {
            val graph = appContext.assets.open("native/sample_graph.json")
                .bufferedReader().use { it.readText() }
            com.droidpath.companion.native.NativeRouter.shortestPath(graph, 1uL, 2uL)
        } catch (error: Exception) {
            null
        }
        android.util.Log.i("DroidPathCompanion", "native A* result: $result")
        state = state.copy(notice = result?.let { "A*: $it" } ?: appContext.getString(R.string.notice_native_unavailable))
    }

    fun saveRelay(config: RelaySettings.Config) {
        relaySettings.save(config)
        state = state.copy(relay = relaySettings.load(), notice = appContext.getString(R.string.notice_relay_saved))
    }

    /** Restarts the daemon so it connects to the relay with the saved settings. */
    fun applyRelay() {
        state = state.copy(notice = appContext.getString(R.string.notice_relay_restart))
        com.droidpath.companion.daemon.DaemonService.restart(appContext)
    }

    fun pairingUri(): String = relaySettings.pairingUri(state.relay)

    fun dismissNotice() {
        state = state.copy(notice = null)
    }

    fun setNavigateTarget(text: String) {
        state = state.copy(navigateTarget = text)
    }

    /**
     * Runs a goal through [com.droidpath.companion.graph.Navigator]: cached
     * A* route first, live exploration second, recording every transition.
     */
    fun navigate() {
        val target = state.navigateTarget.trim()
        if (target.isEmpty()) {
            state = state.copy(notice = appContext.getString(R.string.notice_enter_target))
            return
        }
        state = state.copy(navigating = true, navigationResult = null, notice = null)
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                val client = DaemonLoopbackClient(port = activePort())
                try {
                    client.connect()
                    com.droidpath.companion.graph.Navigator(
                        session = client,
                        store = graphStore,
                    ).navigate(target)
                } catch (error: Exception) {
                    com.droidpath.companion.graph.Navigator.Result.Failed(
                        steps = emptyList(),
                        summary = error.message ?: "daemon error",
                    )
                } finally {
                    client.close()
                }
            }
            state = state.copy(
                navigating = false,
                navigationResult = result.summary + result.steps.joinToString("") { step ->
                    "\n${if (step.ok) "✓" else "✗"} ${step.description}: ${step.detail}"
                },
                graphStats = graphStats(),
            )
        }
    }

    /** Human-readable graph telemetry for the Live screen. */
    fun graphStats(): String {
        val graph = graphStore.load()
        return "${graph.vertices.size} screens, ${graph.edges.size} transitions"
    }

    fun startRecording() {
        state = state.copy(recording = true, recordedSteps = emptyList(), notice = appContext.getString(R.string.notice_recording))
    }

    fun stopRecording() {
        state = state.copy(recording = false)
    }

    fun saveRecording(name: String) {
        val steps = state.recordedSteps
        if (steps.isEmpty()) {
            state = state.copy(notice = appContext.getString(R.string.notice_nothing_recorded))
            return
        }
        val recipe = Recipe(
            id = "user-" + UUID.randomUUID(),
            name = name.ifBlank { appContext.getString(R.string.recipe_recorded_default) },
            description = appContext.getString(R.string.recipe_recorded_desc),
            steps = steps,
        )
        state = state.copy(
            recipes = recipeStore.add(recipe),
            recordedSteps = emptyList(),
            notice = appContext.getString(R.string.notice_saved, recipe.name),
        )
    }

    fun scheduleRecipe(recipe: Recipe, hour: Int, minute: Int) {
        val schedule = RecipeSchedule(
            id = RecipeSchedule.newId(),
            recipeId = recipe.id,
            recipeName = recipe.name,
            hour = hour.coerceIn(0, 23),
            minute = minute.coerceIn(0, 59),
        )
        val updated = scheduleStore.add(schedule)
        ScheduleAlarms.ensureScheduled(appContext, schedule)
        state = state.copy(
            schedules = updated,
            notice = appContext.getString(R.string.notice_scheduled, recipe.name, "%02d:%02d".format(schedule.hour, schedule.minute)),
        )
    }

    fun deleteSchedule(id: String) {
        ScheduleAlarms.cancel(appContext, id)
        state = state.copy(schedules = scheduleStore.remove(id))
    }

    /**
     * Opens the exact-alarm permission screen. The dedicated request action
     * exists only from Android 12; older versions grant exact alarms with the
     * manifest permission alone, so there is nothing to ask for there.
     */
    fun openExactAlarmSettings() {
        if (android.os.Build.VERSION.SDK_INT < android.os.Build.VERSION_CODES.S) {
            state = state.copy(notice = appContext.getString(R.string.notice_exact_ok))
            return
        }
        val intent = android.content.Intent(
            android.provider.Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
            "package:${appContext.packageName}".toUri(),
        ).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            appContext.startActivity(intent)
        } catch (error: Exception) {
            state = state.copy(notice = appContext.getString(R.string.notice_exact_unavailable))
        }
    }

    /**
     * Sends the user to the system battery settings so they can exclude the
     * app themselves. The direct exemption dialog is deliberately not used:
     * Google Play restricts REQUEST_IGNORE_BATTERY_OPTIMIZATIONS to a narrow
     * list of app categories, and F-Droid flags the permission as an
     * anti-feature. This action needs no permission.
     */
    fun openBatterySettings() {
        val intent = android.content.Intent(
            android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS,
        ).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            appContext.startActivity(intent)
        } catch (error: Exception) {
            state = state.copy(notice = appContext.getString(R.string.notice_battery_unavailable))
        }
    }

    fun externalAutomationToken(): String = ExternalRecipeReceiver.token(developerPrefs)

    fun externalAutomationAllowed(): Boolean =
        developerPrefs.getBoolean(ExternalRecipeReceiver.KEY_ALLOW_EXTERNAL, false)

    fun setExternalAutomation(allowed: Boolean) {
        developerPrefs.edit { putBoolean(ExternalRecipeReceiver.KEY_ALLOW_EXTERNAL, allowed) }
        state = state.copy(
            notice = if (allowed) appContext.getString(R.string.notice_external_on) else appContext.getString(R.string.notice_external_off),
        )
    }

    private fun shizukuLabel(): String = when (com.droidpath.companion.daemon.ShizukuDaemonController.availability()) {
        com.droidpath.companion.daemon.ShizukuDaemonController.Availability.NotRunning -> "not running"
        com.droidpath.companion.daemon.ShizukuDaemonController.Availability.PermissionRequired -> "permission required"
        com.droidpath.companion.daemon.ShizukuDaemonController.Availability.Ready -> "ready"
    }

    private fun probeDaemon(): DaemonProbe? = try {
        val client = DaemonLoopbackClient(port = activePort())
        try {
            if (!client.checkPort()) {
                lastProbe = null
                null
            } else {
                val now = android.os.SystemClock.elapsedRealtime()
                val cached = lastProbe
                if (cached != null && cached.pong && now - lastProbeAtMs < PROBE_CACHE_MS) {
                    cached
                } else {
                    val hello = client.connect()
                    val pong = client.ping()
                    DaemonProbe(pong, hello.snapshotNodeCount).also {
                        lastProbe = it
                        lastProbeAtMs = now
                    }
                }
            }
        } finally {
            client.close()
        }
    } catch (error: Exception) {
        null
    }

    private companion object {
        const val PROBE_CACHE_MS = 10_000L
        const val KEY_ONBOARDED = "onboarded"
    }
}
