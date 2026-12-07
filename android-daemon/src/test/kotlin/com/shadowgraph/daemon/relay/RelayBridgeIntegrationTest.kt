package com.shadowgraph.daemon.relay

import java.io.File
import java.net.ServerSocket
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue
import org.junit.jupiter.api.Assumptions.assumeTrue

/**
 * Conditional integration check: Kotlin RelayBridge <-> Rust droidpath-relay
 * <-> a Python consumer. Skips cleanly when the relay binary or Python
 * `websockets` package is unavailable.
 */
class RelayBridgeIntegrationTest {
    private val payload = "hello-kotlin"
    private val deviceToken = "device-token-0123456789"
    private val clientToken = "client-token-0123456789"

    @Test
    fun `relay bridge pipes a consumer session to and from the local daemon`() {
        val repoRoot = generateSequence(File(".").canonicalFile) { it.parentFile }
            .firstOrNull { File(it, "Cargo.toml").isFile }
            ?: return
        val relayBinary = listOf(
            File(repoRoot, "target/debug/droidpath-relay"),
            File(repoRoot, "target/release/droidpath-relay"),
            File(repoRoot, "target/debug/droidpath-relay.exe"),
            File(repoRoot, "target/release/droidpath-relay.exe")
        ).firstOrNull { it.isFile } ?: return
        val python = findPythonWithWebSockets() ?: return
        assumeTrue(relayBinary.isFile)
        assumeTrue(python.isNotEmpty())

        val echoServer = ServerSocket(0)
        val echoPort = echoServer.localPort
        val echoThread = thread(isDaemon = true, name = "test-echo") {
            try {
                val socket = echoServer.accept()
                socket.soTimeout = 10_000
                val input = socket.getInputStream()
                val output = socket.getOutputStream()
                val received = ByteArray(payload.toByteArray(Charsets.UTF_8).size)
                var offset = 0
                while (offset < received.size) {
                    val read = input.read(received, offset, received.size - offset)
                    if (read == -1) break
                    offset += read
                }
                output.write(received, 0, offset)
                output.flush()
                // Keep the socket open until the consumer has received it.
                input.read() // wait for EOF or close
                socket.close()
            } catch (_: Throwable) {
            }
        }

        val relayPort = ServerSocket(0).use { it.localPort }
        val relayUrl = "ws://127.0.0.1:$relayPort"
        val relayProcess = ProcessBuilder(
            relayBinary.absolutePath,
            "--bind", "127.0.0.1:$relayPort",
            "--device-token", deviceToken,
            "--client-token", clientToken
        ).redirectOutput(ProcessBuilder.Redirect.DISCARD).redirectError(ProcessBuilder.Redirect.DISCARD).start()

        val bridge = RelayBridge(
            relayUrl = relayUrl,
            deviceId = "kotlin-mock",
            token = deviceToken,
            localPort = echoPort,
            verbose = false
        )
        try {
            // Wait for relay listener.
            val deadline = System.currentTimeMillis() + 5_000
            while (System.currentTimeMillis() < deadline) {
                try {
                    ServerSocket(0).use { }
                    val probe = java.net.Socket()
                    probe.connect(java.net.InetSocketAddress("127.0.0.1", relayPort), 100)
                    probe.close()
                    break
                } catch (_: Exception) {
                    Thread.sleep(50)
                }
            }
            bridge.start()

            val query = "role=client&device_id=kotlin-mock&token=$clientToken"
            val script = """
import asyncio
import websockets

async def main():
    async with websockets.connect("$relayUrl/relay?$query", max_size=None) as ws:
        await ws.send(b"$payload")
        reply = await asyncio.wait_for(ws.recv(), timeout=5)
        data = reply if isinstance(reply, bytes) else reply.encode()
        print(data.decode("utf-8"), end="")

asyncio.run(main())
""".trimIndent()
            val consumer = ProcessBuilder(python, "-c", script).start()
            val finished = consumer.waitFor(15, TimeUnit.SECONDS)
            if (!finished) consumer.destroyForcibly()
            val output = consumer.inputStream.bufferedReader().readText()
            val error = consumer.errorStream.bufferedReader().readText()
            assertTrue(finished, "consumer timed out; output=$output error=$error")
            assertEquals(0, consumer.exitValue(), error)
            assertEquals(payload, output.trim())
        } finally {
            bridge.close()
            relayProcess.destroy()
            relayProcess.waitFor(3, TimeUnit.SECONDS)
            if (relayProcess.isAlive) relayProcess.destroyForcibly()
            echoServer.close()
        }
    }

    private fun findPythonWithWebSockets(): String? {
        val candidates = listOfNotNull(
            System.getenv("DROIDPATH_TEST_PYTHON"),
            "python3.12",
            "python3.11",
            "python3.10",
            "python3",
            "python"
        )
        return candidates.firstOrNull { candidate ->
            try {
                val check = ProcessBuilder(candidate, "-c", "import websockets").start()
                check.waitFor(5, TimeUnit.SECONDS) && check.exitValue() == 0
            } catch (_: Throwable) {
                false
            }
        }
    }
}
