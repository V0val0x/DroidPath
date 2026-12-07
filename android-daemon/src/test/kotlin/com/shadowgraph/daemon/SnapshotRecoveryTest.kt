package com.shadowgraph.daemon

import com.shadowgraph.daemon.graph.SnapshotRecovery
import kotlin.test.Test
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class SnapshotRecoveryTest {

    @Test
    fun `retries an empty non-secure snapshot while a good one exists`() {
        assertTrue(SnapshotRecovery.shouldRetryEmpty(0, false, 30, 0))
        assertTrue(SnapshotRecovery.shouldRetryEmpty(0, false, 30, SnapshotRecovery.MAX_RETRIES - 1))
        assertFalse(SnapshotRecovery.shouldRetryEmpty(0, false, 30, SnapshotRecovery.MAX_RETRIES))
    }

    @Test
    fun `retries an empty snapshot even when the transition looks secure`() {
        // A null root during a window transition is flagged secure; retry
        // first and only trust the flag if the tree stays empty.
        assertTrue(SnapshotRecovery.shouldRetryEmpty(0, true, 30, 0))
        assertFalse(SnapshotRecovery.shouldRetryEmpty(5, false, 30, 0))
        assertTrue(SnapshotRecovery.shouldRetryEmpty(0, false, 0, 0))
    }

    @Test
    fun `keeps the previous tree only for empty non-secure collections`() {
        assertTrue(SnapshotRecovery.shouldKeepPrevious(0, false, 30))
        assertFalse(SnapshotRecovery.shouldKeepPrevious(0, true, 30))
        assertFalse(SnapshotRecovery.shouldKeepPrevious(3, false, 30))
        assertFalse(SnapshotRecovery.shouldKeepPrevious(0, false, 0))
    }
}
