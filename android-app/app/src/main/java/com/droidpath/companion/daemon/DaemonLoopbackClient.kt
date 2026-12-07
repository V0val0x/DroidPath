package com.droidpath.companion.daemon

import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.Socket

/**
 * Minimal NDJSON client for the on-device daemon (loopback only).
 *
 * The protocol is unchanged from the CLI path: newline-delimited JSON frames
 * where the daemon sends `hello` and `snapshot` first, answers `ping` with
 * `pong`, and emits `input_result` for tap/swipe/keyevent commands.
 */
class DaemonLoopbackClient(
    private val host: String = "127.0.0.1",
    private val port: Int = DaemonLauncher.DEFAULT_PORT,
    private val connectTimeoutMs: Int = 3_000,
    private val readTimeoutMs: Int = 5_000,
) : AutoCloseable {

    private var socket: Socket? = null
    private var reader: BufferedReader? = null

    /** True when the daemon's loopback port accepts a TCP connection. */
    fun checkPort(): Boolean = try {
        val probe = Socket()
        try {
            probe.connect(java.net.InetSocketAddress(host, port), 300)
            true
        } finally {
            probe.close()
        }
    } catch (error: java.io.IOException) {
        false
    }

    fun connect(): DaemonHello {
        val sock = Socket()
        sock.connect(java.net.InetSocketAddress(host, port), connectTimeoutMs)
        sock.soTimeout = readTimeoutMs
        socket = sock
        reader = BufferedReader(InputStreamReader(sock.getInputStream(), Charsets.UTF_8))
        val hello = readFrame()
        require(hello["type"] == "hello") { "expected hello frame, got: ${hello["type"]}" }
        // The daemon always follows hello with an initial snapshot; drain it so
        // the next read is a command response.
        val snapshot = readFrame()
        require(snapshot["type"] == "snapshot") {
            "expected snapshot after hello, got: ${snapshot["type"]}"
        }
        return DaemonHello(
            protocolVersion = hello["protocol_version"] as? Double ?: 0.0,
            format = hello["format"] as? String ?: "",
            sdkInt = (hello["sdk_int"] as? Double)?.toInt() ?: 0,
            deviceModel = hello["device_model"] as? String ?: "",
            daemonVersion = hello["daemon_version"] as? String ?: "",
            snapshotNodeCount = (snapshot["node_count"] as? Number)?.toInt() ?: 0,
        )
    }

    fun ping(): Boolean {
        sendLine("""{"cmd":"ping"}""")
        val frame = readFrame()
        return frame["type"] == "pong"
    }

    fun requestSnapshot(): Boolean {
        sendLine("""{"cmd":"snapshot"}""")
        val frame = readFrame()
        return frame["type"] == "snapshot"
    }

    fun lastFrame(): Map<String, Any?> = readFrame()

    private fun sendLine(payload: String) {
        val out = socket?.getOutputStream() ?: error("not connected")
        out.write((payload + "\n").toByteArray(Charsets.UTF_8))
        out.flush()
    }

    private fun readFrame(): Map<String, Any?> {
        val activeReader = reader ?: error("not connected")
        val line = activeReader.readLine() ?: error("daemon closed the connection")
        return DaemonJson.parseObject(line)
    }

    override fun close() {
        try {
            reader?.close()
        } finally {
            reader = null
            try {
                socket?.close()
            } finally {
                socket = null
            }
        }
    }
}

data class DaemonHello(
    val protocolVersion: Double,
    val format: String,
    val sdkInt: Int,
    val deviceModel: String,
    val daemonVersion: String,
    val snapshotNodeCount: Int,
)

/** One on-device round trip: pong plus the accessibility snapshot size. */
data class DaemonProbe(val pong: Boolean, val nodeCount: Int)
