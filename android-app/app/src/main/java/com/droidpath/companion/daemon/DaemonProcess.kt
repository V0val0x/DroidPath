package com.droidpath.companion.daemon

import android.content.Context
import android.os.Build
import java.io.File

/**
 * Starts and supervises the on-device daemon via shell-level `app_process`.
 *
 * Phase 1 (developer bridge, no Shizuku required): when the user has already
 * run `droidpath-mcp deploy` from a laptop, the JAR at
 * `/data/local/tmp/android-daemon.jar` exists and any shell-privileged context
 * can launch it. On a device with Shizuku the same code path runs from the app;
 * over plain adb it runs from a host command. The invocation itself is
 * identical to the CLI deployment, so protocol parity is guaranteed by
 * construction.
 */
class DaemonProcess(
    private val shellCommandRunner: (command: String) -> Int,
    private val isFile: (path: String) -> Boolean = { File(it).isFile },
) {

    sealed class State {
        data object NotRunning : State()
        data class Running(val source: DaemonClasspathResolver.Source) : State()
        data class Failed(val reason: String) : State()
    }

    var state: State = State.NotRunning
        private set

    /**
     * Attempt to start the daemon with the resolved classpath.
     * Returns the new state.
     */
    fun start(context: Context, config: DaemonLaunchConfig = DaemonLaunchConfig()): State {
        val resolved = DaemonClasspathResolver.resolve(context)
            ?: return State.Failed("no daemon classpath found (deploy the daemon or bundle the DEX)").also { state = it }

        if (!isFile(resolved.classpath)) {
            return State.Failed("classpath missing: ${resolved.classpath}").also { state = it }
        }

        val command = DaemonLauncher.buildShellCommand(resolved.classpath, config)
        val exitCode = shellCommandRunner(
            command + " </dev/null >/dev/null 2>&1 &"
        )
        return if (exitCode == 0) {
            State.Running(resolved.source).also { state = it }
        } else {
            State.Failed("launcher exited with $exitCode").also { state = it }
        }
    }

    /** True when a daemon process is currently alive on the device. */
    fun isAlive(): Boolean =
        try {
            val process = ProcessBuilder("sh", "-c", "pgrep -f '[c]om.shadowgraph.daemon.DaemonMain'")
                .redirectErrorStream(true)
                .start()
            process.waitFor() == 0
        } catch (error: Exception) {
            false
        }

    fun stop(): State {
        shellCommandRunner("pkill -f '[c]om.shadowgraph.daemon.DaemonMain' || true")
        state = State.NotRunning
        return state
    }

    companion object {
        /** Device fingerprint for status reporting. */
        fun deviceSummary(): String =
            "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})"
    }
}
