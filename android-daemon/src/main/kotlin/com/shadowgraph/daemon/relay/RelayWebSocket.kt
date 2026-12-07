package com.shadowgraph.daemon.relay

import java.io.EOFException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URI
import java.security.MessageDigest
import java.util.Base64
import java.util.Random
import javax.net.ssl.SSLSocketFactory

/** Minimal RFC 6455 WebSocket client used by the daemon relay bridge. */
class RelayWebSocket private constructor(
    private val socket: Socket,
    private val input: InputStream,
    private val output: OutputStream
) : AutoCloseable {
    private val writeLock = Any()
    private val maskRandom = Random()

    @Synchronized
    fun sendBinary(payload: ByteArray) {
        writeFrame(OPCODE_BINARY, payload)
    }

    @Synchronized
    fun sendText(text: String) {
        writeFrame(OPCODE_TEXT, text.toByteArray(Charsets.UTF_8))
    }

    @Synchronized
    fun sendClose(code: Int = 1000, reason: String = "") {
        val reasonBytes = reason.toByteArray(Charsets.UTF_8)
        val payload = ByteArray(2 + reasonBytes.size)
        payload[0] = ((code ushr 8) and 0xFF).toByte()
        payload[1] = (code and 0xFF).toByte()
        reasonBytes.copyInto(payload, 2)
        runCatching { writeFrame(OPCODE_CLOSE, payload) }
    }

    /** Reads one complete data message. Control frames are handled internally. */
    fun readMessage(): RelayMessage {
        var messageOpcode = -1
        val buffer = java.io.ByteArrayOutputStream()
        while (true) {
            val frame = WebSocketFrameCodec.readServerFrame(input)
            when (frame.opcode) {
                OPCODE_PING -> sendPong(frame.payload)
                OPCODE_PONG -> Unit
                OPCODE_CLOSE -> throw EOFException("relay closed the websocket")
                OPCODE_CONTINUATION -> {
                    if (messageOpcode == -1) throw IllegalStateException("unexpected continuation frame")
                    buffer.write(frame.payload)
                    if (frame.fin) return RelayMessage(messageOpcode, buffer.toByteArray())
                }
                OPCODE_TEXT, OPCODE_BINARY -> {
                    messageOpcode = frame.opcode
                    buffer.reset()
                    buffer.write(frame.payload)
                    if (frame.fin) return RelayMessage(messageOpcode, buffer.toByteArray())
                }
                else -> throw IllegalStateException("unsupported websocket opcode ${frame.opcode}")
            }
        }
    }

    private fun sendPong(payload: ByteArray) {
        writeFrame(OPCODE_PONG, payload)
    }

    private fun writeFrame(opcode: Int, payload: ByteArray) {
        synchronized(writeLock) {
            val mask = ByteArray(4).also(maskRandom::nextBytes)
            output.write(WebSocketFrameCodec.encodeClientFrame(opcode, payload, mask))
            output.flush()
        }
    }

    override fun close() {
        runCatching { sendClose() }
        runCatching { socket.close() }
    }

    data class RelayMessage(val opcode: Int, val payload: ByteArray) {
        val isText: Boolean get() = opcode == OPCODE_TEXT
        val text: String get() = payload.toString(Charsets.UTF_8)
    }

    companion object {
        const val OPCODE_CONTINUATION = 0x0
        const val OPCODE_TEXT = 0x1
        const val OPCODE_BINARY = 0x2
        const val OPCODE_CLOSE = 0x8
        const val OPCODE_PING = 0x9
        const val OPCODE_PONG = 0xA
        private const val WEBSOCKET_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

        fun connect(url: String, deviceId: String, token: String): RelayWebSocket {
            val endpoint = RelayEndpoint.parse(url)
            val raw = if (endpoint.tls) {
                SSLSocketFactory.getDefault().createSocket()
            } else {
                Socket()
            }
            raw.tcpNoDelay = true
            raw.connect(InetSocketAddress(endpoint.host, endpoint.port), 10_000)
            raw.soTimeout = 0
            val input = raw.getInputStream()
            val output = raw.getOutputStream()
            val keyBytes = ByteArray(16).also { Random().nextBytes(it) }
            val key = Base64.getEncoder().encodeToString(keyBytes)
            val path = endpoint.pathWithQuery(deviceId, token)
            val hostHeader = if (endpoint.defaultPort) endpoint.host else "${endpoint.host}:${endpoint.port}"
            val request = buildString {
                append("GET ").append(path).append(" HTTP/1.1\r\n")
                append("Host: ").append(hostHeader).append("\r\n")
                append("Upgrade: websocket\r\n")
                append("Connection: Upgrade\r\n")
                append("Sec-WebSocket-Key: ").append(key).append("\r\n")
                append("Sec-WebSocket-Version: 13\r\n")
                append("User-Agent: droidpath-daemon/").append(com.shadowgraph.daemon.DaemonVersion.VERSION).append("\r\n")
                append("\r\n")
            }
            output.write(request.toByteArray(Charsets.US_ASCII))
            output.flush()
            val headerText = readHttpHeaders(input)
            val statusLine = headerText.lineSequence().firstOrNull().orEmpty()
            if (!statusLine.contains(" 101 ")) {
                raw.close()
                throw IllegalStateException("relay websocket upgrade failed: $statusLine")
            }
            val expected = Base64.getEncoder().encodeToString(
                MessageDigest.getInstance("SHA-1")
                    .digest((key + WEBSOCKET_GUID).toByteArray(Charsets.US_ASCII))
            )
            val accept = headerText.lineSequence()
                .firstOrNull { it.startsWith("Sec-WebSocket-Accept:", ignoreCase = true) }
                ?.substringAfter(':')
                ?.trim()
            if (accept != expected) {
                raw.close()
                throw IllegalStateException("relay websocket accept key mismatch")
            }
            return RelayWebSocket(raw, input, output)
        }

        private fun readHttpHeaders(input: InputStream): String {
            val builder = StringBuilder()
            while (builder.length < 16 * 1024) {
                val value = input.read()
                if (value == -1) throw EOFException("relay closed during websocket upgrade")
                builder.append(value.toChar())
                if (builder.endsWith("\r\n\r\n")) return builder.toString()
            }
            throw IllegalStateException("relay websocket upgrade headers too large")
        }
    }
}

