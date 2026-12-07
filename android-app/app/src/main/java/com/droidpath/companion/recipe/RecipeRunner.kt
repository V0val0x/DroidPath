package com.droidpath.companion.recipe

import com.droidpath.companion.daemon.SnapshotNode

/** Device operations a recipe needs; implemented by the daemon-backed adapter. */
interface RecipeExecutor {
    fun snapshot(): List<SnapshotNode>
    fun tap(x: Int, y: Int): Boolean
    fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean
    fun keyevent(name: String): Boolean
    fun sleep(ms: Long)
}

data class StepResult(
    val index: Int,
    val description: String,
    val ok: Boolean,
    val detail: String,
)

sealed interface RunResult {
    val steps: List<StepResult>
    val summary: String

    data class Completed(
        override val steps: List<StepResult>,
        override val summary: String = "completed",
    ) : RunResult

    data class Failed(
        override val steps: List<StepResult>,
        val failedStep: Int,
        override val summary: String,
    ) : RunResult

    data class NeedsConfirmation(
        override val steps: List<StepResult>,
        val stepIndex: Int,
        val label: String,
        override val summary: String = "waiting for confirmation",
    ) : RunResult
}

/**
 * Executes recipe steps against a [RecipeExecutor].
 *
 * Safety: any tap on a label classified as hazardous stops the run with
 * [RunResult.NeedsConfirmation] instead of tapping.
 */
