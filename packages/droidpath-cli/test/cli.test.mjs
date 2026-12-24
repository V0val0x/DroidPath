import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { EventEmitter } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const __testDir = path.dirname(fileURLToPath(import.meta.url));

import {
  allocateEphemeralPort,
  bundledDaemonJarPath,
  checkTcpPort,
  deployDaemon,
  parseBlockedDevices,
  parseDevicesOutput,
  sha256File,
  validateSerial,
} from "../src/adb.mjs";
import {
  downloadNativeBinary,
  parseChecksumsManifest,
  releaseAssetName,
  resolveMcpBinaryPath,
  verifySha256Buffer,
} from "../src/binary-resolver.mjs";
import {
  expandClients,
  parseCliArgs,
  pythonCandidates,
  runCli,
  runExportTest,
  usageText,
} from "../src/index.mjs";
import { runQuickstart } from "../src/quickstart.mjs";
import {
  RULES_END_MARKER,
  RULES_START_MARKER,
  buildCompactLocalSystemPrompt,
  buildMcpServerEntry,
  buildOpenAIToolSchemas,
  configureMcpClient,
  defaultCliScriptPath,
  installAgentRulesFile,
  installLocalAiBundle,
  loadCanonicalAgentRules,
  resolveClientConfigPath,
  resolveClientRulesPaths,
} from "../src/mcp-config.mjs";

test("validateSerial rejects command injection and flags", () => {
  assert.equal(validateSerial("00000TEST00000"), true);
  assert.equal(validateSerial("192.168.1.42:5555"), true);
  assert.equal(validateSerial("adb-6106-abc._tls-connect"), true);

  assert.equal(validateSerial(""), false);
  assert.equal(validateSerial("-s"), false);
  assert.equal(validateSerial("6106; rm -rf /"), false);
  assert.equal(validateSerial("serial with spaces"), false);
});

test("parseDevicesOutput extracts USB and Wi-Fi devices while skipping offline", () => {
  const sample = `
* daemon started successfully
List of devices attached
00000TEST00000         device usb:1-1 product:stallion model:Pixel_10a device:stallion transport_id:4
192.168.1.80:5555      device product:panther model:Pixel_7 device:panther transport_id:5
offline_serial         offline transport_id:6
`;
  const devices = parseDevicesOutput(sample);
  assert.equal(devices.length, 2);
  assert.deepEqual(devices[0], {
    serial: "00000TEST00000",
    model: "Pixel 10a",
    isWireless: false,
  });
  assert.deepEqual(devices[1], {
    serial: "192.168.1.80:5555",
    model: "Pixel 7",
    isWireless: true,
  });
});

test("bundled android-daemon.jar exists and is a valid ZIP/DEX archive", () => {
  const jarPath = bundledDaemonJarPath();
  assert.ok(jarPath, "Expected bundled android-daemon.jar to resolve");
  assert.equal(existsSync(jarPath), true);
  const bytes = readFileSync(jarPath);
  // ZIP magic bytes PK\x03\x04
  assert.equal(bytes[0], 0x50);
  assert.equal(bytes[1], 0x4b);
  assert.equal(bytes[2], 0x03);
  assert.equal(bytes[3], 0x04);
  assert.ok(bytes.length > 100_000, "Expected compiled single-DEX JAR > 100KB");
});

test("deployDaemon caches SHA-256 push, sets adb forward, launches app_process and checks READY", async () => {
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-cli-deploy-"));
  const fakeJar = path.join(tmpDir, "android-daemon.jar");
  writeFileSync(fakeJar, Buffer.from("PK\x03\x04fake-dex-payload"));
  const expectedSha = sha256File(fakeJar);

  // Case 1: Remote SHA empty -> must adb push, forward, launch, and report READY
  const calls1 = [];
  const res1 = await deployDaemon({
    serial: "00000TEST00000",
    port: 27189,
    jarPath: fakeJar,
    adbPath: "/fake/adb",
    execAdb: (args) => {
      calls1.push(args);
      const joined = args.join(" ");
      if (joined.includes("sha256sum")) return "";
      if (joined.includes("SHADOWGRAPH_DAEMON_READY")) return "READY\n";
      return "";
    },
  });
  assert.equal(res1.pushed, true);
  assert.equal(res1.ready, true);
  assert.equal(res1.sha256, expectedSha);
  assert.ok(calls1.some((c) => c.includes("push")));
  assert.ok(calls1.some((c) => c.includes("forward") && c.includes("tcp:27189")));
  assert.ok(calls1.some((c) => c.join(" ").includes("com.shadowgraph.daemon.DaemonMain")));

  // Case 2: Remote SHA matches -> must SKIP adb push!
  const calls2 = [];
  const res2 = await deployDaemon({
    serial: "00000TEST00000",
    port: 27189,
    jarPath: fakeJar,
    adbPath: "/fake/adb",
    execAdb: (args) => {
      calls2.push(args);
      const joined = args.join(" ");
      if (joined.includes("sha256sum")) return `${expectedSha}  /data/local/tmp/android-daemon.jar\n`;
      if (joined.includes("SHADOWGRAPH_DAEMON_READY")) return "READY\n";
      return "";
    },
  });
  assert.equal(res2.pushed, false);
  assert.equal(res2.ready, true);
  assert.ok(!calls2.some((c) => c.includes("push")), "Should skip adb push when SHA-256 matches");

  // Case 3: Fatal startup error surfaces immediately with remote log
  await assert.rejects(
    () =>
      deployDaemon({
        serial: "00000TEST00000",
        port: 27189,
        jarPath: fakeJar,
        adbPath: "/fake/adb",
        execAdb: (args) => {
          const joined = args.join(" ");
          if (joined.includes("sha256sum")) return `${expectedSha}  /data/local/tmp/android-daemon.jar`;
          if (joined.includes("SHADOWGRAPH_DAEMON_READY")) return "FAILED\n";
          if (joined.includes("cat ")) return "Fatal startup error: BindException\n";
          return "";
        },
      }),
    /BindException/
  );

  rmSync(tmpDir, { recursive: true, force: true });
});

test("configureMcpClient safely merges Cursor & Claude Desktop configs across platforms and refuses corrupt JSON", () => {
  // Verify cross-platform config path resolution
  assert.equal(
    resolveClientConfigPath("claude", { platform: "darwin", homeDir: "/Users/dev" }),
    "/Users/dev/Library/Application Support/Claude/claude_desktop_config.json"
  );
  assert.equal(
    resolveClientConfigPath("claude", {
      platform: "win32",
      homeDir: "C:\\Users\\dev",
      env: { APPDATA: "C:\\Users\\dev\\AppData\\Roaming" },
    }),
    path.win32.join("C:\\Users\\dev\\AppData\\Roaming", "Claude", "claude_desktop_config.json")
  );
  assert.equal(
    resolveClientConfigPath("claude", { platform: "linux", homeDir: "/home/dev" }),
    "/home/dev/.config/Claude/claude_desktop_config.json"
  );

  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-mcp-cfg-"));
  const cfgPath = path.join(tmpDir, "mcp.json");

  // Pre-existing MCP server must be preserved!
  writeFileSync(
    cfgPath,
    JSON.stringify({ mcpServers: { existing: { command: "echo", args: ["hi"] } }, customKey: 42 })
  );

  const entry = buildMcpServerEntry({
    mode: "stdio",
    binaryPath: "/home/dev/.droidpath/bin/droidpath-mcp",
    jarPath: "/home/dev/.droidpath/share/android-daemon.jar",
  });

  // Dry run must NOT modify disk
  const dry = configureMcpClient({ client: "cursor", configPath: cfgPath, entry, dryRun: true });
  assert.equal(dry.changed, true);
  assert.equal(JSON.parse(readFileSync(cfgPath, "utf8")).mcpServers.droidpath, undefined);

  // Real write merges atomically
  const applied = configureMcpClient({ client: "cursor", configPath: cfgPath, entry, dryRun: false });
  assert.equal(applied.changed, true);
  const saved = JSON.parse(readFileSync(cfgPath, "utf8"));
  assert.equal(saved.customKey, 42);
  assert.deepEqual(saved.mcpServers.existing, { command: "echo", args: ["hi"] });
  assert.deepEqual(saved.mcpServers.droidpath, entry);

  // Second apply is idempotent
  const second = configureMcpClient({ client: "cursor", configPath: cfgPath, entry, dryRun: false });
  assert.equal(second.changed, false);

  // Corrupt JSON must NOT be overwritten
  const badPath = path.join(tmpDir, "corrupt.json");
  writeFileSync(badPath, "{ not valid json");
  assert.throws(
    () => configureMcpClient({ client: "cursor", configPath: badPath, entry }),
    /Refusing to overwrite invalid JSON/
  );

  rmSync(tmpDir, { recursive: true, force: true });
});

