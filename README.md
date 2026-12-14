<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg">
  <img alt="DroidPath: Android control for AI agents through the accessibility tree, not screenshots" src="./assets/header-light.svg" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

<div align="center">

### Control an Android phone from your AI agent, one known route in one LLM call

[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&color=blue)](https://github.com/V0val0x/DroidPath/releases)
[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![CodeQL](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml)
[![V0val0x/DroidPath MCP server](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![DroidPath MCP server on mcprush](https://mcprush.com/badge/droidpath-mcp/compact.svg)](https://mcprush.com/to/droidpath-mcp?ref=badge)
[![Platforms: Windows, Linux, macOS, Android](./assets/badges/platforms.svg)](https://github.com/V0val0x/DroidPath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

**English** | [Русская версия (Russian)](README_RU.md) | [Landing Page](https://v0val0x.github.io/DroidPath/) | [Launch Video](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) | [Python SDK](packages/droidpath-sdk-python/README.md) | [Computer-Use](docs/computer-use.md) | [Companion](android-app) | [Benchmarks](docs/benchmarks.md) | [Cloud Relay](docs/relay.md) | [Press Kit](docs/press-kit.md) | [Security](SECURITY.md)

</div>

Control an Android phone from your AI agent. DroidPath runs a known route as one tool call instead of one LLM turn per tap. The screen is read in 37.68 ms instead of 704.4 ms for a screenshot, about 18x faster, measured on a Pixel 10a ([docs/benchmarks.md](docs/benchmarks.md)). It works through MCP inside the Claude, Cursor or Gemini client you already pay for, so DroidPath itself adds no separate API bill; modeled token use is far lower than a screenshot loop ([docs/benchmarks.md](docs/benchmarks.md)).

<!-- Demo video slot: paste the user-attachments URL here when it exists. Until then the thumbnail below links to the launch video. -->

[![Watch DroidPath Stage 1 Launch Video (60s, 1080p60 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/thumbnail_16x9.png)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4)

**Launch Video (60 fps H.264 + AAC):** [▶ Watch 60s Master (16:9 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) | [30s Vertical (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_vertical_30s.mp4) | [15s Teaser (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_teaser_15s.mp4) | [Captions (.srt)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1.srt) | [Comparison](docs/comparison.md) | [Changelog](CHANGELOG.md)

| | **DroidPath** | [mobile-mcp](https://github.com/mobile-next/mobile-mcp) | [Droidrun / Mobilerun](https://github.com/droidrun/droidrun) | [Maestro](https://github.com/mobile-dev-inc/Maestro) | [Appium](https://github.com/appium/appium) |
|---|---|---|---|---|---|
| iOS | No | Simulator and real device | Real device and simulator | Simulator; "Physical iOS devices are not yet supported" | Yes, through drivers such as `xcuitest` |
| Needs a PC | Yes, or the Companion APK on the phone | Yes (Node.js 20+, platform SDK tools) | Runs on your machine with `adb`; cloud option | Yes (Java 17+) | Host-side server |
| Reads the screen with | Accessibility tree; JPEG only on request | Accessibility snapshots, screenshots as alternative | Accessibility tree plus screenshots | Accessibility layer | WebDriver; LLM-facing format not verified |
| Token cost | Modeled only ([docs/benchmarks.md](docs/benchmarks.md)) | Not verified (no figures in README) | Not verified | Not verified | Not verified |
| License | MIT | Apache-2.0 | MIT | Apache-2.0 | Apache-2.0 |

Full table with per-source notes: [docs/comparison.md](docs/comparison.md).

**Safety in plain words.** Start in Approval Mode, where you approve each tool call in your MCP client. Move to Autopilot, where the client auto-approves ordinary calls, once you trust a flow. Both are settings of the MCP client, not a DroidPath switch. In both modes navigation, exploring, taps, long presses and sliders stop with `requires_confirmation` on payments, transfers, sends and deletes, raw coordinates included. `confirmed: true` lets the action through after a person approves it. On `FLAG_SECURE` screens those tools, plus waiting, swiping, typing and key presses, stop with `secure_screen_active`, and screenshots are blocked. Home, Back, volume and power still work there. Limits: a sideways swipe from a hazardous label (slide to pay) and ENTER, SPACE, DPAD_CENTER or `press_enter` while a Send or Pay button is on screen also stop until `confirmed: true`; coordinates cannot be judged without a fresh accessibility tree, buttons drawn without a label cannot be recognized, and hazard words cover English and Russian only.

## Install

```bash
# 1. npm CLI: deploys the Shadow DOM daemon over adb and writes MCP client configs
npx -y droidpath start --configure
npx -y droidpath doctor          # checks adb, device, daemon, MCP binary and configs
```

> The npm package does not bundle the native `droidpath-mcp` server. It uses the one found in `~/.droidpath/bin` or on `PATH`, which the installer below puts there.

```bash
# 2. Native installer: Rust MCP server + on-device Kotlin daemon + auto-configure Cursor / Claude / Gemini / Antigravity
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

The installer downloads release binaries and checks their SHA-256, but you are still piping a script into a shell: [read `scripts/install.sh`](scripts/install.sh) first.

> **Windows PowerShell:** `$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex`

Python SDK (PyPI): `pip install droidpath`

### Requirements

`adb` on the host (`brew install android-platform-tools` / `winget install Google.PlatformTools` / `sudo apt install adb`) and an Android 8.0+ device with USB or Wireless Debugging. No root. The **Companion APK** (arm64) is the way to run without a PC: it hosts the daemon on the phone itself (see [Android Companion App](#android-companion-app-standalone-mode)).

## What is in the box

*Shadow DOM Streaming, Persistent A\* Symbolic UI Router, 15 MCP Tools & Python SDK, Anthropic Computer-Use Adapter, Self-Hostable WebSocket Relay, Standalone Companion App + On-Device JNI A\**

Rust core and `droidpath-mcp` server, Kotlin on-device daemon, persistent A\* graph router, Tauri desktop HUD, Python SDK, Anthropic computer-use adapter, self-hostable relay, headless Docker-Android fleets and the Companion app.

---

## Why DroidPath?

A pure Vision-Language Model (VLM) loop that takes a screenshot at every tap needs 4.2 LLM calls and 7,673 tokens per task in the modeled comparison below; a warm A\* route needs 1 call and 39 tokens. That comparison is a replay model, not a live-LLM measurement.

**DroidPath is an execution layer for autonomous AI agents:**

- **Zero-Roundtrip Multi-Hop Routing (Layer 3 A\*):** Streams live incremental accessibility diffs (`Shadow DOM`) from an on-device Kotlin daemon over loopback TCP, compiles screens into a persistent Spatial Graph (`shadow_graph.json`), and executes multi-screen workflows locally in Rust with 1 LLM call instead of 4–10.
- **Plug-and-Play Agent Schemas (OpenAI, Anthropic, MCP):** Export ready-to-use JSON function-calling schemas via CLI (`droidpath schemas`), live HTTP (`GET /schemas/openai.json`, `/schemas/anthropic.json`, `/schemas/mcp.json`), or static files in [`schemas/`](./schemas/) — zero custom parsers required.
- **Opt-In Hybrid UI Tree + Vision Streaming:** Need visual context for icons or canvases? Pass `include_vision: true` to `android_get_ui_tree` to receive both the structured UI tree and a downscaled, heavily compressed JPEG as multimodal MCP content (`text` + `image`). Off by default and hard-blocked on `FLAG_SECURE` screens.
- **Self-Correcting Agentic Feedback Loop:** When an element isn't found or a route deviates, DroidPath never returns a bare `"Error"`. It returns structured, PII-redacted telemetry (`screen_delta`, newly appeared nodes, ranked `closest_candidates`, and `suggested_next_actions`).
- **QA Input Variation (`natural_timing`, `timing_seed`):** Off by default; varies tap position, touch duration, swipe path and typing pace to test touch targets, gesture handling and text fields. Pass the returned seed back to repeat a failing run.
- **Vision Fallback (`auto_vision_fallback`):** Off by default; adds numbered boxes to the screenshot when fewer than 5 labelled nodes are visible or after 2 misses in a row. Never on secure screens.
- **Official Python SDK (`droidpath`):** Stdlib-only typed client over all 15 MCP tools with portable parameterized macros (`MacroStore`), SQLite episodic/factual `AgentMemory` + `DroidPathAgent`, CDP `BrowserSession`, and `UsageGuard` entitlements.
- **Anthropic Computer-Use Adapter (`droidpath[computer-use]`):** Drop-in `computer_toolset_20260801` and `computer_20250124` backend combining live UI trees + compressed JPEGs with DroidPath safety gates.
- **Self-Hostable WebSocket Cloud Relay (`droidpath-relay`, `--relay`):** Outbound WebSocket NAT traversal from `android-daemon --relay` to `droidpath-mcp --relay` with separate device/client tokens, zero inbound ports and no `adb forward`.
- **Headless Docker-Android Fleets:** Scale parallel autonomous agents inside headless Linux containers with ephemeral non-colliding daemon ports (`--daemon-port 0`), `ADB_SERVER_SOCKET` routing, `sys.boot_completed` synchronization, and graceful `SIGTERM` shutdown.
- **Safety & Privacy by Construction:** Mandatory Human-in-the-Loop (`requires_confirmation`) gating for hazardous actions (payments, transfers, deletes), `FLAG_SECURE` stops in navigation, explore, wait and direct input with screenshots blocked, on-device password masking, and Luhn card / OTP PII redaction before hashing or persistence.

---

## Agentic Benchmark Summary

Every number below comes from the raw log [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) (`node scripts/benchmark_agentic.mjs --mode live --json`, compiled `target/release/droidpath-mcp`, Google Pixel 10a, Android 17, `com.android.settings` root screen, 59 live UI nodes), unless another log is named. Each number carries its method; the two latency methods are defined in [docs/benchmarks.md](docs/benchmarks.md#two-named-latency-methods).

**Measured on a real device (full RPC round-trip from the host):**
- **`android_get_ui_tree`:** **`37.68 ms`** steady state (`65.40 ms` first call, including the connect) against **`2,504.7 ms`** for `adb uiautomator dump` taken in the same run, which is about 66x in steady state and 38x on the first call. Payload `11.7 KB` against `29.4 KB` of XML. Log: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json).
- **Live multi-step navigation (`Display`, `Battery`, `About phone`):** `100%` (3/3) at `601 ms` average from a cold start (Seed Graph hydration) and `563 ms` average on the warm A\* graph. Log: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json).
- **Opt-in hybrid vision (`include_vision: true`, 540x1212 JPEG q45 plus 59 nodes):** `826.45 ms` and `38.7 KB`, against `704.4 ms` and `230.2 KB` for a raw PNG from `adb screencap -p` (the JPEG is 5.9x smaller; the PNG carries no UI tree and is faster to take). Log: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json).

**Local cache read (not what an agent sees):** an in-process Shadow DOM cache read of 59 nodes, including JSON serialization with no device, TCP or RPC, has a median of 0.04 ms and a p95 of 0.05 ms on Apple Silicon macOS over 20,000 iterations ([log](benchmarks/logs/shadow_cache_read_2026-12-14.json), [method](docs/benchmarks.md#two-named-latency-methods)).

**Modeled, not measured with a live LLM** (replay against a mock daemon plus a cost model of `$3.00 / 1M` input tokens; token counts and task times for the two baselines are estimates):

| Architecture | Avg LLM calls / task | Avg tokens / task | Avg modeled task time | Est. cost / 1k tasks | Source |
|---|---:|---:|---:|---:|---|
| **DroidPath (Shadow DOM + A\* router)** | 1.0 | 39 (warm A\*) / ~1,135 (mock 60-node tree) / 2,923 (live 59-node tree) | 465 ms (563 ms live warm) | $0.12 | [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) |
| **Pure Vision (screenshots + VLM)** | 4.2 | 7,673 | 9,954 ms | $23.02 (192x the DroidPath model figure) | [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) |
| **Appium / `uiautomator` XML** | 4.2 | 29,400 | 8,946 ms | $88.20 (735x the DroidPath model figure) | [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) |

The 192x and 735x ratios are ratios between modeled costs, not measured savings. The live success rate (3/3) applies only to the DroidPath row's navigation suite; the baselines were not run live.

**Computer-use adapter:** a reproducible five-task comparison (mock Android daemon, scripted oracle, not a live device or live LLM) is described with its result table in [docs/computer-use.md](docs/computer-use.md) and runs with `packages/droidpath-sdk-python/benchmarks/compare_computer_use.py`. It has no log file under `benchmarks/` yet, so no headline number is quoted here.

**Zero-cost suite and AndroidWorld:** the no-API-key suite (`benchmarks/free/free_bench.py`, log `benchmarks/free/logs/free_results.json`) lists its failures openly in [docs/benchmarks.md](docs/benchmarks.md). The first AndroidWorld pilot (`benchmarks/androidworld/RESULTS_2026-12-08.md`) is not a trustworthy DroidPath number yet: the DroidPath arm scored 0/20 for harness reasons that are still being diagnosed.

Full methodology and reproduction commands: [**docs/benchmarks.md**](docs/benchmarks.md). Treat any number without a path to a log as unproven.

---

## Quick Start (1-Click Native Install)

**Prerequisites:** Android 8.0+ (API 26+) with USB/Wireless Debugging (no root; the optional Companion APK enables standalone mode) and `adb` (`brew install android-platform-tools` / `winget install Google.PlatformTools` / `sudo apt install adb`).

**macOS & Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Read the script first: [scripts/install.sh](scripts/install.sh) is the exact file this command downloads and runs.

**Windows (PowerShell):**
```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

Verify installation and start the agent API:
```bash
droidpath-mcp doctor                        # Verify ADB, devices, daemon JAR & Spatial Graph
droidpath-mcp --stdio                       # Run MCP server over stdio (Claude, Cursor, Gemini CLI)
droidpath-mcp --http --port 8766            # Run loopback HTTP/SSE + /schemas/* API
droidpath-mcp schemas --format openai       # Print standardized OpenAI function-calling schema
```

---

## Python SDK (`droidpath`)

The official stdlib-only SDK wraps all 15 MCP tools with typed methods, portable parameterized macros, SQLite agent memory, and a Chrome DevTools browser bridge:

```bash
pip install droidpath
```

```python
from droidpath import DroidPathClient

with DroidPathClient() as client:
    result = client.navigate_to_node("Night Light", auto_explore=True)
    print(result.status, result.data)
```

- **Portable Macros (`client.recording`, `MacroStore`, `client.run_macro`):** Record versioned, `${parameter}`-parameterized flows across MCP or `--relay` with automatic stops when a tool returns `requires_confirmation` or `secure_screen_active`.
- **Agent Memory & Planner Loop (`AgentMemory`, `DroidPathAgent`):** SQLite episodic/factual memory with keyword recall paired with `RulePlanner`, `ScriptedPlanner`, or optional `AnthropicPlanner`.
- **Browser Content Bridge (`BrowserSession`):** Stdlib-only Chrome DevTools Protocol client for page text, element rects, clicks, and accessibility trees with automatic `adb forward` cleanup.
- **Media Fixtures (`push_media`, `cleanup_media`):** Copy an image or video into the device gallery, then remove it.
- **Health Checks (`check_health`, `ensure_healthy`):** Probe the live screen once, or retry with backoff and restart a dead server between long jobs.
- **Model-Free Test Export (`export_test`, `npx droidpath export-test`):** Turn a recorded macro into a standalone pytest file; the npm command needs Python and the `droidpath` package.
- **Ready-Made Recipes (`recipes/`):** Six versioned macros for common flows, including two human-in-the-loop recipes that stop at a hazardous step.

See [packages/droidpath-sdk-python/README.md](packages/droidpath-sdk-python/README.md) for the full SDK guide.

## Android Companion App (standalone mode)

The optional Companion APK runs DroidPath entirely on the phone. In standalone mode an Android `AccessibilityService` hosts the same NDJSON daemon protocol on `127.0.0.1:27289`, paired with an on-device Rust A\* router over JNI (`crates/droidpath-android`), so agents need neither a computer nor Shizuku. When Shizuku is available the app can also start the existing daemon with shell privileges, and Developer mode exposes the relay URL, tokens and a pairing QR for `droidpath-mcp --relay`.

- No root and no desktop required in standalone mode (`AccessibilityService` + on-device Rust A\* via JNI).
- First-run onboarding, saved recipes (for example Night Light), live screen tree, run history.
- Labels that look destructive or financial are blocked pending explicit confirmation, and every step is written to a local audit log.
- Verified on a Pixel 10a (Android 17): the Night Light recipe completes from the app with no Shizuku daemon running.

<div align="center">

![DroidPath Companion](assets/companion.png)

</div>

Source: [`android-app/`](android-app) | Architecture: [ADR-001](docs/adr/ADR-001-droidpath-companion-architecture.md) | Roadmap: [docs/companion/roadmap.md](docs/companion/roadmap.md)

## Anthropic Computer-Use Adapter (`droidpath[computer-use]`)

Drop-in [Anthropic computer-use](https://docs.anthropic.com/en/docs/build-with-claude/computer-use) backend supporting both `computer_toolset_20260801` and `computer_20250124`, pairing compressed JPEGs with DroidPath's structured UI tree and safety gates:

```python
from droidpath import DroidPathClient
from droidpath_computer_use import ComputerUseAdapter

with DroidPathClient(deploy=True) as client:
    adapter = ComputerUseAdapter(client)
    state = adapter.screen_state()
    tools = [adapter.toolset_definition()]  # computer_toolset_20260801
    # Pass state.content_blocks() to Claude, then run:
    result = adapter.execute_tool_use(tool_use_block)
```

Install with `pip install "droidpath[computer-use]"`. See [docs/computer-use.md](docs/computer-use.md) for action mappings and benchmark reproduction.

## Cloud Relay (Devices Behind NAT)

Control Android devices behind NAT over outbound WebSockets without inbound ports or `adb forward`:

```bash
# 1. Self-host droidpath-relay with docker-compose
cp deploy/relay/.env.example deploy/relay/.env   # set separate device and client tokens
docker compose --env-file deploy/relay/.env -f deploy/relay/docker-compose.yml up --build

# 2. Start on-device daemon with outbound relay bridge
app_process / com.shadowgraph.daemon.DaemonMain \
  --port 27189 --relay wss://relay.example.com --device-id pixel-8 --relay-token "$DROIDPATH_RELAY_DEVICE_TOKEN"
```

```python
from droidpath import DroidPathClient

with DroidPathClient(
    relay_url="wss://relay.example.com",
    relay_token="<client token>",
    relay_device_id="pixel-8",
) as client:
    print(client.navigate_to_node("Display > Night Light", auto_explore=True).status)
```

CLI bridge: `droidpath-mcp --stdio --relay wss://relay.example.com --device-id pixel-8 --relay-token "$DROIDPATH_RELAY_CLIENT_TOKEN"`.
*(Current limitations in relay-only mode: `BrowserSession`, `android_get_screen_info`, `android_open_url` and `android_launch_app` need a local `adb` and are unavailable. `android_type_text` works over relay since 2.5.1 through the daemon's `type_text` command; an older daemon rejects it with `unknown_cmd:type_text`.)* See [**docs/relay.md**](docs/relay.md) for deployment and TLS setup.

## Agent Framework & SDK Integrations

### LangChain (`langchain-mcp-adapters`)
```python
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent

async with MultiServerMCPClient({
    "droidpath": {"command": "droidpath-mcp", "args": ["--stdio"], "transport": "stdio"}
}) as client:
    agent = create_react_agent("anthropic:claude-sonnet-5-5", client.get_tools())
    await agent.ainvoke({"messages": [("user", "Open Display settings and enable Night Light.")]})
```

### CrewAI (`MCPServerAdapter`)
```python
from crewai import Agent, Task, Crew
from crewai_tools import MCPServerAdapter
from mcp import StdioServerParameters

with MCPServerAdapter(StdioServerParameters(command="droidpath-mcp", args=["--stdio"])) as tools:
    operator = Agent(role="Android Operator", goal="Execute Android workflows", backstory="...", tools=tools)
    task = Task(description="Navigate to Battery Saver via android_navigate_to_node(auto_explore=true).", expected_output="Arrival JSON", agent=operator)
    Crew(agents=[operator], tasks=[task]).kickoff()
```

### OpenAI & Anthropic SDKs (Zero-Parser Schemas)
```bash
# Export static JSON schemas or fetch live from http://127.0.0.1:8766/schemas/*
droidpath-mcp schemas --format openai    > openai-tools.json
droidpath-mcp schemas --format anthropic > anthropic-tools.json
```

See [**docs/integrations.md**](docs/integrations.md) for complete Python/TypeScript examples covering **OpenAI SDK**, **Anthropic SDK (with opt-in hybrid vision)**, **LangChain**, **CrewAI**, **MCP**, and the **Self-Correcting Feedback Loop**.

---

## Headless Docker-Android Agent Fleets

Run parallel autonomous Android agents without any GUI or VNC overhead:

```bash
export DROIDPATH_AUTH_TOKEN="local-dev-token"
docker compose -f docker-compose.headless.yml up --build -d
```

- Dynamic ephemeral ports (`--daemon-port 0`) prevent TCP collisions across parallel workers.
- `DROIDPATH_HEADLESS=1` waits for `sys.boot_completed=1` and enables exponential backoff `UiAutomation` retries.
- `ADB_SERVER_SOCKET` routes ADB across Docker networks or to a host ADB server.

See [**docs/headless-docker.md**](docs/headless-docker.md) for fleet scaling and macOS/CI host-ADB recipes.

---

## Standardized Agent Tool Surface (15 Tools)

The 15 tools in release 2.6.0 are exposed consistently across MCP (`tools/list`), OpenAI (`schemas/openai-tools.json`), and Anthropic (`schemas/anthropic-tools.json`):

| Tool | Role |
|---|---|
| `android_navigate_to_node` | Primary multi-hop A\* graph router (`auto_explore: true` falls back to live discovery). |
| `android_explore_and_click` | Live Shadow DOM semantic search + bounded auto-scroll + graph edge recording. |
| `android_get_ui_tree` | Live compact UI tree inspection + opt-in hybrid JPEG vision (`include_vision: true`, blocked on `FLAG_SECURE`). |
| `android_graph_stats` | Read-only Spatial Graph telemetry (vertices, edges, active hash, daemon status). |
| `android_list_devices` | Enumerates connected USB, Wi-Fi, and emulator ADB targets. |
| `android_tap_element` | Direct pixel or selector tap with structured `feedback` telemetry on miss. |
| `android_swipe` | Zero-fling daemon touch swipe / drag with graph recording. |
| `android_type_text` | ASCII & Unicode text entry (safe shell quoting / clipboard paste) + optional ENTER. |
| `android_keyevent` | System & hardware keyevents (`HOME`, `BACK`, `ENTER`, `APP_SWITCH`, etc.). |
| `android_launch_app` | Opens an installed app by package name and returns the foreground window (hazardous packages need confirmation). |
| `android_wait_for` | Waits until a text or content-desc label appears or disappears, so an agent verifies the screen changed instead of assuming it. |
| `android_set_slider` | Sets a slider (brightness, volume) to an exact fraction; a raw swipe does not land reliably. |
| `android_long_press` | Long-presses a node by label, or raw x/y, for `duration_ms` (default 600): context menus, drag handles. |
| `android_open_url` | Opens a web link or deep link (https, market://, geo:, tel:, mailto: or an app scheme) through a VIEW intent. `file:`, `content:`, `javascript:`, `intent:` and `data:` URLs are rejected; checkout-like URLs need confirmation. Needs `adb`. |
| `android_get_screen_info` | Read-only screen size, density, rotation and orientation. Needs `adb`. |

---

## Trace & replay

Record every tool call of a session and read it back as an HTML report:

```bash
droidpath-mcp --trace ~/.droidpath/traces          # or set DROIDPATH_TRACE_DIR
droidpath-mcp trace view ~/.droidpath/traces/trace-<time>-<id>.jsonl [--out report.html]
```

- `--trace <dir>` writes one `trace-<UTC time>-<id>.jsonl` file per server run and prints its path to stderr. `DROIDPATH_TRACE_DIR` is only a default: `--trace` wins and a blank value is ignored. The file is created with mode `0600` on Unix.
- Each line records the tool name, arguments, duration, error flag, screen hash before and after, up to five on-screen labels and a result preview (at most 2000 characters).
- Typed text is never saved: for `android_type_text` the arguments become `***`, the result is replaced by a summary and no labels are kept. Text typed earlier in the session (3 characters or more) is scrubbed from later labels, previews and arguments, and all strings pass through `redact_pii` (card numbers, OTP codes).
- Other on-screen labels and tool results (app names, messages, addresses) are saved as they are after that redaction. Review a trace before attaching it to a public issue.
- A trace failure never fails a tool call; it only logs to stderr.
- `trace view` writes one self-contained HTML file (inline CSS, no JavaScript, no external resources) with the call count, errors, total tool time, screen changes and a table of every call. Without `--out` the report sits next to the trace with an `.html` extension. It refuses to overwrite the trace file, and the report is also created with mode `0600` on Unix. Malformed lines are skipped and counted in the report.

"Replay" here means reading a recorded session; `trace view` does not re-run the calls.

---

## DroidPath vs Other Tools

The full comparison, with per-source notes, is in [docs/comparison.md](docs/comparison.md).

**If you need iOS, use another tool:** mobile-mcp, Droidrun and Appium list iOS support in their READMEs, and DroidPath does not support it. For repeatable test suites rather than agents, Maestro and Appium are built for that.

---

## Architecture

```
┌────────────────────────────────────────────────────────────────────────────┐
│  AI Agents, Python SDK (droidpath), Computer-Use Adapter, Claude/OpenAI    │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ MCP (stdio / HTTP+SSE) + /schemas/*.json
                                ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  droidpath-mcp & droidpath-core (Native Rust, Zero JVM, ~2 MB)             │
│  • Layer 3 A* Spatial Graph Router & Persistent shadow_graph.json          │
│  • Self-Correcting Agentic Feedback Loop (Delta + PII-Redacted Ranking)    │
│  • Hazardous HITL Gatekeeper & FLAG_SECURE Stops (Nav/Explore/Wait/Input)  │
└───────────┬──────────────────────────────────────────┬─────────────────────┘
            │ Loopback TCP NDJSON (:27189 or :0)       │ --relay (WSS Outbound)
            ▼                                          ▼
┌───────────────────────────────┐      ┌─────────────────────────────────────┐
│  Local USB / Wi-Fi ADB        │      │  droidpath-relay (NAT Broker)       │
└───────────┬───────────────────┘      └───────────────┬─────────────────────┘
            │                                          │ Outbound WebSocket
            ▼                                          ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  android-daemon.jar (app_process), Companion APK (Standalone + JNI A*)     │
│  • Event-Driven UiAutomation / AccessibilityService Shadow DOM (live push) │
│  • Native Zero-Fling Input Injection & Opt-In Compressed Hybrid Vision     │
└────────────────────────────────────────────────────────────────────────────┘
```

DroidPath is **100% `shadow_graph.json` compatible** with native macOS [**AndOnMac**](https://github.com/V0val0x/AndOnMac) and includes an optional **Tauri v2 Desktop HUD** (`apps/droidpath-desktop`) for live visual debugging and graph inspection.

---

## Building & Testing from Source

```bash
# Rust core, MCP server & Cloud Relay
cargo test -p droidpath-core -p droidpath-mcp -p droidpath-relay
cargo clippy -p droidpath-core -p droidpath-mcp -p droidpath-relay --all-targets -- -D warnings

# Kotlin Android daemon (tests + single-DEX android-daemon.jar)
./android-daemon/scripts/build-dex.sh
node packages/droidpath-cli/scripts/sync-daemon.mjs

# Python SDK & Anthropic Computer-Use Adapter
pytest packages/droidpath-sdk-python/tests -q
python packages/droidpath-sdk-python/benchmarks/compare_computer_use.py

# Node CLI
node --test packages/droidpath-cli/test/cli.test.mjs

# Reproducible Hardware Benchmark
node scripts/benchmark_agentic.mjs
```

---

## Community & License

- [Contributing Guide](CONTRIBUTING.md) | [Code of Conduct](CODE_OF_CONDUCT.md) | [Security Policy](SECURITY.md) | [Accessibility](ACCESSIBILITY.md)
- Licensed under the [MIT License](LICENSE).
