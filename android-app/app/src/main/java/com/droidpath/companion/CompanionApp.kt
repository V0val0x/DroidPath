package com.droidpath.companion

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.droidpath.companion.daemon.SnapshotNode
import com.droidpath.companion.recipe.HazardClassifier
import com.droidpath.companion.recipe.Recipe
import com.droidpath.companion.recipe.RunResult
import com.droidpath.companion.relay.RelaySettings
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter

val Bg = Color(0xFF0B0D0F)
val Surface = Color(0xFF12161A)
val Line = Color(0x17F4F7FA)
val TextColor = Color(0xFFF2F5F7)
val Muted = Color(0xFFA3ADB6)
val Faint = Color(0xFF8F98A6)
val Accent = Color(0xFFB6F36A)
val AccentInk = Color(0xFF101408)
val Danger = Color(0xFFFF9A8A)

private val mono = FontFamily.Monospace

@Composable
fun CompanionApp(controller: AppController) {
    val state = controller.state
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Bg)
            .systemBarsPadding(),
    ) {
        when (val screen = state.screen) {
            Screen.Home -> HomeScreen(controller, state)
            Screen.Live -> LiveScreen(controller, state)
            Screen.Plan -> PlanScreen(controller, state)
            Screen.Run -> RunScreen(controller, state)
            Screen.Recipes -> RecipesScreen(controller, state)
            Screen.Developer -> DeveloperScreen(controller, state)
            Screen.History -> HistoryScreen(controller, state)
            Screen.Onboarding -> OnboardingScreen(controller)
        }
    }
}

// ------------------------------------------------------------------ onboarding

@Composable
private fun OnboardingScreen(controller: AppController) {
    var step by remember { mutableStateOf(0) }
    Page(title = "Welcome", onBack = null) {
        when (step) {
            0 -> {
                Text(
                    "DroidPath Companion",
                    color = TextColor,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Medium,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    "Turn your phone into a hands-free assistant. No computer, no root.",
                    color = Muted,
                    fontSize = 14.sp,
                )
                Spacer(Modifier.height(18.dp))
                Text(
                    "Standalone mode uses Android's accessibility service, which you enable once in Settings.",
                    color = Muted,
                    fontSize = 14.sp,
                )
            }
            1 -> {
                Text("Enable accessibility", color = TextColor, fontSize = 20.sp, fontWeight = FontWeight.Medium)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Find DroidPath Companion under Downloaded apps and switch it on.",
                    color = Muted,
                    fontSize = 14.sp,
                )
                Spacer(Modifier.height(14.dp))
                Card {
                    StatusRow(
                        "Standalone",
                        controller.standaloneStatus(),
                        if (controller.standaloneStatus() == "off") Faint else Accent,
                    )
                }
                Spacer(Modifier.height(12.dp))
                QuietButton("Open accessibility settings", controller::openAccessibilitySettings)
            }
            else -> {
                Text("Try it", color = TextColor, fontSize = 20.sp, fontWeight = FontWeight.Medium)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Run the Night Light recipe: it opens Settings, Display and touch, then Night Light.",
                    color = Muted,
                    fontSize = 14.sp,
                )
                Spacer(Modifier.height(14.dp))
                PrimaryButton("Open Recipes", {
                    controller.finishOnboarding()
                    controller.open(Screen.Recipes)
                })
            }
        }

        Spacer(Modifier.height(22.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (step < 2) {
                PrimaryButton("Continue") { step++ }
                QuietButton("Skip", controller::finishOnboarding)
            } else {
                QuietButton("Done", controller::finishOnboarding)
            }
        }
    }
}

// ------------------------------------------------------------------ home