class RecipeRunner(
    private val executor: RecipeExecutor,
    private val settleMs: Long = 600,
    private val shouldStop: () -> Boolean = { false },
) {

    fun run(recipe: Recipe): RunResult {
        val results = mutableListOf<StepResult>()
        recipe.steps.forEachIndexed { index, step ->
            if (shouldStop()) return RunResult.Failed(results, index, "stopped by user")
            val description = describe(step)
            val outcome = execute(step)
            results.add(StepResult(index, description, outcome.ok, outcome.detail))
            when {
                outcome.hazardLabel != null ->
                    return RunResult.NeedsConfirmation(results, index, outcome.hazardLabel)
                !outcome.ok -> return RunResult.Failed(results, index, outcome.detail)
            }
        }
        return RunResult.Completed(results)
    }

    private data class Outcome(
        val ok: Boolean,
        val detail: String,
        val hazardLabel: String? = null,
    )

    private fun execute(step: RecipeStep): Outcome = when (step.action) {
        RecipeStep.Action.TAP_TEXT -> tapText(step)
        RecipeStep.Action.TAP_XY -> {
            val x = step.x ?: return Outcome(false, "missing x")
            val y = step.y ?: return Outcome(false, "missing y")
            val ok = executor.tap(x, y)
            executor.sleep(settleMs)
            Outcome(ok, if (ok) "tapped ($x,$y)" else "tap failed")
        }
        RecipeStep.Action.SWIPE -> {
            val ok = executor.swipe(
                step.x ?: 0, step.y ?: 0, step.x2 ?: 0, step.y2 ?: 0, step.durationMs,
            )
            executor.sleep(settleMs)
            Outcome(ok, if (ok) "swiped" else "swipe failed")
        }
        RecipeStep.Action.KEYEVENT -> {
            val name = step.keycode ?: return Outcome(false, "missing keycode")
            val ok = executor.keyevent(name)
            // Window transitions (for example HOME to the launcher) need more
            // time than an in-place state change.
            executor.sleep(maxOf(settleMs, 2_000))
            Outcome(ok, if (ok) "keyevent $name" else "keyevent $name failed")
        }
        RecipeStep.Action.WAIT -> {
            executor.sleep(step.waitMs)
            Outcome(true, "waited ${step.waitMs} ms")
        }
        RecipeStep.Action.SNAPSHOT -> {
            val nodes = executor.snapshot()
            Outcome(true, "${nodes.size} nodes")
        }
    }

    private fun tapText(step: RecipeStep): Outcome {
        val target = step.target ?: return Outcome(false, "missing target")
        var match = findWithRetry(target)
        var scrolls = 0
        val (width, height) = screenBounds(executor.snapshot())
        while (match == null && scrolls < step.maxScrolls) {
            executor.swipe(width / 2, (height * 0.75).toInt(), width / 2, (height * 0.35).toInt(), 250)
            executor.sleep(settleMs)
            scrolls++
            match = findWithRetry(target)
        }
        if (match == null) {
            return Outcome(false, "'$target' not found after $scrolls scroll(s)")
        }
        val label = match.label.ifEmpty { match.resourceId }
        if (HazardClassifier.isHazardous(label)) {
            return Outcome(false, "hazardous action blocked: '$label'", hazardLabel = label)
        }
        var ok = executor.tap(match.centerX, match.centerY)
        var attempt = 0
        while (!ok && attempt < TAP_RETRIES) {
            // Injection can be rejected while a window transition is still
            // settling (seen right after HOME on Android 17).
            executor.sleep(TAP_RETRY_DELAY_MS)
            ok = executor.tap(match.centerX, match.centerY)
            attempt++
        }
        executor.sleep(settleMs)
        return Outcome(ok, if (ok) "tapped '$label'" else "tap on '$label' failed")
    }

    /** Retries the snapshot: the stream is briefly empty during transitions. */
    private fun findWithRetry(target: String): SnapshotNode? {
        repeat(SNAPSHOT_RETRIES) { attempt ->
            find(executor.snapshot(), target)?.let { return it }
            if (attempt < SNAPSHOT_RETRIES - 1) executor.sleep(SNAPSHOT_RETRY_DELAY_MS)
        }
        return null
    }

    private fun find(nodes: List<SnapshotNode>, target: String): SnapshotNode? {
        val query = target.trim().lowercase()
        if (query.isEmpty()) return null
        val candidates = nodes.filter { it.label.isNotEmpty() && it.centerX > 0 && it.centerY > 0 }
        val tiers = listOf(
            candidates.filter { it.label.lowercase() == query },
            candidates.filter { it.label.lowercase().startsWith(query) },
            candidates.filter { it.label.lowercase().contains(query) },
        )
        for (tier in tiers) {
            // Prefer nodes that actually accept input.
            tier.firstOrNull { it.clickable }?.let { return it }
            tier.firstOrNull()?.let { return it }
        }
        return null
    }

    private fun screenBounds(nodes: List<SnapshotNode>): Pair<Int, Int> {
        var width = 0
        var height = 0
        nodes.forEach { node ->
            parseBounds(node.bounds)?.let { (_, _, right, bottom) ->
                width = maxOf(width, right)
                height = maxOf(height, bottom)
            }
        }
        if (width == 0 || height == 0) return 1080 to 2400
        return width to height
    }

    private fun parseBounds(raw: String): IntArray? = try {
        val first = raw.indexOf("]")
        val leftTop = raw.substring(1, first).split(",")
        val rightBottom = raw.substring(first + 2, raw.length - 1).split(",")
        intArrayOf(
            leftTop[0].trim().toInt(), leftTop[1].trim().toInt(),
            rightBottom[0].trim().toInt(), rightBottom[1].trim().toInt(),
        )
    } catch (error: Exception) {
        null
    }

    private companion object {
        const val TAP_RETRIES = 3
        const val TAP_RETRY_DELAY_MS = 1_000L
        const val SNAPSHOT_RETRIES = 12
        const val SNAPSHOT_RETRY_DELAY_MS = 500L
    }

    private fun describe(step: RecipeStep): String = when (step.action) {
        RecipeStep.Action.TAP_TEXT -> "tap '${step.target}'"
        RecipeStep.Action.TAP_XY -> "tap (${step.x},${step.y})"
        RecipeStep.Action.SWIPE -> "swipe (${step.x},${step.y}) -> (${step.x2},${step.y2})"
        RecipeStep.Action.KEYEVENT -> "keyevent ${step.keycode}"
        RecipeStep.Action.WAIT -> "wait ${step.waitMs} ms"
        RecipeStep.Action.SNAPSHOT -> "snapshot"
    }
}