internal data class RelayEndpoint(
    val host: String,
    val port: Int,
    val tls: Boolean,
    val path: String
) {
    val defaultPort: Boolean
        get() = (tls && port == 443) || (!tls && port == 80)

    fun pathWithQuery(deviceId: String, token: String): String {
        val base = if (path.endsWith("/relay")) path else path.trimEnd('/') + "/relay"
        return "$base?role=device&device_id=${percentEncode(deviceId)}&token=${percentEncode(token)}"
    }

    companion object {
        fun parse(raw: String): RelayEndpoint {
            val uri = try {
                URI(raw.trim())
            } catch (error: Exception) {
                throw IllegalArgumentException("invalid relay URL: $raw", error)
            }
            val scheme = uri.scheme?.lowercase()
            if (scheme != "ws" && scheme != "wss") {
                throw IllegalArgumentException("relay URL must use ws:// or wss://")
            }
            val host = uri.host ?: throw IllegalArgumentException("relay URL has no host")
            if (host.isBlank()) throw IllegalArgumentException("relay URL has no host")
            val tls = scheme == "wss"
            val port = if (uri.port > 0) uri.port else if (tls) 443 else 80
            val path = uri.rawPath?.takeIf { it.isNotEmpty() } ?: "/"
            return RelayEndpoint(host, port, tls, path)
        }

        private fun percentEncode(value: String): String {
            val bytes = value.toByteArray(Charsets.UTF_8)
            val out = StringBuilder(bytes.size)
            for (byte in bytes) {
                val unsigned = byte.toInt() and 0xFF
                val char = unsigned.toChar()
                if (char.isLetterOrDigit() && unsigned < 128 || char == '-' || char == '.' || char == '_' || char == '~') {
                    out.append(char)
                } else {
                    out.append('%')
                    out.append("0123456789ABCDEF"[unsigned ushr 4])
                    out.append("0123456789ABCDEF"[unsigned and 0x0F])
                }
            }
            return out.toString()
        }
    }
}

