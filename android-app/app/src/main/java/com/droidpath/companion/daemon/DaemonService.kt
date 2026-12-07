package com.droidpath.companion.daemon

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import com.droidpath.companion.MainActivity
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/**
 * Owns the daemon lifecycle inside the app (ADR-001, phase 1).
 *
 * The daemon itself must run with shell UID to obtain UiAutomation, so this
 * service delegates the launch to [ShizukuDaemonController] (a Shizuku
 * UserService). The foreground service keeps the Companion alive, shows the
 * state, and restarts the daemon when its loopback port disappears.
 */
class DaemonService : Service() {

    private val executor: ScheduledExecutorService =
        Executors.newSingleThreadScheduledExecutor { runnable ->
            Thread(runnable, "companion-daemon").apply { isDaemon = true }
        }

    override fun onCreate() {
        super.onCreate()
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                // Stop synchronously: stopSelf() shuts the executor down, so a
                // queued stop task could be cancelled before it runs.
                ShizukuDaemonController.stopDaemon()
                updateNotification("daemon stopped")
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            else -> {
                startForeground(NOTIFICATION_ID, buildNotification("starting daemon"))
                val restart = intent?.action == ACTION_RESTART
                executor.execute {
                    if (restart) {
                        ShizukuDaemonController.stopDaemon()
                        Thread.sleep(RESTART_SETTLE_MS)
                    }
                    startDaemon()
                }
                scheduleWatchdog()
                return START_STICKY
            }
        }
    }

    private fun startDaemon() {
        // Idempotent: never launch a second daemon on the same loopback port.
        if (DaemonLoopbackClient().checkPort()) {
            updateNotification("daemon running")
            return
        }
        val resolved = DaemonClasspathResolver.resolve(this)
        if (resolved == null) {
            updateNotification("daemon classpath not found")
            return
        }
        when (ShizukuDaemonController.availability()) {
            ShizukuDaemonController.Availability.NotRunning ->
                updateNotification("Shizuku is not running")
            ShizukuDaemonController.Availability.PermissionRequired ->
                updateNotification("Shizuku permission required")
            ShizukuDaemonController.Availability.Ready -> {
                ShizukuDaemonController.bind()
                val deadline = System.currentTimeMillis() + BIND_TIMEOUT_MS
                val relay = com.droidpath.companion.relay.RelaySettings(this).load()
                while (System.currentTimeMillis() < deadline) {
                    val code = ShizukuDaemonController.startDaemon(
                        classpath = resolved.classpath,
                        relayUrl = if (relay.isConfigured) relay.relayUrl else "",
                        deviceId = relay.deviceId,
                        deviceToken = relay.deviceToken,
                    )
                    if (code == 0) {
                        updateNotification("daemon running (${DaemonClasspathResolver.label(resolved.source)})")
                        return
                    }
                    Thread.sleep(BIND_RETRY_MS)
                }
                updateNotification("daemon start failed")
            }
        }
    }

    private fun scheduleWatchdog() {
        executor.scheduleWithFixedDelay(
            {
                if (!DaemonLoopbackClient().checkPort()) {
                    startDaemon()
                }
            },
            WATCHDOG_INITIAL_DELAY_SECONDS,
            WATCHDOG_PERIOD_SECONDS,
            TimeUnit.SECONDS,
        )
    }

    override fun onDestroy() {
        executor.shutdownNow()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun createChannel() {
        val channel = NotificationChannel(
            CHANNEL_ID,
            "DroidPath daemon",
            NotificationManager.IMPORTANCE_LOW,
        ).apply {
            description = "Keeps the on-device DroidPath daemon running"
            setShowBadge(false)
        }
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    private fun buildNotification(text: String): Notification {
        val openApp = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val stop = PendingIntent.getService(
            this,
            1,
            Intent(this, DaemonService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("DroidPath Companion")
            .setContentText(text)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setOngoing(true)
            .setContentIntent(openApp)
            .addAction(Notification.Action.Builder(null, "Stop daemon", stop).build())
            .build()
    }

    private fun updateNotification(text: String) {
        getSystemService(NotificationManager::class.java)
            .notify(NOTIFICATION_ID, buildNotification(text))
    }

    companion object {
        const val ACTION_START = "com.droidpath.companion.START_DAEMON"
        const val ACTION_STOP = "com.droidpath.companion.STOP_DAEMON"
        const val ACTION_RESTART = "com.droidpath.companion.RESTART_DAEMON"
        private const val RESTART_SETTLE_MS = 500L
        private const val CHANNEL_ID = "droidpath-daemon"
        private const val NOTIFICATION_ID = 27189
        private const val WATCHDOG_INITIAL_DELAY_SECONDS = 10L
        private const val WATCHDOG_PERIOD_SECONDS = 15L
        private const val BIND_TIMEOUT_MS = 3_000L
        private const val BIND_RETRY_MS = 150L

        fun start(context: Context) {
            val intent = Intent(context, DaemonService::class.java).setAction(ACTION_START)
            context.startForegroundService(intent)
        }

        /** Restarts the daemon so it picks up new relay settings. */
        fun restart(context: Context) {
            val intent = Intent(context, DaemonService::class.java).setAction(ACTION_RESTART)
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            val intent = Intent(context, DaemonService::class.java).setAction(ACTION_STOP)
            context.startService(intent)
        }
    }
}
