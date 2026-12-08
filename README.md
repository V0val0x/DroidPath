# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

<div align="center">

### Millisecond-Scale Execution Infrastructure & API for Autonomous Android AI Agents

*Shadow DOM Streaming · Persistent A\* Symbolic UI Router · 12 MCP Tools & Python SDK · Anthropic Computer-Use Adapter · Self-Hostable WebSocket Relay · Standalone Companion App + On-Device JNI A\**

[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&color=blue)](https://github.com/V0val0x/DroidPath/releases)
[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![CodeQL](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml)
[![V0val0x/DroidPath MCP server](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![DroidPath MCP server on mcprush](https://mcprush.com/badge/droidpath-mcp/compact.svg)](https://mcprush.com/to/droidpath-mcp?ref=badge)
[![Platforms: Windows · Linux · macOS · Android](./assets/badges/platforms.svg)](https://github.com/V0val0x/DroidPath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

**English** · [Русская версия (Russian)](README_RU.md) · [Landing Page](https://v0val0x.github.io/DroidPath/) · [Launch Video](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) · [Python SDK](packages/droidpath-sdk-python/README.md) · [Computer-Use](docs/computer-use.md) · [Companion](android-app) · [Benchmarks](docs/benchmarks.md) · [Cloud Relay](docs/relay.md) · [Press Kit](docs/press-kit.md) · [Security](SECURITY.md)

[![Watch DroidPath Stage 1 Launch Video (60s, 1080p60 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/thumbnail_16x9.png)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4)

**Launch Video (60 fps H.264 + AAC):** [▶ Watch 60s Master (16:9 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) · [30s Vertical (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_vertical_30s.mp4) · [15s Teaser (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_teaser_15s.mp4) · [Captions (.srt)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1.srt) · [Comparison](docs/comparison.md) · [Changelog](CHANGELOG.md)

<details>
<summary>Inline motion preview (GIF)</summary>

![DroidPath Autonomous Android Agent Infrastructure Demo](./assets/demo-droidpath-presentation.gif)

</details>

</div>

---

## 30-Second Install

```bash
# Python SDK (PyPI)
pip install droidpath

# Native Rust MCP server + on-device Kotlin daemon + auto-configure Cursor / Claude / Gemini / Antigravity
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

> **Windows PowerShell:** `$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex`

---

## Why DroidPath?

Traditional Android automation tools were built for brittle QA scripts, and pure Vision-Language Model (VLM) loops burn thousands of tokens and 10+ seconds per task taking screenshots at every tap.

**DroidPath is built from the ground up as an execution layer for autonomous AI agents:**

- **Zero-Roundtrip Multi-Hop Routing (Layer 3 A\*):** Streams live incremental accessibility diffs (`Shadow DOM`) from an on-device Kotlin daemon over loopback TCP, compiles screens into a persistent **Spatial Graph** (`shadow_graph.json`), and executes multi-screen workflows locally in Rust with **1 LLM call instead of 4–10**.
- **Plug-and-Play Agent Schemas (OpenAI · Anthropic · MCP):** Export ready-to-use JSON function-calling schemas via CLI (`droidpath schemas`), live HTTP (`GET /schemas/openai.json`, `/schemas/anthropic.json`, `/schemas/mcp.json`), or static files in [`schemas/`](./schemas/) — zero custom parsers required.
- **Opt-In Hybrid UI Tree + Vision Streaming:** Need visual context for icons or canvases? Pass `include_vision: true` to `android_get_ui_tree` to receive both the structured UI tree and a downscaled, heavily compressed JPEG as multimodal MCP content (`text` + `image`). Strictly **off by default** and **hard-blocked on `FLAG_SECURE` screens**.
- **Self-Correcting Agentic Feedback Loop:** When an element isn't found or a route deviates, DroidPath never returns a bare `"Error"`. It returns structured, **PII-redacted telemetry** (`screen_delta`, newly appeared nodes, ranked `closest_candidates`, and `suggested_next_actions`) so agents recover in 1 turn.
- **Official Python SDK (`droidpath`):** Stdlib-only typed client over all 12 MCP tools with portable parameterized macros (`MacroStore`), SQLite episodic/factual `AgentMemory` + `DroidPathAgent`, CDP `BrowserSession`, and `UsageGuard` entitlements.
- **Anthropic Computer-Use Adapter (`droidpath[computer-use]`):** Drop-in `computer_toolset_20260801` and `computer_20250124` backend combining live UI trees + compressed JPEGs with DroidPath safety gates.
- **Self-Hostable WebSocket Cloud Relay (`droidpath-relay`, `--relay`):** Outbound WebSocket NAT traversal from `android-daemon --relay` to `droidpath-mcp --relay` with separate device/client tokens, zero inbound ports, no `adb forward`, and sub-ms loopback relay overhead.
- **Headless Docker-Android Fleets:** Scale parallel autonomous agents inside headless Linux containers with ephemeral non-colliding daemon ports (`--daemon-port 0`), `ADB_SERVER_SOCKET` routing, `sys.boot_completed` synchronization, and graceful `SIGTERM` shutdown.
- **Safety & Privacy by Construction:** Mandatory Human-in-the-Loop (`requires_confirmation`) gating for hazardous actions (payments, transfers, deletes), automatic `FLAG_SECURE` / biometric pause, on-device password masking, and Luhn card / OTP PII redaction before hashing or persistence.

---

## Agentic Benchmark Summary

Measured live over USB ADB on an unlocked **Google Pixel 10a (`com.android.settings`, 54 interactive nodes)** using `node scripts/benchmark_agentic.mjs --mode live --json` against compiled `target/release/droidpath-mcp`:

**Live Pixel 10a Hardware Primitives & End-to-End Suite:**
- **Shadow DOM Read Latency:** **`37.68 ms`** steady-state (`65.40 ms` cold connect) vs **`2,504.7 ms`** `adb uiautomator dump` (**66× faster** · `11.7 KB` vs `29.4 KB` XML). Raw log: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json)
- **Live E2E Multi-Step Navigation (`Display`, `Battery`, `About phone`):** **`100%` success (3/3)** at **`601 ms` avg Cold-Start** (Seed Graph hydration) and **`563 ms` avg Warm A\***
- **Opt-In Hybrid Vision (`include_vision: true`, `540×1212` JPEG q45 + 59 nodes):** **`826.45 ms` · `38.7 KB` JPEG** vs **`704.4 ms` · `230.2 KB` raw PNG** from `adb screencap -p` (**5.9× smaller payload**)

**Multi-Step Architecture & Cost Comparison (`$3.00 / 1M` input tokens · Replay Model):**

| Architecture | Avg LLM Calls / Task | Avg Tokens / Task | Avg Task Time | Est. Cost / 1k Tasks | Live Success Rate |
|---|---:|---:|---:|---:|---:|
| **DroidPath (Shadow DOM + A\* Router)** | **1.0** | **39** *(warm A\*)* / **~1,135** *(cold tree)* | **465 ms** *(563 ms live)* | **$0.12** | **100% (3/3 live)** |
| **Pure Vision (Screenshots + VLM)** | 4.2 | 7,673 | 9,954 ms | $23.02 *(192× higher)* | — |
| **Appium / `uiautomator` XML** | 4.2 | 29,400 | 8,946 ms | $88.20 *(735× higher)* | — |

**Reproducible Anthropic Computer-Use Benchmark (`packages/droidpath-sdk-python/benchmarks/compare_computer_use.py`):**
Measured across **5 Settings tasks (`Open Night Light`, `Open Internet`, `Open Battery`, `Open Apps`, `Open About phone`), mock Android daemon, scripted oracle**:
- **Tokens:** **`28,254 → 11,037`** (**`2.56×` fewer tokens**, `12` vision turns vs `5` DroidPath calls)
- **Cost:** **`$0.10204 → $0.03911`** (**`2.61×` lower cost**)
- **Modeled Latency & Success:** **`24.03 s → 10.02 s`** at **`5/5 vs 5/5` (`100%`)** task parity

Full hardware & replay methodology and reproduction commands are in [**docs/benchmarks.md**](docs/benchmarks.md).

---

## Quick Start (1-Click Native Install)

**Prerequisites:** Android 8.0+ (API 26+) with USB/Wireless Debugging (no root; the optional Companion APK enables standalone mode) and `adb` (`brew install android-platform-tools` / `winget install Google.PlatformTools` / `sudo apt install adb`).

**macOS & Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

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

The official stdlib-only SDK wraps all 12 MCP tools with typed methods, portable parameterized macros, SQLite agent memory, and a Chrome DevTools browser bridge:

```bash
pip install droidpath
```

```python
from droidpath import DroidPathClient

with DroidPathClient() as client:
    result = client.navigate_to_node("Night Light", auto_explore=True)
    print(result.status, result.data)
```

- **Portable Macros (`client.recording`, `MacroStore`, `client.run_macro`):** Record versioned, `${parameter}`-parameterized flows across MCP or `--relay` with automatic safety stops on `requires_confirmation` and `FLAG_SECURE`.
- **Agent Memory & Planner Loop (`AgentMemory`, `DroidPathAgent`):** SQLite episodic/factual memory with keyword recall paired with `RulePlanner`, `ScriptedPlanner`, or optional `AnthropicPlanner`.
- **Browser Content Bridge (`BrowserSession`):** Stdlib-only Chrome DevTools Protocol client for page text, element rects, clicks, and accessibility trees with automatic `adb forward` cleanup.

See [packages/droidpath-sdk-python/README.md](packages/droidpath-sdk-python/README.md) for the full SDK guide.

## Android Companion App (standalone mode)

The optional Companion APK runs DroidPath entirely on the phone. In **standalone mode** an Android `AccessibilityService` hosts the same NDJSON daemon protocol on `127.0.0.1:27289`, paired with an **on-device Rust A\* router over JNI (`crates/droidpath-android`)**, so agents need neither a computer nor Shizuku. When **Shizuku** is available the app can also start the existing daemon with shell privileges, and **Developer mode** exposes the relay URL, tokens and a pairing QR for `droidpath-mcp --relay`.

- No root and no desktop required in standalone mode (`AccessibilityService` + on-device Rust A\* via JNI).
- First-run onboarding, saved recipes (for example Night Light), live screen tree, run history.
- Labels that look destructive or financial are blocked pending explicit confirmation, and every step is written to a local audit log.
- Verified on a Pixel 10a (Android 17): the Night Light recipe completes from the app with no Shizuku daemon running.

<div align="center">

![DroidPath Companion](assets/companion.png)

</div>

Source: [`android-app/`](android-app) · Architecture: [ADR-001](docs/adr/ADR-001-droidpath-companion-architecture.md) · Roadmap: [docs/companion/roadmap.md](docs/companion/roadmap.md)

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

Control Android devices behind NAT over outbound WebSockets without inbound ports or `adb forward` (sub-ms loopback relay overhead):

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
*(Current limitation: `android_type_text` and `BrowserSession` require a local `adb` companion and are unavailable in relay-only mode.)* See [**docs/relay.md**](docs/relay.md) for deployment and TLS setup.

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
- `ADB_SERVER_SOCKET` routes ADB cleanly across Docker networks or to a host ADB server.

See [**docs/headless-docker.md**](docs/headless-docker.md) for fleet scaling and macOS/CI host-ADB recipes.

---

## Standardized Agent Tool Surface (12 Tools)

The 12 tools in `main` (9 of them in the 2.5.1 release) are exposed consistently across MCP (`tools/list`), OpenAI (`schemas/openai-tools.json`), and Anthropic (`schemas/anthropic-tools.json`):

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
| `android_launch_app` | Opens an installed app by package name and returns the foreground window (hazardous packages need confirmation). *(next release)* |
| `android_wait_for` | Waits until a text or content-desc label appears or disappears, so an agent verifies the screen changed instead of assuming it. *(next release)* |
| `android_set_slider` | Sets a slider (brightness, volume) to an exact fraction; a raw swipe does not land reliably. *(next release)* |

---

## Architecture

```
┌────────────────────────────────────────────────────────────────────────────┐
│  AI Agents · Python SDK (droidpath) · Computer-Use Adapter · Claude/OpenAI │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ MCP (stdio / HTTP+SSE) + /schemas/*.json
                                ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  droidpath-mcp & droidpath-core (Native Rust · Zero JVM · ~2 MB)           │
│  • Layer 3 A* Spatial Graph Router & Persistent shadow_graph.json          │
│  • Self-Correcting Agentic Feedback Loop (Delta + PII-Redacted Ranking)    │
│  • Hazardous HITL Gatekeeper & FLAG_SECURE Privacy Pause                   │
└───────────┬──────────────────────────────────────────┬─────────────────────┘
            │ Loopback TCP NDJSON (:27189 or :0)       │ --relay (WSS Outbound)
            ▼                                          ▼
┌───────────────────────────────┐      ┌─────────────────────────────────────┐
│  Local USB / Wi-Fi ADB        │      │  droidpath-relay (NAT Broker)       │
└───────────┬───────────────────┘      └───────────────┬─────────────────────┘
            │                                          │ Outbound WebSocket
            ▼                                          ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  android-daemon.jar (app_process) · Companion APK (Standalone + JNI A*)    │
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

- [Contributing Guide](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Security Policy](SECURITY.md) · [Accessibility](ACCESSIBILITY.md)
- Licensed under the [MIT License](LICENSE).
