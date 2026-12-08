package com.droidpath.companion.native

import com.droidpath.companion.daemon.DaemonJson
import com.droidpath.companion.graph.ScreenFingerprint
import com.droidpath.companion.graph.toULongOrNull

/**
 * Optional access to the Rust core through JNI.
 *
 * The shared library is built by `scripts/build-android-native.sh` and shipped
 * in `jniLibs/arm64-v8a`. When it is absent (for example in JVM unit tests or a
 * developer build without the NDK), every call falls back gracefully so the
 * app keeps working on the Kotlin-only path.
 */
object NativeRouter {

    private val loaded: Boolean = runCatching {
        System.loadLibrary("droidpath_android")
    }.isSuccess

    val isAvailable: Boolean get() = loaded

    fun version(): String =
        if (loaded) runCatching { nativeVersion() }.getOrDefault("unavailable") else "unavailable"

    fun add(a: Int, b: Int): Int =
        if (loaded) runCatching { nativeAdd(a, b) }.getOrDefault(a + b) else a + b

    /**
     * Hashes one screen exactly like the host-side core, returning the layout
     * hash plus the labels the graph uses to match targets.
     */
    fun screenHash(nodesJson: String, activePackage: String): ScreenFingerprint? {
        if (!loaded) return null
        val raw = runCatching { nativeScreenHash(nodesJson, activePackage) }.getOrNull() ?: return null
        val fields = DaemonJson.parseObject(raw)
        val hash = fields["layoutHash"].toULongOrNull() ?: return null
        return ScreenFingerprint(
            layoutHash = hash,
            activePackage = fields["activePackage"] as? String ?: activePackage,
            sampleInteractiveLabels = (fields["sampleInteractiveLabels"] as? List<*>)
                ?.filterIsInstance<String>() ?: emptyList(),
        )
    }

    /**
     * A* over a persisted Spatial Graph snapshot, computed on the device.
     * Returns the core's compact JSON result, or null when the native core is
     * unavailable. Hashes travel as raw bits in a jlong.
     */
    fun shortestPath(graphJson: String, startHash: ULong, targetHash: ULong): String? =
        if (loaded) {
            runCatching {
                nativeShortestPath(graphJson, startHash.toLong(), targetHash.toLong())
            }.getOrNull()
        } else {
            null
        }

    private external fun nativeVersion(): String
    private external fun nativeAdd(a: Int, b: Int): Int
    private external fun nativeScreenHash(nodesJson: String, activePackage: String): String
    private external fun nativeShortestPath(graphJson: String, startHash: Long, targetHash: Long): String
}