@Composable
private fun HomeScreen(controller: AppController, state: UiState) {
    Page(title = "DroidPath", subtitle = "Companion", onBack = null) {
        StatusCard(state)
        Spacer(Modifier.height(10.dp))
        Card {
            StatusRow(
                "Standalone",
                controller.standaloneStatus(),
                if (controller.standaloneStatus() == "off") Faint else Accent,
            )
            Hairline()
            Row(
                Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                QuietButton("Accessibility settings", controller::openAccessibilitySettings)
            }
        }
        Spacer(Modifier.height(20.dp))
        Text(
            "What should I do?",
            color = TextColor,
            fontSize = 16.sp,
            fontWeight = FontWeight.Medium,
        )
        Spacer(Modifier.height(8.dp))
        Field(
            value = state.taskText,
            onValueChange = controller::setTaskText,
            placeholder = "open Display\nscroll down\nback",
            singleLine = false,
        )
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton("Plan", controller::submitTask)
            QuietButton("Live screen", { controller.open(Screen.Live) })
        }
        Spacer(Modifier.height(18.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            NavLink("Recipes") { controller.open(Screen.Recipes) }
            NavLink("History") { controller.open(Screen.History) }
            NavLink("Developer") { controller.open(Screen.Developer) }
        }
        Spacer(Modifier.height(20.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            QuietButton("Start daemon", controller::startDaemon)
            QuietButton("Stop", controller::stopDaemon)
        }
        Notice(state)
    }
}

@Composable
private fun StatusCard(state: UiState) {
    Card {
        StatusRow(
            "Daemon",
            when {
                state.daemon?.pong == true -> "pong · ${state.daemon.nodeCount} nodes"
                state.daemon != null -> "unreachable"
                else -> "not running"
            },
            when {
                state.daemon?.pong == true -> Accent
                state.daemon != null -> Danger
                else -> Faint
            },
        )
        Hairline()
        StatusRow("Shizuku", state.shizuku, if (state.shizuku == "ready") Accent else Faint)
        Hairline()
        StatusRow("Protocol", "ndjson/1", TextColor)
        Hairline()
        val nativeVersion = com.droidpath.companion.native.NativeRouter.version()
        StatusRow(
            "Native A*",
            nativeVersion,
            if (com.droidpath.companion.native.NativeRouter.isAvailable) Accent else Faint,
        )
    }
}

// ------------------------------------------------------------------ live tree

@Composable
private fun LiveScreen(controller: AppController, state: UiState) {
    Page(title = "Live screen", onBack = { controller.open(Screen.Home) }) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            QuietButton("Refresh", controller::loadNodes)
        }
        Spacer(Modifier.height(10.dp))
        Field(
            value = state.navigateTarget,
            onValueChange = controller::setNavigateTarget,
            placeholder = "Navigate to (e.g. Night Light)",
            singleLine = true,
        )
        Spacer(Modifier.height(8.dp))
        Row(
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            PrimaryButton(if (state.navigating) "Navigating..." else "Navigate") {
                if (!state.navigating) controller.navigate()
            }
            Text("Graph: ${state.graphStats}", color = Faint, fontSize = 12.sp)
        }
        state.navigationResult?.let { result ->
            Spacer(Modifier.height(8.dp))
            Text(result, color = Muted, fontSize = 12.sp, fontFamily = mono)
        }
        Spacer(Modifier.height(10.dp))
        Row(
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            QuietButton(
                if (state.recording) "Stop recording" else "Record",
                if (state.recording) controller::stopRecording else controller::startRecording,
            )
            Text("${state.recordedSteps.size} recorded steps", color = Faint, fontSize = 12.sp)
        }
        if (!state.recording && state.recordedSteps.isNotEmpty()) {
            var recordingName by remember { mutableStateOf("") }
            Spacer(Modifier.height(6.dp))
            Field(recordingName, { recordingName = it }, "Recording name", singleLine = true)
            Spacer(Modifier.height(6.dp))
            PrimaryButton("Save recording") { controller.saveRecording(recordingName) }
        }
        Spacer(Modifier.height(10.dp))
        if (state.nodes.isEmpty()) {
            Text("No nodes. Is the daemon running?", color = Muted, fontSize = 14.sp)
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                state.nodes.forEach { node ->
                    NodeRow(node, onClick = { controller.tapNode(node) })
                }
            }
        }
        Notice(state)
    }
}

