package com.droidpath.companion

import com.droidpath.companion.daemon.DaemonLauncher
import com.droidpath.companion.daemon.DaemonLoopbackClient

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            CompanionScreen(
                onSelfCheck = ::runSelfCheck,
                daemonStatus = ::daemonStatusText,
                onDaemonPing = ::pingDaemonOnce,
            )
        }
    }

    /** Runs the bundled-asset self-check against the app AssetManager. */
    private fun runSelfCheck(): SelfCheckResult =
        SelfCheck.run { name ->
            runCatching { assets.open(name).use { stream -> stream.readBytes() } }.isSuccess
        }

    /** Status label for the daemon row (reads the loopback port once). */
    private fun daemonStatusText(): String = try {
        val client = DaemonLoopbackClient()
        try {
            if (client.checkPort()) "port ${DaemonLauncher.DEFAULT_PORT} open" else "not running"
        } finally {
            client.close()
        }
    } catch (error: Exception) {
        "not running"
    }

    /** One-shot daemon ping from the UI; null when the port is closed. */
    private fun pingDaemonOnce(): Boolean? = try {
        val client = DaemonLoopbackClient()
        try {
            if (!client.checkPort()) {
                null
            } else {
                client.connect()
                client.ping()
            }
        } finally {
            client.close()
        }
    } catch (error: Exception) {
        false
    }
}
