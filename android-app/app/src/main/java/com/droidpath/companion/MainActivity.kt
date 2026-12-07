package com.droidpath.companion

import com.droidpath.companion.daemon.DaemonLauncher
import com.droidpath.companion.daemon.DaemonLoopbackClient

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            // Daemon reachability is probed off the main thread: loopback
            // sockets are still NetworkOnMainThreadException on Android 17.
            var daemonPinged by remember { mutableStateOf<Boolean?>(null) }
            LaunchedEffect(Unit) {
                daemonPinged = withContext(Dispatchers.IO) { pingDaemonOnce() }
            }
            CompanionScreen(
                onSelfCheck = ::runSelfCheck,
                daemonStatus = ::daemonStatusText,
                onDaemonPing = { daemonPinged },
            )
        }
    }

    /** Called from Dispatchers.IO; never from the UI thread. */
    @Suppress("unused")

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

    /** One-shot daemon ping; null when the port is closed. */
    private fun pingDaemonOnce(): Boolean? = try {
        val client = DaemonLoopbackClient()
        try {
            if (!client.checkPort()) {
                android.util.Log.w(TAG, "daemon port closed")
                null
            } else {
                val hello = client.connect()
                android.util.Log.i(TAG, "daemon hello: sdk=${hello.sdkInt} model=${hello.deviceModel} v=${hello.daemonVersion}")
                val pong = client.ping()
                android.util.Log.i(TAG, "daemon ping result: $pong")
                pong
            }
        } finally {
            client.close()
        }
    } catch (error: Exception) {
        android.util.Log.w(TAG, "daemon ping failed", error)
        false
    }

    private companion object {
        const val TAG = "DroidPathCompanion"
    }
}
