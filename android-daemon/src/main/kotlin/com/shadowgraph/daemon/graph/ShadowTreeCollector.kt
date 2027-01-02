package com.shadowgraph.daemon.graph

import android.app.UiAutomation
import android.graphics.Rect
import android.os.Build
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import com.shadowgraph.daemon.config.DaemonConfig
import java.lang.reflect.Method

/**
 * Traverses Android's live `UiAutomation` window & accessibility hierarchy iteratively,
 * producing an immutable [ShadowTreeSnapshot] while recycling all acquired nodes safely.
 */
class ShadowTreeCollector(private val config: DaemonConfig) {
    private data class StackEntry(
        val node: AccessibilityNodeInfo,
        val parentEmittedId: Long?,
        val structuralParentHash: Long,
        val childIndex: Int,
        val depth: Int,
        val windowId: Int
    )

    private val rectScratch = Rect()
    private val stackScratch = ArrayList<StackEntry>(128)
    private val seenIdsScratch = HashSet<Long>(256)
    @Volatile
    var prefetchFallbackCount: Long = 0L
        private set

    private val getSourceNodeIdMethod: Method? = try {
        AccessibilityNodeInfo::class.java.getDeclaredMethod("getSourceNodeId").apply {
            isAccessible = true
        }.also {
            if (config.verbose) {
                System.err.println("[ShadowGraph] Resolved AccessibilityNodeInfo.getSourceNodeId()")
            }
        }
    } catch (t: Throwable) {
        if (config.verbose) {
            System.err.println("[ShadowGraph] getSourceNodeId() unavailable (${t.javaClass.simpleName}); using structural hash")
        }
        null
    }

