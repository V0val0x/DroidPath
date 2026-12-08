package com.droidpath.companion.daemon

import com.droidpath.companion.graph.DeviceSession
import com.droidpath.companion.standalone.JsonOutput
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
) : DeviceSession {

    private var socket: Socket? = null
    private var reader: BufferedReader? = null
    private var initialSnapshot: List<SnapshotNode> = emptyList()
    private var lastSnapshotPackage: String = ""
    private val nextCommandId = java.util.concurrent.atomic.AtomicLong(1)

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

    override fun connect(): DaemonHello {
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
        initialSnapshot = SnapshotNode.listFrom(snapshot)
        lastSnapshotPackage = snapshot["package"] as? String ?: ""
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

    /**
     * Current accessibility nodes, typed.
     *
     * Uses a fresh short-lived connection: a long-lived session is flooded with
     * continuous diff frames, so a requested snapshot can be delayed past any
     * reasonable deadline. A new session always receives hello + a full
     * snapshot immediately.
     */
    override fun snapshotNodes(): List<SnapshotNode> {
        close()
        connect()
        return initialSnapshot
    }

    /** Injects a tap and waits for the daemon's input result. */
    override fun tap(x: Int, y: Int): Boolean =
        input("""{"cmd":"tap","id":${nextId()},"x":$x,"y":$y}""")

    override fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean =
        input(
            """{"cmd":"swipe","id":${nextId()},"x1":$x1,"y1":$y1,"x2":$x2,"y2":$y2,""" +
                """"duration_ms":$durationMs,"hold_ms":25}"""
        )

    /** Sends a numeric key event (see [KeyCodes]). */
    override fun keyevent(keyCode: Int): Boolean =
        input("""{"cmd":"keyevent","id":${nextId()},"keycode":$keyCode}""")

    private fun input(payload: String): Boolean {
        // Same reason as snapshotNodes(): use a fresh session so the reply is
        // not queued behind a long stream of diff frames.
        close()
        connect()
        sendLine(payload)
        // Leftover snapshot/diff/heartbeat frames are harmless: readUntil
        // matches on the frame type, and every input gets its own result.
        val result = readUntil("input_result")
        if (result["ok"] != true) {
            error("daemon input failed: ${result["error"] ?: "unknown error"}")
        }
        return true
    }

    /**
     * Reads until a frame of [type] arrives.
     *
     * The daemon streams diffs continuously, so a small frame budget is not
     * enough. Bounded by [MAX_FRAMES_PER_COMMAND] and [READ_BUDGET_MS] so a
     * dead daemon fails instead of hanging.
     */
    private fun readUntil(type: String): Map<String, Any?> {
        val deadline = System.currentTimeMillis() + READ_BUDGET_MS
        repeat(MAX_FRAMES_PER_COMMAND) {
            val frame = readFrame()
            if (frame["type"] == type) return frame
            if (System.currentTimeMillis() > deadline) {
                error("daemon did not answer with a '$type' frame within the deadline")
            }
        }
        error("daemon did not answer with a '$type' frame")
    }

    private fun nextId(): Long = nextCommandId.incrementAndGet()

    private companion object {
        const val MAX_FRAMES_PER_COMMAND = 5_000
        const val READ_BUDGET_MS = 10_000L
    }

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

    override fun snapshotPackage(): String = lastSnapshotPackage

    /** Types into the focused field via the daemon; needs no local adb. */
    override fun typeText(text: String, pressEnter: Boolean): Boolean =
        input(
            """{"cmd":"type_text","id":${nextId()},"text":${JsonOutput.encode(text)},""" +
                """"press_enter":$pressEnter}"""
        )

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

/** Android key codes used by recipes and the UI. */
object KeyCodes {
    private val byName = mapOf(
        "HOME" to 3,
        "BACK" to 4,
        "ENTER" to 66,
        "DELETE" to 67,
        "RECENTS" to 187,
        "POWER" to 26,
        "WAKEUP" to 224,
        "NOTIFICATION" to 83,
    )

    fun fromName(name: String): Int? = byName[name.trim().uppercase()] ?: name.trim().toIntOrNull()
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
