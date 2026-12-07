package com.shadowgraph.daemon.relay

import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Outbound relay connection for the on-device daemon.
 *
 * The bridge keeps one WebSocket to the relay open across consumer sessions.
 * When the relay sends `session_start`, the bridge opens a fresh loopback TCP
 * connection to [localPort] and pipes it to the WebSocket; `session_end` closes
 * it. This gives every MCP consumer the daemon's `hello` + snapshot handshake.
 */
class RelayBridge(
    private val relayUrl: String,
    private val deviceId: String,
    private val token: String,
    private val localPort: Int,
    private val verbose: Boolean = false
) {
    private val running = AtomicBoolean(false)
    private val sessionLock = Any()
    private var session: LocalSession? = null
    private var watcher: Thread? = null

    fun start() {
        if (!running.compareAndSet(false, true)) return
        watcher = Thread({ runLoop() }, "shadow-relay-bridge").apply {
            isDaemon = true
            start()
        }
    }

    fun close() {
        if (!running.compareAndSet(true, false)) return
        closeSession()
        watcher?.interrupt()
        watcher = null
    }

    private fun runLoop() {
        var backoffMs = 500L
        while (running.get()) {
            var socket: RelayWebSocket? = null
            try {
                socket = RelayWebSocket.connect(relayUrl, deviceId, token)
                backoffMs = 500L
                log("connected to $relayUrl as $deviceId")
                while (running.get()) {
                    val message = socket.readMessage()
                    if (message.isText) {
                        handleControl(message.text, socket)
                    } else {
                        val current = synchronized(sessionLock) { session }
                        current?.deliver(message.payload)
                    }
                }
            } catch (error: Throwable) {
                if (running.get()) {
                    log("relay connection ended: ${error.message ?: error.javaClass.simpleName}")
                }
            } finally {
                closeSession()
                runCatching { socket?.close() }
            }
            if (!running.get()) break
            try {
                Thread.sleep(backoffMs)
            } catch (_: InterruptedException) {
                break
            }
            backoffMs = (backoffMs * 2).coerceAtMost(10_000L)
        }
    }

    private fun handleControl(text: String, socket: RelayWebSocket) {
        val action = Regex("\"action\"\\s*:\\s*\"([^\"]+)\"").find(text)?.groupValues?.get(1) ?: return
        when (action) {
            "session_start" -> {
                closeSession()
                openSession(socket)
            }
            "session_end" -> closeSession()
        }
    }

    private fun openSession(websocket: RelayWebSocket) {
        val client = Socket()
        client.tcpNoDelay = true
        client.connect(InetSocketAddress("127.0.0.1", localPort), 5_000)
        val local = LocalSession(client, websocket)
        synchronized(sessionLock) { session = local }
        log("relay consumer session opened")
        Thread({
            val buffer = ByteArray(16 * 1024)
            try {
                while (local.active.get() && running.get()) {
                    val read = local.input.read(buffer)
                    if (read <= 0) break
                    local.emit(buffer.copyOf(read))
                }
            } catch (_: Throwable) {
            } finally {
                local.close()
            }
        }, "shadow-relay-uplink").apply {
            isDaemon = true
            start()
        }
    }

    private fun closeSession() {
        val current = synchronized(sessionLock) {
            val value = session
            session = null
            value
        }
        current?.close()
    }

    private fun log(message: String) {
        if (verbose) {
            System.err.println("[ShadowGraph] relay: $message")
        }
    }

    private inner class LocalSession(
        val socket: Socket,
        private val websocket: RelayWebSocket
    ) {
        val input = socket.getInputStream()
        val active = AtomicBoolean(true)
        private val output = socket.getOutputStream()

        fun emit(payload: ByteArray) {
            runCatching { websocket.sendBinary(payload) }.onFailure {
                active.set(false)
            }
        }

        fun deliver(payload: ByteArray) {
            runCatching {
                output.write(payload)
                output.flush()
            }.onFailure {
                active.set(false)
                runCatching { socket.close() }
            }
        }

        fun close() {
            if (!active.compareAndSet(true, false)) return
            runCatching { output.flush() }
            runCatching { socket.close() }
        }
    }
}
