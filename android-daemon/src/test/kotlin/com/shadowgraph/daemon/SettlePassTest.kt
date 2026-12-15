package com.shadowgraph.daemon

import com.shadowgraph.daemon.accessibility.SettlePass
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class SettlePassTest {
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
}