    fun collect(seq: Long, uiAutomation: UiAutomation): ShadowTreeSnapshot {
        val timestampNs = System.nanoTime()
        val timestampMs = System.currentTimeMillis()
        val nodes = ArrayList<ShadowNode>(128)
        val nodesById = LinkedHashMap<Long, ShadowNode>(256)
        seenIdsScratch.clear()

        var bestAnyPackage = ""
        var bestAnyWindowId = -1
        var bestAnyPriority = -1

        var bestAppPackage = ""
        var bestAppWindowId = -1
        var bestAppPriority = -1

        var hasNullRootAppWindow = false

        val windows: List<AccessibilityWindowInfo> = try {
            uiAutomation.windows ?: emptyList()
        } catch (_: Throwable) {
            emptyList()
        }

        if (windows.isNotEmpty()) {
            for (i in 0 until windows.size) {
                val window = windows[i]
                try {
                    val winId = window.id
                    val isApp = window.type == AccessibilityWindowInfo.TYPE_APPLICATION
                    val isActive = window.isActive
                    val isFocused = window.isFocused
                    val priority = (if (isActive) 4 else 0) +
                        (if (isFocused) 2 else 0) +
                        (if (isApp) 1 else 0)

                    var windowPrefetchMode = initialPrefetchMode(Build.VERSION.SDK_INT)
                    val root = fetchWithPrefetchFallback(
                        mode = windowPrefetchMode,
                        onModeChange = { nextMode, reason ->
                            windowPrefetchMode = nextMode
                            prefetchFallbackCount++
                            if (config.verbose) {
                                System.err.println(
                                    "[ShadowGraph] Binder prefetch downgrade -> $nextMode on window id=$winId ($reason)"
                                )
                            }
                        },
                        dfsPrefetched = { window.getRoot(PREFETCH_STRATEGY_DFS) },
                        noPrefetch = { window.getRoot(PREFETCH_STRATEGY_NONE) },
                        legacy = { window.root }
                    )
                    if (config.verbose) {
                        System.err.println(
                            "[ShadowGraph] window id=$winId type=${window.type} " +
                                "active=$isActive focused=$isFocused layer=${window.layer} " +
                                "root=${root != null} pkg=${root?.packageName} " +
                                "prefetchMode=$windowPrefetchMode"
                        )
                    }
                    if (root != null) {
                        val rootPkg = root.packageName?.toString()?.trim().orEmpty()
                        if (priority > bestAnyPriority) {
                            bestAnyPriority = priority
                            bestAnyWindowId = winId
                            if (rootPkg.isNotEmpty()) {
                                bestAnyPackage = rootPkg
                            }
                        } else if (bestAnyPackage.isEmpty() && rootPkg.isNotEmpty()) {
                            bestAnyPackage = rootPkg
                        }

                        if (isApp && rootPkg.isNotEmpty() && rootPkg != SYSTEM_UI_PACKAGE && priority > bestAppPriority) {
                            bestAppPriority = priority
                            bestAppWindowId = winId
                            bestAppPackage = rootPkg
                        }

                        traverseWindowRoot(
                            root = root,
                            windowId = winId,
                            initialPrefetchMode = windowPrefetchMode,
                            nodes = nodes,
                            nodesById = nodesById
                        )
                    } else if (isApp && (isActive || isFocused)) {
                        hasNullRootAppWindow = true
                    }
                } finally {
                    safeRecycleWindow(window)
                }
            }
        } else {
            val root = try {
                uiAutomation.rootInActiveWindow
            } catch (_: Throwable) {
                null
            }
            if (root != null) {
                bestAnyWindowId = root.windowId
                bestAnyPackage = root.packageName?.toString()?.trim().orEmpty()
                if (bestAnyPackage.isNotEmpty() && bestAnyPackage != SYSTEM_UI_PACKAGE) {
                    bestAppWindowId = bestAnyWindowId
                    bestAppPackage = bestAnyPackage
                }
                traverseWindowRoot(
                    root = root,
                    windowId = bestAnyWindowId,
                    initialPrefetchMode = initialPrefetchMode(Build.VERSION.SDK_INT),
                    nodes = nodes,
                    nodesById = nodesById
                )
            } else {
                hasNullRootAppWindow = true
            }
        }

        // Overlay masking (#3): anchor snapshot metadata to the visible foreground app window
        // whenever a heads-up notification or transient systemui window overlays it.
        val activePackage = if (bestAppPackage.isNotEmpty()) bestAppPackage else bestAnyPackage
        val activeWindowId = if (bestAppWindowId != -1) bestAppWindowId else bestAnyWindowId

        // Secure screen / FLAG_SECURE / biometric detection (#7)
        var nonSystemUiNodeCount = 0
        var biometricPromptActive = false
        for (i in 0 until nodes.size) {
            val n = nodes[i]
            if (n.packageName != SYSTEM_UI_PACKAGE && !n.resourceId.startsWith("$SYSTEM_UI_PACKAGE:")) {
                nonSystemUiNodeCount++
            }
            if (!biometricPromptActive && n.visible && isBiometricOrCredentialNode(n)) {
                biometricPromptActive = true
            }
        }

        val emptyTree = nodes.isEmpty() || (hasNullRootAppWindow && nonSystemUiNodeCount == 0)
        val secureScreenActive = biometricPromptActive || emptyTree
        val secureScreenReason = when {
            biometricPromptActive -> "biometric_prompt"
            hasNullRootAppWindow -> "flag_secure_null_root"
            nodes.isEmpty() -> "empty_accessibility_tree"
            else -> null
        }

        return ShadowTreeSnapshot(
            seq = seq,
            timestampNs = timestampNs,
            timestampMs = timestampMs,
            activePackage = activePackage,
            activeWindowId = activeWindowId,
            nodes = nodes,
            nodesById = nodesById,
            secureScreenActive = secureScreenActive,
            secureScreenReason = secureScreenReason
        )
    }

    private fun isBiometricOrCredentialNode(node: ShadowNode): Boolean {
        val rid = node.resourceId.lowercase()
        val cls = node.className.lowercase()
        if (cls.contains("biometricprompt") || cls.contains("lockpatternview") || cls.contains("pinentry")) {
            return true
        }
        val isCredentialHost = node.packageName == SYSTEM_UI_PACKAGE ||
            node.packageName == "com.android.settings" ||
            rid.startsWith("$SYSTEM_UI_PACKAGE:")
        if (!isCredentialHost) return false
        return rid.contains("biometric") ||
            rid.contains("auth_credential") ||
            rid.contains("keyguard_password") ||
            rid.contains("pinentry") ||
            rid.contains("pin_entry") ||
            rid.contains("lockpattern") ||
            rid.contains("lock_pattern")
    }

