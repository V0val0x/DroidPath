package com.droidpath.companion.graph

import com.droidpath.companion.daemon.DaemonJson
import java.io.File

/**
 * Durable storage for the on-device navigation graph.
 *
 * Writes are atomic (temp file + rename) so a process kill mid-save never
 * leaves a truncated graph behind, and the whole graph is small enough to keep
 * in memory between saves.
 */
class SpatialGraphStore(private val file: File) {

    @Synchronized
    fun load(): SpatialGraph {
        if (!file.isFile) return SpatialGraph()
        return try {
            val raw = file.readText()
            if (DaemonJson.parseObject(raw)[SpatialGraph.FIELD_TEXT_EXCLUDED] != true) {
                // Older versions saved what text fields showed, mixed with other
                // labels. The graph is only a cache: drop it and learn again.
                file.delete()
                return SpatialGraph()
            }
            SpatialGraph.fromSnapshotJson(raw)
        } catch (error: Exception) {
            SpatialGraph()
        }
    }

    @Synchronized
    fun save(graph: SpatialGraph) {
        file.parentFile?.mkdirs()
        val temp = File(file.parentFile, "${file.name}.tmp")
        temp.writeText(graph.toSnapshotJson())
        if (!temp.renameTo(file)) {
            file.writeText(temp.readText())
            temp.delete()
        }
    }

    @Synchronized
    fun update(block: (SpatialGraph) -> Unit): SpatialGraph {
        val graph = load()
        block(graph)
        save(graph)
        return graph
    }
}
