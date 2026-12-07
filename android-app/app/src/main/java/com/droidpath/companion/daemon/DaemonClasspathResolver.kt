package com.droidpath.companion.daemon

import android.content.Context
import java.io.File

/**
 * Where the Companion can find a daemon classpath to launch.
 *
 * The daemon DEX is not yet bundled into the APK (that lands with the Shizuku
 * integration, which also extracts it). Until then the app offers the two
 * launch sources that exist today:
 *
 * - [Source.EXISTING_JAR]: the JAR already pushed by `droidpath-mcp deploy`
 *   at `/data/local/tmp/android-daemon.jar`. This is the "developer bridge":
 *   a laptop-deployed daemon works with the app immediately, without Shizuku.
 * - [Source.APK]: the app's own APK path. Once the daemon DEX is bundled, the
 *   app becomes self-contained (Path A of ADR-001).
 */
object DaemonClasspathResolver {

    private val DEPLOYED_JAR = "/data/local/tmp/android-daemon.jar"

    enum class Source { EXISTING_JAR, APK }

    data class Resolved(val source: Source, val classpath: String)

    fun resolve(context: Context): Resolved? {
        val deployed = File(DEPLOYED_JAR)
        if (deployed.isFile) {
            return Resolved(Source.EXISTING_JAR, DEPLOYED_JAR)
        }
        // APK classpath only becomes valid once the daemon DEX is bundled.
        return null
    }

    /** Human-readable label for the UI ("existing JAR" / "bundled APK"). */
    fun label(source: Source): String = when (source) {
        Source.EXISTING_JAR -> "existing JAR"
        Source.APK -> "bundled APK"
    }
}
