package com.shadowgraph.daemon

import com.shadowgraph.daemon.graph.ShadowTreeCollector
import com.shadowgraph.daemon.graph.ShadowTreeCollector.PrefetchMode
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class ShadowTreeCollectorPrefetchTest {
    private class TransactionTooLargeException(message: String) : RuntimeException(message)

    @Test
    fun `enables binder prefetch only on API 33 and above`() {
        assertFalse(ShadowTreeCollector.shouldUseBinderPrefetch(29))
        assertFalse(ShadowTreeCollector.shouldUseBinderPrefetch(32))
        assertTrue(ShadowTreeCollector.shouldUseBinderPrefetch(33))
        assertTrue(ShadowTreeCollector.shouldUseBinderPrefetch(35))
        assertEquals(PrefetchMode.LEGACY, ShadowTreeCollector.initialPrefetchMode(32))
        assertEquals(PrefetchMode.DFS_PREFETCH, ShadowTreeCollector.initialPrefetchMode(33))
        assertEquals(8, ShadowTreeCollector.PREFETCH_STRATEGY_DFS)
        assertEquals(0, ShadowTreeCollector.PREFETCH_STRATEGY_NONE)
    }

    @Test
    fun `detects TransactionTooLargeException directly and through cause chains`() {
        val direct = TransactionTooLargeException("data parcel size 1200000 bytes")
        assertTrue(ShadowTreeCollector.isTransactionTooLarge(direct))

        val wrapped = IllegalStateException("binder failure", RuntimeException("ipc", direct))
        assertTrue(ShadowTreeCollector.isTransactionTooLarge(wrapped))

        assertFalse(ShadowTreeCollector.isTransactionTooLarge(IllegalArgumentException("other")))
    }

    @Test
    fun `uses prefetched path when enabled and succeeds without fallback`() {
        var prefetchedCalled = 0
        var noPrefetchCalled = 0
        var legacyCalled = 0
        val modeChanges = mutableListOf<Pair<PrefetchMode, String>>()

        val result = ShadowTreeCollector.fetchWithPrefetchFallback(
            mode = PrefetchMode.DFS_PREFETCH,
            onModeChange = { m, r -> modeChanges.add(m to r) },
            dfsPrefetched = {
                prefetchedCalled++
                "prefetched-node"
            },
            noPrefetch = {
                noPrefetchCalled++
                "no-prefetch-node"
            },
            legacy = {
                legacyCalled++
                "legacy-node"
            }
        )

        assertEquals("prefetched-node", result)
        assertEquals(1, prefetchedCalled)
        assertEquals(0, noPrefetchCalled)
        assertEquals(0, legacyCalled)
        assertTrue(modeChanges.isEmpty())
    }

    @Test
    fun `downgrades TransactionTooLargeException to NO_PREFETCH instead of legacy hybrid prefetch`() {
        var nextMode: PrefetchMode? = null
        var fallbackReason: String? = null
        var legacyCalled = 0

        val recovered = ShadowTreeCollector.fetchWithPrefetchFallback(
            mode = PrefetchMode.DFS_PREFETCH,
            onModeChange = { m, r ->
                nextMode = m
                fallbackReason = r
            },
            dfsPrefetched = { throw RuntimeException("binder", TransactionTooLargeException("too large")) },
            noPrefetch = { "single-node-no-prefetch" },
            legacy = {
                legacyCalled++
                "legacy-hybrid-prefetch"
            }
        )
        assertEquals("single-node-no-prefetch", recovered)
        assertEquals(PrefetchMode.NO_PREFETCH, nextMode)
        assertEquals("RuntimeException", fallbackReason)
        assertEquals(0, legacyCalled)
    }

    @Test
    fun `downgrades NoSuchMethodError directly to LEGACY`() {
        var nextMode: PrefetchMode? = null
        var methodFallbackReason: String? = null

        val recovered = ShadowTreeCollector.fetchWithPrefetchFallback(
            mode = PrefetchMode.DFS_PREFETCH,
            onModeChange = { m, r ->
                nextMode = m
                methodFallbackReason = r
            },
            dfsPrefetched = { throw NoSuchMethodError("getChild(II)") },
            noPrefetch = { error("should not call noPrefetch on NoSuchMethodError") },
            legacy = { "legacy-node" }
        )
        assertEquals("legacy-node", recovered)
        assertEquals(PrefetchMode.LEGACY, nextMode)
        assertEquals("NoSuchMethodError", methodFallbackReason)
    }

    @Test
    fun `skips prefetched path in LEGACY mode and swallows unexpected errors safely`() {
        var prefetchedCalled = 0
        val res = ShadowTreeCollector.fetchWithPrefetchFallback(
            mode = PrefetchMode.LEGACY,
            onModeChange = { _, _ -> error("should not invoke onModeChange in LEGACY mode") },
            dfsPrefetched = {
                prefetchedCalled++
                "never"
            },
            noPrefetch = { "never" },
            legacy = { "direct-legacy" }
        )
        assertEquals("direct-legacy", res)
        assertEquals(0, prefetchedCalled)

        val nullOnFailure = ShadowTreeCollector.fetchWithPrefetchFallback<String>(
            mode = PrefetchMode.DFS_PREFETCH,
            onModeChange = { _, _ -> error("should not trigger prefetch fallback on unrelated SecurityException") },
            dfsPrefetched = { throw SecurityException("detached") },
            noPrefetch = { "should-not-run" },
            legacy = { "should-not-run" }
        )
        assertNull(nullOnFailure)
    }
}
