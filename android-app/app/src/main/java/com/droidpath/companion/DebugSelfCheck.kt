package com.droidpath.companion

import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.util.Log
import com.droidpath.companion.daemon.DaemonJson
import com.droidpath.companion.daemon.DaemonLauncher
import com.droidpath.companion.daemon.DaemonLoopbackClient
import com.droidpath.companion.graph.NativePath
import com.droidpath.companion.graph.SpatialGraph
import com.droidpath.companion.graph.SpatialGraphStore
import com.droidpath.companion.graph.nodesJson
import com.droidpath.companion.graph.toULongOrNull
import com.droidpath.companion.native.NativeRouter
import com.droidpath.companion.standalone.DroidPathAccessibilityService
import java.io.File

/**
 * Debug-only on-device checks for the native graph path.
 *
 * Never runs in a release build (the debuggable flag is required), and only
 * logs hashes and timings, never UI text. Triggered with:
 *
 * ```text
 * adb shell am start -n com.droidpath.companion/.MainActivity \
 *   --es self_check probe --es targets "History,Clear"
 * ```
 */
object DebugSelfCheck {

    private const val TAG = "DroidPathSelfCheck"

    fun maybeRun(context: Context, intent: Intent?) {
        val debuggable = (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0
        Log.i(TAG, "maybeRun debuggable=$debuggable mode=${intent?.getStringExtra("self_check")}")
        if (!debuggable) return
        val mode = intent?.getStringExtra("self_check") ?: return
        val targets = intent.getStringExtra("targets")
            ?.split(',')
            ?.map { it.trim() }
            ?.filter { it.isNotEmpty() }
            ?: emptyList()
        val portOverride = intent.getIntExtra("port", 0)
        Thread(
            { run(context.applicationContext, mode, targets, portOverride) },
            "debug-self-check",
        ).apply {
            isDaemon = true
            start()
        }
    }

    private fun run(context: Context, mode: String, targets: List<String>, portOverride: Int) {
        try {
            when (mode) {
                "hash" -> hashProbe(portOverride)
                "probe" -> routeProbe(context, targets, portOverride)
                else -> Log.w(TAG, "unknown self_check mode: $mode")
            }
        } catch (t: Throwable) {
            Log.e(TAG, "self-check failed: ${t.javaClass.simpleName}: ${t.message}")
        }
    }

    private fun port(override: Int): Int = when {
        override > 0 -> override
        DroidPathAccessibilityService.isRunning -> DroidPathAccessibilityService.PORT
        else -> DaemonLauncher.DEFAULT_PORT
    }

    private fun hashProbe(portOverride: Int) {
        DaemonLoopbackClient(port = port(portOverride)).use { client ->
            client.connect()
            val nodes = client.snapshotNodes()
            val started = System.nanoTime()
            val fingerprint = NativeRouter.screenHash(nodesJson(nodes), client.snapshotPackage())
            val elapsedMs = (System.nanoTime() - started) / 1_000_000
            Log.i(
                TAG,
                "hash nodes=${nodes.size} native=${NativeRouter.isAvailable} " +
                    "fingerprint=$fingerprint elapsed_ms=$elapsedMs",
            )
        }
    }

    private fun routeProbe(context: Context, targets: List<String>, portOverride: Int) {
        if (targets.isEmpty()) {
            Log.e(TAG, "probe needs --es targets \"Label1,Label2\"")
            return
        }
        val store = SpatialGraphStore(File(context.filesDir, "shadow_graph.json"))
        // The activity is still attaching its Compose input handlers right
        // after am start; gestures sent now would be ignored.
        Thread.sleep(STARTUP_SETTLE_MS)
        DaemonLoopbackClient(port = port(portOverride)).use { client ->
            client.connect()
            var nodes = client.snapshotNodes()
            var current = NativeRouter.screenHash(nodesJson(nodes), client.snapshotPackage())
                ?: error("native hasher unavailable")
            val start = current
            val graph = store.load()
            graph.observeVertex(current)

            for (target in targets) {
                val node = nodes.firstOrNull { it.label.equals(target, true) && it.clickable }
                    ?: nodes.firstOrNull { it.label.equals(target, true) }
                    ?: error("'$target' is not on screen")
                val before = current
                val started = System.currentTimeMillis()
                check(client.tap(node.centerX, node.centerY)) { "tap '$target' failed" }
                Thread.sleep(SETTLE_MS)
                nodes = client.snapshotNodes()
                val next = NativeRouter.screenHash(nodesJson(nodes), client.snapshotPackage())
                    ?: error("native hasher unavailable after tap")
                graph.recordTransition(
                    before, next, "tap:${node.label}", node.label,
                    System.currentTimeMillis() - started,
                )
                Log.i(
                    TAG,
                    "observed hop '${node.label}' hash=${before.layoutHash}->${next.layoutHash} " +
                        "elapsed_ms=${System.currentTimeMillis() - started} " +
                        "labels=${next.sampleInteractiveLabels}",
                )
                current = next
            }
            store.save(graph)

            val astarStarted = System.nanoTime()
            val raw = NativeRouter.shortestPath(
                graph.toSnapshotJson(), start.layoutHash, current.layoutHash,
            )
            val astarMs = (System.nanoTime() - astarStarted) / 1_000_000
            Log.i(TAG, "astar elapsed_ms=$astarMs result=$raw")
            val fields = DaemonJson.parseObject(raw ?: "")
            if (fields["found"] != true) {
                Log.e(TAG, "no route computed")
                return
            }
            val hops = (fields["edges"] as? List<*>).orEmpty().mapNotNull { item ->
                val edge = item as? Map<*, *> ?: return@mapNotNull null
                val from = edge["from"].toULongOrNull() ?: return@mapNotNull null
                val to = edge["to"].toULongOrNull() ?: return@mapNotNull null
                val signature = edge["signature"] as? String ?: return@mapNotNull null
                NativePath(from, to, signature)
            }
            // Observation left the UI at the destination; walk back to the
            // start screen before replaying so each hop is a real check.
            var attempts = 0
            while (current.layoutHash != start.layoutHash && attempts < MAX_RETURN_ATTEMPTS) {
                val backLabel = listOf("Cancel", "←", "Close", "Back").firstOrNull { candidate ->
                    nodes.any { it.label.equals(candidate, true) && it.clickable }
                } ?: break
                val backNode = nodes.first { it.label.equals(backLabel, true) && it.clickable }
                client.tap(backNode.centerX, backNode.centerY)
                Thread.sleep(SETTLE_MS)
                nodes = client.snapshotNodes()
                current = NativeRouter.screenHash(nodesJson(nodes), client.snapshotPackage())
                    ?: current
                attempts++
                Log.i(TAG, "returned toward start via '$backLabel' hash=${current.layoutHash}")
            }
            if (current.layoutHash != start.layoutHash) {
                Log.w(TAG, "replay skipped: could not return to the start screen")
                return
            }

            for (hop in hops) {
                val label = graph.edges[SpatialGraph.edgeKey(hop.from, hop.to, hop.signature)]
                    ?.targetLabel ?: error("route edge ${hop.signature} is not in the graph")
                val node = nodes.firstOrNull { it.label.equals(label, true) }
                    ?: error("'$label' is not on screen during replay")
                val replayStarted = System.currentTimeMillis()
                check(client.tap(node.centerX, node.centerY)) { "replay tap '$label' failed" }
                var matched = false
                val deadline = System.currentTimeMillis() + REPLAY_TIMEOUT_MS
                while (System.currentTimeMillis() < deadline) {
                    Thread.sleep(REPLAY_POLL_MS)
                    nodes = client.snapshotNodes()
                    val fingerprint =
                        NativeRouter.screenHash(nodesJson(nodes), client.snapshotPackage()) ?: break
                    if (fingerprint.layoutHash == hop.to) {
                        matched = true
                        current = fingerprint
                        break
                    }
                }
                Log.i(
                    TAG,
                    "replay hop '$label' matched=$matched " +
                        "elapsed_ms=${System.currentTimeMillis() - replayStarted}",
                )
            }
        }
    }

    private const val SETTLE_MS = 800L
    private const val STARTUP_SETTLE_MS = 2_500L
    private const val REPLAY_POLL_MS = 150L
    private const val REPLAY_TIMEOUT_MS = 3_000L
    private const val MAX_RETURN_ATTEMPTS = 4
}