    private fun traverseWindowRoot(
        root: AccessibilityNodeInfo,
        windowId: Int,
        initialPrefetchMode: PrefetchMode,
        nodes: ArrayList<ShadowNode>,
        nodesById: LinkedHashMap<Long, ShadowNode>
    ) {
        var prefetchMode = initialPrefetchMode
        stackScratch.clear()
        stackScratch.add(
            StackEntry(
                node = root,
                parentEmittedId = null,
                structuralParentHash = mix64(windowId.toLong()),
                childIndex = 0,
                depth = 0,
                windowId = windowId
            )
        )

        while (stackScratch.isNotEmpty()) {
            val entry = stackScratch.removeAt(stackScratch.size - 1)
            val node = entry.node
            try {
                if (nodes.size >= MAX_NODES_SAFETY_CAP) {
                    continue
                }

                val visible = node.isVisibleToUser
                if (!config.includeInvisible && !visible) {
                    continue
                }

                node.getBoundsInScreen(rectScratch)
                val rawText = node.text?.toString()?.trim().orEmpty()
                val rawContentDesc = node.contentDescription?.toString()?.trim().orEmpty()
                val resourceId = node.viewIdResourceName?.trim().orEmpty()
                val packageName = node.packageName?.toString()?.trim().orEmpty()
                val className = ShadowNode.shortClassName(node.className)

                val clickable = node.isClickable
                val scrollable = node.isScrollable
                val editable = node.isEditable
                val focused = node.isFocused
                @Suppress("DEPRECATION")
                val checked = node.isChecked
                val enabled = node.isEnabled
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
                val (text, contentDesc) = redactNodeText(
                    rawText = rawText,
                    rawContentDesc = rawContentDesc,
                    resourceId = resourceId,
                    isPassword = isPassword,
                    editable = editable,
                    isShowingHint = isShowingHint
                )

                val structuralHash = computeStructuralHash(
                    parentHash = entry.structuralParentHash,
                    childIndex = entry.childIndex,
                    className = className,
                    resourceId = resourceId
                )
                val nodeId = resolveUniqueNodeId(
                    node = node,
                    windowId = entry.windowId,
                    structuralHash = structuralHash
                )

                val isMeaningful = clickable || scrollable || editable || focused ||
                    text.isNotEmpty() || contentDesc.isNotEmpty() || resourceId.isNotEmpty()

                val emittedParentId: Long?
                if (!config.meaningfulOnly || isMeaningful) {
                    val emitted = ShadowNode(
                        nodeId = nodeId,
                        parentId = entry.parentEmittedId,
                        windowId = entry.windowId,
                        index = nodes.size,
                        childIndex = entry.childIndex,
                        depth = entry.depth,
                        packageName = packageName,
                        className = className,
                        resourceId = resourceId,
                        text = text,
                        contentDesc = contentDesc,
                        left = rectScratch.left,
                        top = rectScratch.top,
                        right = rectScratch.right,
                        bottom = rectScratch.bottom,
                        clickable = clickable,
                        scrollable = scrollable,
                        editable = editable,
                        focused = focused,
                        checked = checked,
                        enabled = enabled,
                        visible = visible
                    )
                    nodes.add(emitted)
                    nodesById[nodeId] = emitted
                    emittedParentId = nodeId
                } else {
                    emittedParentId = entry.parentEmittedId
                }

                if (entry.depth < config.maxDepth) {
                    val childCount = node.childCount
                    // Push children in reverse order so child 0 is popped first (standard DFS order)
                    for (cIdx in childCount - 1 downTo 0) {
                        val child = fetchWithPrefetchFallback(
                            mode = prefetchMode,
                            onModeChange = { nextMode, reason ->
                                prefetchMode = nextMode
                                prefetchFallbackCount++
                                if (config.verbose) {
                                    System.err.println(
                                        "[ShadowGraph] Binder child prefetch downgrade -> $nextMode at depth=${entry.depth} ($reason)"
                                    )
                                }
                            },
                            dfsPrefetched = { node.getChild(cIdx, PREFETCH_STRATEGY_DFS) },
                            noPrefetch = { node.getChild(cIdx, PREFETCH_STRATEGY_NONE) },
                            legacy = { node.getChild(cIdx) }
                        )
                        if (child != null) {
                            stackScratch.add(
                                StackEntry(
                                    node = child,
                                    parentEmittedId = emittedParentId,
                                    structuralParentHash = structuralHash,
                                    childIndex = cIdx,
                                    depth = entry.depth + 1,
                                    windowId = entry.windowId
                                )
                            )
                        }
                    }
                }
            } finally {
                safeRecycleNode(node)
            }
        }
    }

