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

    private external fun nativeVersion(): String
    private external fun nativeAdd(a: Int, b: Int): Int
}
