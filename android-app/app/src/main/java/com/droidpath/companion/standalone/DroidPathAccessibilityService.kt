package com.droidpath.companion.standalone

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/**
 * Standalone mode (ADR-001 Path B): the accessibility service itself hosts the
 * daemon protocol, so no Shizuku and no computer are needed.
 *
 * It serves hello/snapshot/ping/tap/swipe/keyevent/type_text on 127.0.0.1:27289. The
 * existing MCP server or the app's own recipes can connect to that port
 * unchanged.
 */
class DroidPathAccessibilityService : AccessibilityService() {

    private var server: StandaloneServer? = null

    override fun onServiceConnected() {
        super.onServiceConnected()
        if (server?.isRunning == true) return
        val handler = object : StandaloneServer.Handler {
            override fun snapshot(): StandaloneServer.SnapshotPayload {
                val root = rootInActiveWindow
                    ?: return StandaloneServer.SnapshotPayload("", false, emptyList())
                val packageName = root.packageName?.toString() ?: ""
                val nodes = AccessibilityTreeBuilder.build(AndroidNodeSource(root), packageName)
                return StandaloneServer.SnapshotPayload(packageName, false, nodes)
            }

            override fun tap(x: Int, y: Int): Boolean =
                dispatchStroke(x.toFloat(), y.toFloat(), x + 0.5f, y + 0.5f, TAP_DURATION_MS)

            override fun swipe(
                x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int, holdMs: Int,
            ): Boolean = dispatchStroke(
                x1.toFloat(), y1.toFloat(), x2.toFloat(), y2.toFloat(),
                (durationMs + holdMs).toLong().coerceAtLeast(10L),
            )

            override fun keyevent(keycode: Int): Boolean {
                val action = when (keycode) {
                    3 -> GLOBAL_ACTION_HOME
                    4 -> GLOBAL_ACTION_BACK
                    187 -> GLOBAL_ACTION_RECENTS
                    83 -> GLOBAL_ACTION_NOTIFICATIONS
                    else -> null
                }
                return action != null && performGlobalAction(action)
            }

            override fun typeText(text: String, pressEnter: Boolean): Boolean {
                val target = findFocusedEditable(rootInActiveWindow) ?: return false
                val args = android.os.Bundle().apply {
                    putCharSequence(
                        AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                        text,
                    )
                }
                val set = target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
                if (!set || !pressEnter) return set
                return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                    target.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
                } else {
                    // ACTION_IME_ENTER arrived in API 30; on 29 the text is
                    // inserted but ENTER cannot be synthesized here.
                    false
                }
            }

            override fun shutdown() {
                stopSelf()
            }
        }
        val instance = StandaloneServer(
            port = PORT,
            handler = handler,
            hello = StandaloneServer.Hello(sdkInt = Build.VERSION.SDK_INT, deviceModel = Build.MODEL),
        )
        if (instance.start()) {
            server = instance
            isRunning = true
        }
    }

    /** Breadth-first search for the focused editable node, bounded to avoid cycles. */
    private fun findFocusedEditable(root: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        if (root == null) return null
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var visited = 0
        while (queue.isNotEmpty() && visited < MAX_NODES) {
            val node = queue.removeFirst()
            visited++
            if (node.isEditable && node.isFocused) return node
            for (i in 0 until node.childCount) {
                val child = try {
                    node.getChild(i)
                } catch (error: Exception) {
                    null
                }
                if (child != null) queue.add(child)
            }
        }
        return null
    }

    private fun dispatchStroke(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long): Boolean {        val path = Path().apply {
            moveTo(x1, y1)
            lineTo(x2, y2)
        }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, durationMs.coerceIn(10L, 10_000L)))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) = Unit

    override fun onInterrupt() = Unit

    override fun onDestroy() {
        server?.stop()
        server = null
        isRunning = false
        super.onDestroy()
    }

    private class AndroidNodeSource(private val node: AccessibilityNodeInfo) : NodeSource {
        override val text: String get() = node.text?.toString() ?: ""
        override val contentDesc: String get() = node.contentDescription?.toString() ?: ""
        override val resourceId: String get() = node.viewIdResourceName ?: ""
        override val className: String get() = node.className?.toString() ?: ""
        override val bounds: IntArray
            get() {
                val rect = Rect()
                node.getBoundsInScreen(rect)
                return intArrayOf(rect.left, rect.top, rect.right, rect.bottom)
            }
        override val clickable: Boolean get() = node.isClickable
        override val scrollable: Boolean get() = node.isScrollable
        override val editable: Boolean get() = node.isEditable
        override val focused: Boolean get() = node.isFocused
        override val checked: Boolean get() = node.isChecked
        override val enabled: Boolean get() = node.isEnabled
        override val children: List<NodeSource>
            get() = (0 until node.childCount).mapNotNull { index ->
                node.getChild(index)?.let { AndroidNodeSource(it) }
            }
    }

    companion object {
        const val PORT = 27289
        private const val TAP_DURATION_MS = 40L
        private const val MAX_NODES = 500

        @Volatile
        var isRunning: Boolean = false
            private set
    }
}