internal data class DecodedFrame(val fin: Boolean, val opcode: Int, val payload: ByteArray)

internal object WebSocketFrameCodec {
    fun encodeClientFrame(opcode: Int, payload: ByteArray, mask: ByteArray): ByteArray {
        require(mask.size == 4) { "mask must be 4 bytes" }
        val headerSize = when {
            payload.size < 126 -> 2
            payload.size <= 0xFFFF -> 4
            else -> 10
        }
        val frame = ByteArray(headerSize + 4 + payload.size)
        frame[0] = (0x80 or (opcode and 0x0F)).toByte()
        when {
            payload.size < 126 -> {
                frame[1] = (0x80 or payload.size).toByte()
                var cursor = 2
                mask.copyInto(frame, cursor)
                cursor += 4
                for (index in payload.indices) {
                    frame[cursor + index] = (payload[index].toInt() xor mask[index % 4].toInt()).toByte()
                }
            }
            payload.size <= 0xFFFF -> {
                frame[1] = (0x80 or 126).toByte()
                frame[2] = ((payload.size ushr 8) and 0xFF).toByte()
                frame[3] = (payload.size and 0xFF).toByte()
                var cursor = 4
                mask.copyInto(frame, cursor)
                cursor += 4
                for (index in payload.indices) {
                    frame[cursor + index] = (payload[index].toInt() xor mask[index % 4].toInt()).toByte()
                }
            }
            else -> {
                frame[1] = (0x80 or 127).toByte()
                var length = payload.size.toLong()
                for (offset in 0 until 8) {
                    frame[9 - offset] = (length and 0xFF).toByte()
                    length = length ushr 8
                }
                var cursor = 10
                mask.copyInto(frame, cursor)
                cursor += 4
                for (index in payload.indices) {
                    frame[cursor + index] = (payload[index].toInt() xor mask[index % 4].toInt()).toByte()
                }
            }
        }
        return frame
    }

    fun readServerFrame(input: InputStream): DecodedFrame {
        val first = input.read()
        if (first == -1) throw EOFException("relay websocket closed")
        val second = input.read()
        if (second == -1) throw EOFException("truncated websocket frame")
        val fin = (first and 0x80) != 0
        val opcode = first and 0x0F
        val masked = (second and 0x80) != 0
        var length = (second and 0x7F).toLong()
        if (length == 126L) {
            length = ((readByte(input).toLong() shl 8) or readByte(input).toLong())
        } else if (length == 127L) {
            length = 0
            repeat(8) { length = (length shl 8) or readByte(input).toLong() }
        }
        if (length < 0 || length > 16L * 1024L * 1024L) {
            throw IllegalStateException("websocket frame too large: $length")
        }
        val mask = if (masked) readFully(input, 4) else null
        val payload = readFully(input, length.toInt())
        if (mask != null) {
            for (index in payload.indices) {
                payload[index] = (payload[index].toInt() xor mask[index % 4].toInt()).toByte()
            }
        }
        return DecodedFrame(fin, opcode, payload)
    }

    private fun readByte(input: InputStream): Int {
        val value = input.read()
        if (value == -1) throw EOFException("truncated websocket frame")
        return value
    }

    private fun readFully(input: InputStream, size: Int): ByteArray {
        val buffer = ByteArray(size)
        var offset = 0
        while (offset < size) {
            val read = input.read(buffer, offset, size - offset)
            if (read == -1) throw EOFException("truncated websocket payload")
            offset += read
        }
        return buffer
    }
}

