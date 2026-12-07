package com.droidpath.companion.recipe

import com.droidpath.companion.daemon.DaemonLoopbackClient
import com.droidpath.companion.daemon.DaemonRecipeExecutor
import com.droidpath.companion.daemon.SnapshotNode
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs
import kotlin.test.assertTrue

/**
 * Opt-in end-to-end test against a real Android device.
 *
 * Run with the daemon listening on 127.0.0.1:27189 (adb forward) and:
 *
 *   DROIDPATH_LIVE_DAEMON=1 ./gradlew :app:testDebugUnitTest \
 *       --tests '*NightLightLiveTest*'
 *
 * It executes the shipped Night Light recipe through the production runner
 * and executor, then checks that the Night Light settings screen is reached.
 * It is skipped (not failed) on machines without a device.
 */
class NightLightLiveTest {

    private class RecordingExecutor(private val delegate: RecipeExecutor) : RecipeExecutor {
        var lastSnapshot: List<SnapshotNode> = emptyList()

        override fun snapshot(): List<SnapshotNode> =
            delegate.snapshot().also { lastSnapshot = it }

        override fun tap(x: Int, y: Int): Boolean = delegate.tap(x, y)
        override fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean =
            delegate.swipe(x1, y1, x2, y2, durationMs)
        override fun keyevent(name: String): Boolean = delegate.keyevent(name)
        override fun sleep(ms: Long) = delegate.sleep(ms)
    }

    @Test
    fun `night light recipe reaches the night light screen`() {
        if (System.getenv("DROIDPATH_LIVE_DAEMON") != "1") {
            println("skipped: set DROIDPATH_LIVE_DAEMON=1 with a device daemon on 127.0.0.1:27189")
            return
        }
        val port = System.getenv("DROIDPATH_LIVE_PORT")?.toIntOrNull()
            ?: com.droidpath.companion.daemon.DaemonLauncher.DEFAULT_PORT
        val client = DaemonLoopbackClient(port = port)
        try {
            client.connect()
            val executor = RecordingExecutor(DaemonRecipeExecutor(client))
            val initial = executor.snapshot()
            println("initial nodes: ${initial.size}")
            println("initial labels: ${initial.map { it.label }.filter { it.isNotEmpty() }.take(20)}")
            val recipe = DefaultRecipes.nightLight()
            val effective = if (System.getenv("DROIDPATH_LIVE_SKIP_HOME") == "1") {
                recipe.copy(steps = recipe.steps.drop(1))
            } else {
                recipe
            }
            val result = RecipeRunner(executor, settleMs = 800).run(effective)

            println("run result: ${result.summary}")
            result.steps.forEach { println("  ${it.index} ${it.ok} ${it.description}: ${it.detail}") }

            assertIs<RunResult.Completed>(result)
            val labels = executor.lastSnapshot.map { it.label.lowercase() }
            assertTrue(
                labels.any { it.contains("night light") },
                "expected the Night Light settings screen, saw: $labels",
            )
            assertEquals(effective.steps.size, result.steps.size)
        } finally {
            client.close()
        }
    }
}
