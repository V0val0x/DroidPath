package com.droidpath.companion

/**
 * Existence check for a bundled asset by name. The Android activity backs this
 * with AssetManager; JVM tests provide a fake implementation.
 */
fun interface AssetProvider {
    fun exists(name: String): Boolean
}

/** Outcome of the companion self-check. */
data class SelfCheckResult(
    val passed: Boolean,
    val missing: List<String>,
)

/**
 * Trivial local self-check for the companion skeleton: verifies that the
 * protocol notes asset bundled into the APK is readable. Pure Kotlin, no
 * Android types, so it runs in plain JVM unit tests.
 */
object SelfCheck {

    /** Assets the self-check expects to find inside the APK. */
    val requiredAssets: List<String> = listOf("protocol/ndjson-notes.txt")

    fun run(provider: AssetProvider): SelfCheckResult {
        val missing = requiredAssets.filterNot(provider::exists)
        return SelfCheckResult(missing.isEmpty(), missing)
    }
}
