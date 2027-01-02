package com.shadowgraph.daemon

import com.shadowgraph.daemon.vision.BufferedFrame
import com.shadowgraph.daemon.vision.FrameRingBuffer
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class FrameRingBufferTest {

    private fun frame(seq: Long, atMs: Long, payload: ByteArray = byteArrayOf(1, 2, 3, 4)): BufferedFrame =
        BufferedFrame(
            seq = seq,
            capturedAtMs = atMs,
            width = 540,
            height = 960,
            quality = 50,
            jpegBytes = payload
        )

    @Test
    fun wraparoundKeepsMostRecentFramesAndHonorsFreshnessTtl() {
        val ring = FrameRingBuffer(capacity = 2)
        assertTrue(ring.push(frame(1, 100L), isSecureScreenActive = false))
        assertTrue(ring.push(frame(2, 120L), isSecureScreenActive = false))
        assertTrue(ring.push(frame(3, 150L), isSecureScreenActive = false))

        assertEquals(2, ring.size())
        val fresh = ring.latestFresh(nowMs = 200L, maxAgeMs = 100L, isSecureScreenActive = false)
        assertNotNull(fresh)
        assertEquals(3L, fresh.seq)

        val stale = ring.latestFresh(nowMs = 500L, maxAgeMs = 100L, isSecureScreenActive = false)
        assertNull(stale)
    }

    @Test
    fun flagSecurePurgesAndZerosPreviouslyBufferedBytes() {
        val ring = FrameRingBuffer(capacity = 2)
        val secretBytes = byteArrayOf(9, 8, 7, 6)
        assertTrue(ring.push(frame(1, 100L, secretBytes), isSecureScreenActive = false))
        assertEquals(1, ring.size())

        val blocked = ring.latestFresh(nowMs = 110L, maxAgeMs = 250L, isSecureScreenActive = true)
        assertNull(blocked)
        assertEquals(0, ring.size())
        assertContentEquals(byteArrayOf(0, 0, 0, 0), secretBytes)

        val newSecret = byteArrayOf(5, 5, 5)
        assertFalse(ring.push(frame(2, 120L, newSecret), isSecureScreenActive = true))
        assertEquals(0, ring.size())
        assertContentEquals(byteArrayOf(0, 0, 0), newSecret)
    }
}