@Composable
private fun NodeRow(node: SnapshotNode, onClick: () -> Unit) {
    val label = node.label.ifEmpty { node.resourceId }
    if (label.isEmpty() && !node.clickable) return
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(Surface)
            .border(1.dp, Line, RoundedCornerShape(8.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            label.ifEmpty { "(unlabeled)" },
            color = TextColor,
            fontSize = 13.sp,
            modifier = Modifier.weight(1f),
        )
        Text(
            "@(${node.centerX},${node.centerY})",
            color = Faint,
            fontSize = 11.sp,
            fontFamily = mono,
        )
    }
}

// ------------------------------------------------------------------ plan

@Composable
private fun PlanScreen(controller: AppController, state: UiState) {
    val plan = state.plan
    var name by remember { mutableStateOf("") }
    Page(title = "Review plan", onBack = { controller.open(Screen.Home) }) {
        if (plan == null) {
            Text("No plan", color = Muted, fontSize = 14.sp)
            return@Page
        }
        plan.steps.forEachIndexed { index, step ->
            val target = step.target ?: ""
            val hazardous = HazardClassifier.isHazardous(target)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(Surface)
                    .border(1.dp, if (hazardous) Danger else Line, RoundedCornerShape(8.dp))
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("${index + 1}", color = Faint, fontSize = 12.sp, fontFamily = mono)
                Spacer(Modifier.size(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(step.action.wire, color = TextColor, fontSize = 13.sp)
                    if (target.isNotEmpty()) {
                        Text(
                            target + if (hazardous) "  (needs confirmation)" else "",
                            color = if (hazardous) Danger else Muted,
                            fontSize = 12.sp,
                        )
                    }
                }
            }
            Spacer(Modifier.height(6.dp))
        }
        if (state.unsupported.isNotEmpty()) {
            Spacer(Modifier.height(8.dp))
            Text("Skipped (unsupported):", color = Danger, fontSize = 13.sp)
            state.unsupported.forEach { Text("- $it", color = Muted, fontSize = 12.sp) }
        }
        Spacer(Modifier.height(16.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton("Run", controller::runPlan)
            QuietButton("Back", { controller.open(Screen.Home) })
        }
        Spacer(Modifier.height(16.dp))
        Text("Save as recipe", color = TextColor, fontSize = 14.sp)
        Spacer(Modifier.height(6.dp))
        Field(value = name, onValueChange = { name = it }, placeholder = "Recipe name", singleLine = true)
        Spacer(Modifier.height(6.dp))
        QuietButton("Save", { controller.savePlan(name) })
        Notice(state)
    }
}

// ------------------------------------------------------------------ run

@Composable
private fun RunScreen(controller: AppController, state: UiState) {
    Page(title = "Run", onBack = { controller.open(Screen.Home) }) {
        val result = state.runResult
        if (state.running) {
            Text("Running...", color = Accent, fontSize = 14.sp)
            Spacer(Modifier.height(10.dp))
            QuietButton("Stop", controller::cancelRun)
        }
        if (result != null) {
            Text(result.summary, color = if (result is RunResult.Completed) Accent else Danger, fontSize = 14.sp)
            Spacer(Modifier.height(10.dp))
            result.steps.forEach { step ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        if (step.ok) "OK" else "FAIL",
                        color = if (step.ok) Accent else Danger,
                        fontSize = 11.sp,
                        fontFamily = mono,
                        fontWeight = FontWeight.Medium,
                    )
                    Spacer(Modifier.size(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(step.description, color = TextColor, fontSize = 13.sp)
                        Text(step.detail, color = Muted, fontSize = 11.sp)
                    }
                }
            }
        }
        Notice(state)
    }
}

// ------------------------------------------------------------------ recipes

