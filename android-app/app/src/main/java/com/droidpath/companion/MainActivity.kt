package com.droidpath.companion

import com.droidpath.companion.daemon.DaemonLauncher
import com.droidpath.companion.daemon.DaemonLoopbackClient
import com.droidpath.companion.daemon.DaemonProbe

import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.droidpath.companion.daemon.DaemonService
import com.droidpath.companion.daemon.ShizukuDaemonController
import rikka.shizuku.Shizuku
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

        // Shizuku grants shell-level access through its own dialog; the result
        // arrives here rather than through onActivityResult.
        Shizuku.addRequestPermissionResultListener { requestCode, grantResult ->
            if (requestCode == ShizukuDaemonController.PERMISSION_REQUEST_CODE &&
                grantResult == PackageManager.PERMISSION_GRANTED
            ) {
                ShizukuDaemonController.bind()
            }
        }
        setContent {
            // Daemon reachability is probed off the main thread: loopback
            // sockets are still NetworkOnMainThreadException on Android 17.
            var daemonProbe by remember { mutableStateOf<DaemonProbe?>(null) }
            // Keep the status live while the screen is visible: the daemon can
            // be started or stopped from this same screen.
            LaunchedEffect(Unit) {
                while (true) {
                    daemonProbe = withContext(Dispatchers.IO) { probeDaemonOnce() }
                    kotlinx.coroutines.delay(2000)
                }
            }
            CompanionScreen(
                onSelfCheck = ::runSelfCheck,
                daemonStatus = ::daemonStatusText,
                daemonPingResult = daemonProbe?.pong,
                daemonNodeCount = daemonProbe?.nodeCount,
                onStartDaemon = ::startDaemon,
                onStopDaemon = ::stopDaemon,
                shizukuStatus = ::shizukuStatusText,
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

    /** One on-device round trip; null when the daemon port is closed. */
    private fun probeDaemonOnce(): DaemonProbe? = try {
        val client = DaemonLoopbackClient()
        try {
            if (!client.checkPort()) {
                android.util.Log.w(TAG, "daemon port closed")
                null
            } else {
                val hello = client.connect()
                val pong = client.ping()
                android.util.Log.i(
                    TAG,
                    "daemon round trip: pong=$pong nodes=${hello.snapshotNodeCount} v=${hello.daemonVersion}",
                )
                DaemonProbe(pong, hello.snapshotNodeCount)
            }
        } finally {
            client.close()
        }
    } catch (error: Exception) {
        android.util.Log.w(TAG, "daemon probe failed", error)
        null
    }

    /** Requests Shizuku access if needed, then starts the foreground service. */
    private fun startDaemon() {
        ShizukuDaemonController.ensurePermission()
        DaemonService.start(this)
    }

    private fun stopDaemon() {
        DaemonService.stop(this)
    }

    private fun shizukuStatusText(): String = when (ShizukuDaemonController.availability()) {
        ShizukuDaemonController.Availability.NotRunning -> "not running"
        ShizukuDaemonController.Availability.PermissionRequired -> "permission required"
        ShizukuDaemonController.Availability.Ready -> "ready"
    }

    private companion object {
        const val TAG = "DroidPathCompanion"
    }
}
