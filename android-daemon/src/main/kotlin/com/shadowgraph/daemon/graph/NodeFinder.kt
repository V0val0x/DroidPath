package com.shadowgraph.daemon.graph

import android.app.UiAutomation
import android.graphics.Rect
import android.os.Build
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo

data class NodeFindResult(
    val ok: Boolean,
    val nodes: List<ShadowNode> = emptyList(),
    val error: String? = null,
    val elapsedMs: Long = 0L
)

/**
 * Targeted on-device node lookup backed by Android's native
 * `AccessibilityNodeInfo.findAccessibilityNodeInfosByViewId` and
 * `AccessibilityNodeInfo.findAccessibilityNodeInfosByText`.
 *
 * Avoids serializing or walking the entire hierarchy when the caller only
 * needs to locate a specific button, label, or resource ID.
 */
object NodeFinder {
    const val DEFAULT_MAX_RESULTS = 20
    const val MAX_RESULTS_LIMIT = 100
    const val MAX_QUERY_LENGTH = 256

    fun clampMaxResults(raw: Int): Int = raw.coerceIn(1, MAX_RESULTS_LIMIT)

    /**
     * Pure JVM-testable guard checked before touching `UiAutomation`.
     * Returns a non-null error [NodeFindResult] when the request must be refused.
     */
    fun checkPreconditions(
        isSecureScreenActive: Boolean,
        text: String? = null,
        viewId: String? = null
    ): NodeFindResult? {
        if (isSecureScreenActive) {
            return NodeFindResult(ok = false, error = "secure_screen_active", elapsedMs = 0L)
        }
        val queryText = text?.trim()?.takeIf { it.isNotEmpty() }
        val queryViewId = viewId?.trim()?.takeIf { it.isNotEmpty() }
        if (queryText == null && queryViewId == null) {
            return NodeFindResult(ok = false, error = "missing_text_or_view_id", elapsedMs = 0L)
        }
        return null
    }

    /**
     * Pure JVM-testable post-redaction filter applied to candidate nodes.
     * Prevents `findAccessibilityNodeInfosByText` from acting as a character-by-character
     * oracle against masked password fields, and enforces combined `view_id` + `text` matching.
     */
    fun matchesPostRedactionFilter(
        shadow: ShadowNode,
        isPassword: Boolean,
        queryText: String?,
        queryViewId: String?
    ): Boolean {
        if (queryText == null) return true
        val descMatches = shadow.contentDesc.contains(queryText, ignoreCase = true)
        if (isPassword || shadow.text == "***") {
            return descMatches
        }
        if (queryViewId != null) {
            return shadow.text.contains(queryText, ignoreCase = true) || descMatches
        }
        return true
    }

    fun find(
        uia: UiAutomation?,
        isSecureScreenActive: Boolean,
        text: String? = null,
        viewId: String? = null,
        maxResults: Int = DEFAULT_MAX_RESULTS
    ): NodeFindResult {
        val startMs = SystemClock.uptimeMillis()
        checkPreconditions(isSecureScreenActive, text, viewId)?.let { return it }
        if (uia == null) {
            return NodeFindResult(
                ok = false,
                error = "uiautomation_unavailable",
                elapsedMs = maxOf(0L, SystemClock.uptimeMillis() - startMs)
            )
        }

        val queryText = text?.trim()?.takeIf { it.isNotEmpty() }
        val queryViewId = viewId?.trim()?.takeIf { it.isNotEmpty() }

        val limit = clampMaxResults(maxResults)
        val results = ArrayList<ShadowNode>(minOf(limit, 16))
        val seenKeys = HashSet<String>(minOf(limit * 2, 32))
        val rect = Rect()

        val roots = ArrayList<Pair<AccessibilityNodeInfo, Int>>(4)
        try {
            val windows: List<AccessibilityWindowInfo> = try {
                uia.windows ?: emptyList()
            } catch (_: Throwable) {
                emptyList()
            }

            if (windows.isNotEmpty()) {
                for (i in 0 until windows.size) {
                    val window = windows[i]
                    try {
                        val root = try {
                            window.root
                        } catch (_: Throwable) {
                            null
                        }
                        if (root != null) {
                            roots.add(root to window.id)
                        }
                    } finally {
                        safeRecycleWindow(window)
                    }
                }
            } else {
                val root = try {
                    uia.rootInActiveWindow
                } catch (_: Throwable) {
                    null
                }
                if (root != null) {
                    roots.add(root to root.windowId)
                }
            }

            for ((root, windowId) in roots) {
                if (results.size >= limit) break
                val matched = queryRoot(root, queryText, queryViewId)
                try {
                    for (node in matched) {
                        if (results.size >= limit) break
                        if (!node.isVisibleToUser) continue
                        val isPassword = node.isPassword
                        val shadow = toShadowNode(node, windowId, results.size, rect)
                        if (!matchesPostRedactionFilter(shadow, isPassword, queryText, queryViewId)) {
                            continue
                        }
                        val dedupKey = "${shadow.windowId}|${shadow.resourceId}|${shadow.className}|${shadow.left},${shadow.top},${shadow.right},${shadow.bottom}|${shadow.text}"
                        if (seenKeys.add(dedupKey)) {
                            results.add(shadow)
                        }
                    }
                } finally {
                    for (node in matched) {
                        if (node !== root) {
                            safeRecycleNode(node)
                        }
                    }
                }
            }

            return NodeFindResult(
                ok = true,
                nodes = results,
                elapsedMs = maxOf(0L, SystemClock.uptimeMillis() - startMs)
            )
        } catch (t: Throwable) {
            return NodeFindResult(
                ok = false,
                error = "${t.javaClass.simpleName}: ${t.message ?: "find_node_failed"}",
                elapsedMs = maxOf(0L, SystemClock.uptimeMillis() - startMs)
            )
        } finally {
            for ((root, _) in roots) {
                safeRecycleNode(root)
            }
        }
    }

