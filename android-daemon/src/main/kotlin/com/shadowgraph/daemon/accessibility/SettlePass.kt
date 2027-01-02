package com.shadowgraph.daemon.accessibility

import com.shadowgraph.daemon.graph.ShadowNode
import com.shadowgraph.daemon.graph.ShadowTreeSnapshot
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

/**
 * Playwright-style actionability blockers evaluated before dispatching a tap.
 */
enum class ActionabilityBlocker {
    DETACHED,
    NOT_VISIBLE,
    ZERO_BOUNDS,
    DISABLED,
    OBSTRUCTED,
    UNSTABLE_BOUNDS
}

data class ActionabilityReport(
    val nodeId: Long,
    val tapX: Int,
    val tapY: Int,
    val blockers: List<ActionabilityBlocker>,
    val occluderNodeId: Long? = null
) {
    val actionable: Boolean get() = blockers.isEmpty()
}

/**
 * Evaluates Playwright-style tap actionability on a [ShadowTreeSnapshot] pair:
 * attached, visible, non-zero bounds, enabled, unobstructed by higher-layer
 * overlays, and stable bounds across consecutive snapshots.
 */
object ActionabilityChecker {
    fun check(
        current: ShadowTreeSnapshot,
        previous: ShadowTreeSnapshot?,
        nodeId: Long
    ): ActionabilityReport {
        val node = current.nodesById[nodeId]
            ?: return ActionabilityReport(
                nodeId = nodeId,
                tapX = 0,
                tapY = 0,
                blockers = listOf(ActionabilityBlocker.DETACHED)
            )

        val blockers = ArrayList<ActionabilityBlocker>(4)
        var occluderId: Long? = null

        if (!node.visible) {
            blockers.add(ActionabilityBlocker.NOT_VISIBLE)
        }
        val hasBounds = node.right > node.left && node.bottom > node.top
        if (!hasBounds) {
            blockers.add(ActionabilityBlocker.ZERO_BOUNDS)
        }
        if (!node.enabled) {
            blockers.add(ActionabilityBlocker.DISABLED)
        }

        val tapX = node.centerX
        val tapY = node.centerY

        if (hasBounds && node.visible) {
            val occluder = findOccluder(current, node, tapX, tapY)
            if (occluder != null) {
                occluderId = occluder.nodeId
                blockers.add(ActionabilityBlocker.OBSTRUCTED)
            }
        }

        if (previous != null) {
            val prevNode = previous.nodesById[nodeId]
            if (prevNode != null && !prevNode.boundsEquals(node)) {
                blockers.add(ActionabilityBlocker.UNSTABLE_BOUNDS)
            }
        }

        return ActionabilityReport(
            nodeId = nodeId,
            tapX = tapX,
            tapY = tapY,
            blockers = blockers,
            occluderNodeId = occluderId
        )
    }

    private fun findOccluder(
        snapshot: ShadowTreeSnapshot,
        target: ShadowNode,
        x: Int,
        y: Int
    ): ShadowNode? {
        for (i in 0 until snapshot.nodes.size) {
            val other = snapshot.nodes[i]
            if (other.nodeId == target.nodeId || !other.visible) continue
            if (other.right <= other.left || other.bottom <= other.top) continue
            if (x < other.left || x > other.right || y < other.top || y > other.bottom) continue
            if (isAncestorOrDescendant(snapshot.nodesById, target, other)) continue

            val interactiveOrOverlay =
                other.clickable || other.editable || other.scrollable || isOverlayClass(other.className)
            val passiveSystemBar =
                other.packageName == "com.android.systemui" && !interactiveOrOverlay
            val crossWindowOverlay =
                other.windowId != target.windowId &&
                    other.windowId != snapshot.activeWindowId &&
                    !passiveSystemBar
            val sameWindowOverlay =
                other.windowId == target.windowId &&
                    other.index > target.index &&
                    interactiveOrOverlay

            if (crossWindowOverlay || sameWindowOverlay) {
                return other
            }
        }
        return null
    }

    private fun isAncestorOrDescendant(
        nodesById: Map<Long, ShadowNode>,
        a: ShadowNode,
        b: ShadowNode
    ): Boolean {
        if (hasAncestor(nodesById, a, b.nodeId)) return true
        return hasAncestor(nodesById, b, a.nodeId)
    }

    private fun hasAncestor(
        nodesById: Map<Long, ShadowNode>,
        start: ShadowNode,
        candidateAncestorId: Long
    ): Boolean {
        var curParent = start.parentId
        var hops = 0
        while (curParent != null && hops < 64) {
            if (curParent == candidateAncestorId) return true
            curParent = nodesById[curParent]?.parentId
            hops++
        }
        return false
    }

    private fun isOverlayClass(className: String): Boolean {
        val lower = className.lowercase()
        return lower.contains("dialog") || lower.contains("popup") || lower.contains("scrim")
    }
}

/**
 * Runs [action] once the screen has been quiet for [quietMs].
 *
 * Collections triggered by an event can still read nodes that Android cached
 * before the change, and no further event follows to correct them. This pass
 * re-reads the screen afterwards. On a screen that never goes quiet it runs
 * every [maxWaitMs], so animations cannot postpone it forever.
 */
class SettlePass(
    private val executor: ScheduledExecutorService,
    private val quietMs: Long = 200L,
    private val maxWaitMs: Long = 1_000L,
    private val nowMs: () -> Long = { System.nanoTime() / 1_000_000L },
    private val action: () -> Unit
) {
    private var pending: ScheduledFuture<*>? = null
    private var firstTouchMs = 0L

    @Synchronized
    fun touch() {
        val now = nowMs()
        val current = pending
        if (current == null) {
            firstTouchMs = now
        } else {
            if (now - firstTouchMs >= maxWaitMs - quietMs) return
            current.cancel(false)
        }
        pending = try {
            executor.schedule({ run() }, quietMs, TimeUnit.MILLISECONDS)
        } catch (_: RejectedExecutionException) {
            null
        }
    }

    private fun run() {
        synchronized(this) { pending = null }
        action()
    }
}
