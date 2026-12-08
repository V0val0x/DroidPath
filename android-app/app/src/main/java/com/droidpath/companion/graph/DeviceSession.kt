package com.droidpath.companion.graph

import com.droidpath.companion.daemon.DaemonHello
import com.droidpath.companion.daemon.SnapshotNode

/**
 * The device operations the navigator needs.
 *
 * [com.droidpath.companion.daemon.DaemonLoopbackClient] implements it for the
 * real daemon; unit tests use a scripted fake.
 */
interface DeviceSession : AutoCloseable {
    fun connect(): DaemonHello
    fun snapshotNodes(): List<SnapshotNode>

    /** Package of the last snapshot, empty when unknown. */
    fun snapshotPackage(): String
    fun tap(x: Int, y: Int): Boolean
    fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean
    fun keyevent(keyCode: Int): Boolean
    fun typeText(text: String, pressEnter: Boolean): Boolean
}
