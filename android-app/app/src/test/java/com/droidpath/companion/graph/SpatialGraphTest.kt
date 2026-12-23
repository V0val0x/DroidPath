package com.droidpath.companion.graph

import java.io.File
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

class SpatialGraphTest {

    private fun tempStore(): SpatialGraphStore {
        val dir = Files.createTempDirectory("droidpath-graph").toFile()
        return SpatialGraphStore(File(dir, "shadow_graph.json"))
    }

    @Test
    fun roundTripsHashesAboveLongMaxValue() {
        val store = tempStore()
        val huge = ULong.MAX_VALUE - 3uL
        val from = ScreenFingerprint(huge, "com.test", listOf("Display"))
        val to = ScreenFingerprint(42uL, "com.test", listOf("Night Light"))
        val graph = SpatialGraph()
        graph.recordTransition(from, to, "tap:Display", "Display", 120)
        store.save(graph)

        val loaded = store.load()
        assertNotNull(loaded.vertex(huge))
        assertEquals(listOf("Display"), loaded.vertex(huge)?.sampleInteractiveLabels)
        assertEquals(1, loaded.edges.size)
        val edge = loaded.edges.values.first()
        assertEquals(huge, edge.fromHash)
        assertEquals(42uL, edge.toHash)
        assertEquals("tap:Display", edge.actionSignature)
        assertEquals("Display", edge.targetLabel)
    }

    @Test
    fun snapshotJsonUsesNumericHashesAndCoreFieldNames() {
        val graph = SpatialGraph()
        val vertex = ScreenFingerprint(ULong.MAX_VALUE, "com.test", listOf("Settings"))
        graph.observeVertex(vertex)
        val raw = graph.toSnapshotJson()
        assertTrue(raw.contains("\"layoutHash\":18446744073709551615"), raw)
        assertTrue(!raw.contains("\"layoutHash\":\""), raw)
        assertTrue(raw.contains("\"firstSeenAt\""), raw)
        assertTrue(raw.contains("\"discoveryDepth\""), raw)
    }

    @Test
    fun matchesTargetLabelsByExactPrefixThenSubstring() {
        val graph = SpatialGraph()
        graph.observeVertex(ScreenFingerprint(1uL, "com.test", listOf("Display settings")))
        graph.observeVertex(ScreenFingerprint(2uL, "com.test", listOf("Night Light")))
        assertEquals(2uL, graph.vertexMatchingLabel("night light")?.layoutHash)
        assertEquals(1uL, graph.vertexMatchingLabel("Display")?.layoutHash)
        assertEquals(null, graph.vertexMatchingLabel("Bluetooth"))
    }

    @Test
    fun repeatedTransitionsUpdateTheMovingAverage() {
        val graph = SpatialGraph()
        val from = ScreenFingerprint(1uL, "com.test", listOf("A"))
        val to = ScreenFingerprint(2uL, "com.test", listOf("B"))
        graph.recordTransition(from, to, "tap:A", "A", 100)
        graph.recordTransition(from, to, "tap:A", "A", 300)
        val edge = graph.edges.values.single()
        assertEquals(2, edge.traversalCount)
        assertEquals(200.0, edge.averageTransitionMs)
    }

    @Test
    fun dropsFilesThatMayHoldTypedText() {
        val dir = Files.createTempDirectory("droidpath-graph").toFile()
        val file = File(dir, "shadow_graph.json")
        file.writeText(
            """{"vertices":[{"layoutHash":1,"activePackage":"a","sampleInteractiveLabels":["my secret"]}],"edges":[]}""",
        )
        val store = SpatialGraphStore(file)
        assertTrue(store.load().vertices.isEmpty())
        assertTrue(!file.exists())

        store.update { it.observeVertex(ScreenFingerprint(2uL, "a", listOf("Display"))) }
        assertEquals(1, store.load().vertices.size)
    }
}