@Composable
private fun RecipesScreen(controller: AppController, state: UiState) {
    var scheduling by remember { mutableStateOf<Recipe?>(null) }
    var hour by remember { mutableStateOf("7") }
    var minute by remember { mutableStateOf("0") }
    Page(title = "Recipes", onBack = { controller.open(Screen.Home) }) {
        scheduling?.let { recipe ->
            Text("Schedule '${recipe.name}' daily", color = TextColor, fontSize = 14.sp)
            Spacer(Modifier.height(6.dp))
            Field(hour, { hour = it }, "Hour (0-23)", singleLine = true)
            Spacer(Modifier.height(6.dp))
            Field(minute, { minute = it }, "Minute (0-59)", singleLine = true)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                PrimaryButton("Save schedule", {
                    controller.scheduleRecipe(
                        recipe,
                        hour.toIntOrNull() ?: 7,
                        minute.toIntOrNull() ?: 0,
                    )
                    scheduling = null
                })
                QuietButton("Cancel", { scheduling = null })
            }
            Spacer(Modifier.height(16.dp))
        }
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            state.recipes.forEach { recipe ->
                RecipeCard(
                    recipe = recipe,
                    onRun = { controller.run(recipe) },
                    onSchedule = { scheduling = recipe },
                    onDelete = if (recipe.id.startsWith("user-")) {
                        { controller.deleteRecipe(recipe.id) }
                    } else {
                        null
                    },
                )
            }
        }
        if (state.schedules.isNotEmpty()) {
            Spacer(Modifier.height(16.dp))
            Text("Scheduled", color = TextColor, fontSize = 15.sp, fontWeight = FontWeight.Medium)
            Spacer(Modifier.height(6.dp))
            state.schedules.forEach { schedule ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        "%02d:%02d  %s".format(schedule.hour, schedule.minute, schedule.recipeName),
                        color = Muted,
                        fontSize = 13.sp,
                        modifier = Modifier.weight(1f),
                    )
                    QuietButton("Delete", { controller.deleteSchedule(schedule.id) })
                }
            }
        }
        Notice(state)
    }
}

@Composable
private fun RecipeCard(
    recipe: Recipe,
    onRun: () -> Unit,
    onSchedule: () -> Unit,
    onDelete: (() -> Unit)?,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(Surface)
            .border(1.dp, Line, RoundedCornerShape(10.dp))
            .padding(14.dp),
    ) {
        Text(recipe.name, color = TextColor, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        if (recipe.description.isNotEmpty()) {
            Spacer(Modifier.height(4.dp))
            Text(recipe.description, color = Muted, fontSize = 12.sp)
        }
        Spacer(Modifier.height(4.dp))
        Text("${recipe.steps.size} steps", color = Faint, fontSize = 11.sp, fontFamily = mono)
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton("Run", onRun)
            QuietButton("Schedule", onSchedule)
            if (onDelete != null) QuietButton("Delete", onDelete)
        }
    }
}

// ------------------------------------------------------------------ developer

