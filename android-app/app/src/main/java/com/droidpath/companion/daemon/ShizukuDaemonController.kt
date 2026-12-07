package com.droidpath.companion.daemon

import android.content.ComponentName
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.IBinder
import rikka.shizuku.Shizuku

/**
 * Thin facade over Shizuku for starting/stopping the daemon.
 *
 * Responsibilities:
 *  - check binder availability and request the Shizuku permission;
 *  - bind the [DaemonStarterService] UserService;
 *  - forward start/stop calls once the service is connected.
 *
 * All methods are safe to call before Shizuku is ready: they return a
 * "not available" result instead of throwing.
 */
object ShizukuDaemonController {

    const val PERMISSION_REQUEST_CODE = 1001

    sealed interface Availability {
        data object NotRunning : Availability
        data object PermissionRequired : Availability
        data object Ready : Availability
    }

    @Volatile
    private var starter: IDaemonStarter? = null

    private val userServiceArgs: Shizuku.UserServiceArgs by lazy {
        Shizuku.UserServiceArgs(
            ComponentName(
                "com.droidpath.companion",
                DaemonStarterService::class.java.name,
            ),
        )
            .daemon(true)
            .processNameSuffix("daemon_starter")
            .debuggable(false)
            .version(USER_SERVICE_VERSION)
    }

    private val connection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, service: IBinder?) {
            starter = service?.let { IDaemonStarter.Stub.asInterface(it) }
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            starter = null
        }
    }

    fun availability(): Availability = when {
        !Shizuku.pingBinder() -> Availability.NotRunning
        Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED -> Availability.Ready
        else -> Availability.PermissionRequired
    }

    /** Requests the Shizuku permission if needed; true when already granted. */
    fun ensurePermission(): Boolean {
        if (!Shizuku.pingBinder()) return false
        if (Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED) return true
        Shizuku.requestPermission(PERMISSION_REQUEST_CODE)
        return false
    }

    /** Binds the UserService (idempotent enough for the UI's use). */
    fun bind() {
        if (!Shizuku.pingBinder()) return
        Shizuku.bindUserService(userServiceArgs, connection)
    }

    fun startDaemon(
        classpath: String,
        port: Int = DaemonLauncher.DEFAULT_PORT,
        relayUrl: String = "",
        deviceId: String = "",
        deviceToken: String = "",
    ): Int = starter?.startDaemon(classpath, port, relayUrl, deviceId, deviceToken) ?: ERROR_NOT_BOUND

    fun stopDaemon(): Int = starter?.stopDaemon() ?: ERROR_NOT_BOUND

    const val ERROR_NOT_BOUND = -1

    // Bump whenever the UserService AIDL or implementation changes: Shizuku
    // caches one instance per version.
    private const val USER_SERVICE_VERSION = 2
}
