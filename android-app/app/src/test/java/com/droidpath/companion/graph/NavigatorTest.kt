package com.droidpath.companion.graph

import java.io.File
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs
import kotlin.test.assertTrue

class NavigatorTest {

    private fun store(): SpatialGraphStore {
        val dir = Files.createTempDirectory("droidpath-nav").toFile()
        return SpatialGraphStore(File(dir, "shadow_graph.json"))
    }

    @Test
    fun exploresAndRecordsTransitionsWhenNoRouteExists() {
        val graphStore = store()
        val device = FakeDevice(
            screens = listOf(
                listOf(node("Display", x = 10, y = 10)),
                listOf(node("Night Light", x = 20, y = 20, clickable = false)),
            ),
            transitions = mapOf((0 to "Display") to 1),
        )
        val result = Navigator(
            session = device,
            store = graphStore,
            hashScreen = ::fakeHash,
            shortestPath = { _, _, _ -> null },
            settleMs = 0,
            sleep = {},
        ).navigate("Night Light", maxSteps = 3)

        val completed = assertIs<Navigator.Result.Completed>(result, "result: $result")
        assertTrue(completed.steps.any { it.description == "tap 'Display'" }, "$completed")
        assertEquals(listOf("Display"), device.tapped)
        val graph = graphStore.load()
        assertEquals(2, graph.vertices.size)
        assertEquals(1, graph.edges.size)
        assertEquals(1, device.screenIndex)
    }

    @Test
    fun replaysACachedNativeRouteAndVerifiesEachHop() {
        val graphStore = store()
        val screenA = listOf(node("Home", x = 5, y = 5), node("Display", x = 10, y = 10))
        val screenB = listOf(node("Night Light", x = 20, y = 20, clickable = false))
        val hashA = fakeHash(screenA, "com.test").layoutHash
        val hashB = fakeHash(screenB, "com.test").layoutHash
        val graph = SpatialGraph()
        graph.observeVertex(fakeHash(screenA, "com.test"))
        graph.observeVertex(fakeHash(screenB, "com.test"))
        graph.recordTransition(
            fakeHash(screenA, "com.test"), fakeHash(screenB, "com.test"),
            "tap:Display", "Display", 80,
        )
        graphStore.save(graph)

        val device = FakeDevice(
            screens = listOf(screenA, screenB),
            transitions = mapOf((0 to "Display") to 1),
        )
        val route = """{"found":true,"hops":1,"edges":[{"from":$hashA,"to":$hashB,"signature":"tap:Display"}]}"""
        val result = Navigator(
            session = device,
            store = graphStore,
            hashScreen = ::fakeHash,
            shortestPath = { _, start, target ->
                if (start == hashA && target == hashB) route else null
            },
            settleMs = 0,
            sleep = {},
        ).navigate("Night Light")

        val completed = assertIs<Navigator.Result.Completed>(result, "result: $result")
        assertEquals("arrived via graph", completed.summary)
        assertTrue(completed.steps.any { it.description.startsWith("route tap 'Display'") }, "$completed")
        assertEquals(1, device.screenIndex)
    }

    @Test
    fun stopsOnPathDeviationAndRecordsTheRealTransition() {
        val graphStore = store()
        val screenA = listOf(node("Display", x = 10, y = 10))
        val screenWrong = listOf(node("Bluetooth", x = 30, y = 30))
        val hashA = fakeHash(screenA, "com.test").layoutHash
        val hashB = fakeHash(screenWrong, "com.test").layoutHash
        val graph = SpatialGraph()
        graph.observeVertex(fakeHash(screenA, "com.test"))
        graph.observeVertex(ScreenFingerprint(999uL, "com.test", listOf("Night Light")))
        graph.recordTransition(
            fakeHash(screenA, "com.test"), ScreenFingerprint(999uL, "com.test", listOf("Night Light")),
            "tap:Display", "Display", 80,
        )
        graphStore.save(graph)

        val device = FakeDevice(
            screens = listOf(screenA, screenWrong),
            transitions = mapOf((0 to "Display") to 1),
        )
        val route = """{"found":true,"hops":1,"edges":[{"from":$hashA,"to":999,"signature":"tap:Display"}]}"""
        val result = Navigator(
            session = device,
            store = graphStore,
            hashScreen = ::fakeHash,
            shortestPath = { _, _, _ -> route },
            settleMs = 0,
            sleep = {},
        ).navigate("Night Light")

        val failed = assertIs<Navigator.Result.Failed>(result, "result: $result")
        assertTrue(failed.summary.contains("path deviation"), failed.summary)
        val graphAfter = graphStore.load()
        assertTrue(
            graphAfter.edges.values.any { it.fromHash == hashA && it.toHash == hashB },
            "the observed transition should be recorded",
        )
    }

    @Test
    fun reportsWhenTheHasherIsUnavailable() {
        val result = Navigator(
            session = FakeDevice(listOf(listOf(node("A")))),
            store = store(),
            hashScreen = { _, _ -> null },
            shortestPath = { _, _, _ -> null },
            settleMs = 0,
            sleep = {},
        ).navigate("A")
        val failed = assertIs<Navigator.Result.Failed>(result)
        assertTrue(failed.summary.contains("hasher"), failed.summary)
    }

    @Test
    fun aTapOnATextFieldIsNeitherSavedNorRepeated() {
        val graphStore = store()
        val field = node("my secret", x = 10, y = 10).copy(editable = true, bounds = "[0,0][20,20]")
        val device = FakeDevice(
            screens = listOf(
                listOf(field, node("Next", x = 30, y = 30)),
                listOf(node("Night Light", x = 20, y = 20, clickable = false)),
            ),
            transitions = mapOf((0 to "Next") to 1),
        )
        val result = Navigator(
            session = device,
            store = graphStore,
            // Without known labels the first node, the field, is tried first.
            hashScreen = { nodes, name ->
                val hash = fakeHash(nodes.filterNot { it.isTextField }, name).layoutHash
                ScreenFingerprint(hash, name, emptyList())
            },
            shortestPath = { _, _, _ -> null },
            settleMs = 0,
            sleep = {},
        ).navigate("Night Light", maxSteps = 4)

        assertIs<Navigator.Result.Completed>(result, "result: $result")
        assertEquals(listOf("my secret", "Next"), device.tapped)
        assertEquals(listOf("tap:Next"), graphStore.load().edges.values.map { it.actionSignature })
        assertTrue("my secret" !in graphStore.load().toSnapshotJson())
        assertTrue("my secret" !in result.toString())
    }
}