    private fun queryRoot(
        root: AccessibilityNodeInfo,
        queryText: String?,
        queryViewId: String?
    ): List<AccessibilityNodeInfo> {
        return try {
            when {
                queryViewId != null -> root.findAccessibilityNodeInfosByViewId(queryViewId) ?: emptyList()
                queryText != null -> root.findAccessibilityNodeInfosByText(queryText) ?: emptyList()
                else -> emptyList()
            }
        } catch (_: Throwable) {
            emptyList()
        }
    }

    private fun toShadowNode(
        node: AccessibilityNodeInfo,
        windowId: Int,
        index: Int,
        rect: Rect
    ): ShadowNode {
        node.getBoundsInScreen(rect)
        val rawText = node.text?.toString()?.trim().orEmpty()
        val rawContentDesc = node.contentDescription?.toString()?.trim().orEmpty()
        val resourceId = node.viewIdResourceName?.trim().orEmpty()
        val packageName = node.packageName?.toString()?.trim().orEmpty()
        val className = ShadowNode.shortClassName(node.className)
        val editable = node.isEditable
        val isPassword = node.isPassword
        val isShowingHint = if (Build.VERSION.SDK_INT >= 26) {
            try {
                node.isShowingHintText
            } catch (_: Throwable) {
                false
            }
        } else {
            false
        }
        val (text, contentDesc) = ShadowTreeCollector.redactNodeText(
            rawText = rawText,
            rawContentDesc = rawContentDesc,
            resourceId = resourceId,
            isPassword = isPassword,
            editable = editable,
            isShowingHint = isShowingHint
        )
        val nodeId = (windowId.toLong() shl 32) xor
            (index.toLong() and 0xFFFFL) xor
            ((rect.left.toLong() and 0xFFFFL) shl 16) xor
            (rect.top.toLong() and 0xFFFFL)

        @Suppress("DEPRECATION")
        val checked = node.isChecked

        return ShadowNode(
            nodeId = nodeId,
            parentId = null,
            windowId = windowId,
            index = index,
            childIndex = 0,
            depth = 0,
            packageName = packageName,
            className = className,
            resourceId = resourceId,
            text = text,
            contentDesc = contentDesc,
            clickable = node.isClickable,
            scrollable = node.isScrollable,
            editable = editable,
            focused = node.isFocused,
            checked = checked,
            enabled = node.isEnabled,
            visible = node.isVisibleToUser,
            left = rect.left,
            top = rect.top,
            right = rect.right,
            bottom = rect.bottom
        )
    }

    @Suppress("DEPRECATION")
    private fun safeRecycleNode(node: AccessibilityNodeInfo) {
        try {
            node.recycle()
        } catch (_: Throwable) {
        }
    }

    @Suppress("DEPRECATION")
    private fun safeRecycleWindow(window: AccessibilityWindowInfo) {
        try {
            window.recycle()
        } catch (_: Throwable) {
        }
    }
}
