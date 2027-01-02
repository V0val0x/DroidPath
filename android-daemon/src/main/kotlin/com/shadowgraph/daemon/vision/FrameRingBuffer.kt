package com.shadowgraph.daemon.vision

import java.util.Arrays

/**
 * Immutable metadata + JPEG payload held inside [FrameRingBuffer].
 */
class BufferedFrame(
    val seq: Long,
    val capturedAtMs: Long,
    val width: Int,
    val height: Int,
    val quality: Int,
    val jpegBytes: ByteArray,
    val requestedMaxWidth: Int = width
) {
    internal fun zero() {
        Arrays.fill(jpegBytes, 0.toByte())
    }
}

/**
 * Optional hook for a hardware-backed `MediaCodec` + virtual `Surface`
 * encoder feeding compressed keyframes straight into [FrameRingBuffer].
 */
interface SurfaceFrameProducer {
    val isActive: Boolean
    fun start()
    fun stop()
}

/**
 * Thread-safe fixed-capacity ring buffer keeping the most recent compressed
 * JPEG frames so hybrid-vision fallback can serve frames without waiting for
 * a blocking `takeScreenshot()` call.
 *
 * Privacy invariant: whenever `isSecureScreenActive` is true, [purge] zeros
 * and drops every buffered frame immediately before returning.
 */
class FrameRingBuffer(capacity: Int = DEFAULT_CAPACITY) {
    private val slots = arrayOfNulls<BufferedFrame>(capacity.coerceAtLeast(1))
    private var writeCursor = 0
    private var storedCount = 0

    @Synchronized
    fun size(): Int = storedCount

    @Synchronized
    fun push(frame: BufferedFrame, isSecureScreenActive: Boolean): Boolean {
        if (isSecureScreenActive) {
            frame.zero()
            purge()
            return false
        }
        slots[writeCursor]?.zero()
        slots[writeCursor] = frame
        writeCursor = (writeCursor + 1) % slots.size
        if (storedCount < slots.size) {
            storedCount++
        }
        return true
    }

    @Synchronized
    fun latestFresh(nowMs: Long, maxAgeMs: Long, isSecureScreenActive: Boolean): BufferedFrame? {
        if (isSecureScreenActive) {
            purge()
            return null
        }
        if (storedCount == 0 || maxAgeMs < 0L) return null
        val newestIdx = if (writeCursor == 0) slots.size - 1 else writeCursor - 1
        val newest = slots[newestIdx] ?: return null
        val ageMs = nowMs - newest.capturedAtMs
        return if (ageMs in 0L..maxAgeMs) newest else null
    }

    @Synchronized
    fun purge() {
        for (i in slots.indices) {
            slots[i]?.zero()
            slots[i] = null
        }
        writeCursor = 0
        storedCount = 0
    }

    companion object {
        const val DEFAULT_CAPACITY = 4
        const val DEFAULT_MAX_AGE_MS = 250L
    }
}
