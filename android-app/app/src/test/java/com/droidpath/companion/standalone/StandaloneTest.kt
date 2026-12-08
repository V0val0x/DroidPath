package com.droidpath.companion.standalone

import com.droidpath.companion.daemon.DaemonJson
import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs
import kotlin.test.assertTrue

class StandaloneTest {

    private class FakeNode(
        override val text: String = "",
        override val contentDesc: String = "",
        override val resourceId: String = "",
        override val className: String = "android.widget.TextView",
        override val bounds: IntArray,
        override val clickable: Boolean = false,
        override val scrollable: Boolean = false,
        override val editable: Boolean = false,
        override val focused: Boolean = false,
        override val checked: Boolean = false,
        override val enabled: Boolean = true,
        override val children: List<NodeSource> = emptyList(),
    ) : NodeSource

    @Test
    fun `builder flattens depth-first with parent links and centers`() {
        val child = FakeNode(text = "Display", bounds = intArrayOf(10, 20, 110, 220), clickable = true)
        val root = FakeNode(text = "Settings", bounds = intArrayOf(0, 0, 1080, 2400), children = listOf(child))

        val nodes = AccessibilityTreeBuilder.build(root, "com.android.settings")

        assertEquals(2, nodes.size)
        assertEquals(0, nodes[0].index)
        assertEquals("Settings", nodes[0].text)
        assertEquals(60, nodes[1].centerX)
        assertEquals(120, nodes[1].centerY)
        assertEquals("[10,20][110,220]", nodes[1].bounds)
        assertEquals(nodes[0].nodeId, nodes[1].parentId)
        assertEquals(1, nodes[1].depth)
        assertEquals("com.android.settings", nodes[1].packageName)
        assertTrue(nodes[1].clickable)
    }

    @Test
    fun `builder respects max depth`() {
        var node: NodeSource = FakeNode(bounds = intArrayOf(0, 0, 10, 10))
        repeat(5) { node = FakeNode(bounds = intArrayOf(0, 0, 10, 10), children = listOf(node)) }
        val nodes = AccessibilityTreeBuilder.build(node, "pkg", maxDepth = 2)
        assertEquals(3, nodes.size)
    }

    @Test
    fun `wire shape matches the daemon node keys`() {
        val node = AccessibilityTreeBuilder.build(
            FakeNode(text = "OK", bounds = intArrayOf(1, 2, 3, 4)),
            "pkg",
        ).first().toWire()
        listOf(
            "index", "text", "resource_id", "content_desc", "class", "clickable",
            "scrollable", "bounds", "center_x", "center_y", "node_id", "parent_id",
            "window_id", "child_index", "depth", "package_name", "editable", "focused",
            "checked", "enabled", "visible",
        ).forEach { key -> assertTrue(node.containsKey(key), "missing $key") }
    }

    @Test
    fun `parses supported commands and clamps values`() {
        assertIs<StandaloneCommand.Snapshot>(StandaloneCommand.parse("""{"cmd":"snapshot"}"""))
        assertIs<StandaloneCommand.Ping>(StandaloneCommand.parse("""{"cmd":"ping"}"""))
        val tap = assertIs<StandaloneCommand.Tap>(StandaloneCommand.parse("""{"cmd":"tap","id":7,"x":10,"y":20}"""))
        assertEquals(10, tap.x)
        assertEquals(7L, tap.id)
        val swipe = assertIs<StandaloneCommand.Swipe>(
            StandaloneCommand.parse("""{"cmd":"swipe","x1":1,"y1":2,"x2":3,"y2":4,"duration_ms":99999}"""),
        )
        assertEquals(10_000, swipe.durationMs)
    }

    @Test
    fun `parses type_text and rejects invalid payloads`() {
        val typed = assertIs<StandaloneCommand.TypeText>(
            StandaloneCommand.parse("""{"cmd":"type_text","id":9,"text":"hi \"there\"","press_enter":true}"""),
        )
        assertEquals("hi \"there\"", typed.text)
        assertTrue(typed.pressEnter)
        assertIs<StandaloneCommand.Unknown>(StandaloneCommand.parse("""{"cmd":"type_text","text":""}"""))
        assertIs<StandaloneCommand.Unknown>(
            StandaloneCommand.parse("""{"cmd":"type_text","text":"x","press_enter":"yes"}"""),
        )
    }

