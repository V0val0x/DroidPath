package com.droidpath.companion.native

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
     * A* over a persisted Spatial Graph snapshot, computed on the device.
     * Returns the core's compact JSON result, or null when the native core is
     * unavailable.
     */
    fun shortestPath(graphJson: String, startHash: Long, targetHash: Long): String? =
        if (loaded) {
            runCatching { nativeShortestPath(graphJson, startHash, targetHash) }.getOrNull()
        } else {
            null
        }

    private external fun nativeVersion(): String
    private external fun nativeAdd(a: Int, b: Int): Int
    private external fun nativeShortestPath(graphJson: String, startHash: Long, targetHash: Long): String
}
