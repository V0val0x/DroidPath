package com.shadowgraph.daemon.relay

import java.io.ByteArrayInputStream
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class WebSocketFrameCodecTest {
    @Test
    fun `client frames are masked and round-trip through a server frame reader`() {
        val payload = "hello relay".toByteArray(Charsets.UTF_8)
        val mask = byteArrayOf(1, 2, 3, 4)
        val clientFrame = WebSocketFrameCodec.encodeClientFrame(RelayWebSocket.OPCODE_TEXT, payload, mask)
        assertEquals(0x80 or RelayWebSocket.OPCODE_TEXT, clientFrame[0].toInt() and 0xFF)
        assertTrue((clientFrame[1].toInt() and 0x80) != 0, "client payloads must be masked")
        // Decode what the client would receive back: a server frame with the same payload.
        val serverFrame = serverFrame(RelayWebSocket.OPCODE_TEXT, payload)
        val decoded = WebSocketFrameCodec.readServerFrame(ByteArrayInputStream(serverFrame))
        assertEquals(RelayWebSocket.OPCODE_TEXT, decoded.opcode)
        assertContentEquals(payload, decoded.payload)
        assertTrue(decoded.fin)
    }

    @Test
    fun `extended lengths are encoded`() {
        val payload = ByteArray(300) { it.toByte() }
        val masked = WebSocketFrameCodec.encodeClientFrame(RelayWebSocket.OPCODE_BINARY, payload, byteArrayOf(9, 9, 9, 9))
        assertEquals(126, (masked[1].toInt() and 0x7F))
        // Skip the 4 mask bytes after the 2 extended-length bytes to verify payload length.
        val extended = ((masked[2].toInt() and 0xFF) shl 8) or (masked[3].toInt() and 0xFF)
        assertEquals(300, extended)

        val server = serverFrame(RelayWebSocket.OPCODE_BINARY, payload)
        val decoded = WebSocketFrameCodec.readServerFrame(ByteArrayInputStream(server))
        assertContentEquals(payload, decoded.payload)
    }

    @Test
    fun `64-bit length server frames are read`() {
        val payload = ByteArray(1000) { 7 }
        val server = serverFrame(RelayWebSocket.OPCODE_BINARY, payload, longLength = true)
        val decoded = WebSocketFrameCodec.readServerFrame(ByteArrayInputStream(server))
        assertContentEquals(payload, decoded.payload)
    }

    @Test
    fun `masked server frames are unmasked`() {
        val payload = "masked".toByteArray(Charsets.UTF_8)
        val mask = byteArrayOf(4, 3, 2, 1)
        val body = ByteArray(payload.size) { index ->
            (payload[index].toInt() xor mask[index % 4].toInt()).toByte()
        }
        val length = payload.size
        val frame = byteArrayOf(0x81.toByte(), (0x80 or length).toByte()) + mask + body
        val decoded = WebSocketFrameCodec.readServerFrame(ByteArrayInputStream(frame))
        assertContentEquals(payload, decoded.payload)
    }

    @Test
    fun `truncated frames fail`() {
        assertFailsWith<Exception> {
            WebSocketFrameCodec.readServerFrame(ByteArrayInputStream(byteArrayOf(0x81.toByte(), 5, 'h'.code.toByte())))
        }
    }
}

class RelayEndpointTest {
    @Test
    fun `parses ws and wss URLs`() {
        val plain = RelayEndpoint.parse("ws://relay.example.com:8787/custom")
        assertEquals("relay.example.com", plain.host)
        assertEquals(8787, plain.port)
        assertEquals(false, plain.tls)
        assertEquals("/custom", plain.path)

        val tls = RelayEndpoint.parse("wss://relay.example.com")
        assertEquals(443, tls.port)
        assertEquals(true, tls.tls)
        assertEquals("/", tls.path)

        val loopback = RelayEndpoint.parse("ws://127.0.0.1:8787/relay")
        assertEquals(8787, loopback.port)
        assertEquals("/relay", loopback.path)
    }

    @Test
    fun `rejects non websocket schemes`() {
        assertFailsWith<IllegalArgumentException> { RelayEndpoint.parse("http://relay.example.com") }
        assertFailsWith<IllegalArgumentException> { RelayEndpoint.parse("https://relay.example.com") }
        assertFailsWith<IllegalArgumentException> { RelayEndpoint.parse("not a url") }
    }

    @Test
    fun `appends relay path and encodes query values`() {
        val endpoint = RelayEndpoint.parse("ws://127.0.0.1:8787")
        val query = endpoint.pathWithQuery("pixel 8", "a+b")
        assertEquals("/relay?role=device&device_id=pixel%208&token=a%2Bb", query)
    }
}

/** Build an unmasked server frame for testing. */
private fun serverFrame(opcode: Int, payload: ByteArray, longLength: Boolean = false): ByteArray {
    val header = when {
        longLength -> {
            val length = payload.size.toLong()
            byteArrayOf((0x80 or opcode).toByte(), 127.toByte()) +
                (0 until 8).map { shift -> ((length ushr ((7 - shift) * 8)) and 0xFF).toByte() }.toByteArray()
        }
        payload.size < 126 -> byteArrayOf((0x80 or opcode).toByte(), payload.size.toByte())
        payload.size <= 0xFFFF -> byteArrayOf(
            (0x80 or opcode).toByte(),
            126.toByte(),
            ((payload.size ushr 8) and 0xFF).toByte(),
            (payload.size and 0xFF).toByte()
        )
        else -> throw IllegalArgumentException("too large")
    }
    return header + payload
}
