package com.shadowgraph.daemon

import com.shadowgraph.daemon.accessibility.ActionabilityBlocker
import com.shadowgraph.daemon.accessibility.ActionabilityChecker
import com.shadowgraph.daemon.accessibility.SettlePass
import com.shadowgraph.daemon.graph.ShadowNode
import com.shadowgraph.daemon.graph.ShadowTreeSnapshot
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class SettlePassTest {
    private fun node(
        id: Long,
        parentId: Long? = null,
        windowId: Int = 10,
        index: Int = 0,
        left: Int = 100,
        top: Int = 200,
        right: Int = 300,
        bottom: Int = 280,
        clickable: Boolean = true,
        enabled: Boolean = true,
        visible: Boolean = true,
        packageName: String = "com.example.app",
        className: String = "Button",
        text: String = "Continue"
    ) = ShadowNode(
        nodeId = id,
        parentId = parentId,
        windowId = windowId,
        index = index,
        childIndex = 0,
        depth = if (parentId == null) 0 else 1,
        packageName = packageName,
        className = className,
        resourceId = "",
        text = text,
        contentDesc = "",
        left = left,
        top = top,
        right = right,
        bottom = bottom,
        clickable = clickable,
        scrollable = false,
        editable = false,
        focused = false,
        checked = false,
        enabled = enabled,
        visible = visible
    )

    private fun snap(seq: Long, nodes: List<ShadowNode>, activeWindowId: Int = 10) =
        ShadowTreeSnapshot.fromNodes(
            seq = seq,
            timestampNs = seq * 1_000_000L,
            timestampMs = seq * 10L,
            activePackage = "com.example.app",
            activeWindowId = activeWindowId,
            nodes = nodes
        )

    private fun withPass(quietMs: Long, maxWaitMs: Long, block: (SettlePass, AtomicInteger) -> Unit) {
        val executor = Executors.newSingleThreadScheduledExecutor()
        val runs = AtomicInteger()
        try {
            block(SettlePass(executor, quietMs, maxWaitMs) { runs.incrementAndGet() }, runs)
        } finally {
            executor.shutdownNow()
        }
    }

    @Test
    fun aBurstEndsInOnePass() = withPass(quietMs = 100, maxWaitMs = 10_000) { pass, runs ->
        repeat(5) { pass.touch() }
        assertEquals(0, runs.get())
        Thread.sleep(400)
        assertEquals(1, runs.get())
        pass.touch()
        Thread.sleep(400)
        assertEquals(2, runs.get())
    }

    @Test
    fun aBusyScreenCannotPostponeThePassForever() = withPass(quietMs = 100, maxWaitMs = 300) { pass, runs ->
        repeat(60) {
            pass.touch()
            Thread.sleep(20)
        }
        assertTrue(runs.get() >= 2, "runs=${runs.get()}")
    }

    @Test
    fun actionabilityPassesForStableVisibleEnabledUnobstructedNode() {
        val btn = node(id = 1L, index = 1)
        val childLabel = node(id = 2L, parentId = 1L, index = 2, clickable = false, className = "TextView")
        val prev = snap(1L, listOf(btn, childLabel))
        val curr = snap(2L, listOf(btn, childLabel))

        val report = ActionabilityChecker.check(curr, prev, 1L)
        assertTrue(report.actionable, "expected actionable, got ${report.blockers}")
        assertEquals(200, report.tapX)
        assertEquals(240, report.tapY)
    }

    @Test
    fun actionabilityFlagsDetachedInvisibleZeroBoundsDisabledAndUnstable() {
        val missing = ActionabilityChecker.check(snap(1L, emptyList()), null, 99L)
        assertEquals(listOf(ActionabilityBlocker.DETACHED), missing.blockers)

        val broken = node(id = 1L, left = 50, top = 50, right = 50, bottom = 50, enabled = false, visible = false)
        val prev = snap(1L, listOf(node(id = 1L, left = 10, top = 10, right = 100, bottom = 100)))
        val report = ActionabilityChecker.check(snap(2L, listOf(broken)), prev, 1L)
        assertFalse(report.actionable)
        assertTrue(ActionabilityBlocker.NOT_VISIBLE in report.blockers)
        assertTrue(ActionabilityBlocker.ZERO_BOUNDS in report.blockers)
        assertTrue(ActionabilityBlocker.DISABLED in report.blockers)
        assertTrue(ActionabilityBlocker.UNSTABLE_BOUNDS in report.blockers)
    }

    @Test
    fun actionabilityDetectsCrossWindowAndSameWindowOverlays() {
        val target = node(id = 1L, windowId = 10, index = 1, left = 100, top = 100, right = 400, bottom = 200)
        val banner = node(
            id = 2L,
            windowId = 99,
            index = 2,
            left = 0,
            top = 0,
            right = 1080,
            bottom = 250,
            packageName = "com.android.systemui",
            text = "Heads-up notification"
        )
        val crossWindow = ActionabilityChecker.check(snap(1L, listOf(target, banner), activeWindowId = 10), null, 1L)
        assertFalse(crossWindow.actionable)
        assertEquals(listOf(ActionabilityBlocker.OBSTRUCTED), crossWindow.blockers)
        assertEquals(2L, crossWindow.occluderNodeId)

        val scrim = node(
            id = 3L,
            windowId = 10,
            index = 5,
            left = 0,
            top = 0,
            right = 1080,
            bottom = 1920,
            clickable = true,
            className = "ModalDialog"
        )
        val sameWindow = ActionabilityChecker.check(snap(2L, listOf(target, scrim), activeWindowId = 10), null, 1L)
        assertFalse(sameWindow.actionable)
        assertEquals(listOf(ActionabilityBlocker.OBSTRUCTED), sameWindow.blockers)
        assertEquals(3L, sameWindow.occluderNodeId)
    }

    @Test
    fun actionabilityIgnoresPassiveSystemBarOnEdgeToEdgeButton() {
        val target = node(id = 1L, windowId = 10, index = 1, left = 100, top = 20, right = 400, bottom = 120)
        val statusBar = node(
            id = 2L,
            windowId = 99,
            index = 0,
            left = 0,
            top = 0,
            right = 1080,
            bottom = 96,
            clickable = false,
            className = "FrameLayout",
            packageName = "com.android.systemui",
            text = ""
        )
        val report = ActionabilityChecker.check(snap(1L, listOf(statusBar, target), activeWindowId = 10), null, 1L)
        assertTrue(report.actionable)
    }
}
