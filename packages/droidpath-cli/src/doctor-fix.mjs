import { validateSerial } from "./adb.mjs";

// Safe, reversible fixes for `droidpath doctor --fix`.
//
// Allowed actions: start the adb server, set an adb forward for the daemon
// port. Everything else is printed as a command for the user to run.
// Nothing here installs packages, changes device settings, or confirms
// hazardous actions.

const DAEMON_PGREP = "pgrep -f '[c]om.shadowgraph.daemon.DaemonMain' >/dev/null 2>&1 && echo RUNNING";

export function adbInstallCommand(platform) {
  if (platform === "darwin") return "brew install --cask android-platform-tools";
  if (platform === "win32") return "winget install Google.PlatformTools";
  return "sudo apt install adb   (or your distro's android-tools package)";
}

/**
 * @param {object} p
 * @param {string|null} p.adbPath
 * @param {Array<{serial:string}>} p.devices
 * @param {boolean} p.serverError  listing devices failed (adb server not running)
 * @param {number} p.port          daemon port (0 = dynamic, nothing to forward)
 * @param {boolean} p.tcpReachable
 * @param {string|null} p.serial   requested device serial
 * @param {(args:string[])=>string} p.execAdb
 * @param {()=>Array} p.listDevices
 * @param {(host:string,port:number,ms:number)=>Promise<boolean>} p.checkTcpPort
 * @param {string} p.platform
 * @returns {Promise<Array<{id:string,status:string,message:string,command?:string}>>}
 */
export async function runDoctorFixes({
  adbPath,
  devices,
  serverError,
  port,
  tcpReachable,
  serial,
  execAdb,
  listDevices,
  checkTcpPort,
  platform,
}) {
  const fixes = [];

  if (!adbPath) {
    const command = adbInstallCommand(platform);
    fixes.push({
      id: "adb-install",
      status: "manual",
      message: "adb was not found. Install Android platform tools, then run doctor again.",
      command,
    });
    return fixes;
  }

  let currentDevices = devices;
  if (serverError) {
    try {
      execAdb(["start-server"]);
    } catch (error) {
      fixes.push({
        id: "adb-server",
        status: "failed",
        message: `Could not start the adb server: ${error.message}`,
        command: "adb start-server",
      });
      return fixes;
    }
    fixes.push({
      id: "adb-server",
      status: "applied",
      message: "Started the adb server.",
      command: "adb start-server",
    });
    try {
      currentDevices = listDevices();
    } catch (error) {
      fixes.push({
        id: "device-list",
        status: "failed",
        message: `Started the adb server, but listing devices failed: ${error.message}`,
        command: "adb devices -l",
      });
      return fixes;
    }
  }

  if (currentDevices.length === 0) {
    fixes.push({
      id: "device",
      status: "manual",
      message:
        "No authorized device. Enable Developer options and USB debugging, connect the phone, and approve the prompt on it. For Wi-Fi: Developer options > Wireless debugging > Pair device with pairing code, then run `adb pair <ip:port>` yourself. Or use the Companion app: see docs/companion/README.md.",
      command: "adb devices -l",
    });
    return fixes;
  }

  if (tcpReachable) {
    fixes.push({ id: "adb-forward", status: "not_needed", message: "Daemon already reachable. Nothing to fix." });
    return fixes;
  }

  if (!(port > 0)) {
    fixes.push({
      id: "adb-forward",
      status: "not_needed",
      message: "Daemon port is dynamic (0). `droidpath start` picks and forwards a port.",
    });
    return fixes;
  }

  const target = serial || currentDevices[0].serial;
  if (!serial && currentDevices.length > 1) {
    fixes.push({
      id: "device-choice",
      status: "manual",
      message: `Several devices are attached and no --serial was given. Using ${target}. Pass --serial <serial> to pick another, so the adb forward does not replace another phone's.`,
      command: "adb devices -l",
    });
  }
  if (!validateSerial(target)) {
    fixes.push({
      id: "serial",
      status: "failed",
      message: "Invalid device serial. Skipped the fix. Use a serial from `adb devices -l`.",
    });
    return fixes;
  }
  let onDevice = false;
  try {
    onDevice = execAdb(["-s", target, "shell", DAEMON_PGREP]).includes("RUNNING");
  } catch {
    onDevice = false;
  }
  if (!onDevice) {
    fixes.push({
      id: "daemon",
      status: "manual",
      message: "The daemon is not running on the device. Start it with the command below.",
      command: "droidpath start",
    });
    return fixes;
  }

  const forwardArgs = ["-s", target, "forward", `tcp:${port}`, `tcp:${port}`];
  const forwardCmd = `adb ${forwardArgs.join(" ")}`;
  try {
    execAdb(forwardArgs);
    const ok = await checkTcpPort("127.0.0.1", port, 350);
    fixes.push({
      id: "adb-forward",
      status: ok ? "applied" : "failed",
      message: ok
        ? `Set adb forward tcp:${port}. Daemon is reachable.`
        : `Set adb forward tcp:${port}, but the daemon still does not answer. Try \`droidpath start\`.`,
      command: forwardCmd,
    });
  } catch (error) {
    fixes.push({
      id: "adb-forward",
      status: "failed",
      message: `Could not set adb forward: ${error.message}`,
      command: forwardCmd,
    });
  }
  return fixes;
}

export function formatFixLines(fixes) {
  const icon = { applied: "✅", not_needed: "✓", manual: "👉", failed: "❌" };
  const lines = ["Fix:"];
  const applied = fixes.some((f) => f.status === "applied");
  for (const f of fixes) {
    lines.push(`  ${icon[f.status] || "-"} ${f.message}`);
    if (f.command && f.status !== "not_needed") lines.push(`      ${f.command}`);
  }
  if (applied) lines.push("  Run `droidpath doctor` again to confirm.");
  return lines;
}