test("releaseAssetName covers all 6 desktop targets and CLI parses flags cleanly", () => {
  assert.equal(releaseAssetName("darwin", "arm64"), "droidpath-mcp-aarch64-apple-darwin");
  assert.equal(releaseAssetName("darwin", "x64"), "droidpath-mcp-x86_64-apple-darwin");
  assert.equal(releaseAssetName("linux", "x64"), "droidpath-mcp-x86_64-unknown-linux-gnu");
  assert.equal(releaseAssetName("linux", "arm64"), "droidpath-mcp-aarch64-unknown-linux-gnu");
  assert.equal(releaseAssetName("win32", "x64"), "droidpath-mcp-x86_64-pc-windows-msvc.exe");
  assert.equal(releaseAssetName("win32", "arm64"), "droidpath-mcp-aarch64-pc-windows-msvc.exe");

  const parsed = parseCliArgs([
    "init",
    "--client",
    "cursor",
    "--http",
    "--port",
    "9000",
    "--auth-token",
    "secret-123",
    "--graph-path",
    "/tmp/custom-graph.json",
    "--dry-run",
  ]);
  assert.deepEqual(parsed.positional, ["init"]);
  assert.equal(parsed.flags.client, "cursor");
  assert.equal(parsed.flags.http, true);
  assert.equal(parsed.flags.port, 9000);
  assert.equal(parsed.flags.authToken, "secret-123");
  assert.equal(parsed.flags.graphPath, "/tmp/custom-graph.json");
  assert.equal(parsed.flags.dryRun, true);

  // When native binary is absent, buildMcpServerEntry must point to local bin/droidpath.mjs (NOT unpublished npx!)
  const fallbackEntry = buildMcpServerEntry({ mode: "stdio", binaryPath: null, daemonPort: 27190 });
  assert.notEqual(fallbackEntry.command, "npx");
  assert.equal(fallbackEntry.command, process.execPath);
  assert.equal(fallbackEntry.args[0], defaultCliScriptPath());
  assert.ok(fallbackEntry.args.includes("mcp"));
  assert.ok(fallbackEntry.args.includes("--stdio"));
  assert.ok(fallbackEntry.args.includes("27190"));

  // Without either native binary or local CLI script, fall back cleanly to native droidpath-mcp on PATH
  const pathFallback = buildMcpServerEntry({ mode: "stdio", binaryPath: null, cliScriptPath: null });
  assert.equal(pathFallback.command, "droidpath-mcp");
  assert.deepEqual(pathFallback.args, ["--stdio"]);

  // resolveMcpBinaryPath & resolveClientConfigPath honor custom DROIDPATH_HOME
  const customHome = mkdtempSync(path.join(os.tmpdir(), "droidpath-custom-home-"));
  try {
    const exeName = process.platform === "win32" ? "droidpath-mcp.exe" : "droidpath-mcp";
    const fakeBinDir = path.join(customHome, "bin");
    const fakeBin = path.join(fakeBinDir, exeName);
    mkdirSync(fakeBinDir, { recursive: true });
    writeFileSync(fakeBin, "stub");
    assert.equal(
      resolveMcpBinaryPath({ env: { DROIDPATH_HOME: customHome, PATH: "" } }),
      fakeBin
    );
    assert.equal(
      resolveClientConfigPath("local", {
        platform: "darwin",
        homeDir: "/Users/dev",
        env: { DROIDPATH_HOME: "/opt/droidpath" },
      }),
      "/opt/droidpath/local-ai/mcp-http.json"
    );
  } finally {
    rmSync(customHome, { recursive: true, force: true });
  }
});

test("runCli --version, --help, and doctor --json succeed cleanly", async () => {
  const lines = [];
  const io = { out: (s) => lines.push(s), err: () => {} };

  assert.equal(await runCli(["--version"], io), 0);
  const pkgVersion = JSON.parse(readFileSync(path.join(__testDir, "..", "package.json"), "utf8")).version;
  assert.equal(lines[0], `droidpath ${pkgVersion}`);

  lines.length = 0;
  io.doctor = {
    resolveAdbPath: () => "/fake/adb",
    listDevices: () => [],
    checkTcpPort: async () => false,
  };
  assert.equal(await runCli(["doctor", "--json"], io), 0);
  const report = JSON.parse(lines.join("\n"));
  assert.equal(report.cliVersion, pkgVersion);
  assert.equal(report.daemonJar.found, true);
});

test("checkTcpPort distinguishes live NDJSON android-daemon from stale adb forward EOF tunnel", async () => {
  // 1. Stale adb forward simulation: accepts TCP and immediately closes (EOF with 0 bytes)
  const staleServer = net.createServer((sock) => {
    sock.on("error", () => {});
    sock.end();
  });
  await new Promise((r) => staleServer.listen(0, "127.0.0.1", r));
  const stalePort = staleServer.address().port;
  assert.equal(await checkTcpPort("127.0.0.1", stalePort, 300), false);
  staleServer.close();

  // 2. Live android-daemon simulation: responds with NDJSON frame containing '{'
  const liveServer = net.createServer((sock) => {
    sock.on("error", () => {});
    sock.on("data", () => {
      sock.end('{"type":"pong","seq":1}\n');
    });
  });
  await new Promise((r) => liveServer.listen(0, "127.0.0.1", r));
  const livePort = liveServer.address().port;
  assert.equal(await checkTcpPort("127.0.0.1", livePort, 300), true);
  liveServer.close();
});

test("supports Gemini CLI, Antigravity, LM Studio, Ollama/OpenWebUI/Local AI config paths and local HTTP manifest", () => {
  assert.equal(
    resolveClientConfigPath("gemini", { platform: "darwin", homeDir: "/Users/dev" }),
    "/Users/dev/.gemini/settings.json"
  );
  assert.equal(
    resolveClientConfigPath("gemini-cli", { platform: "linux", homeDir: "/home/dev" }),
    "/home/dev/.gemini/settings.json"
  );
  assert.equal(
    resolveClientConfigPath("antigravity", { platform: "darwin", homeDir: "/Users/dev" }),
    "/Users/dev/.gemini/antigravity/mcp_config.json"
  );
  assert.equal(
    resolveClientConfigPath("lm-studio", { platform: "darwin", homeDir: "/Users/dev" }),
    "/Users/dev/.lmstudio/mcp.json"
  );
  assert.equal(
    resolveClientConfigPath("local", { platform: "darwin", homeDir: "/Users/dev" }),
    "/Users/dev/.droidpath/local-ai/mcp-http.json"
  );
  assert.equal(
    resolveClientConfigPath("ollama", { platform: "darwin", homeDir: "/Users/dev" }),
    "/Users/dev/.droidpath/local-ai/mcp-http.json"
  );

  assert.deepEqual(expandClients("all"), [
    "cursor",
    "claude",
    "claude-code",
    "gemini",
    "antigravity",
    "lm-studio",
    "local",
  ]);

  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-local-ai-"));
  const localCfgPath = path.join(tmpDir, "mcp-http.json");
  const entry = buildMcpServerEntry({ mode: "stdio" });
  const localRes = configureMcpClient({
    client: "local",
    configPath: localCfgPath,
    entry,
    port: 8766,
  });
  assert.equal(localRes.changed, true);
  const parsed = JSON.parse(readFileSync(localCfgPath, "utf8"));
  assert.equal(parsed.mcpServers.droidpath.url, "http://127.0.0.1:8766/sse");
  assert.equal(parsed.localAi.loopbackOnly, true);
  assert.equal(parsed.localAi.messageUrl, "http://127.0.0.1:8766/message");

  // Local AI bundle exports compact system prompt + OpenAI tool schemas
  const bundle = installLocalAiBundle({ outDir: tmpDir, port: 8766, dryRun: false });
  assert.equal(bundle.length, 2);
  assert.equal(bundle[0].changed, true);
  const toolsJson = JSON.parse(readFileSync(path.join(tmpDir, "openai-tools.json"), "utf8"));
  assert.equal(toolsJson.server.loopbackOnly, true);
  const navFn = toolsJson.tools.find((t) => t.function.name === "android_navigate_to_node");
  const expFn = toolsJson.tools.find((t) => t.function.name === "android_explore_and_click");
  assert.ok(navFn?.function.parameters.properties.auto_explore);
  assert.ok(expFn?.function.parameters.properties.target);
  assert.equal(buildOpenAIToolSchemas().length, 16);
  assert.equal(toolsJson.tools.length, 16, "local-model export must list all 16 tools");
  assert.match(buildCompactLocalSystemPrompt(), /android_navigate_to_node/);
  assert.match(buildCompactLocalSystemPrompt(), /requires_confirmation/);
  assert.match(buildCompactLocalSystemPrompt(), /secure_screen_active/);

  rmSync(tmpDir, { recursive: true, force: true });
});

