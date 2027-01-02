package com.shadowgraph.daemon

import com.shadowgraph.daemon.graph.NodeFinder
import com.shadowgraph.daemon.graph.ShadowNode
import com.shadowgraph.daemon.transport.ByteArrayBuffer
import com.shadowgraph.daemon.transport.CommandParser
import com.shadowgraph.daemon.transport.InboundCommand
import com.shadowgraph.daemon.transport.NdjsonWireEncoder
import com.shadowgraph.daemon.transport.WireFindNodeResult
import com.shadowgraph.daemon.vision.BufferedFrame
import com.shadowgraph.daemon.vision.FrameRingBuffer
import com.shadowgraph.daemon.vision.VisionCapturer
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNotNull
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test

class FindNodeTest {
    @Test
    fun parsesValidFindNodeCommands() {
        val byText = CommandParser.parseLine("""{"cmd":"find_node","id":7,"text":"Wi-Fi"}""")
        assertEquals(InboundCommand.FindNode(id = 7L, text = "Wi-Fi", viewId = null, maxResults = 20), byText)

        val byViewId = CommandParser.parseLine("""{"cmd":"find_node","id":8,"view_id":"com.android.settings:id/switch_widget","max_results":5}""")
        assertEquals(
            InboundCommand.FindNode(
                id = 8L,
                text = null,
                viewId = "com.android.settings:id/switch_widget",
                maxResults = 5
            ),
            byViewId
        )

        val combined = CommandParser.parseLine("""{"cmd":"find_node","id":9,"text":"On","view_id":"android:id/title","max_results":100}""")
        assertEquals(
            InboundCommand.FindNode(id = 9L, text = "On", viewId = "android:id/title", maxResults = 100),
            combined
        )
    }

    @Test
    fun rejectsInvalidFindNodeCommands() {
        val missing = CommandParser.parseLine("""{"cmd":"find_node","id":1}""") as InboundCommand.Unknown
        assertEquals("missing_text_or_view_id", missing.reason)
        assertEquals(1L, missing.id)
        assertEquals("find_node", missing.cmd)

        val blank = CommandParser.parseLine("""{"cmd":"find_node","id":2,"text":"   "}""") as InboundCommand.Unknown
        assertEquals("missing_text_or_view_id", blank.reason)

        val badLimit = CommandParser.parseLine("""{"cmd":"find_node","id":3,"text":"OK","max_results":0}""") as InboundCommand.Unknown
        assertEquals("max_results_out_of_range", badLimit.reason)

        val tooHigh = CommandParser.parseLine("""{"cmd":"find_node","id":4,"text":"OK","max_results":101}""") as InboundCommand.Unknown
        assertEquals("max_results_out_of_range", tooHigh.reason)

        val overlong = "a".repeat(NodeFinder.MAX_QUERY_LENGTH + 1)
        val tooLong = CommandParser.parseLine("""{"cmd":"find_node","id":5,"text":"$overlong"}""") as InboundCommand.Unknown
        assertEquals("text_too_long", tooLong.reason)
    }

