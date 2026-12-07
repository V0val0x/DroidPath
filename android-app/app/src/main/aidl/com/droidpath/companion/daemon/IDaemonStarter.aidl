package com.droidpath.companion.daemon;

/**
 * Runs inside the Shizuku server process (shell UID) so the daemon can obtain
 * UiAutomation privileges without root or a computer.
 */
interface IDaemonStarter {
    /** Starts the daemon; returns the shell exit code (0 on success). */
    int startDaemon(String classpath, int port);

    /** Stops any running daemon; returns the shell exit code. */
    int stopDaemon();
}