test("installAgentRulesFile merges idempotent managed blocks without clobbering user content", () => {
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-rules-"));
  const rulesFile = path.join(tmpDir, "GEMINI.md");

  // 1. Existing user content before and after must stay intact
  writeFileSync(rulesFile, "# My Custom Project Rules\nKeep TypeScript strict.\n", "utf8");

  // Dry-run does not modify file
  const dry = installAgentRulesFile({ filePath: rulesFile, content: "Rule V1", dryRun: true });
  assert.equal(dry.changed, true);
  assert.equal(dry.action, "appended");
  assert.equal(readFileSync(rulesFile, "utf8").includes(RULES_START_MARKER), false);

  // Append managed block
  const r1 = installAgentRulesFile({ filePath: rulesFile, content: "Rule V1", dryRun: false });
  assert.equal(r1.changed, true);
  assert.equal(r1.action, "appended");
  const afterAppend = readFileSync(rulesFile, "utf8");
  assert.match(afterAppend, /# My Custom Project Rules/);
  assert.match(afterAppend, /Keep TypeScript strict\./);
  assert.ok(afterAppend.includes(`${RULES_START_MARKER}\nRule V1\n${RULES_END_MARKER}`));

  // Append trailing user content below block, then update managed block -> trailing text preserved!
  writeFileSync(rulesFile, `${afterAppend}\n## User Footer\nDo not delete me.\n`, "utf8");
  const r2 = installAgentRulesFile({ filePath: rulesFile, content: "Rule V2", dryRun: false });
  assert.equal(r2.changed, true);
  assert.equal(r2.action, "updated");
  const afterUpdate = readFileSync(rulesFile, "utf8");
  assert.match(afterUpdate, /# My Custom Project Rules/);
  assert.match(afterUpdate, /## User Footer\nDo not delete me\./);
  assert.ok(afterUpdate.includes("Rule V2"));
  assert.ok(!afterUpdate.includes("Rule V1"));

  // Re-running with same content is a pure no-op
  const r3 = installAgentRulesFile({ filePath: rulesFile, content: "Rule V2", dryRun: false });
  assert.equal(r3.changed, false);
  assert.equal(r3.action, "unchanged");

  // Malformed markers must refuse to overwrite
  const badFile = path.join(tmpDir, "BROKEN.md");
  writeFileSync(badFile, `Header\n${RULES_START_MARKER}\nUnclosed block\n`, "utf8");
  assert.throws(
    () => installAgentRulesFile({ filePath: badFile, content: "Rule V3" }),
    /Malformed DroidPath rules markers/
  );

  // Verify bundled canonical rules asset loads cleanly
  const canonical = loadCanonicalAgentRules();
  assert.match(canonical, /android_navigate_to_node/);
  assert.match(canonical, /android_explore_and_click/);
  assert.match(canonical, /android_screenshot/);
  assert.match(canonical, /requires_confirmation/);
  assert.match(canonical, /secure_screen_active/);

  rmSync(tmpDir, { recursive: true, force: true });
});

test("CLI rules command, --format exports, and init --no-rules flag work cleanly", async () => {
  const parsedNoRules = parseCliArgs(["init", "--client", "gemini,antigravity", "--no-rules", "--dry-run"]);
  assert.equal(parsedNoRules.flags.noRules, true);
  assert.equal(parsedNoRules.flags.client, "gemini,antigravity");

  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-cli-rules-"));
  const lines = [];
  const io = { out: (s) => lines.push(s), err: (s) => lines.push(s) };

  // 1. `droidpath rules --dir <tmpDir> --client all --json`
  assert.equal(await runCli(["rules", "--dir", tmpDir, "--client", "all", "--json"], io), 0);
  const rulesReport = JSON.parse(lines.join("\n"));
  assert.ok(rulesReport.rules.length >= 6);
  assert.equal(existsSync(path.join(tmpDir, ".cursorrules")), true);
  assert.equal(existsSync(path.join(tmpDir, "CLAUDE.md")), true);
  assert.equal(existsSync(path.join(tmpDir, "GEMINI.md")), true);
  assert.equal(existsSync(path.join(tmpDir, ".agent", "rules", "droidpath.md")), true);
  assert.equal(existsSync(path.join(tmpDir, ".droidpath-local-ai", "system-prompt.md")), true);
  assert.equal(existsSync(path.join(tmpDir, ".droidpath-local-ai", "openai-tools.json")), true);

  // 2. `droidpath rules --format openai` prints valid OpenAI function schemas
  lines.length = 0;
  assert.equal(await runCli(["rules", "--format", "openai"], io), 0);
  const schemas = JSON.parse(lines.join("\n"));
  assert.ok(Array.isArray(schemas));
  assert.ok(schemas.some((t) => t.function.name === "android_explore_and_click"));
  assert.equal(schemas.length, 16, "rules --format openai must list all 16 tools");

  // 3. `droidpath rules --format prompt`, `local`, and `system-prompt` print compact local system prompt
  for (const fmt of ["prompt", "local", "system-prompt"]) {
    lines.length = 0;
    assert.equal(await runCli(["rules", "--format", fmt], io), 0);
    const out = lines.join("\n");
    assert.match(out, /android_navigate_to_node/);
    assert.match(out, /android_explore_and_click/);
  }

  // 4. `droidpath init --dry-run --no-rules --json` configures MCP entries with zero rules
  lines.length = 0;
  assert.equal(
    await runCli(["init", "--client", "cursor,gemini,antigravity,local", "--no-rules", "--dry-run", "--json"], io),
    0
  );
  const initNoRules = JSON.parse(lines.join("\n"));
  assert.equal(initNoRules.configured.length, 4);
  assert.equal(initNoRules.rules.length, 0);

  // 5. `droidpath init --dry-run --dir <tmpDir2> --json` installs rules by default
  const tmpDir2 = mkdtempSync(path.join(os.tmpdir(), "droidpath-cli-init-default-"));
  lines.length = 0;
  assert.equal(
    await runCli(["init", "--client", "cursor,gemini,antigravity,local", "--dir", tmpDir2, "--dry-run", "--json"], io),
    0
  );
  const initWithRules = JSON.parse(lines.join("\n"));
  assert.equal(initWithRules.configured.length, 4);
  assert.ok(initWithRules.rules.length >= 5, "init must install rules by default");

  // Verify resolveClientRulesPaths global mode
  const globalGemini = resolveClientRulesPaths("gemini", {
    projectDir: tmpDir,
    homeDir: "/Users/dev",
    globalInstall: true,
    platform: "darwin",
  });
  assert.ok(globalGemini.includes("/Users/dev/.gemini/GEMINI.md"));

  rmSync(tmpDir, { recursive: true, force: true });
  rmSync(tmpDir2, { recursive: true, force: true });
});

test("parseChecksumsManifest and verifySha256Buffer handle GNU/BSD formats, spaces, and tamper rejection", () => {
  const payload = Buffer.from("#!/bin/sh\necho droidpath-ok\n");
  const digest = createHash("sha256").update(payload).digest("hex");
  const manifest = [
    "# comment line",
    `${digest.toUpperCase()}  droidpath-mcp-aarch64-apple-darwin`,
    `${digest} *./DroidPath Desktop 2.1.1.dmg`,
    `not-a-valid-line`,
    "",
  ].join("\r\n");

  const parsed = parseChecksumsManifest(manifest);
  assert.equal(parsed.get("droidpath-mcp-aarch64-apple-darwin"), digest);
  assert.equal(parsed.get("DroidPath Desktop 2.1.1.dmg"), digest);

  assert.equal(verifySha256Buffer(payload, digest.toUpperCase(), "droidpath-mcp"), digest);
  assert.throws(
    () => verifySha256Buffer(Buffer.from("tampered"), digest, "droidpath-mcp"),
    /SHA-256 verification failed/
  );
  assert.throws(
    () => verifySha256Buffer(payload, "short", "droidpath-mcp"),
    /Invalid expected SHA-256/
  );
});

test("downloadNativeBinary enforces fail-closed SHA-256 verification, redirect pinning, atomic install, and opt-in bypass", async () => {
  const goodPayload = Buffer.from("#!/bin/sh\necho verified-binary\n");
  const goodHash = createHash("sha256").update(goodPayload).digest("hex");
  const tamperedPayload = Buffer.from("#!/bin/sh\necho evil-binary\n");
  const asset = "droidpath-mcp-aarch64-apple-darwin";
  const requestedUrls = [];

  const server = http.createServer((req, res) => {
    requestedUrls.push(req.url);
    // Simulate GitHub /releases/latest/download/ -> /releases/download/v2.1.1/ redirect pinning
    if (req.url === "/latest/checksums.txt") {
      res.writeHead(302, { Location: "/v2.1.1/checksums.txt" });
      res.end();
      return;
    }
    if (req.url === "/v2.1.1/checksums.txt") {
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.end(`${goodHash}  ${asset}\n`);
      return;
    }
    if (req.url === `/v2.1.1/${asset}`) {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(goodPayload);
      return;
    }
    if (req.url === "/tampered/checksums.txt") {
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.end(`${goodHash}  ${asset}\n`);
      return;
    }
    if (req.url === `/tampered/${asset}`) {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(tamperedPayload);
      return;
    }
    if (req.url === "/missing-entry/checksums.txt") {
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.end(`${goodHash}  some-other-asset\n`);
      return;
    }
    if (req.url === `/no-manifest/${asset}`) {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(goodPayload);
      return;
    }
    res.writeHead(404);
    res.end("Not Found");
  });

  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const port = server.address().port;
  const origin = `http://127.0.0.1:${port}`;
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-sha-dl-"));

  try {
    // 1. Valid download via /latest redirect pins binary request to /v2.1.1/<asset>
    const dest = await downloadNativeBinary({
      baseUrl: `${origin}/latest`,
      destDir: path.join(tmpDir, "ok"),
      platform: "darwin",
      arch: "arm64",
    });
    assert.equal(existsSync(dest), true);
    assert.deepEqual(readFileSync(dest), goodPayload);
    assert.ok(
      requestedUrls.includes(`/v2.1.1/${asset}`),
      `Expected redirect-pinned fetch to /v2.1.1/${asset}, got ${JSON.stringify(requestedUrls)}`
    );

    // 2. Tampered binary MUST fail closed and MUST NOT write destination file
    const tamperedDir = path.join(tmpDir, "tampered");
    await assert.rejects(
      () =>
        downloadNativeBinary({
          baseUrl: `${origin}/tampered`,
          destDir: tamperedDir,
          platform: "darwin",
          arch: "arm64",
        }),
      /SHA-256 verification failed/
    );
    assert.equal(existsSync(path.join(tamperedDir, "droidpath-mcp")), false);

    // 3. Missing checksums.txt MUST fail closed by default
    await assert.rejects(
      () =>
        downloadNativeBinary({
          baseUrl: `${origin}/no-manifest`,
          destDir: path.join(tmpDir, "no-manifest"),
          platform: "darwin",
          arch: "arm64",
        }),
      /Failed to fetch SHA-256 checksums\.txt/
    );

    // 4. Missing asset entry in checksums.txt MUST fail closed
    await assert.rejects(
      () =>
        downloadNativeBinary({
          baseUrl: `${origin}/missing-entry`,
          destDir: path.join(tmpDir, "missing-entry"),
          platform: "darwin",
          arch: "arm64",
        }),
      /missing from checksums\.txt/
    );

    // 5. Explicit opt-in allowUnverified succeeds even without checksums.txt
    const unverifiedDest = await downloadNativeBinary({
      baseUrl: `${origin}/no-manifest`,
      destDir: path.join(tmpDir, "unverified"),
      platform: "darwin",
      arch: "arm64",
      allowUnverified: true,
    });
    assert.equal(existsSync(unverifiedDest), true);
    assert.deepEqual(readFileSync(unverifiedDest), goodPayload);

    // 6. CLI flag parser accepts --allow-unverified
    const parsed = parseCliArgs(["mcp", "--allow-unverified"]);
    assert.equal(parsed.flags.allowUnverified, true);
  } finally {
    server.close();
    rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("downloadNativeBinary and install.sh handle 2-hop GitHub -> external S3 CDN redirects and Windows ARM64 fallback", async () => {
  const asset = releaseAssetName(process.platform, process.arch) || "droidpath-mcp-aarch64-apple-darwin";
  const winX64Asset = "droidpath-mcp-x86_64-pc-windows-msvc.exe";
  const jarAsset = "android-daemon.jar";
  const goodBin = Buffer.from("#!/bin/sh\necho github-cdn-ok\n");
  const goodWinX64 = asset === winX64Asset ? goodBin : Buffer.from("MZ-fake-win-x64-binary");
  const goodJar = Buffer.from("PK\x03\x04cdn-jar-ok");
  const binSha = createHash("sha256").update(goodBin).digest("hex");
  const winX64Sha = createHash("sha256").update(goodWinX64).digest("hex");
  const jarSha = createHash("sha256").update(goodJar).digest("hex");
  const manifestLines = [`${binSha}  ${asset}`, `${jarSha}  ${jarAsset}`];
  if (asset !== winX64Asset) {
    manifestLines.push(`${winX64Sha}  ${winX64Asset}`);
  }
  const manifestBody = `${manifestLines.join("\n")}\n`;

  const githubReqs = [];
  const cdnReqs = [];

  // Second server simulates external signed CDN host (release-assets.githubusercontent.com)
  const cdnServer = http.createServer((req, res) => {
    cdnReqs.push(req.url);
    if (req.url === "/github-production-release-asset/999/uuid-checksums?sp=r&sig=abc") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(manifestBody);
      return;
    }
    if (req.url === "/github-production-release-asset/999/uuid-bin?sp=r&sig=def") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(goodBin);
      return;
    }
    if (req.url === "/github-production-release-asset/999/uuid-win64?sp=r&sig=ghi") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(goodWinX64);
      return;
    }
    if (req.url === "/github-production-release-asset/999/uuid-jar?sp=r&sig=jkl") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(goodJar);
      return;
    }
    // Any unsigned request directly to CDN must return 403 just like real Azure/S3 CDN
    res.writeHead(403);
    res.end("Forbidden unsigned CDN path");
  });

  await new Promise((r) => cdnServer.listen(0, "127.0.0.1", r));
  const cdnOrigin = `http://127.0.0.1:${cdnServer.address().port}`;

  // First server simulates github.com 2-hop redirects (/releases/latest/download -> /releases/download/v2.1.2 -> external CDN)
  const githubServer = http.createServer((req, res) => {
    githubReqs.push(req.url);
    if (req.url === "/releases/latest/download/checksums.txt") {
      res.writeHead(302, { Location: "/releases/download/v2.1.2/checksums.txt" });
      res.end();
      return;
    }
    if (req.url === "/releases/download/v2.1.2/checksums.txt") {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-checksums?sp=r&sig=abc`,
      });
      res.end();
      return;
    }
    if (req.url === `/releases/download/v2.1.2/${asset}`) {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-bin?sp=r&sig=def`,
      });
      res.end();
      return;
    }
    if (req.url === `/releases/download/v2.1.2/${winX64Asset}`) {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-win64?sp=r&sig=ghi`,
      });
      res.end();
      return;
    }
    if (req.url === `/releases/download/v2.1.2/${jarAsset}`) {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-jar?sp=r&sig=jkl`,
      });
      res.end();
      return;
    }
    res.writeHead(404);
    res.end("Not Found");
  });

  await new Promise((r) => githubServer.listen(0, "127.0.0.1", r));
  const githubOrigin = `http://127.0.0.1:${githubServer.address().port}`;
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-cdn-redirect-"));

  try {
    // 1. Node downloadNativeBinary follows 2-hop redirect to external CDN and STILL pins binary URL to /releases/download/v2.1.2/<asset>
    const dest = await downloadNativeBinary({
      baseUrl: `${githubOrigin}/releases/latest/download`,
      destDir: path.join(tmpDir, "node-ok"),
      platform: process.platform,
      arch: process.arch,
    });
    assert.deepEqual(readFileSync(dest), goodBin);
    assert.ok(
      githubReqs.includes(`/releases/download/v2.1.2/${asset}`),
      `Expected pinned v2.1.2 request on github host, got ${JSON.stringify(githubReqs)}`
    );
    assert.ok(
      !cdnReqs.some((u) => u.includes(asset)),
      `Must NEVER request binary directly from CDN base URL, got ${JSON.stringify(cdnReqs)}`
    );

    // 2. Windows ARM64 fallback to x64 when ARM64 asset is absent from checksums.txt (verified fail-closed!)
    const winDest = await downloadNativeBinary({
      baseUrl: `${githubOrigin}/releases/latest/download`,
      destDir: path.join(tmpDir, "win-arm64-fallback"),
      platform: "win32",
      arch: "arm64",
    });
    assert.deepEqual(readFileSync(winDest), goodWinX64);
    assert.ok(githubReqs.includes(`/releases/download/v2.1.2/${winX64Asset}`));

    // 3. Unix scripts/install.sh also pins /releases/download/v2.1.2 across the 2-hop CDN redirect
    const scriptPath = path.resolve(__testDir, "../../../scripts/install.sh");
    if (process.platform !== "win32" && existsSync(scriptPath)) {
      githubReqs.length = 0;
      const shHome = path.join(tmpDir, "sh-cdn-ok");
      const shRes = await execFileAsync("bash", [scriptPath], {
        env: {
          ...process.env,
          DROIDPATH_HOME: shHome,
          DROIDPATH_RELEASE_BASE_URL: `${githubOrigin}/releases/latest/download`,
        },
      });
      assert.match(shRes.stdout, /Verified SHA-256/);
      assert.deepEqual(readFileSync(path.join(shHome, "bin", "droidpath-mcp")), goodBin);
      assert.deepEqual(readFileSync(path.join(shHome, "share", "android-daemon.jar")), goodJar);
      assert.ok(
        githubReqs.includes(`/releases/download/v2.1.2/${asset}`),
        `install.sh must pin tag v2.1.2 across 2-hop CDN redirect, got ${JSON.stringify(githubReqs)}`
      );
      assert.ok(
        githubReqs.includes(`/releases/download/v2.1.2/${jarAsset}`),
        `install.sh must pin jar tag v2.1.2 across 2-hop CDN redirect, got ${JSON.stringify(githubReqs)}`
      );
    }
  } finally {
    githubServer.close();
    cdnServer.close();
    rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("scripts/install.sh verifies SHA-256 checksums.txt fail-closed on Unix", async (t) => {
  const scriptPath = path.resolve(__testDir, "../../../scripts/install.sh");
  if (process.platform === "win32" || !existsSync(scriptPath)) {
    t.skip("Unix monorepo install.sh not available on this host");
    return;
  }

  const mcpAsset = releaseAssetName(process.platform, process.arch);
  if (!mcpAsset) {
    t.skip(`Unsupported platform/arch: ${process.platform}/${process.arch}`);
    return;
  }

  const jarAsset = "android-daemon.jar";
  const goodMcp = Buffer.from("#!/bin/sh\necho droidpath-mcp-ok\n");
  const goodJar = Buffer.from("PK\x03\x04droidpath-jar-ok");
  const badMcp = Buffer.from("#!/bin/sh\necho evil\n");
  const mcpSha = createHash("sha256").update(goodMcp).digest("hex");
  const jarSha = createHash("sha256").update(goodJar).digest("hex");

  const server = http.createServer((req, res) => {
    if (req.url === "/latest/checksums.txt") {
      res.writeHead(302, { Location: "/v2.1.1/checksums.txt" });
      res.end();
      return;
    }
    if (req.url === "/v2.1.1/checksums.txt") {
      res.writeHead(200);
      res.end(`${mcpSha}  ${mcpAsset}\n${jarSha}  ${jarAsset}\n`);
      return;
    }
    if (req.url === `/v2.1.1/${mcpAsset}`) {
      res.writeHead(200);
      res.end(goodMcp);
      return;
    }
    if (req.url === `/v2.1.1/${jarAsset}`) {
      res.writeHead(200);
      res.end(goodJar);
      return;
    }
    if (req.url === "/tampered/checksums.txt") {
      res.writeHead(200);
      res.end(`${mcpSha}  ${mcpAsset}\n${jarSha}  ${jarAsset}\n`);
      return;
    }
    if (req.url === `/tampered/${mcpAsset}`) {
      res.writeHead(200);
      res.end(badMcp);
      return;
    }
    if (req.url === `/tampered/${jarAsset}`) {
      res.writeHead(200);
      res.end(goodJar);
      return;
    }
    res.writeHead(404);
    res.end("not found");
  });

  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-install-sh-"));

  try {
    const okHome = path.join(tmpDir, "ok");
    const okRes = await execFileAsync("bash", [scriptPath, "--configure-mcp", "all"], {
      env: {
        ...process.env,
        HOME: okHome,
        DROIDPATH_HOME: path.join(okHome, ".droidpath"),
        DROIDPATH_RELEASE_BASE_URL: `${base}/latest`,
      },
    });
    assert.match(okRes.stdout, /Verified SHA-256/);
    assert.deepEqual(readFileSync(path.join(okHome, ".droidpath", "bin", "droidpath-mcp")), goodMcp);
    assert.deepEqual(readFileSync(path.join(okHome, ".droidpath", "share", "android-daemon.jar")), goodJar);

    // Verify --configure-mcp all wrote Cursor, Claude Desktop, Gemini CLI, and Antigravity configs
    const expectedClaudePath =
      process.platform === "darwin"
        ? path.join(okHome, "Library", "Application Support", "Claude", "claude_desktop_config.json")
        : path.join(okHome, ".config", "Claude", "claude_desktop_config.json");
    for (const cfgPath of [
      path.join(okHome, ".cursor", "mcp.json"),
      expectedClaudePath,
      path.join(okHome, ".gemini", "settings.json"),
      path.join(okHome, ".gemini", "antigravity", "mcp_config.json"),
    ]) {
      assert.equal(existsSync(cfgPath), true, `Expected MCP config at ${cfgPath}`);
      const parsed = JSON.parse(readFileSync(cfgPath, "utf8"));
      assert.equal(
        parsed.mcpServers.droidpath.command,
        path.join(okHome, ".droidpath", "bin", "droidpath-mcp")
      );
      assert.ok(parsed.mcpServers.droidpath.args.includes("--stdio"));
    }

    // Verify targeted --configure-mcp gemini & antigravity + UTF-8 BOM preservation & DROIDPATH_CONFIGURE_MCP env var
    const geminiOnlyHome = path.join(tmpDir, "gemini-only");
    mkdirSync(path.join(geminiOnlyHome, ".gemini"), { recursive: true });
    writeFileSync(
      path.join(geminiOnlyHome, ".gemini", "settings.json"),
      `\uFEFF${JSON.stringify({ theme: "dark", mcpServers: { existing: { command: "echo" } } })}\n`,
      "utf8"
    );
    await execFileAsync("bash", [scriptPath], {
      env: {
        ...process.env,
        HOME: geminiOnlyHome,
        DROIDPATH_HOME: path.join(geminiOnlyHome, ".droidpath"),
        DROIDPATH_CONFIGURE_MCP: "gemini",
        DROIDPATH_RELEASE_BASE_URL: `${base}/latest`,
      },
    });
    assert.equal(existsSync(path.join(geminiOnlyHome, ".gemini", "settings.json")), true);
    const mergedGemini = JSON.parse(readFileSync(path.join(geminiOnlyHome, ".gemini", "settings.json"), "utf8"));
    assert.equal(mergedGemini.theme, "dark");
    assert.deepEqual(mergedGemini.mcpServers.existing, { command: "echo" });
    assert.equal(
      mergedGemini.mcpServers.droidpath.command,
      path.join(geminiOnlyHome, ".droidpath", "bin", "droidpath-mcp")
    );
    assert.equal(existsSync(path.join(geminiOnlyHome, ".cursor", "mcp.json")), false);

    // Invalid DROIDPATH_CONFIGURE_MCP must fail fast BEFORE downloading/installing any binary
    const invalidCfgHome = path.join(tmpDir, "invalid-cfg");
    await assert.rejects(
      () =>
        execFileAsync("bash", [scriptPath], {
          env: {
            ...process.env,
            HOME: invalidCfgHome,
            DROIDPATH_HOME: path.join(invalidCfgHome, ".droidpath"),
            DROIDPATH_CONFIGURE_MCP: "not-a-client",
            DROIDPATH_RELEASE_BASE_URL: `${base}/latest`,
          },
        }),
      (err) => String(err.stderr).includes("Invalid --configure-mcp")
    );
    assert.equal(existsSync(path.join(invalidCfgHome, ".droidpath", "bin", "droidpath-mcp")), false);

    const tamHome = path.join(tmpDir, "tampered");
    await assert.rejects(
      () =>
        execFileAsync("bash", [scriptPath], {
          env: {
            ...process.env,
            HOME: tamHome,
            DROIDPATH_HOME: tamHome,
            DROIDPATH_RELEASE_BASE_URL: `${base}/tampered`,
          },
        }),
      (err) => String(err.stderr).includes("SHA-256 mismatch")
    );
    assert.equal(existsSync(path.join(tamHome, "bin", "droidpath-mcp")), false);
  } finally {
    server.close();
    rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("scripts/install.ps1 verifies 2-hop GitHub -> external S3 CDN redirects, application/octet-stream checksums.txt, MCP configs, and tamper rejection on Windows", async (t) => {
  const scriptPath = path.resolve(__testDir, "../../../scripts/install.ps1");
  if (process.platform !== "win32" || !existsSync(scriptPath)) {
    t.skip("Windows PowerShell install.ps1 test runs on win32 hosts");
    return;
  }

  const winAsset = releaseAssetName("win32", process.arch) || "droidpath-mcp-x86_64-pc-windows-msvc.exe";
  const jarAsset = "android-daemon.jar";
  const goodMcp = Buffer.from("MZ-droidpath-mcp-win-verified-ok");
  const goodJar = Buffer.from("PK\x03\x04droidpath-jar-win-ok");
  const badMcp = Buffer.from("MZ-tampered-evil-payload");
  const mcpSha = createHash("sha256").update(goodMcp).digest("hex");
  const jarSha = createHash("sha256").update(goodJar).digest("hex");
  const manifestBody = `${mcpSha}  ${winAsset}\n${jarSha}  ${jarAsset}\n`;

  const githubReqs = [];
  const cdnReqs = [];

  // External signed CDN mock serving application/octet-stream (exact GitHub S3 CDN behavior)
  const cdnServer = http.createServer((req, res) => {
    cdnReqs.push(`${req.method} ${req.url}`);
    if (req.url === "/github-production-release-asset/999/uuid-checksums?sp=r&sig=abc") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(req.method === "HEAD" ? undefined : manifestBody);
      return;
    }
    if (req.url === "/github-production-release-asset/999/uuid-win-bin?sp=r&sig=def") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(req.method === "HEAD" ? undefined : goodMcp);
      return;
    }
    if (req.url === "/github-production-release-asset/999/uuid-jar?sp=r&sig=jkl") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(req.method === "HEAD" ? undefined : goodJar);
      return;
    }
    res.writeHead(403);
    res.end("Forbidden unsigned CDN path");
  });

  await new Promise((r) => cdnServer.listen(0, "127.0.0.1", r));
  const cdnOrigin = `http://127.0.0.1:${cdnServer.address().port}`;

  // GitHub mock performing 2-hop redirect: /releases/latest/download -> /releases/download/v2.2.0 -> external CDN
  const githubServer = http.createServer((req, res) => {
    githubReqs.push(`${req.method} ${req.url}`);
    if (req.url === "/releases/latest/download/checksums.txt") {
      res.writeHead(302, { Location: "/releases/download/v2.2.0/checksums.txt" });
      res.end();
      return;
    }
    if (req.url === "/releases/download/v2.2.0/checksums.txt") {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-checksums?sp=r&sig=abc`,
      });
      res.end();
      return;
    }
    if (req.url === `/releases/download/v2.2.0/${winAsset}`) {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-win-bin?sp=r&sig=def`,
      });
      res.end();
      return;
    }
    if (req.url === `/releases/download/v2.2.0/${jarAsset}`) {
      res.writeHead(302, {
        Location: `${cdnOrigin}/github-production-release-asset/999/uuid-jar?sp=r&sig=jkl`,
      });
      res.end();
      return;
    }
    // Tampered artifact endpoint (fail-closed rejection test)
    if (req.url === "/tampered/checksums.txt") {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(req.method === "HEAD" ? undefined : manifestBody);
      return;
    }
    if (req.url === `/tampered/${winAsset}`) {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(req.method === "HEAD" ? undefined : badMcp);
      return;
    }
    if (req.url === `/tampered/${jarAsset}`) {
      res.writeHead(200, { "Content-Type": "application/octet-stream" });
      res.end(req.method === "HEAD" ? undefined : goodJar);
      return;
    }
    res.writeHead(404);
    res.end("Not Found");
  });

  await new Promise((r) => githubServer.listen(0, "127.0.0.1", r));
  const githubOrigin = `http://127.0.0.1:${githubServer.address().port}`;
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-install-ps1-"));

  try {
    // 1. Valid 2-hop CDN install + -ConfigureMcp all
    const okProfile = path.join(tmpDir, "ok-profile");
    const okAppData = path.join(okProfile, "AppData", "Roaming");
    const okDroidPathHome = path.join(okProfile, ".droidpath");

    const okRes = await execFileAsync(
      "powershell.exe",
      [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        scriptPath,
        "-ReleaseBaseUrl",
        `${githubOrigin}/releases/latest/download`,
        "-ConfigureMcp",
        "all",
      ],
      {
        env: {
          ...process.env,
          USERPROFILE: okProfile,
          APPDATA: okAppData,
          DROIDPATH_HOME: okDroidPathHome,
          DROIDPATH_SKIP_PATH_UPDATE: "1",
        },
      }
    );

    assert.match(okRes.stdout, /Verified SHA-256/);
    assert.deepEqual(readFileSync(path.join(okDroidPathHome, "bin", "droidpath-mcp.exe")), goodMcp);
    assert.deepEqual(readFileSync(path.join(okDroidPathHome, "share", "android-daemon.jar")), goodJar);

    // Verify 2-hop redirect pinning hit /releases/download/v2.2.0/<asset> on githubServer and NEVER unsigned CDN
    assert.ok(
      githubReqs.includes(`GET /releases/download/v2.2.0/${winAsset}`),
      `install.ps1 must pin tag v2.2.0 across 2-hop CDN redirect, got ${JSON.stringify(githubReqs)}`
    );
    assert.ok(
      githubReqs.includes(`GET /releases/download/v2.2.0/${jarAsset}`),
      `install.ps1 must pin jar tag v2.2.0 across 2-hop CDN redirect, got ${JSON.stringify(githubReqs)}`
    );
    assert.ok(
      !cdnReqs.some((u) => u.includes(winAsset) || u.includes(jarAsset)),
      `install.ps1 must NEVER request artifacts directly from CDN base URL, got ${JSON.stringify(cdnReqs)}`
    );

    // Verify -ConfigureMcp all wrote Cursor, Claude Desktop, Gemini CLI, and Antigravity JSON configs
    for (const cfgPath of [
      path.join(okProfile, ".cursor", "mcp.json"),
      path.join(okAppData, "Claude", "claude_desktop_config.json"),
      path.join(okProfile, ".gemini", "settings.json"),
      path.join(okProfile, ".gemini", "antigravity", "mcp_config.json"),
    ]) {
      assert.equal(existsSync(cfgPath), true, `Expected Windows MCP config at ${cfgPath}`);
      const parsed = JSON.parse(readFileSync(cfgPath, "utf8"));
      assert.equal(
        parsed.mcpServers.droidpath.command,
        path.join(okDroidPathHome, "bin", "droidpath-mcp.exe")
      );
      assert.ok(parsed.mcpServers.droidpath.args.includes("--stdio"));
    }

    // 2. Verify documented `irm ... | iex` (Invoke-Expression + env vars) path works end-to-end on Windows
    const iexProfile = path.join(tmpDir, "iex-profile");
    const iexAppData = path.join(iexProfile, "AppData", "Roaming");
    const iexDroidPathHome = path.join(iexProfile, ".droidpath");
    const iexRes = await execFileAsync(
      "powershell.exe",
      [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        `Invoke-Expression (Get-Content -Raw -Path '${scriptPath.replaceAll("'", "''")}')`,
      ],
      {
        env: {
          ...process.env,
          USERPROFILE: iexProfile,
          APPDATA: iexAppData,
          DROIDPATH_HOME: iexDroidPathHome,
          DROIDPATH_RELEASE_BASE_URL: `${githubOrigin}/releases/latest/download`,
          DROIDPATH_CONFIGURE_MCP: "all",
          DROIDPATH_SKIP_PATH_UPDATE: "1",
        },
      }
    );
    assert.match(iexRes.stdout, /Verified SHA-256/);
    assert.deepEqual(readFileSync(path.join(iexDroidPathHome, "bin", "droidpath-mcp.exe")), goodMcp);
    assert.equal(existsSync(path.join(iexProfile, ".gemini", "settings.json")), true);
    assert.equal(existsSync(path.join(iexProfile, ".gemini", "antigravity", "mcp_config.json")), true);

    // 3. Invalid DROIDPATH_CONFIGURE_MCP must fail fast BEFORE downloading or installing binaries
    const badCfgProfile = path.join(tmpDir, "bad-cfg-profile");
    const badCfgHome = path.join(badCfgProfile, ".droidpath");
    await assert.rejects(
      () =>
        execFileAsync(
          "powershell.exe",
          ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", scriptPath],
          {
            env: {
              ...process.env,
              USERPROFILE: badCfgProfile,
              APPDATA: path.join(badCfgProfile, "AppData", "Roaming"),
              DROIDPATH_HOME: badCfgHome,
              DROIDPATH_RELEASE_BASE_URL: `${githubOrigin}/releases/latest/download`,
              DROIDPATH_CONFIGURE_MCP: "not-a-client",
              DROIDPATH_SKIP_PATH_UPDATE: "1",
            },
          }
        ),
      (err) => `${err.stderr || ""}${err.stdout || ""}`.includes("Invalid DROIDPATH_CONFIGURE_MCP")
    );
    assert.equal(existsSync(path.join(badCfgHome, "bin", "droidpath-mcp.exe")), false);

    // 4. Tampered binary MUST fail closed and MUST NOT write droidpath-mcp.exe
    const tamProfile = path.join(tmpDir, "tampered-profile");
    const tamHome = path.join(tamProfile, ".droidpath");
    await assert.rejects(
      () =>
        execFileAsync(
          "powershell.exe",
          [
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            scriptPath,
            "-ReleaseBaseUrl",
            `${githubOrigin}/tampered`,
          ],
          {
            env: {
              ...process.env,
              USERPROFILE: tamProfile,
              APPDATA: path.join(tamProfile, "AppData", "Roaming"),
              DROIDPATH_HOME: tamHome,
              DROIDPATH_SKIP_PATH_UPDATE: "1",
            },
          }
        ),
      (err) => `${err.stderr || ""}${err.stdout || ""}`.includes("SHA-256 verification failed")
    );
    assert.equal(existsSync(path.join(tamHome, "bin", "droidpath-mcp.exe")), false);
  } finally {
    githubServer.close();
    cdnServer.close();
    rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("CLI schemas command exports OpenAI, Anthropic, MCP, and bundled JSON schemas", async () => {
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), "droidpath-schemas-cli-"));
  try {
    for (const fmt of ["openai", "anthropic", "mcp", "all"]) {
      const lines = [];
      const code = await runCli(["schemas", "--format", fmt], {
        out: (s) => lines.push(s),
        err: () => {},
      });
      assert.equal(code, 0);
      const parsed = JSON.parse(lines.join("\n"));
      if (fmt === "openai") {
        assert.equal(parsed.length, 16);
        assert.equal(parsed[0].type, "function");
      } else if (fmt === "anthropic") {
        assert.equal(parsed.length, 16);
        assert.ok(parsed[0].input_schema);
      } else if (fmt === "mcp") {
        assert.equal(parsed.tools.length, 16);
      } else {
        assert.equal(parsed.tool_count, 16);
        assert.equal(parsed.openai.length, 16);
        assert.equal(parsed.anthropic.length, 16);
      }
    }

    const outFile = path.join(tmpDir, "out", "anthropic.json");
    const code = await runCli(["schemas", "--format", "anthropic", "--out", outFile], {
      out: () => {},
      err: () => {},
    });
    assert.equal(code, 0);
    const written = JSON.parse(readFileSync(outFile, "utf8"));
    assert.equal(written.length, 16);
  } finally {
    rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("headless allocateEphemeralPort and deployDaemon(port: 0, headless: true) work without port collisions", async () => {
  const p = await allocateEphemeralPort();
  assert.ok(Number.isInteger(p) && p >= 1024 && p <= 65535);

  const calls = [];
  let bootPolls = 0;
  const fakeAdb = (args) => {
    calls.push(args.join(" "));
    if (args.includes("getprop") && args.includes("sys.boot_completed")) {
      bootPolls += 1;
      return bootPolls >= 2 ? "1\n" : "0\n";
    }
    if (args.includes("sha256sum")) return "";
    if (args.some((a) => a.includes("SHADOWGRAPH_DAEMON_READY"))) return "READY\n";
    return "";
  };

  const report = await deployDaemon({
    serial: "emulator-5554",
    port: 0,
    headless: true,
    bootTimeoutMs: 5000,
    adbPath: "/usr/bin/adb",
    execAdb: fakeAdb,
  });
  assert.equal(report.ready, true);
  assert.ok(report.port >= 1024);
  assert.equal(bootPolls, 2, "headless deployDaemon must poll sys.boot_completed until 1");
  assert.ok(calls.some((c) => c.includes(`forward tcp:${report.port} tcp:${report.port}`)));
  assert.ok(calls.some((c) => c.includes("--wait-boot --connect-retries=12")));

  // Verify inline fallback buildOpenAIToolSchemas includes v2.3 hybrid vision properties
  const inlineSchemas = buildOpenAIToolSchemas();
  const uiTree = inlineSchemas.find((t) => t.function.name === "android_get_ui_tree");
  assert.ok(uiTree, "android_get_ui_tree must exist in inline OpenAI schemas");
  assert.equal(uiTree.function.parameters.properties.include_vision.default, false);
  assert.equal(uiTree.function.parameters.properties.vision_max_width.default, 540);
  assert.equal(uiTree.function.parameters.properties.vision_quality.default, 50);

  // Verify --bind-host parsing in Node CLI
  const parsedBind = parseCliArgs(["mcp", "--http", "--bind-host", "0.0.0.0", "--auth-token", "tok"]);
  assert.equal(parsedBind.flags.http, true);
  assert.equal(parsedBind.flags.bindHost, "0.0.0.0");
  assert.equal(parsedBind.flags.authToken, "tok");
  assert.throws(() => parseCliArgs(["mcp", "--http", "--bind-host", "   "]), /--bind-host/);
});

test("package.json mcpName matches the registry name in server.json", () => {
  const pkg = JSON.parse(readFileSync(path.join(__testDir, "..", "package.json"), "utf8"));
  const server = JSON.parse(readFileSync(path.join(__testDir, "..", "..", "..", "server.json"), "utf8"));
  assert.equal(pkg.mcpName, server.name);
  assert.match(pkg.mcpName, /^io\.github\.V0val0x\//);
});

test("npm package ships the launcher, sources and bundled daemon jar", async () => {
  // On Windows npm is a .cmd shim, which execFile can only start through a shell.
  const isWin = process.platform === "win32";
  const { stdout } = await execFileAsync(isWin ? "npm.cmd" : "npm", ["pack", "--dry-run", "--json"], {
    cwd: path.join(__testDir, ".."),
    shell: isWin,
  });
  const files = JSON.parse(stdout)[0].files.map((f) => f.path);
  assert.ok(files.includes("bin/droidpath.mjs"));
  assert.ok(files.includes("assets/android-daemon.jar"));
  assert.ok(files.some((f) => f.startsWith("src/")));
  assert.ok(!files.some((f) => f.startsWith("test/")));
});

test("`droidpath mcp --stdio` hands stdout to the server untouched (no banner noise)", async () => {
  if (process.platform === "win32") return;
  const dir = mkdtempSync(path.join(os.tmpdir(), "droidpath-fakemcp-"));
  try {
    const fake = path.join(dir, "droidpath-mcp");
    writeFileSync(fake, '#!/bin/sh\nprintf \'{"jsonrpc":"2.0","id":1,"result":{}}\\n\'\n', { mode: 0o755 });
    const { stdout } = await execFileAsync(
      process.execPath,
      [path.join(__testDir, "..", "bin", "droidpath.mjs"), "mcp", "--stdio", "--no-auto-deploy"],
      { env: { ...process.env, DROIDPATH_MCP_BIN: fake, DROIDPATH_HOME: dir } }
    );
    assert.equal(stdout, '{"jsonrpc":"2.0","id":1,"result":{}}\n');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("CLI_VERSION follows package.json (no hard-coded version drift)", async () => {
  const { CLI_VERSION } = await import("../src/index.mjs");
  const pkg = JSON.parse(readFileSync(path.join(__testDir, "..", "package.json"), "utf8"));
  assert.equal(CLI_VERSION, pkg.version);
});

function fakeSpawn({ code = 0, stderr = "", error = null } = {}) {
  const calls = [];
  const spawnFn = (command, args, options) => {
    calls.push({ command, args, options });
    const child = new EventEmitter();
    child.stderr = new EventEmitter();
    process.nextTick(() => {
      if (error) {
        child.emit("error", error);
        return;
      }
      if (stderr) child.stderr.emit("data", stderr);
      child.emit("close", code);
    });
    return child;
  };
  return { spawnFn, calls };
}

test("export-test forwards its arguments unchanged to the Python SDK", async () => {
  const { spawnFn, calls } = fakeSpawn({ code: 0 });
  const args = [
    "recipes/browser_open_and_find.json",
    "-o",
    "-",
    "--format",
    "pytest",
    "-p",
    "url=https://example.com",
  ];
  const code = await runExportTest(args, { spawnFn, platform: "linux", err: () => {} });

  assert.equal(code, 0);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].command, "python3");
  assert.deepEqual(calls[0].args, ["-m", "droidpath", "export-test", ...args]);
  assert.equal(calls[0].options.shell, false);

  // runCli must not steal --out/--format from the forwarded command.
  const viaCli = fakeSpawn({ code: 0 });
  assert.equal(
    await runCli(["export-test", "macro.json", "--out", "-"], {
      out: () => {},
      err: () => {},
      spawnFn: viaCli.spawnFn,
    }),
    0
  );
  // Windows starts the launcher as `py -3`.
  const forwarded = viaCli.calls[0].args.filter((arg) => arg !== "-3");
  assert.deepEqual(forwarded, ["-m", "droidpath", "export-test", "macro.json", "--out", "-"]);
});

test("run-recipe and compile-recipe forward their own name", async () => {
  for (const command of ["run-recipe", "compile-recipe", "record"]) {
    const { spawnFn, calls } = fakeSpawn({ code: 3 });
    const io = { out: () => {}, err: () => {}, spawnFn };
    assert.equal(await runCli([command, "a.json", "--dry-run"], io), 3);
    const forwarded = calls[0].args.filter((arg) => arg !== "-3");
    assert.deepEqual(forwarded, ["-m", "droidpath", command, "a.json", "--dry-run"]);
    assert.ok(usageText().includes(command));
  }
});

test("export-test returns the child exit code and explains a missing SDK", async () => {
  const errors = [];
  const { spawnFn } = fakeSpawn({
    code: 1,
    stderr: "/usr/bin/python3: No module named droidpath\n",
  });
  const code = await runExportTest(["macro.json"], {
    spawnFn,
    platform: "linux",
    err: (text) => errors.push(text),
  });
  assert.equal(code, 1);
  assert.ok(errors.join("").includes("pip install droidpath"));
});

test("export-test on Windows tries py -3, then python", async () => {
  const calls = [];
  const spawnFn = (command, args) => {
    calls.push({ command, args });
    const child = new EventEmitter();
    child.stderr = new EventEmitter();
    process.nextTick(() => {
      if (command === "py") {
        const error = new Error("spawn py ENOENT");
        error.code = "ENOENT";
        child.emit("error", error);
      } else {
        child.emit("close", 0);
      }
    });
    return child;
  };

  const code = await runExportTest(["macro.json"], { spawnFn, platform: "win32", err: () => {} });
  assert.equal(code, 0);
  assert.equal(calls.length, 2);
  assert.equal(calls[0].command, "py");
  assert.deepEqual(calls[0].args.slice(0, 2), ["-3", "-m"]);
  assert.equal(calls[1].command, "python");
  assert.deepEqual(calls[1].args, ["-m", "droidpath", "export-test", "macro.json"]);
});

test("pythonCandidates and --help know about export-test", () => {
  assert.deepEqual(pythonCandidates("win32").map((item) => item.command), ["py", "python"]);
  assert.deepEqual(pythonCandidates("darwin").map((item) => item.command), ["python3"]);
  assert.match(usageText(), /export-test/);
  // `py -3` would skip an active virtual environment.
  const active = pythonCandidates("win32", { VIRTUAL_ENV: "C:\\work\\.venv" });
  assert.deepEqual(active.map((item) => item.command), ["python"]);
});

// ---- doctor --fix ----

function doctorFixHarness(over = {}) {
  const calls = [];
  const out = [];
  const state = { serverUp: true, forwardOk: false, daemonOnDevice: true, ...over.state };
  const doctor = {
    resolveAdbPath: () => (over.noAdb ? null : "/fake/adb"),
    listDevices: () => {
      if (!state.serverUp) throw new Error("adb server is not running");
      return over.devices ?? [{ serial: "FAKE123", model: "Fake", isWireless: false }];
    },
    checkTcpPort: async () => state.forwardOk,
    execAdb: (args) => {
      calls.push(args);
      const joined = args.join(" ");
      if (joined === "start-server") {
        state.serverUp = true;
        return "";
      }
      if (args.includes("forward")) {
        state.forwardOk = true;
        return "";
      }
      if (joined.includes("pgrep")) return state.daemonOnDevice ? "RUNNING\n" : "";
      return "";
    },
    platform: over.platform || "darwin",
  };
  const io = { out: (s) => out.push(s), err: () => {}, doctor };
  return { io, calls, out, state };
}

test("doctor without --fix never calls adb mutations and prints no Fix section", async () => {
  const { io, calls, out } = doctorFixHarness({ state: { serverUp: false } });
  assert.equal(await runCli(["doctor"], io), 0);
  assert.deepEqual(calls, []);
  assert.ok(!out.some((l) => l.startsWith("Fix:")));
});

test("doctor --fix starts the adb server when it is not running", async () => {
  const { io, calls, out, state } = doctorFixHarness({ state: { serverUp: false, forwardOk: true } });
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  assert.deepEqual(calls[0], ["start-server"]);
  assert.equal(state.serverUp, true);
  assert.match(out.join("\n"), /Started the adb server/);
  assert.match(out.join("\n"), /Run `droidpath doctor` again/);
});

test("doctor --fix sets adb forward when daemon runs on device but not locally", async () => {
  const { io, calls, out } = doctorFixHarness();
  assert.equal(await runCli(["doctor", "--fix", "--daemon-port", "27189"], io), 0);
  assert.ok(calls.some((c) => c.join(" ") === "-s FAKE123 forward tcp:27189 tcp:27189"));
  assert.match(out.join("\n"), /forward tcp:27189/);
});

test("doctor --fix is a no-op when the daemon is already reachable", async () => {
  const { io, calls, out } = doctorFixHarness({ state: { forwardOk: true } });
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  assert.deepEqual(calls, []);
  assert.match(out.join("\n"), /Nothing to fix/);
});

test("doctor --fix prints install guidance and runs nothing when adb is missing", async () => {
  const { io, calls, out } = doctorFixHarness({ noAdb: true, platform: "darwin" });
  assert.equal(await runCli(["doctor", "--fix"], io), 1);
  assert.deepEqual(calls, []);
  assert.match(out.join("\n"), /brew install --cask android-platform-tools/);
});

test("doctor --fix prints USB debugging and Companion guidance when no device is attached", async () => {
  const { io, calls, out } = doctorFixHarness({ devices: [], state: { forwardOk: false } });
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  assert.deepEqual(calls, []);
  const text = out.join("\n");
  assert.match(text, /USB debugging/);
  assert.match(text, /docs\/companion\/README\.md/);
});

test("doctor --fix prints the start command when the daemon is not on the device", async () => {
  const { io, calls, out } = doctorFixHarness({ state: { daemonOnDevice: false } });
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  assert.ok(!calls.some((c) => c.includes("forward")));
  assert.match(out.join("\n"), /droidpath start/);
});

test("doctor --fix --json adds a fixes array and never passes confirmed", async () => {
  const { io, out } = doctorFixHarness();
  assert.equal(await runCli(["doctor", "--fix", "--json"], io), 0);
  const report = JSON.parse(out.join("\n"));
  assert.ok(Array.isArray(report.fixes));
  assert.ok(report.fixes.some((f) => f.id === "adb-forward" && f.status === "applied"));
  assert.ok(!JSON.stringify(report).includes("confirmed"));
});

test("parseCliArgs recognises --fix", () => {
  assert.equal(parseCliArgs(["doctor", "--fix"]).flags.fix, true);
  assert.equal(parseCliArgs(["doctor"]).flags.fix, false);
});

test("doctor --fix reports failure when start-server throws", async () => {
  const { io, out } = doctorFixHarness({ state: { serverUp: false } });
  io.doctor.execAdb = () => {
    throw new Error("boom");
  };
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  assert.match(out.join("\n"), /Could not start the adb server: boom/);
});

test("doctor --fix reports failure when forward throws", async () => {
  const { io, out } = doctorFixHarness();
  const base = io.doctor.execAdb;
  io.doctor.execAdb = (args) => {
    if (args.includes("forward")) throw new Error("nope");
    return base(args);
  };
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  assert.match(out.join("\n"), /Could not set adb forward: nope/);
  assert.ok(!out.join("\n").includes("Run `droidpath doctor` again"));
});

test("doctor --fix with --daemon-port 0 does not forward", async () => {
  const { io, calls, out } = doctorFixHarness();
  assert.equal(await runCli(["doctor", "--fix", "--daemon-port", "0"], io), 0);
  assert.ok(!calls.some((c) => c.includes("forward")));
  assert.match(out.join("\n"), /dynamic/);
});

test("doctor --fix honours --serial override", async () => {
  const { io, calls } = doctorFixHarness();
  assert.equal(await runCli(["doctor", "--fix", "--serial", "OTHER9"], io), 0);
  assert.ok(calls.some((c) => c.join(" ") === "-s OTHER9 forward tcp:27189 tcp:27189"));
});

test("doctor --fix skips an invalid serial", async () => {
  const { io, calls, out } = doctorFixHarness();
  assert.equal(await runCli(["doctor", "--fix", "--serial", "bad serial;x"], io), 0);
  assert.deepEqual(calls, []);
  assert.match(out.join("\n"), /Invalid device serial/);
});

test("runDoctorFixes rejects a serial starting with a dash", async () => {
  const { runDoctorFixes } = await import("../src/doctor-fix.mjs");
  const calls = [];
  const fixes = await runDoctorFixes({
    adbPath: "/fake/adb",
    devices: [{ serial: "A1" }],
    serverError: false,
    port: 27189,
    tcpReachable: false,
    serial: "-s",
    execAdb: (a) => {
      calls.push(a);
      return "";
    },
    listDevices: () => [],
    checkTcpPort: async () => false,
    platform: "darwin",
  });
  assert.deepEqual(calls, []);
  assert.equal(fixes[0].id, "serial");
  assert.equal(fixes[0].status, "failed");
});

test("doctor --fix names the chosen serial when several devices are attached", async () => {
  const { io, calls, out } = doctorFixHarness({
    devices: [
      { serial: "AAA111", model: "A", isWireless: false },
      { serial: "BBB222", model: "B", isWireless: false },
    ],
  });
  assert.equal(await runCli(["doctor", "--fix"], io), 0);
  const text = out.join("\n");
  assert.match(text, /Using AAA111/);
  assert.match(text, /--serial/);
  assert.ok(calls.some((a) => a.join(" ") === "-s AAA111 forward tcp:27189 tcp:27189" || a.includes("AAA111")));
});

test("doctor --fix reports a device listing failure after a successful server start", async () => {
  const { runDoctorFixes } = await import("../src/doctor-fix.mjs");
  const fixes = await runDoctorFixes({
    adbPath: "/fake/adb",
    devices: [],
    serverError: true,
    port: 27189,
    tcpReachable: false,
    serial: null,
    execAdb: () => "",
    listDevices: () => {
      throw new Error("boom");
    },
    checkTcpPort: async () => false,
    platform: "darwin",
  });
  const text = fixes.map((f) => f.message).join("\n");
  assert.equal(fixes[0].id, "adb-server");
  assert.equal(fixes[0].status, "applied");
  assert.doesNotMatch(text, /Could not start/);
  assert.match(text, /listing devices failed: boom/);
});

// ---- adb missing from PATH ----

function runCliProcess(args) {
  const emptyBin = mkdtempSync(path.join(os.tmpdir(), "droidpath-nopath-"));
  const home = mkdtempSync(path.join(os.tmpdir(), "droidpath-nohome-"));
  const cli = path.join(__testDir, "..", "bin", "droidpath.mjs");
  const env = {
    PATH: emptyBin,
    HOME: home,
    USERPROFILE: home,
    DROIDPATH_ADB_PATH_ONLY: "1",
    DROIDPATH_HOME: home,
  };
  return execFileAsync(process.execPath, [cli, ...args], { env, timeout: 20000 })
    .then((r) => ({ code: 0, ...r }))
    .catch((e) => ({ code: e.code, stdout: e.stdout || "", stderr: e.stderr || "" }))
    .finally(() => {
      rmSync(emptyBin, { recursive: true, force: true });
      rmSync(home, { recursive: true, force: true });
    });
}

const ADB_HINT_RE = /adb[\s\S]*brew install --cask android-platform-tools[\s\S]*apt install[\s\S]*winget install Google\.PlatformTools/;

test("droidpath start exits 1 with an adb install hint per platform when adb is not on PATH", async () => {
  const r = await runCliProcess(["start"]);
  assert.equal(r.code, 1);
  assert.match(r.stderr, ADB_HINT_RE);
});

test("droidpath doctor exits 1 with an adb install hint per platform when adb is not on PATH", async () => {
  const r = await runCliProcess(["doctor"]);
  assert.equal(r.code, 1);
  assert.match(r.stdout, /ADB:\s+❌ Not found/);
  assert.match(r.stderr, ADB_HINT_RE);
});

test("droidpath doctor --fix still prints fix guidance and exits 1 when adb is missing", async () => {
  const r = await runCliProcess(["doctor", "--fix"]);
  assert.equal(r.code, 1);
  assert.match(r.stdout, /Fix:/);
});

test("resolveAdbPath with DROIDPATH_ADB_PATH_ONLY ignores fixed platform locations", async () => {
  const { resolveAdbPath } = await import("../src/adb.mjs");
  const empty = mkdtempSync(path.join(os.tmpdir(), "droidpath-empty-"));
  try {
    assert.equal(resolveAdbPath({ PATH: empty, DROIDPATH_ADB_PATH_ONLY: "1" }, "darwin"), null);
  } finally {
    rmSync(empty, { recursive: true, force: true });
  }
});

// ---- quickstart ----

const EMULATOR = { serial: "emulator-5554", model: "sdk", isWireless: false };
const PHONE = { serial: "PHONE1", model: "Pixel", isWireless: false };

async function quickstart(over = {}, flags = {}) {
  const out = [];
  const deployed = [];
  const code = await runQuickstart({
    flags: { serial: null, daemonPort: 27189, allowUnverified: false, ...flags },
    jarPath: "/jar",
    python: [{ command: "python3", args: [] }],
    cliVersion: "0",
    out: (line) => out.push(line),
    platform: "linux",
    env: {},
    adbPath: "/fake/adb",
    devicesFn: () => [EMULATOR],
    blockedFn: () => [],
    forwardsFn: () => "",
    portFree: async () => true,
    freePort: async () => 40001,
    deploy: async (options) => deployed.push(options),
    findBinary: () => "/bin/droidpath-mcp",
    download: async () => {
      throw new Error("unexpected download");
    },
    run: (command, args) => ({
      status: 0,
      stdout: args.includes("schemas") ? '{"include_screen":{}}' : "",
      stderr: "",
    }),
    ...over,
  });
  return { code, text: out.join("\n"), deployed };
}

test("quickstart prints the three commands when everything is ready", async () => {
  const { code, text, deployed } = await quickstart();
  assert.equal(code, 0);
  assert.deepEqual([deployed[0].serial, deployed[0].port], ["emulator-5554", 27189]);
  for (const part of ["droidpath record battery.json", "droidpath run-recipe battery.json", "droidpath export-test battery.json"]) {
    assert.ok(text.includes(`python3 -m ${part}`), part);
  }
  assert.ok(!text.includes("--daemon-port"));
});

test("quickstart never picks one of several devices", async () => {
  const both = { devicesFn: () => [PHONE, EMULATOR] };
  const open = await quickstart(both);
  assert.equal(open.code, 1);
  assert.equal(open.deployed.length, 0);
  assert.match(open.text, /quickstart --serial emulator-5554/);
  const chosen = await quickstart(both, { serial: "emulator-5554" });
  assert.equal(chosen.deployed[0].serial, "emulator-5554");
  const fromEnv = await quickstart({ ...both, env: { ANDROID_SERIAL: "PHONE1" } });
  assert.equal(fromEnv.deployed[0].serial, "PHONE1");
  const gone = await quickstart(both, { serial: "emulator-5556" });
  assert.equal(gone.code, 1);
  assert.match(gone.text, /emulator-5556 is not attached/);
});

test("quickstart leaves a port alone that belongs to another device or program", async () => {
  const other = await quickstart({ forwardsFn: () => "PHONE1 tcp:27189 tcp:27189\n" });
  assert.equal(other.deployed[0].port, 40001);
  assert.match(other.text, /in use by PHONE1/);
  assert.match(other.text, /run-recipe battery.json --serial emulator-5554 --daemon-port 40001/);
  const busy = await quickstart({ portFree: async () => false });
  assert.equal(busy.deployed[0].port, 40001);
  const own = await quickstart({
    forwardsFn: () => "emulator-5554 tcp:27189 tcp:27189\n",
    portFree: async () => false,
  });
  assert.equal(own.deployed[0].port, 27189);
  const again = await quickstart({
    forwardsFn: () => "PHONE1 tcp:27189 tcp:27189\nemulator-5554 tcp:40555 tcp:40555\n",
  });
  assert.equal(again.deployed[0].port, 40555);
});

test("quickstart names what is missing and how to get it", async () => {
  const noAdb = await quickstart({ adbPath: null });
  assert.equal(noAdb.code, 1);
  assert.match(noAdb.text, /platform-tools/);
  const locked = await quickstart({
    devicesFn: () => [],
    blockedFn: () => parseBlockedDevices("List of devices attached\nPHONE1\tunauthorized usb:1\n"),
  });
  assert.equal(locked.code, 1);
  assert.match(locked.text, /PHONE1 is unauthorized: unlock the phone/);
  assert.match((await quickstart({ devicesFn: () => [] })).text, /USB debugging/);

  const sdk = (stderr) => ({
    run: (command, args) =>
      args.includes("schemas")
        ? { status: 0, stdout: '"include_screen"', stderr: "" }
        : { status: 1, stdout: "", stderr },
  });
  const absent = await quickstart(sdk("No module named droidpath"));
  assert.equal(absent.code, 1);
  assert.match(absent.text, /venv \.venv/);
  const old = await quickstart(sdk("error: argument command: invalid choice: 'record'"));
  assert.match(old.text, /pip install --upgrade droidpath/);

  const oldServer = await quickstart({ run: () => ({ status: 0, stdout: "{}", stderr: "" }) });
  assert.equal(oldServer.code, 1);
  assert.match(oldServer.text, /too old for recipes/);
  assert.ok(!oldServer.text.includes("Ready."));
});

test("quickstart downloads the server only when there is none", async () => {
  let downloads = 0;
  const { code } = await quickstart({
    findBinary: () => null,
    download: async ({ allowUnverified }) => {
      assert.equal(allowUnverified, false);
      downloads += 1;
      return "/new/droidpath-mcp";
    },
  });
  assert.equal(code, 0);
  assert.equal(downloads, 1);
});

test("parseBlockedDevices skips ready devices", () => {
  const listing = "List of devices attached\nA1 device usb:1\nemulator-5554 offline\nB2 no permissions; see docs\n";
  assert.deepEqual(parseBlockedDevices(listing).map((d) => [d.serial, d.state]), [
    ["emulator-5554", "offline"],
    ["B2", "no permissions"],
  ]);
});

test("a taken port is explained when the helper is started", async () => {
  const execAdb = (args) => {
    if (args.includes("forward")) throw new Error("cannot bind listener: Address already in use");
    return "";
  };
  await assert.rejects(
    deployDaemon({ serial: "emulator-5554", jarPath: null, adbPath: "/fake", execAdb: (a) => (a.join(" ").includes("test -f") ? "OK" : execAdb(a)) }),
    /--daemon-port 0/
  );
});
