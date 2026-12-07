package com.droidpath.companion.daemon

import java.io.File

/**
 * Describes how the on-device daemon can be started.
 *
 * Path A of ADR-001 bundles the existing daemon DEX inside the Companion APK
 * and launches it with `app_process`, the same mechanism the adb deployment
 * uses today. The only difference is the classpath: adb pushes a standalone JAR
 * while the app points at its own APK (or an extracted copy).
 */
sealed interface DaemonLaunchMode {
    /** Launch with the installed APK path as CLASSPATH (no extraction needed). */
    data object ApkClasspath : DaemonLaunchMode

    /** Launch from a DEX/JAR extracted into the app's files directory. */
    data class ExtractedDex(val dexPath: String) : DaemonLaunchMode
}

data class DaemonLaunchConfig(
    val port: Int = 27189,
    val debounceMs: Long = 20,
    val maxDepth: Int = 48,
    val heartbeatMs: Long = 5000,
    val connectRetries: Int = 8,
) {
    fun toArgumentList(mode: DaemonLaunchMode): List<String> {
        val base = mutableListOf(
            "com.shadowgraph.daemon.DaemonMain",
            "--port=$port",
            "--debounce-ms=$debounceMs",
            "--max-depth=$maxDepth",
            "--heartbeat-ms=$heartbeatMs",
            "--no-stdin-watchdog",
            "--connect-retries=$connectRetries",
        )
        return base
    }
}

/**
 * Pure command builder for launching the daemon via `app_process`.
 *
 * Kept free of Android types so it is unit-testable on the JVM.
 */
object DaemonLauncher {

    const val DAEMON_ENTRY = "com.shadowgraph.daemon.DaemonMain"
    const val DEFAULT_PORT = 27189

    /**
     * Build the `app_process` argument list for a given classpath.
     *
     * Mirrors the production invocation used by `droidpath-mcp deploy`:
     * `app_process / com.shadowgraph.daemon.DaemonMain --port=... ...`
     */
    fun buildArguments(classpath: String, config: DaemonLaunchConfig): List<String> {
        require(classpath.isNotBlank()) { "classpath must not be blank" }
        return buildList {
            add("CLASSPATH=$classpath")
            add("app_process")
            add("/")
            add(DAEMON_ENTRY)
            add("--port=${config.port}")
            add("--debounce-ms=${config.debounceMs}")
            add("--max-depth=${config.maxDepth}")
            add("--heartbeat-ms=${config.heartbeatMs}")
            add("--no-stdin-watchdog")
            add("--connect-retries=${config.connectRetries}")
        }
    }

    /**
     * Build the same launch as a single shell command (used by shell-based
     * launchers such as Shizuku's `newProcess`).
     */
    fun buildShellCommand(classpath: String, config: DaemonLaunchConfig): String {
        val args = buildArguments(classpath, config).joinToString(" ")
        return "CLASSPATH=$classpath app_process / $DAEMON_ENTRY" +
            " --port=${config.port}" +
            " --debounce-ms=${config.debounceMs}" +
            " --max-depth=${config.maxDepth}" +
            " --heartbeat-ms=${config.heartbeatMs}" +
            " --no-stdin-watchdog" +
            " --connect-retries=${config.connectRetries}"
    }

    /**
     * Extract the daemon entry point from an argument list (for logging without
     * leaking the full command).
     */
    fun entryPointOf(arguments: List<String>): String =
        arguments.firstOrNull { !it.startsWith("-") && it.contains("com.shadowgraph") } ?: ""
}