    private fun resolveUniqueNodeId(
        node: AccessibilityNodeInfo,
        windowId: Int,
        structuralHash: Long
    ): Long {
        var candidate = structuralHash
        val method = getSourceNodeIdMethod
        if (method != null) {
            val rawSourceId = try {
                (method.invoke(node) as? Long) ?: -1L
            } catch (_: Throwable) {
                -1L
            }
            if (rawSourceId != -1L && rawSourceId != Long.MAX_VALUE) {
                candidate = mix64((windowId.toLong() shl 32) xor rawSourceId)
            }
        }

        // Guard against hash collisions or virtual views sharing sourceNodeId
        while (!seenIdsScratch.add(candidate)) {
            candidate = mix64(candidate xor structuralHash xor 0x9E3779B97F4A7C15UL.toLong())
        }
        return candidate
    }

    private fun computeStructuralHash(
        parentHash: Long,
        childIndex: Int,
        className: String,
        resourceId: String
    ): Long {
        var h = parentHash * FNV_PRIME
        h = (h xor childIndex.toLong()) * FNV_PRIME
        for (i in 0 until className.length) {
            h = (h xor className[i].code.toLong()) * FNV_PRIME
        }
        if (resourceId.isNotEmpty()) {
            h = (h xor 0xFFL) * FNV_PRIME
            for (i in 0 until resourceId.length) {
                h = (h xor resourceId[i].code.toLong()) * FNV_PRIME
            }
        }
        return mix64(h)
    }

