package com.droidpath.companion.daemon

import com.droidpath.companion.recipe.RecipeExecutor

/** [RecipeExecutor] backed by the on-device daemon over loopback NDJSON. */
class DaemonRecipeExecutor(
    private val client: DaemonLoopbackClient,
) : RecipeExecutor {

    override fun snapshot(): List<SnapshotNode> = try {
        client.snapshotNodes()
    } catch (error: Exception) {
        emptyList()
    }

    override fun tap(x: Int, y: Int): Boolean = try {
        client.tap(x, y)
    } catch (error: Exception) {
        false
    }

    override fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean = try {
        client.swipe(x1, y1, x2, y2, durationMs)
    } catch (error: Exception) {
        false
    }

    override fun keyevent(name: String): Boolean = try {
        val code = KeyCodes.fromName(name) ?: return false
        client.keyevent(code)
    } catch (error: Exception) {
        false
    }

    override fun sleep(ms: Long) {
        Thread.sleep(ms)
    }
}
