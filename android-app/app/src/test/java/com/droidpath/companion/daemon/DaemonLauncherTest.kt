package com.droidpath.companion.daemon

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class DaemonLauncherTest {

    @Test
    fun `builds the same app_process invocation as the adb deployment`() {
        val config = DaemonLaunchConfig()
        val args = DaemonLauncher.buildArguments("/data/local/tmp/android-daemon.jar", config)

        assertEquals("CLASSPATH=/data/local/tmp/android-daemon.jar", args[0])
        assertEquals("app_process", args[1])
        assertEquals("/", args[2])
        assertEquals(DaemonLauncher.DAEMON_ENTRY, args[3])
        assertTrue("--port=${DaemonLauncher.DEFAULT_PORT}" in args)
        assertTrue("--no-stdin-watchdog" in args)
        assertTrue("--connect-retries=8" in args)
    }

    @Test
    fun `respects a custom port and retry count`() {
        val config = DaemonLaunchConfig(port = 27999, connectRetries = 12)
        val args = DaemonLauncher.buildArguments("base.apk", config)
        assertTrue("--port=27999" in args)
        assertTrue("--connect-retries=12" in args)
    }

    @Test
    fun `shell command contains classpath and entry point exactly once`() {
        val command = DaemonLauncher.buildShellCommand("/apex/base.apk", DaemonLaunchConfig())
        assertTrue(command.startsWith("CLASSPATH=/apex/base.apk app_process"))
        assertEquals(1, Regex(DaemonLauncher.DAEMON_ENTRY).findAll(command).count())
        assertEquals(1, command.count { it == '\n' } + 1) // single line
    }

    @Test
    fun `rejects a blank classpath`() {
        assertFailsWith<IllegalArgumentException> {
            DaemonLauncher.buildArguments("  ", DaemonLaunchConfig())
        }
    }

    @Test
    fun `exposes the entry point for logging`() {
        val args = DaemonLauncher.buildArguments("base.apk", DaemonLaunchConfig())
        assertEquals(DaemonLauncher.DAEMON_ENTRY, DaemonLauncher.entryPointOf(args))
    }
}
