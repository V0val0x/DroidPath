package com.shadowgraph.daemon.accessibility

import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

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
