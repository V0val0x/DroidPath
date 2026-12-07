package com.droidpath.companion.daemon

/**
 * Shizuku UserService: runs in the Shizuku server process with shell UID.
 *
 * Shizuku instantiates this class inside its own process and expects an
 * IBinder, so it extends the AIDL Stub directly instead of android.app.Service.
 * This is the only place in the app that may launch `app_process` for the
 * daemon, because UiAutomation requires shell or accessibility privileges.
 */
class DaemonStarterService : IDaemonStarter.Stub() {

    override fun startDaemon(
        classpath: String,
        port: Int,
        relayUrl: String,
        deviceId: String,
        deviceToken: String,
    ): Int {
        val quoted = classpath.replace("'", "'\\''")
        val command = buildString {
            append("CLASSPATH='").append(quoted).append("' ")
            append("nohup app_process / ").append(DaemonLauncher.DAEMON_ENTRY).append(' ')
            append("--port=").append(port).append(' ')
            append("--no-stdin-watchdog ")
            append("--connect-retries=8 ")
            if (relayUrl.isNotBlank()) {
                append("--relay=").append(shellQuote(relayUrl)).append(' ')
                append("--device-id=").append(shellQuote(deviceId)).append(' ')
                append("--relay-token=").append(shellQuote(deviceToken)).append(' ')
            }
            append("</dev/null >/data/local/tmp/companion-daemon.log 2>&1 &")
        }
        val process = Runtime.getRuntime().exec(arrayOf("sh", "-c", command))
        return process.waitFor()
    }

    private fun shellQuote(value: String): String =
        "'" + value.replace("'", "'\\''") + "'"

    override fun stopDaemon(): Int {
        val process = Runtime.getRuntime()
            .exec(arrayOf("sh", "-c", "pkill -f '[c]om.shadowgraph.daemon.DaemonMain' || true"))
        return process.waitFor()
    }
}
