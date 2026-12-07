package com.droidpath.companion.daemon

import android.content.Context
import java.io.File

/**
 * Where the Companion finds a daemon classpath to launch.
 *
 * Priority:
 *  1. [Source.BUNDLED]: the DEX shipped as an APK asset, extracted to the
 *     app's external files directory so the Shizuku shell process can read it.
 *  2. [Source.EXISTING_JAR]: a JAR already pushed by `droidpath-mcp deploy`
 *     at `/data/local/tmp/android-daemon.jar` (developer bridge).
 *
 * The external files directory is used because the Shizuku UserService runs
 * as the shell user, which cannot read the app's private data directory.
 */
object DaemonClasspathResolver {

    private const val DEPLOYED_JAR = "/data/local/tmp/android-daemon.jar"
    private const val ASSET_PATH = "daemon/android-daemon.jar"
    private const val FILE_NAME = "android-daemon.jar"

    enum class Source { BUNDLED, EXISTING_JAR }

    data class Resolved(val source: Source, val classpath: String)

    fun resolve(context: Context): Resolved? {
        extractBundled(context)?.let { return Resolved(Source.BUNDLED, it.absolutePath) }
        if (File(DEPLOYED_JAR).isFile) {
            return Resolved(Source.EXISTING_JAR, DEPLOYED_JAR)
        }
        return null
    }

    /** Copies the bundled DEX out of the APK when missing or stale. */
    fun extractBundled(context: Context): File? = try {
        val directory = context.getExternalFilesDir("daemon") ?: context.filesDir
        val target = File(directory, FILE_NAME)
        val bundled = context.assets.open(ASSET_PATH).use { it.readBytes() }
        val upToDate = target.isFile &&
            target.length() == bundled.size.toLong() &&
            target.readBytes().contentEquals(bundled)
        if (!upToDate) {
            directory.mkdirs()
            target.writeBytes(bundled)
        }
        target
    } catch (error: Exception) {
        null
    }

    /** Human-readable label for the UI ("bundled APK" / "deployed JAR"). */
    fun label(source: Source): String = when (source) {
        Source.BUNDLED -> "bundled APK"
        Source.EXISTING_JAR -> "deployed JAR"
    }
}
