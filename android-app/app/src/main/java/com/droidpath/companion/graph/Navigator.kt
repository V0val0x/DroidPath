package com.droidpath.companion.graph

import com.droidpath.companion.daemon.DaemonJson
import com.droidpath.companion.daemon.SnapshotNode
import com.droidpath.companion.native.NativeRouter
import com.droidpath.companion.recipe.HazardClassifier

/**
 * Executes a goal such as "Night Light" with the on-device graph.
 *
 * It first asks the native A* for a cached route and replays it by target
 * label, verifying every hop against the expected screen hash. Without a
 * route it explores the live UI, recording each observed transition so the
 * next run is a straight graph replay.
 */
class Navigator(
    private val session: DeviceSession,
    private val store: SpatialGraphStore,
    private val hashScreen: (List<SnapshotNode>, String) -> ScreenFingerprint? =
        { nodes, packageName -> NativeRouter.screenHash(nodesJson(nodes), packageName) },
    private val shortestPath: (String, ULong, ULong) -> String? =
        { graphJson, start, target -> NativeRouter.shortestPath(graphJson, start, target) },
    private val settleMs: Long = 700,
    private val sleep: (Long) -> Unit = { Thread.sleep(it) },
) {

    sealed interface Result {
        val steps: List<Step>
        val summary: String

        data class Completed(
            override val steps: List<Step>,
            override val summary: String = "arrived",
        ) : Result

        data class Failed(
            override val steps: List<Step>,
            override val summary: String,
        ) : Result
    }

    data class Step(val description: String, val ok: Boolean, val detail: String)

    fun navigate(target: String, maxSteps: Int = 8): Result =
        Run(target, maxSteps).execute()

    private inner class Run(private val target: String, private val maxSteps: Int) {
        private val steps = mutableListOf<Step>()
        private var nodes: List<SnapshotNode> = emptyList()
        private var current: ScreenFingerprint? = null
        private var graph: SpatialGraph = SpatialGraph()
        private val tappedFields = mutableSetOf<Pair<ULong, String>>()

        fun execute(): Result {
            try {
                session.connect()
            } catch (error: Exception) {
                return Result.Failed(steps, "daemon unreachable: ${error.message}")
            }
            if (!refresh()) return Result.Failed(steps, "native screen hasher unavailable")
            graph = store.load()
            graph.observeVertex(current!!)
            store.save(graph)

            if (findTarget() != null) {
                steps += Step("target visible", true, target)
                return Result.Completed(steps)
            }

            tryGraphRoute()?.let { return it }

            repeat(maxSteps) {
                if (findTarget() != null) {
                    return Result.Completed(steps)
                }
                graph = store.load()
                val next = chooseExplorationNode()
                if (next == null) {
                    if (!scrollAndRecord()) {
                        return Result.Failed(steps, "no route to '$target' and nothing left to explore")
                    }
                    return@repeat
                }
                if (HazardClassifier.isHazardous(next.label)) {
                    return Result.Failed(steps, "hazardous action blocked: '${next.label}'")
                }
                if (!tapAndRecord(next)) {
                    return Result.Failed(steps, "tap on '${next.label}' failed")
                }
            }
            return if (findTarget() != null) {
                Result.Completed(steps)
            } else {
                Result.Failed(steps, "target '$target' not reached after $maxSteps steps")
            }
        }

        /** Replays a cached A* route. Returns null when there is no route. */
        private fun tryGraphRoute(): Result? {
            val start = current ?: return null
            val targetVertex = graph.vertexMatchingLabel(target) ?: return null
            if (targetVertex.layoutHash == start.layoutHash) return null
            val raw = shortestPath(
                graph.toSnapshotJson(),
                start.layoutHash,
                targetVertex.layoutHash,
            ) ?: run {
                steps += Step("graph route", false, "native A* unavailable; exploring")
                return null
            }
            val fields = DaemonJson.parseObject(raw)
            if (fields["found"] != true) {
                steps += Step("graph route", false, "no cached route; exploring")
                return null
            }
            val edges = (fields["edges"] as? List<*>).orEmpty().mapNotNull { item ->
                val edge = item as? Map<*, *> ?: return@mapNotNull null
                val from = edge["from"].toULongOrNull() ?: return@mapNotNull null
                val to = edge["to"].toULongOrNull() ?: return@mapNotNull null
                val signature = edge["signature"] as? String ?: return@mapNotNull null
                graph.edges[SpatialGraph.edgeKey(from, to, signature)]
            }
            if (edges.isEmpty()) return null

            for (edge in edges) {
                val node = findLabel(edge.targetLabel)
                if (node == null) {
                    return Result.Failed(
                        steps,
                        "route step '${edge.targetLabel}' is not on the current screen",
                    )
                }
                if (HazardClassifier.isHazardous(node.label)) {
                    return Result.Failed(steps, "hazardous action blocked: '${node.label}'")
                }
                val before = current ?: return Result.Failed(steps, "lost screen state")
                val started = System.currentTimeMillis()
                val ok = session.tap(node.centerX, node.centerY)
                sleep(settleMs)
                if (!ok) return Result.Failed(steps, "tap on '${edge.targetLabel}' failed")
                val elapsed = System.currentTimeMillis() - started
                if (!refresh()) return Result.Failed(steps, "native screen hasher unavailable")
                val after = current ?: return Result.Failed(steps, "lost screen state")
                store.update { it.recordTraversal(edge, elapsed) }
                steps += Step(
                    "route tap '${edge.targetLabel}'",
                    after.layoutHash == edge.toHash,
                    "expected ${edge.toHash}, got ${after.layoutHash}",
                )
                if (after.layoutHash != edge.toHash) {
                    store.update {
                        it.recordTransition(
                            before, after, "tap:${edge.targetLabel}", edge.targetLabel, elapsed,
                        )
                    }
                    return Result.Failed(steps, "path deviation at '${edge.targetLabel}'")
                }
            }
            return Result.Completed(steps, summary = "arrived via graph")
        }

        private fun chooseExplorationNode(): SnapshotNode? {
            val start = current ?: return null
            val tried = graph.knownEdgesFrom(start.layoutHash).map { it.actionSignature }.toSet()
            val candidates = nodes.filter { node ->
                node.clickable &&
                    node.label.isNotEmpty() &&
                    node.centerX > 0 &&
                    node.centerY > 0 &&
                    !HazardClassifier.isHazardous(node.label) &&
                    node.packageName != "com.android.systemui" &&
                    "tap:${node.label}" !in tried &&
                    (start.layoutHash to node.bounds) !in tappedFields
            }
            // Prefer labels that lead to a known screen, then anything new.
            return candidates.firstOrNull { node ->
                graph.vertices.values.any { node.label in it.sampleInteractiveLabels }
            } ?: candidates.firstOrNull()
        }

        private fun tapAndRecord(node: SnapshotNode): Boolean {
            val before = current ?: return false
            val started = System.currentTimeMillis()
            if (!session.tap(node.centerX, node.centerY)) return false
            sleep(settleMs)
            val elapsed = System.currentTimeMillis() - started
            if (!refresh()) return false
            val after = current ?: return false
            if (node.isTextField) {
                // Its label may be typed text, so the tap is not saved.
                tappedFields += before.layoutHash to node.bounds
                steps += Step("tap on a text field", true, "not recorded")
                return true
            }
            store.update {
                it.recordTransition(
                    before, after, "tap:${node.label}", node.label, elapsed,
                )
            }
            steps += Step("tap '${node.label}'", true, "transition recorded")
            return true
        }

        private fun scrollAndRecord(): Boolean {
            val before = current ?: return false
            val (width, height) = screenBounds()
            val started = System.currentTimeMillis()
            val ok = session.swipe(
                width / 2, (height * 0.75).toInt(), width / 2, (height * 0.35).toInt(), 300,
            )
            sleep(settleMs)
            if (!ok) return false
            val elapsed = System.currentTimeMillis() - started
            if (!refresh()) return false
            val after = current ?: return false
            if (after.layoutHash == before.layoutHash) return false
            store.update {
                it.recordTransition(before, after, "swipe:scroll_down", "scroll", elapsed)
            }
            steps += Step("scroll", true, "recorded")
            return true
        }

        private fun refresh(): Boolean {
            nodes = session.snapshotNodes()
            current = hashScreen(nodes, session.snapshotPackage())
            return current != null
        }

        private fun findTarget(): SnapshotNode? = findLabel(target)

        private fun findLabel(raw: String): SnapshotNode? {
            val query = raw.trim().lowercase()
            if (query.isEmpty()) return null
            val candidates = nodes.filter { it.label.isNotEmpty() }
            val tiers = listOf(
                candidates.filter { it.label.lowercase() == query },
                candidates.filter { it.label.lowercase().startsWith(query) },
                candidates.filter { it.label.lowercase().contains(query) },
            )
            for (tier in tiers) {
                tier.firstOrNull { it.clickable }?.let { return it }
                tier.firstOrNull()?.let { return it }
            }
            return null
        }

        private fun screenBounds(): Pair<Int, Int> {
            var width = 0
            var height = 0
            nodes.forEach { node ->
                parseBounds(node.bounds)?.let { (_, _, right, bottom) ->
                    width = maxOf(width, right)
                    height = maxOf(height, bottom)
                }
            }
            if (width == 0 || height == 0) return 1080 to 2400
            return width to height
        }

        private fun parseBounds(raw: String): IntArray? = try {
            val first = raw.indexOf("]")
            val leftTop = raw.substring(1, first).split(",")
            val rightBottom = raw.substring(first + 2, raw.length - 1).split(",")
            intArrayOf(
                leftTop[0].trim().toInt(), leftTop[1].trim().toInt(),
                rightBottom[0].trim().toInt(), rightBottom[1].trim().toInt(),
            )
        } catch (error: Exception) {
            null
        }
    }
}