    @Test
    fun `rejects malformed commands`() {
        assertIs<StandaloneCommand.Unknown>(StandaloneCommand.parse("not json"))
        assertIs<StandaloneCommand.Unknown>(StandaloneCommand.parse("""{"cmd":"tap","x":-1,"y":0}"""))
        assertIs<StandaloneCommand.Unknown>(StandaloneCommand.parse("""{"cmd":"keyevent","keycode":99999}"""))
        assertIs<StandaloneCommand.Unknown>(StandaloneCommand.parse("""{"cmd":"nope"}"""))
    }

    @Test
    fun `server speaks the daemon protocol over loopback`() {
        val nodes = AccessibilityTreeBuilder.build(
            FakeNode(text = "Hello", bounds = intArrayOf(0, 0, 100, 100)),
            "com.example",
        )
        val handler = object : StandaloneServer.Handler {
            var taps = 0
            override fun snapshot() =
                StandaloneServer.SnapshotPayload("com.example", false, nodes)
            override fun tap(x: Int, y: Int): Boolean {
                taps++
                return true
            }
            override fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int, holdMs: Int) =
                true
            override fun keyevent(keycode: Int) = keycode == 4
            override fun typeText(text: String, pressEnter: Boolean) = text.isNotEmpty()
            override fun shutdown() = Unit
        }
        val server = StandaloneServer(
            port = 0,
            handler = handler,
            hello = StandaloneServer.Hello(sdkInt = 37, deviceModel = "Test"),
        )
        assertTrue(server.start())
        try {
            Socket().use { socket ->
                socket.connect(InetSocketAddress("127.0.0.1", server.boundPort), 2_000)
                val reader = BufferedReader(InputStreamReader(socket.getInputStream()))
                val writer = BufferedWriter(OutputStreamWriter(socket.getOutputStream()))

                val hello = DaemonJson.parseObject(reader.readLine())
                assertEquals("hello", hello["type"])
                assertEquals("Test", hello["device_model"])
                val first = DaemonJson.parseObject(reader.readLine())
                assertEquals("snapshot", first["type"])
                assertEquals(1, (first["nodes"] as List<*>).size)

                writer.write("""{"cmd":"ping"}"""); writer.newLine(); writer.flush()
                assertEquals("pong", DaemonJson.parseObject(reader.readLine())["type"])

                writer.write("""{"cmd":"tap","id":3,"x":10,"y":20}"""); writer.newLine(); writer.flush()
                val tapResult = DaemonJson.parseObject(reader.readLine())
                assertEquals("input_result", tapResult["type"])
                assertEquals(true, tapResult["ok"])
                assertEquals(1, handler.taps)

                writer.write("""{"cmd":"keyevent","id":4,"keycode":4}"""); writer.newLine(); writer.flush()
                assertEquals(true, DaemonJson.parseObject(reader.readLine())["ok"])

                writer.write("""{"cmd":"bogus"}"""); writer.newLine(); writer.flush()
                val error = DaemonJson.parseObject(reader.readLine())
                assertEquals("error", error["type"])
            }
            // A client that disconnects before reading its reply must not
            // take the server (or the app process) down.
            Socket().use { socket ->
                socket.connect(InetSocketAddress("127.0.0.1", server.boundPort), 2_000)
                val reader = BufferedReader(InputStreamReader(socket.getInputStream()))
                reader.readLine()
                reader.readLine()
                val writer = BufferedWriter(OutputStreamWriter(socket.getOutputStream()))
                writer.write("""{"cmd":"ping"}"""); writer.newLine(); writer.flush()
            }
            Thread.sleep(200)
            assertTrue(server.isRunning)

            Socket().use { socket ->
                socket.connect(InetSocketAddress("127.0.0.1", server.boundPort), 2_000)
                val reader = BufferedReader(InputStreamReader(socket.getInputStream()))
                reader.readLine()
                reader.readLine()
                val writer = BufferedWriter(OutputStreamWriter(socket.getOutputStream()))
                writer.write("""{"cmd":"ping"}"""); writer.newLine(); writer.flush()
                assertEquals("pong", DaemonJson.parseObject(reader.readLine())["type"])
            }
        } finally {
            server.stop()
        }
    }
}