    @Test
    fun encodesFindNodeResultOkAndError() {
        val encoder = NdjsonWireEncoder()
        val buf = ByteArrayBuffer(1024)
        val node = ShadowNode(
            nodeId = 42L,
            parentId = null,
            windowId = 1,
            index = 0,
            childIndex = 0,
            depth = 0,
            packageName = "com.android.settings",
            className = "TextView",
            resourceId = "android:id/title",
            text = "Wi-Fi",
            contentDesc = "",
            clickable = true,
            scrollable = false,
            editable = false,
            focused = false,
            checked = false,
            enabled = true,
            visible = true,
            left = 10,
            top = 20,
            right = 210,
            bottom = 120
        )

        encoder.encodeFindNodeResult(
            WireFindNodeResult(
                id = 7L,
                ok = true,
                nodes = listOf(node),
                elapsedMs = 3L,
                timestampMs = 123456L
            ),
            buf
        )
        val okJson = String(buf.toByteArray(), Charsets.UTF_8)
        assertTrue(okJson.startsWith("""{"type":"find_node_result","id":7,"ok":true,"nodes":[{"""), okJson)
        assertTrue(okJson.contains(""""text":"Wi-Fi""""), okJson)
        assertTrue(okJson.contains(""""center_x":110,"center_y":70"""), okJson)
        assertTrue(okJson.endsWith(""""elapsed_ms":3,"ts_ms":123456}""" + "\n"), okJson)

        encoder.encodeFindNodeResult(
            WireFindNodeResult(
                id = 8L,
                ok = false,
                error = "secure_screen_active",
                elapsedMs = 0L,
                timestampMs = 123457L
            ),
            buf
        )
        val errJson = String(buf.toByteArray(), Charsets.UTF_8)
        assertTrue(errJson.contains(""""ok":false,"nodes":[],"error":"secure_screen_active""""), errJson)
    }

    @Test
    fun nodeFinderEnforcesSecureScreenAndQueryGuards() {
        val secure = NodeFinder.checkPreconditions(isSecureScreenActive = true, text = "PIN")
        assertNotNull(secure)
        assertFalse(secure!!.ok)
        assertEquals("secure_screen_active", secure.error)

        val empty = NodeFinder.checkPreconditions(isSecureScreenActive = false, text = "   ", viewId = null)
        assertNotNull(empty)
        assertFalse(empty!!.ok)
        assertEquals("missing_text_or_view_id", empty.error)

        assertNull(NodeFinder.checkPreconditions(isSecureScreenActive = false, text = "Wi-Fi"))
        assertNull(NodeFinder.checkPreconditions(isSecureScreenActive = false, viewId = "android:id/title"))

        assertEquals(1, NodeFinder.clampMaxResults(0))
        assertEquals(100, NodeFinder.clampMaxResults(500))
    }

    @Test
    fun ringBufferAndSecurityGuardPurgeOnFlagSecure() {
        val ring = FrameRingBuffer(capacity = 2)
        val payload = byteArrayOf(0x11, 0x22, 0x33, 0x44)
        assertTrue(
            ring.push(
                BufferedFrame(
                    seq = 1L,
                    capturedAtMs = 1_000L,
                    width = 320,
                    height = 640,
                    quality = 50,
                    jpegBytes = payload
                ),
                isSecureScreenActive = false
            )
        )
        assertEquals(1, ring.size())

        assertNull(ring.latestFresh(nowMs = 1_050L, maxAgeMs = 250L, isSecureScreenActive = true))
        assertEquals(0, ring.size())
        assertTrue(payload.all { it == 0.toByte() })

        val blocked = VisionCapturer.checkSecurityGuard(isSecureScreenActive = true)
        assertNotNull(blocked)
        assertFalse(blocked!!.ok)
        assertEquals("FLAG_SECURE", blocked.blockedReason)
    }

    @Test
    fun nodeFinderBlocksPasswordTextOracleAndEnforcesCombinedFilter() {
        val passwordField = ShadowNode(
            nodeId = 10L,
            parentId = null,
            windowId = 1,
            index = 0,
            childIndex = 0,
            depth = 0,
            packageName = "com.example.bank",
            className = "EditText",
            resourceId = "com.example.bank:id/password_input",
            text = "***",
            contentDesc = "Password field",
            clickable = true,
            scrollable = false,
            editable = true,
            focused = true,
            checked = false,
            enabled = true,
            visible = true,
            left = 0,
            top = 0,
            right = 400,
            bottom = 100
        )

        // Searching for characters of a secret password must NOT match the password node
        assertFalse(
            NodeFinder.matchesPostRedactionFilter(
                shadow = passwordField,
                isPassword = true,
                queryText = "secret",
                queryViewId = null
            )
        )
        // Non-secret contentDesc match is still permitted
        assertTrue(
            NodeFinder.matchesPostRedactionFilter(
                shadow = passwordField,
                isPassword = true,
                queryText = "Password",
                queryViewId = null
            )
        )
        // Pure viewId lookup (no text oracle) is permitted
        assertTrue(
            NodeFinder.matchesPostRedactionFilter(
                shadow = passwordField,
                isPassword = true,
                queryText = null,
                queryViewId = "com.example.bank:id/password_input"
            )
        )
    }

    @Test
    fun visionCapturerChecksCachedFrameParameters() {
        val cached = BufferedFrame(
            seq = 1L,
            capturedAtMs = 1_000L,
            width = 320,
            height = 640,
            quality = 30,
            jpegBytes = byteArrayOf(1, 2, 3),
            requestedMaxWidth = 320
        )
        assertTrue(VisionCapturer.matchesRequestedParameters(cached, maxWidth = 320, quality = 30))
        assertFalse(VisionCapturer.matchesRequestedParameters(cached, maxWidth = 1080, quality = 30))
        assertFalse(VisionCapturer.matchesRequestedParameters(cached, maxWidth = 320, quality = 85))
    }
}