@Composable
private fun DeveloperScreen(controller: AppController, state: UiState) {
    var url by remember { mutableStateOf(state.relay.relayUrl) }
    var deviceId by remember { mutableStateOf(state.relay.deviceId) }
    var deviceToken by remember { mutableStateOf(state.relay.deviceToken) }
    var clientToken by remember { mutableStateOf(state.relay.clientToken) }
    Page(title = "Developer mode", onBack = { controller.open(Screen.Home) }) {
        Text("Relay", color = TextColor, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        Spacer(Modifier.height(8.dp))
        MonoField("Relay URL (wss://...)", url) { url = it }
        MonoField("Device id", deviceId) { deviceId = it }
        MonoField("Device token", deviceToken) { deviceToken = it }
        MonoField("Client token", clientToken) { clientToken = it }
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton("Save + apply", {
                controller.saveRelay(RelaySettings.Config(url, deviceId, deviceToken, clientToken))
                controller.applyRelay()
            })
            QuietButton("Save only", {
                controller.saveRelay(RelaySettings.Config(url, deviceId, deviceToken, clientToken))
            })
        }
        Spacer(Modifier.height(16.dp))
        Text("Pairing QR (laptop)", color = TextColor, fontSize = 14.sp)
        Spacer(Modifier.height(8.dp))
        QrCode(controller.pairingUri())
        Spacer(Modifier.height(6.dp))
        Text(controller.pairingUri(), color = Faint, fontSize = 10.sp, fontFamily = mono)
        Spacer(Modifier.height(16.dp))
        StatusCard(state)
        Spacer(Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            QuietButton("Start daemon", controller::startDaemon)
            QuietButton("Stop", controller::stopDaemon)
        }
        Spacer(Modifier.height(10.dp))
        QuietButton("Test native A*", controller::testNativeAStar)
        Spacer(Modifier.height(16.dp))
        Text("Automation", color = TextColor, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        Spacer(Modifier.height(8.dp))
        var allowExternal by remember { mutableStateOf(controller.externalAutomationAllowed()) }
        QuietButton(
            if (allowExternal) "Disable external automation" else "Enable external automation",
            {
                controller.setExternalAutomation(!allowExternal)
                allowExternal = !allowExternal
            },
        )
        if (allowExternal) {
            Spacer(Modifier.height(8.dp))
            Text("Token", color = Muted, fontSize = 11.sp)
            Text(controller.externalAutomationToken(), color = Faint, fontSize = 11.sp, fontFamily = mono)
            Spacer(Modifier.height(4.dp))
            Text(
                "adb shell am broadcast -a com.droidpath.companion.RUN_RECIPE " +
                    "--es token <token> --es recipe \"Night Light\"",
                color = Faint,
                fontSize = 10.sp,
                fontFamily = mono,
            )
        }
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            QuietButton("Battery optimization", controller::requestBatteryOptimizationExemption)
            QuietButton("Exact alarms", controller::openExactAlarmSettings)
        }
        Notice(state)
    }
}

@Composable
private fun QrCode(content: String) {
    val bitmap = remember(content) {
        runCatching {
            val matrix = QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, 512, 512)
            val pixels = IntArray(matrix.width * matrix.height) { index ->
                val x = index % matrix.width
                val y = index / matrix.width
                if (matrix[x, y]) 0xFF101408.toInt() else 0xFFFFFFFF.toInt()
            }
            android.graphics.Bitmap.createBitmap(
                pixels,
                matrix.width,
                matrix.height,
                android.graphics.Bitmap.Config.ARGB_8888,
            )
        }.getOrNull()
    }
    if (bitmap != null) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = "Relay pairing QR code",
            modifier = Modifier
                .size(220.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(Color.White)
                .padding(8.dp),
        )
    } else {
        Text("QR unavailable", color = Danger, fontSize = 12.sp)
    }
}

// ------------------------------------------------------------------ history

@Composable
private fun HistoryScreen(controller: AppController, state: UiState) {
    Page(title = "History", onBack = { controller.open(Screen.Home) }) {
        if (state.history.isEmpty()) {
            Text("No runs yet", color = Muted, fontSize = 14.sp)
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                state.history.forEach { entry ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(Surface)
                            .padding(horizontal = 12.dp, vertical = 8.dp),
                    ) {
                        Row {
                            Text(entry.recipe, color = TextColor, fontSize = 12.sp, modifier = Modifier.weight(1f))
                            Text(
                                java.time.Instant.ofEpochMilli(entry.timestamp)
                                    .atZone(java.time.ZoneId.systemDefault())
                                    .toLocalTime()
                                    .toString()
                                    .take(8),
                                color = Faint,
                                fontSize = 10.sp,
                                fontFamily = mono,
                            )
                        }
                        Text(entry.action, color = Muted, fontSize = 11.sp)
                        Text(entry.result, color = if (entry.result.startsWith("failed") || entry.result == "blocked") Danger else Faint, fontSize = 11.sp)
                    }
                }
            }
        }
        Spacer(Modifier.height(10.dp))
        QuietButton("Clear", controller::clearHistory)
    }
}