    @Suppress("DEPRECATION")
    private fun safeRecycleNode(node: AccessibilityNodeInfo) {
        if (Build.VERSION.SDK_INT < 34) {
            try {
                node.recycle()
            } catch (_: Throwable) {
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun safeRecycleWindow(window: AccessibilityWindowInfo) {
        if (Build.VERSION.SDK_INT < 34) {
            try {
                window.recycle()
            } catch (_: Throwable) {
            }
        }
    }

    internal enum class PrefetchMode {
        /** API 33+: `getRoot(FLAG_PREFETCH_DESCENDANTS_DEPTH_FIRST)` / `getChild(idx, ...)`. */
        DFS_PREFETCH,
        /** API 33+ after `TransactionTooLargeException`: `getRoot(0)` / `getChild(idx, 0)` (zero descendant prefetch). */
        NO_PREFETCH,
        /** API < 33 or missing overload: `window.root` / `node.getChild(idx)`. */
        LEGACY
    }

    companion object {
        private const val SYSTEM_UI_PACKAGE = "com.android.systemui"
        private const val MAX_NODES_SAFETY_CAP = 4096
        private const val FNV_PRIME = 1099511628211L

        /** Android 13 (API 33) minimum SDK for `getRoot(int)` / `getChild(int, int)` prefetching. */
        internal const val MIN_PREFETCH_SDK_INT = 33

        /**
         * Matches `AccessibilityNodeInfo.FLAG_PREFETCH_DESCENDANTS_DEPTH_FIRST` (0x08),
         * aligned with our iterative DFS traversal in [traverseWindowRoot].
         */
        internal const val PREFETCH_STRATEGY_DFS =
            AccessibilityNodeInfo.FLAG_PREFETCH_DESCENDANTS_DEPTH_FIRST

        /**
         * Disables Binder descendant prefetching (`0`) on API 33+ so `TransactionTooLargeException`
         * recovery actually fetches a single node instead of re-triggering AOSP's default
         * `FLAG_PREFETCH_DESCENDANTS_HYBRID` inside the 0-arg `getRoot()` / 1-arg `getChild(idx)`.
         */
        internal const val PREFETCH_STRATEGY_NONE = 0

        internal fun shouldUseBinderPrefetch(sdkInt: Int): Boolean = sdkInt >= MIN_PREFETCH_SDK_INT

        internal fun initialPrefetchMode(sdkInt: Int): PrefetchMode =
            if (shouldUseBinderPrefetch(sdkInt)) PrefetchMode.DFS_PREFETCH else PrefetchMode.LEGACY

        internal fun isTransactionTooLarge(t: Throwable): Boolean {
            var cur: Throwable? = t
            var depth = 0
            while (cur != null && depth < 12) {
                val name = cur.javaClass.name
                if (name == "android.os.TransactionTooLargeException" ||
                    cur.javaClass.simpleName == "TransactionTooLargeException"
                ) {
                    return true
                }
                cur = cur.cause
                depth++
            }
            return false
        }

        internal inline fun <T> fetchWithPrefetchFallback(
            mode: PrefetchMode,
            onModeChange: (PrefetchMode, String) -> Unit,
            dfsPrefetched: () -> T?,
            noPrefetch: () -> T?,
            legacy: () -> T?
        ): T? {
            return when (mode) {
                PrefetchMode.LEGACY -> try {
                    legacy()
                } catch (_: Throwable) {
                    null
                }
                PrefetchMode.NO_PREFETCH -> try {
                    noPrefetch()
                } catch (t: Throwable) {
                    if (t is NoSuchMethodError || t is UnsupportedOperationException) {
                        onModeChange(PrefetchMode.LEGACY, t.javaClass.simpleName)
                        try {
                            legacy()
                        } catch (_: Throwable) {
                            null
                        }
                    } else {
                        null
                    }
                }
                PrefetchMode.DFS_PREFETCH -> try {
                    dfsPrefetched()
                } catch (t: Throwable) {
                    when {
                        isTransactionTooLarge(t) -> {
                            onModeChange(PrefetchMode.NO_PREFETCH, t.javaClass.simpleName)
                            try {
                                noPrefetch()
                            } catch (t2: Throwable) {
                                if (t2 is NoSuchMethodError || t2 is UnsupportedOperationException) {
                                    onModeChange(PrefetchMode.LEGACY, t2.javaClass.simpleName)
                                    try {
                                        legacy()
                                    } catch (_: Throwable) {
                                        null
                                    }
                                } else {
                                    null
                                }
                            }
                        }
                        t is NoSuchMethodError || t is UnsupportedOperationException -> {
                            onModeChange(PrefetchMode.LEGACY, t.javaClass.simpleName)
                            try {
                                legacy()
                            } catch (_: Throwable) {
                                null
                            }
                        }
                        else -> null
                    }
                }
            }
        }

        private val SENSITIVE_RESOURCE_ID_MARKERS = arrayOf(
            "password",
            "passwd",
            "passcode",
            "pin_input",
            "pininput",
            "cvv",
            "cvc",
            "security_code",
            "securitycode"
        )

        internal fun shortResourceId(resourceId: String): String {
            val idMarkerIdx = resourceId.indexOf(":id/")
            if (idMarkerIdx >= 0 && idMarkerIdx + 4 < resourceId.length) {
                return resourceId.substring(idMarkerIdx + 4)
            }
            val slashIdx = resourceId.lastIndexOf('/')
            if (slashIdx >= 0 && slashIdx + 1 < resourceId.length) {
                return resourceId.substring(slashIdx + 1)
            }
            return resourceId
        }

        fun hasSensitiveResourceId(resourceId: String): Boolean {
            if (resourceId.isEmpty()) return false
            val shortId = shortResourceId(resourceId).lowercase()
            for (marker in SENSITIVE_RESOURCE_ID_MARKERS) {
                if (shortId.contains(marker)) {
                    return true
                }
            }
            return false
        }

        /**
         * Privacy-by-design on-device redaction applied before packing [ShadowNode] or emitting over TCP.
         * Masks entered credentials/CVV/PIN values to `"***"` while preserving placeholder/hint text.
         */
        fun redactNodeText(
            rawText: String,
            rawContentDesc: String,
            resourceId: String,
            isPassword: Boolean,
            editable: Boolean,
            isShowingHint: Boolean
        ): Pair<String, String> {
            val shouldRedact = !isShowingHint &&
                rawText.isNotEmpty() &&
                (isPassword || (editable && hasSensitiveResourceId(resourceId)))

            if (!shouldRedact) {
                return rawText to rawContentDesc
            }

            val redactedDesc = if (rawContentDesc == rawText) "***" else rawContentDesc
            return "***" to redactedDesc
        }

        private fun mix64(zIn: Long): Long {
            var z = zIn
            z = (z xor (z ushr 30)) * -4658895280553007687L
            z = (z xor (z ushr 27)) * -7723592293110705685L
            return z xor (z ushr 31)
        }
    }
}
