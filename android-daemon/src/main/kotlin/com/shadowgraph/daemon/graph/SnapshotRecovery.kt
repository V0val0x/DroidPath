package com.shadowgraph.daemon.graph

/**
 * Decides how to react when a collection returns an empty tree.
 *
 * After a window transition (HOME, app switch) UiAutomation can briefly return
 * a null root. Broadcasting that empty tree would erase the last good snapshot,
 * and some windows (the launcher) emit no further events to repopulate it.
 * Empty collections are therefore retried a few times. A null root is also
 * how secure windows look, so the secure flag alone cannot decide: only an
 * empty tree that survives the retries is treated as secure/empty.
 */
object SnapshotRecovery {

    const val MAX_RETRIES = 3
    const val RETRY_DELAY_MS = 200L

    fun shouldRetryEmpty(
        nextNodeCount: Int,
        secureScreenActive: Boolean,
        previousNodeCount: Int,
        attempts: Int,
    ): Boolean = nextNodeCount == 0 &&
        attempts < MAX_RETRIES

    fun shouldKeepPrevious(
        nextNodeCount: Int,
        secureScreenActive: Boolean,
        previousNodeCount: Int,
    ): Boolean = nextNodeCount == 0 && !secureScreenActive && previousNodeCount > 0
}