// ------------------------------------------------------------------ shared components

@Composable
private fun Page(
    title: String,
    subtitle: String? = null,
    onBack: (() -> Unit)?,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 20.dp, vertical = 16.dp)
            .verticalScroll(rememberScrollState()),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (onBack != null) {
                Text(
                    "←",
                    color = Muted,
                    fontSize = 20.sp,
                    modifier = Modifier
                        .clickable(onClick = onBack)
                        .padding(end = 14.dp),
                )
            }
            Text(title, color = TextColor, fontSize = 20.sp, fontWeight = FontWeight.Medium)
            if (subtitle != null) {
                Spacer(Modifier.size(6.dp))
                Text(subtitle, color = Muted, fontSize = 20.sp)
            }
        }
        Spacer(Modifier.height(18.dp))
        content()
    }
}

@Composable
private fun Card(content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(Surface)
            .border(1.dp, Line, RoundedCornerShape(14.dp)),
        content = content,
    )
}

@Composable
private fun StatusRow(label: String, value: String, valueColor: Color) {
    Row(Modifier.padding(horizontal = 14.dp, vertical = 11.dp)) {
        Text("$label: ", color = Muted, fontSize = 12.sp, fontFamily = mono)
        Text(value, color = valueColor, fontSize = 12.sp, fontFamily = mono, modifier = Modifier.weight(1f))
    }
}

@Composable
private fun Hairline() {
    Box(
        Modifier
            .fillMaxWidth()
            .height(1.dp)
            .background(Line),
    )
}

@Composable
private fun PrimaryButton(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .background(Accent)
            .clickable(onClick = onClick)
            .padding(horizontal = 18.dp, vertical = 10.dp),
    ) {
        Text(label, color = AccentInk, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun QuietButton(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .border(1.dp, Line, RoundedCornerShape(10.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 18.dp, vertical = 10.dp),
    ) {
        Text(label, color = Muted, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun NavLink(label: String, onClick: () -> Unit) {
    Text(
        label,
        color = Muted,
        fontSize = 13.sp,
        modifier = Modifier.clickable(onClick = onClick),
    )
}

@Composable
private fun Field(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String,
    singleLine: Boolean,
) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(Surface)
            .border(1.dp, Line, RoundedCornerShape(10.dp))
            .padding(horizontal = 12.dp, vertical = 10.dp),
    ) {
        BasicTextField(
            value = value,
            onValueChange = onValueChange,
            singleLine = singleLine,
            textStyle = TextStyle(color = TextColor, fontSize = 14.sp),
            modifier = Modifier.fillMaxWidth(),
            decorationBox = { inner ->
                if (value.isEmpty()) Text(placeholder, color = Faint, fontSize = 14.sp)
                inner()
            },
        )
    }
}

@Composable
private fun MonoField(label: String, value: String, onValueChange: (String) -> Unit) {
    Text(label, color = Muted, fontSize = 11.sp, fontFamily = mono)
    Spacer(Modifier.height(4.dp))
    Field(value = value, onValueChange = onValueChange, placeholder = label, singleLine = true)
    Spacer(Modifier.height(8.dp))
}

@Composable
private fun Notice(state: UiState) {
    state.notice?.let {
        Spacer(Modifier.height(12.dp))
        Text(it, color = Muted, fontSize = 12.sp)
    }
}

// ------------------------------------------------------------------ text helper

@Composable
private fun Text(
    text: String,
    color: Color,
    fontSize: androidx.compose.ui.unit.TextUnit,
    fontWeight: FontWeight? = null,
    fontFamily: FontFamily? = null,
    modifier: Modifier = Modifier,
) {
    androidx.compose.foundation.text.BasicText(
        text = AnnotatedString(text),
        modifier = modifier,
        style = TextStyle(
            color = color,
            fontSize = fontSize,
            fontWeight = fontWeight,
            fontFamily = fontFamily,
        ),
    )
}
