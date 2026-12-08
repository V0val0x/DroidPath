package com.droidpath.companion.standalone

import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.atomic.AtomicLong

/**
 * Loopback NDJSON server for standalone mode.
 *
 * Speaks the same frame shape as the Kotlin daemon (hello, snapshot, pong,
 * input_result, error), so `droidpath-mcp --daemon-port <port>` and the app's
 * own recipes work unchanged. The transport is plain JVM sockets; the
 * accessibility plumbing lives behind [Handler].
 */
class StandaloneServer(
    private val port: Int,
    private val handler: Handler,
    private val hello: Hello,
) {

    interface Handler {
        fun snapshot(): SnapshotPayload
        fun tap(x: Int, y: Int): Boolean
        fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int, holdMs: Int): Boolean
        fun keyevent(keycode: Int): Boolean
        fun typeText(text: String, pressEnter: Boolean): Boolean
        fun shutdown()
    }

    data class Hello(
        val sdkInt: Int,
        val deviceModel: String,
        val daemonVersion: String = "companion",
        val protocolVersion: Int = 1,
        val format: String = "ndjson/1",
    )

    data class SnapshotPayload(
        val packageName: String,
        val secure: Boolean,
        val nodes: List<UiNode>,
    )

    @Volatile
    var isRunning: Boolean = false
        private set

    @Volatile
    var boundPort: Int = -1
        private set

    private var serverSocket: ServerSocket? = null
    private var acceptThread: Thread? = null
    private val sequence = AtomicLong(1)

    fun start(): Boolean {
        if (isRunning) return true
        return try {
            val socket = ServerSocket().apply {
                reuseAddress = true
                bind(InetSocketAddress("127.0.0.1", port), 8)
            }
            serverSocket = socket
            boundPort = socket.localPort
            isRunning = true
            acceptThread = Thread({ acceptLoop(socket) }, "standalone-accept").apply {
                isDaemon = true
                start()
            }
            true
        } catch (error: Exception) {
            isRunning = false
            false
        }
    }

    fun stop() {
        isRunning = false
        try {
            serverSocket?.close()
        } catch (_: Exception) {
        }
        serverSocket = null
        acceptThread = null
    }

    private fun acceptLoop(socket: ServerSocket) {
        while (isRunning && !socket.isClosed) {
            val client = try {
                socket.accept()
            } catch (_: Exception) {
                break
            }
            Thread({ handleClient(client) }, "standalone-client").apply {
                isDaemon = true
                start()
            }
        }
    }

    private fun handleClient(client: Socket) {
        // A client can disconnect mid-write; an uncaught exception here would
        // kill the whole app process on Android.
        try {
            serveClient(client)
        } catch (_: Exception) {
            // client went away
        }
    }

    private fun serveClient(client: Socket) {
        client.use { socket ->
            socket.tcpNoDelay = true
            val reader = BufferedReader(InputStreamReader(socket.getInputStream(), Charsets.UTF_8))
            val writer = BufferedWriter(OutputStreamWriter(socket.getOutputStream(), Charsets.UTF_8))
            fun send(frame: Map<String, Any?>) {
                writer.write(JsonOutput.encode(frame))
                writer.write("\n")
                writer.flush()
            }

            send(
                mapOf(
                    "type" to "hello",
                    "protocol_version" to hello.protocolVersion,
                    "format" to hello.format,
                    "sdk_int" to hello.sdkInt,
                    "device_model" to hello.deviceModel,
                    "pid" to 0,
                    "capabilities" to listOf("input"),
                    "daemon_version" to hello.daemonVersion,
                ),
            )
            send(snapshotFrame(handler.snapshot(), "initial"))

            while (true) {
                val line = try {
                    reader.readLine()
                } catch (_: Exception) {
                    null
                } ?: break
                if (line.isBlank()) continue
                when (val command = StandaloneCommand.parse(line)) {
                    StandaloneCommand.Snapshot ->
                        send(snapshotFrame(handler.snapshot(), "requested"))
                    StandaloneCommand.Ping ->
                        send(mapOf("type" to "pong", "ts_ms" to System.currentTimeMillis()))
                    is StandaloneCommand.Tap -> {
                        val started = System.currentTimeMillis()
                        val ok = handler.tap(command.x, command.y)
                        send(inputResult(command.id, "tap", ok, started))
                    }
                    is StandaloneCommand.Swipe -> {
                        val started = System.currentTimeMillis()
                        val ok = handler.swipe(
                            command.x1, command.y1, command.x2, command.y2,
                            command.durationMs, command.holdMs,
                        )
                        send(inputResult(command.id, "swipe", ok, started))
                    }
                    is StandaloneCommand.Keyevent -> {
                        val started = System.currentTimeMillis()
                        val ok = handler.keyevent(command.keycode)
                        send(inputResult(command.id, "keyevent", ok, started))
                    }
                    is StandaloneCommand.TypeText -> {
                        val started = System.currentTimeMillis()
                        val ok = handler.typeText(command.text, command.pressEnter)
                        send(inputResult(command.id, "type_text", ok, started))
                    }
                    StandaloneCommand.Shutdown -> {
                        handler.shutdown()
                        return
                    }
                    is StandaloneCommand.Unknown ->
                        send(
                            mapOf(
                                "type" to "error",
                                "id" to (command.id ?: 0L),
                                "error" to command.reason,
                            ),
                        )
                }
            }
        }
    }

    private fun snapshotFrame(payload: SnapshotPayload, reason: String): Map<String, Any?> = mapOf(
        "type" to "snapshot",
        "seq" to sequence.getAndIncrement(),
        "ts_ms" to System.currentTimeMillis(),
        "reason" to reason,
        "package" to payload.packageName,
        "window_id" to 0,
        "secure_screen" to payload.secure,
        "node_count" to payload.nodes.size,
        "nodes" to payload.nodes.map { it.toWire() },
    )

    private fun inputResult(id: Long, cmd: String, ok: Boolean, startedMs: Long): Map<String, Any?> =
        mapOf(
            "type" to "input_result",
            "id" to id,
            "cmd" to cmd,
            "ok" to ok,
            "elapsed_ms" to (System.currentTimeMillis() - startedMs),
            "ts_ms" to System.currentTimeMillis(),
        )
}
