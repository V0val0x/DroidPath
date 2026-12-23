import { spawnSync } from "node:child_process";
import net from "node:net";

import {
  adbMissingMessage,
  allocateEphemeralPort,
  deployDaemon,
  listBlockedDevices,
  listDevices,
  resolveAdbPath,
  runAdb,
} from "./adb.mjs";
import { downloadNativeBinary, resolveMcpBinaryPath } from "./binary-resolver.mjs";

// `droidpath quickstart`: everything a first recipe needs, one line per part,
// then the exact commands to type. It downloads the server when it is missing
// (SHA-256 checked) and starts the on-device helper. It installs no packages,
// changes no device settings and never picks one of several devices by itself.

const DEFAULT_PORT = 27189;

/** Serial that owns the adb forward of a local port, or null. */
export function forwardOwner(listing, port) {
  for (const line of String(listing || "").split(/\r?\n/)) {
    const [serial, local] = line.trim().split(/\s+/);
    if (local === `tcp:${port}`) return serial;
  }
  return null;
}

/** A local port an earlier run already forwarded to the helper of this device, or null. */
export function earlierPort(listing, serial) {
  for (const line of String(listing || "").split(/\r?\n/)) {
    const match = /^(\S+)\s+tcp:(\d+)\s+tcp:(\d+)$/.exec(line.trim());
    if (match && match[1] === serial && match[2] === match[3]) return Number(match[2]);
  }
  return null;
}

function portIsFree(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.listen(port, "127.0.0.1", () => server.close(() => resolve(true)));
  });
}

/** Is the SDK there, and new enough to record? "ok", "missing", "old" or "no-python". */
export function checkPythonSdk(candidates, run = spawnSync) {
  for (const { command, args } of candidates) {
    const done = run(command, [...args, "-m", "droidpath", "record", "--help"], {
      encoding: "utf8",
      timeout: 20000,
      windowsHide: true,
    });
    if (done.error) continue;
    const python = [command, ...args].join(" ");
    if (done.status === 0) return { state: "ok", python };
    return { state: /invalid choice/.test(done.stderr || "") ? "old" : "missing", python };
  }
  return { state: "no-python", python: null };
}

/** Recipes need the short screen text, which servers up to 2.6.0 do not have. */
export function serverSupportsRecipes(binary, run = spawnSync) {
  const done = run(binary, ["schemas", "--format", "mcp"], {
    encoding: "utf8",
    timeout: 20000,
    windowsHide: true,
    maxBuffer: 16 * 1024 * 1024,
  });
  return !done.error && done.status === 0 && done.stdout.includes('"include_screen"');
}

export function venvCommands(platform) {
  return platform === "win32"
    ? ["py -3 -m venv .venv", ".venv\\Scripts\\activate", "python -m pip install droidpath"]
    : ["python3 -m venv .venv", ". .venv/bin/activate", "python3 -m pip install droidpath"];
}

export function nextCommands({ python, serial, port }) {
  const device = `--serial ${serial}${port === DEFAULT_PORT ? "" : ` --daemon-port ${port}`}`;
  return [
    `${python} -m droidpath record battery.json --goal "Open the Battery page" ${device} --do "launch com.android.settings" --do "tap Battery"`,
    `${python} -m droidpath run-recipe battery.json ${device}`,
    `${python} -m droidpath export-test battery.json -o test_battery.py`,
  ];
}

export async function runQuickstart({
  flags,
  jarPath,
  python,
  cliVersion,
  out,
  platform = process.platform,
  env = process.env,
  adbPath = resolveAdbPath(),
  devicesFn = () => listDevices({ adbPath }),
  blockedFn = () => listBlockedDevices({ adbPath }),
  forwardsFn = () => runAdb(["forward", "--list"], { adbPath }),
  portFree = portIsFree,
  freePort = allocateEphemeralPort,
  deploy = deployDaemon,
  findBinary = resolveMcpBinaryPath,
  download = downloadNativeBinary,
  run = spawnSync,
}) {
  out(`DroidPath quickstart v${cliVersion}`);
  const stop = (lines) => {
    for (const line of lines) out(line);
    out("Then run `droidpath quickstart` again.");
    return 1;
  };

  if (!adbPath) return stop(["  ❌ adb", ...adbMissingMessage().split("\n").map((l) => `     ${l}`)]);
  out(`  ✅ adb: ${adbPath}`);

  const devices = devicesFn();
  if (devices.length === 0) {
    const blocked = blockedFn();
    return stop([
      "  ❌ device",
      ...(blocked.length > 0
        ? blocked.map((d) => `     ${d.serial} is ${d.state}: ${d.advice}`)
        : [
            "     No phone or emulator found. On the phone: Settings > About phone, tap Build number",
            "     seven times, then System > Developer options > USB debugging. Or start an emulator.",
          ]),
    ]);
  }
  const wanted = flags.serial || env.ANDROID_SERIAL || null;
  const device = wanted ? devices.find((d) => d.serial === wanted) : devices[0];
  if (!device || (!wanted && devices.length > 1)) {
    return stop([
      `  ❌ device: ${device ? "several are attached, so name one" : `${wanted} is not attached`}`,
      ...devices.map((d) => `     droidpath quickstart --serial ${d.serial}   (${d.model})`),
    ]);
  }
  out(`  ✅ device: ${device.model} (${device.serial})`);

  let binary = findBinary();
  if (!binary) {
    binary = await download({
      allowUnverified: flags.allowUnverified,
      logger: (message) => out(`     ${message}`),
    });
  }
  const serverOk = serverSupportsRecipes(binary, run);
  out(`  ${serverOk ? "✅" : "❌"} server: ${binary}`);
  if (!serverOk) {
    out("     It does not start, or it is too old for recipes. Delete it and run quickstart again to get");
    out("     the current release, or set DROIDPATH_MCP_BIN to a newer build.");
  }

  // Another device's forward on this port would be taken over without a word.
  let port = flags.daemonPort;
  const forwards = forwardsFn();
  const owner = forwardOwner(forwards, port);
  if (port === 0 || (owner ? owner !== device.serial : !(await portFree(port)))) {
    const taken = port;
    port = earlierPort(forwards, device.serial) ?? (await freePort());
    if (taken) out(`     Port ${taken} is in use${owner ? ` by ${owner}` : ""}; using ${port}.`);
  }
  await deploy({ serial: device.serial, port, jarPath, adbPath });
  out(`  ✅ helper on the device: running, local port ${port}`);

  const sdk = checkPythonSdk(python, run);
  const sdkOk = sdk.state === "ok";
  if (sdkOk) {
    out("  ✅ Python SDK");
  } else if (sdk.state === "old") {
    out("  ❌ Python SDK: too old for recipes");
    out(`     ${sdk.python} -m pip install --upgrade droidpath`);
  } else {
    out(`  ❌ Python SDK: ${sdk.state === "no-python" ? "Python 3.9+ was not found" : "not installed"}`);
    for (const command of venvCommands(platform)) out(`     ${command}`);
  }
  if (!serverOk || !sdkOk) return stop([]);

  const [record, replay, exported] = nextCommands({ python: sdk.python, serial: device.serial, port });
  out("");
  out("Ready. Your first recipe (use the labels your phone shows):");
  out(`  1. Do a task once and save it:\n     ${record}`);
  out(`  2. Repeat it, checked, with no model:\n     ${replay}`);
  out(`  3. Turn it into a pytest file:\n     ${exported}`);
  out("Leave out the --do parts to go step by step.");
  out("Guide: https://github.com/V0val0x/DroidPath/blob/main/docs/quickstart-recipes.md");
  return 0;
}
