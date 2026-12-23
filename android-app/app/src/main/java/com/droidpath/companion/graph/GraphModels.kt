package com.droidpath.companion.graph

import com.droidpath.companion.daemon.DaemonJson
import com.droidpath.companion.daemon.SnapshotNode
import com.droidpath.companion.standalone.JsonOutput
import java.math.BigInteger
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID

/**
 * One hashed screen, as returned by the Rust core through JNI.
 *
 * The hash is a u64. Kotlin stores it as [ULong] because the value exceeds
 * [Long.MAX_VALUE] for roughly half of all screens.
 */
data class ScreenFingerprint(
    val layoutHash: ULong,
    val activePackage: String,
    val sampleInteractiveLabels: List<String>,
)

data class GraphVertex(
    val layoutHash: ULong,
    val activePackage: String,
    val sampleInteractiveLabels: List<String>,
    var visitCount: Int = 1,
    val firstSeenAt: String = isoNow(),
    var lastSeenAt: String = firstSeenAt,
    var discoveryDepth: Int = 0,
)

data class GraphEdge(
    val fromHash: ULong,
    val toHash: ULong,
    val actionSignature: String,
    val targetLabel: String,
    var traversalCount: Int = 1,
    var averageTransitionMs: Double = 0.0,
    var lastTraversedAt: String = isoNow(),
)

/** One hop returned by the native A* result. */
data class NativePath(
    val from: ULong,
    val to: ULong,
    val signature: String,
)

/** ISO-8601 seconds in UTC, the format the Rust graph models expect. */
fun isoNow(): String {
    val format = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
    format.timeZone = TimeZone.getTimeZone("UTC")
    return format.format(Date())
}

/** Parses numbers from either the hand-written JSON parser or JNI strings. */
fun Any?.toULongOrNull(): ULong? = when (this) {
    is ULong -> this
    is Long -> if (this >= 0L) this.toULong() else null
    is Int -> if (this >= 0) this.toULong() else null
    is BigInteger -> if (signum() >= 0) toString().toULongOrNull() else null
    is Double -> if (this >= 0.0 && this == Math.floor(this)) toULong() else null
    is String -> runCatching { toULong() }.getOrNull()
    else -> null
}

/**
 * Persistent navigation graph stored on the phone.
 *
 * Serializes to the exact `SpatialGraphSnapshot` shape of `droidpath-core`, so
 * the same JSON goes straight into the JNI A* without conversion.
 */
