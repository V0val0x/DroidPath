package com.droidpath.companion.graph

import com.droidpath.companion.daemon.DaemonHello
import com.droidpath.companion.daemon.SnapshotNode

/** Scripted device for navigator tests: taps move between screens by label. */
class FakeDevice(
    private val screens: List<List<SnapshotNode>>,
    private val transitions: Map<Pair<Int, String>, Int> = emptyMap(),
    private val packageName: String = "com.test",
) : DeviceSession {

    var screenIndex: Int = 0
        private set
    val tapped: MutableList<String> = mutableListOf()

    override fun connect(): DaemonHello = DaemonHello(
        protocolVersion = 1.0,
        format = "ndjson/1",
        sdkInt = 36,
        deviceModel = "Fake",
        daemonVersion = "test",
        snapshotNodeCount = screens[screenIndex].size,
    )

    override fun snapshotNodes(): List<SnapshotNode> = screens[screenIndex]

    override fun snapshotPackage(): String = packageName

    override fun tap(x: Int, y: Int): Boolean {
        val node = screens[screenIndex].firstOrNull { it.centerX == x && it.centerY == y }
            ?: return false
        tapped.add(node.label)
        val next = transitions[screenIndex to node.label] ?: return true
        screenIndex = next
        return true
    }

    override fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean = true

    override fun keyevent(keyCode: Int): Boolean = true

    override fun typeText(text: String, pressEnter: Boolean): Boolean = true

    override fun close() = Unit
}

/** Deterministic stand-in for the JNI hasher, so tests run on the plain JVM. */
fun fakeHash(nodes: List<SnapshotNode>, packageName: String): ScreenFingerprint {
    var hash = 14_695_981_039_346_656_037uL
    val labels = nodes.map { it.label }.filter { it.isNotEmpty() }.sorted()
    for (part in listOf(packageName) + labels) {
        for (byte in part.toByteArray()) {
            hash = (hash xor byte.toULong()) * 1_099_511_628_211uL
        }
    }
    return ScreenFingerprint(hash, packageName, labels)
}

fun node(label: String, x: Int = 50, y: Int = 50, clickable: Boolean = true): SnapshotNode =
    SnapshotNode(
        index = 0,
        text = label,
        contentDesc = "",
        resourceId = "",
        className = "android.widget.TextView",
        bounds = "[0,0][100,100]",
        centerX = x,
        centerY = y,
        clickable = clickable,
        scrollable = false,
        editable = false,
        packageName = "com.test",
    )