class SpatialGraph(
    val vertices: MutableMap<ULong, GraphVertex> = LinkedHashMap(),
    val edges: MutableMap<String, GraphEdge> = LinkedHashMap(),
) {

    fun vertex(hash: ULong): GraphVertex? = vertices[hash]

    /** Best vertex for a target label: exact, then prefix, then substring. */
    fun vertexMatchingLabel(target: String): GraphVertex? {
        val query = target.trim().lowercase()
        if (query.isEmpty()) return null
        val scored = vertices.values.mapNotNull { vertex ->
            val labels = vertex.sampleInteractiveLabels.map { it.lowercase() }
            val score = when {
                labels.any { it == query } -> 3
                labels.any { it.startsWith(query) || query.startsWith(it) } -> 2
                labels.any { it.contains(query) } -> 1
                else -> 0
            }
            if (score == 0) null else vertex to score
        }
        return scored.maxByOrNull { it.second }?.first
    }

    fun observeVertex(fingerprint: ScreenFingerprint, depth: Int = 0): GraphVertex {
        val existing = vertices[fingerprint.layoutHash]
        if (existing != null) {
            existing.visitCount++
            existing.lastSeenAt = isoNow()
            return existing
        }
        val created = GraphVertex(
            layoutHash = fingerprint.layoutHash,
            activePackage = fingerprint.activePackage,
            sampleInteractiveLabels = fingerprint.sampleInteractiveLabels,
            discoveryDepth = depth,
        )
        vertices[created.layoutHash] = created
        return created
    }

    fun knownEdgesFrom(hash: ULong): List<GraphEdge> =
        edges.values.filter { it.fromHash == hash }

    fun recordTransition(
        from: ScreenFingerprint,
        to: ScreenFingerprint,
        actionSignature: String,
        targetLabel: String,
        elapsedMs: Long,
    ): GraphEdge {
        observeVertex(from)
        observeVertex(to, depth = (vertices[from.layoutHash]?.discoveryDepth ?: 0) + 1)
        val key = edgeKey(from.layoutHash, to.layoutHash, actionSignature)
        val existing = edges[key]
        if (existing != null) {
            existing.averageTransitionMs = movingAverage(
                existing.averageTransitionMs, existing.traversalCount, elapsedMs.toDouble(),
            )
            existing.traversalCount++
            existing.lastTraversedAt = isoNow()
            return existing
        }
        val created = GraphEdge(
            fromHash = from.layoutHash,
            toHash = to.layoutHash,
            actionSignature = actionSignature,
            targetLabel = targetLabel,
            averageTransitionMs = elapsedMs.toDouble(),
        )
        edges[key] = created
        return created
    }

    fun recordTraversal(edge: GraphEdge, elapsedMs: Long) {
        edge.averageTransitionMs = movingAverage(
            edge.averageTransitionMs, edge.traversalCount, elapsedMs.toDouble(),
        )
        edge.traversalCount++
        edge.lastTraversedAt = isoNow()
    }

    /** Serializes to the `SpatialGraphSnapshot` shape expected by the Rust core. */
    fun toSnapshotJson(): String = JsonOutput.encode(
        mapOf(
            FIELD_TEXT_EXCLUDED to true,
            "vertices" to vertices.values.map { vertex ->
                mapOf(
                    "layoutHash" to JsonOutput.Raw(vertex.layoutHash.toString()),
                    "activePackage" to vertex.activePackage,
                    "sampleInteractiveLabels" to vertex.sampleInteractiveLabels,
                    "firstSeenAt" to vertex.firstSeenAt,
                    "lastSeenAt" to vertex.lastSeenAt,
                    "visitCount" to vertex.visitCount,
                    "discoveryDepth" to vertex.discoveryDepth,
                )
            },
            "edges" to edges.values.map { edge ->
                mapOf(
                    "id" to UUID.randomUUID().toString().uppercase(Locale.US),
                    "fromHash" to JsonOutput.Raw(edge.fromHash.toString()),
                    "toHash" to JsonOutput.Raw(edge.toHash.toString()),
                    "action" to mapOf(
                        "kind" to "tap",
                        "targetDescription" to edge.targetLabel,
                        "timestamp" to edge.lastTraversedAt,
                    ),
                    "actionSignature" to edge.actionSignature,
                    "traversalCount" to edge.traversalCount,
                    "averageTransitionMs" to edge.averageTransitionMs,
                    "isSpanningTreeEdge" to false,
                    "lastTraversedAt" to edge.lastTraversedAt,
                )
            },
        ),
    )

    companion object {
        /** Marks files that never held the text of text fields. */
        const val FIELD_TEXT_EXCLUDED = "fieldTextExcluded"

        fun fromSnapshotJson(raw: String): SpatialGraph {
            val graph = SpatialGraph()
            val root = DaemonJson.parseObject(raw)
            (root["vertices"] as? List<*>)?.forEach { item ->
                val fields = item as? Map<*, *> ?: return@forEach
                val hash = fields["layoutHash"].toULongOrNull() ?: return@forEach
                graph.vertices[hash] = GraphVertex(
                    layoutHash = hash,
                    activePackage = fields["activePackage"] as? String ?: "",
                    sampleInteractiveLabels = (fields["sampleInteractiveLabels"] as? List<*>)
                        ?.filterIsInstance<String>() ?: emptyList(),
                    visitCount = (fields["visitCount"] as? Number)?.toInt() ?: 1,
                    firstSeenAt = fields["firstSeenAt"] as? String ?: isoNow(),
                    lastSeenAt = fields["lastSeenAt"] as? String ?: isoNow(),
                    discoveryDepth = (fields["discoveryDepth"] as? Number)?.toInt() ?: 0,
                )
            }
            (root["edges"] as? List<*>)?.forEach { item ->
                val fields = item as? Map<*, *> ?: return@forEach
                val from = fields["fromHash"].toULongOrNull() ?: return@forEach
                val to = fields["toHash"].toULongOrNull() ?: return@forEach
                val signature = fields["actionSignature"] as? String ?: return@forEach
                val action = fields["action"] as? Map<*, *>
                graph.edges[edgeKey(from, to, signature)] = GraphEdge(
                    fromHash = from,
                    toHash = to,
                    actionSignature = signature,
                    targetLabel = action?.get("targetDescription") as? String ?: "",
                    traversalCount = (fields["traversalCount"] as? Number)?.toInt() ?: 1,
                    averageTransitionMs = (fields["averageTransitionMs"] as? Number)?.toDouble() ?: 0.0,
                    lastTraversedAt = fields["lastTraversedAt"] as? String ?: isoNow(),
                )
            }
            return graph
        }

        fun edgeKey(from: ULong, to: ULong, signature: String): String = "$from|$to|$signature"

        private fun movingAverage(previous: Double, count: Int, sample: Double): Double =
            if (count <= 0) sample else (previous * count + sample) / (count + 1)
    }
}

/** Encodes snapshot nodes for the JNI hasher (snake_case, daemon wire names). */
fun nodesJson(nodes: List<SnapshotNode>): String =
    JsonOutput.encode(nodes.map { it.toHashJson() })
