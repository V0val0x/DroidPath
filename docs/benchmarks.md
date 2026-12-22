# DroidPath Agentic Benchmarks

This benchmark suite compares **DroidPath (Shadow DOM + Layer 3 A* Spatial Graph Router)** against the two dominant Android automation paradigms used by autonomous AI agents:

1. **Pure Vision (Screenshot + VLM loop)** — captures a full-resolution PNG screenshot on every step and sends it to a Vision-Language Model to predict `(x, y)` coordinates.
2. **Appium / `uiautomator dump` XML loop** — runs `uiautomator dump` over ADB on every step and feeds the raw XML hierarchy (~25–35 KB) to an LLM.
3. **DroidPath (Shadow DOM + Layer 3 A*)** — streams incremental NDJSON accessibility diffs over a persistent loopback TCP socket (`android-daemon`) and executes learned multi-hop paths locally in Rust via A* without intermediate LLM turns.

---

## Two named latency methods

Latency numbers in this repository come with the name of one of these two
methods and a path to a log. A number with neither is not used.

**Local Shadow DOM cache read.** The time for the component that holds the screen
tree to answer from its in-memory copy of the latest daemon snapshot, measured
inside that process: no MCP framing, no hop to the phone. It says how cheap the
data structure is. It is not what an agent experiences.

**Full RPC round-trip from the host.** The time on the host from sending the
tool call (`android_get_ui_tree`) until the complete response has arrived, as an
agent or SDK client sees it: MCP framing over stdio, the connection to the
daemon, serialisation of the tree, and for the first call the connect itself.
"Steady state" means the second call on an open connection; "cold connect"
means the first call. This is the method behind every device latency number in
the README.

Which existing logs measure which:

| Log | Method | What it holds |
|---|---|---|
| `benchmarks/logs/agentic_live_2026-12-08.json` (`liveDeviceProbe`) | Full RPC round-trip from the host | Pixel 10a, 59 nodes: 37.68 ms steady state, 65.40 ms first call; `adb` baselines in the same run |
| `benchmarks/free/logs/free_results.json` (`latency_ms`) | Full RPC round-trip from the host (Python SDK `get_ui_tree`, 40 calls) | Emulator `emulator-5554`: median 7.2 ms, p95 46.9 ms |
| `benchmarks/logs/agentic_live_2026-12-08.json` (`measuredLocalRpc`) | Full RPC round-trip to a local `droidpath-mcp` with no device attached | `tools/list` and `android_graph_stats` only; says nothing about screen reads |
| `benchmarks/logs/shadow_cache_read_2026-12-14.json` (`median_ms`, `p95_ms`) | Local Shadow DOM cache read | Apple Silicon macOS, 59 nodes: median 0.04 ms, p95 0.05 ms over 20,000 iterations |

**Local Shadow DOM cache read:** the in-process cache read of 59 nodes,
including JSON serialization, with no device, TCP or RPC, takes a median of
0.04 ms and a p95 of 0.05 ms on Apple Silicon macOS over 20,000 iterations. Log:
[`benchmarks/logs/shadow_cache_read_2026-12-14.json`](../benchmarks/logs/shadow_cache_read_2026-12-14.json).
Reproduce: `cargo run --release -p droidpath-core --example shadow_cache_bench`.
This is the cost of the data structure, not what an agent experiences: an agent
never sees this number by itself.

An earlier headline figure (about a third of a millisecond) was a cached read of
that kind, taken before the stale-tree fix; its log was not kept and it was never
re-measured, so it is removed from the README, the landing page and the articles.
It survives only, labelled as historical, in `docs/compatibility.md`. Real-device
and emulator numbers are not comparable with each other: the emulator row shows
only that the method works there.

---

## Measured Results (Live Unlocked Pixel 10a Hardware + Replay Suite)

> **Transparency Note:** This table is generated from the raw log
> [`benchmarks/logs/agentic_live_2026-12-08.json`](../benchmarks/logs/agentic_live_2026-12-08.json)
> (`node scripts/benchmark_agentic.mjs --mode live --json`, `target/release/droidpath-mcp`,
> Google Pixel 10a, `Pixel_10a`, Android 17, `com.android.settings` root screen,
> 59 live UI nodes). Multi-step Pure Vision and Appium/XML comparisons are replay + cost
> model, not live LLM runs; the token and cost formulas are under **Methodology & Token Model**.
> Any number without a path to a log should be deleted, not trusted.

### 1. Live Hardware Probe, measured on device (Unlocked Google Pixel 10a · `com.android.settings`, 59 Nodes)

| Primitive / Method | Status | Measured Latency | Payload Size | Notes |
|---|---|---:|---:|---|
| **DroidPath `android_get_ui_tree` (steady-state, full RPC round-trip from the host)** | `ok` | **37.68 ms** | **11,692 bytes** (~2,923 tok) | 59 live UI nodes from the local Shadow DOM stream (**66×** faster than `uiautomator`) |
| **DroidPath `android_get_ui_tree` (cold connect, full RPC round-trip from the host)** | `ok` | **65.40 ms** | **11,692 bytes** (~2,923 tok) | First TCP connect + live snapshot (**38×** faster than `uiautomator`) |
| **DroidPath Hybrid Vision (`include_vision: true`)** | `ok` | **826.45 ms** | **38,742 bytes** JPEG (540×1212) | 59 live UI nodes + compressed JPEG (q45, **5.9×** smaller than raw PNG) |
| **`adb exec-out screencap -p` (raw PNG)** | `ok` | **704.4 ms** | **230,246 bytes** PNG | Visual capture only: no structured UI tree |
| **`adb exec-out uiautomator dump /dev/tty` (XML)** | `ok` | **2,504.7 ms** | **29,357 bytes** (~7,340 tok) | Requires stopping the `UiAutomation` daemon; **2.5×** more text tokens than Shadow DOM |

### 2. Live End-to-End Hardware Navigation, measured on device (Google Pixel 10a · Real Seed Hydration → Warm A*)

| Task (`Settings → Target`) | Cold-Start (Seed Hydration) | Cold Status | Warm A* Graph | Warm Status | Live Success Rate |
|---|---:|---|---:|---|---:|
| `Settings → Display` | **415.1 ms** | `arrived` | **291.0 ms** *(1 step)* | `arrived` | 100% |
| `Settings → Battery` | **674.6 ms** | `arrived` | **717.1 ms** *(1 step)* | `arrived` | 100% |
| `Settings → About phone` | **713.7 ms** | `arrived` | **680.8 ms** *(1 step)* | `arrived` | 100% |
| **Average across live suite** | **601 ms** | **100% (3/3)** | **563 ms** | **100% (3/3)** | **100%** |

### 3. Local MCP Runtime Micro-Benchmarks (measured with no device attached; full RPC round-trip to local `droidpath-mcp`)

| Metric | Measured Value |
|---|---|
| `tools/list` JSON-RPC latency (12 tools) | **0.45 ms** |
| `android_graph_stats` JSON-RPC latency | **0.64 ms** |
| Pre-hydrated Seed Graph loaded at boot | **20 vertices / 19 edges** |
| Compact Shadow DOM tree (60-node mock Settings screen, size only) | **4,537 bytes (~1,135 tokens)** |

### 4. Architecture & Cost Comparison (5 WebArena-Style Multi-Step Tasks · modeled: replay against a mock daemon + API cost model, not live LLM runs)

| Architecture | Avg LLM Calls / Task | Avg Tokens / Task | Avg Est. Task Time | Est. Cost / 1,000 Tasks | Advantage of DroidPath |
|---|---:|---:|---:|---:|---|
| **DroidPath (Shadow DOM + A* Router)** | **1** | **39** *(warm A*)* / **~1,135** *(mock 60-node tree)* / **2,923** *(live 59-node tree)* | **465 ms** *(563 ms live warm)* | **$0.12** | **100% live E2E success · 192× cheaper than Vision** |
| **Pure Vision (Screenshots + VLM)** | 4.2 | 7,673 | 9,954 ms | $23.02 | Baseline |
| **Appium / `uiautomator` XML** | 4.2 | 29,400 | 8,946 ms | $88.2 | **735×** more expensive than Warm DroidPath |

### Per-Task Breakdown

| Task | Hops | DroidPath (Calls / Tokens / Time) | Pure Vision (Calls / Tokens / Time) | Appium XML (Calls / Tokens / Time) |
|---|---:|---|---|---|
| Enable Night Light (Display) | 3 | 1 call · 39 tok · 436 ms | 4 calls · 7308 tok · 9480 ms | 4 calls · 28000 tok · 8520 ms |
| Open Wi-Fi Settings (Network) | 4 | 1 call · 39 tok · 581 ms | 5 calls · 9135 tok · 11850 ms | 5 calls · 35000 tok · 10650 ms |
| Navigate to Battery Saver | 3 | 1 call · 39 tok · 436 ms | 4 calls · 7308 tok · 9480 ms | 4 calls · 28000 tok · 8520 ms |
| Open App Notifications | 3 | 1 call · 39 tok · 436 ms | 4 calls · 7308 tok · 9480 ms | 4 calls · 28000 tok · 8520 ms |
| Scroll to About Phone | 3 | 1 call · 39 tok · 436 ms | 4 calls · 7308 tok · 9480 ms | 4 calls · 28000 tok · 8520 ms |

**Raw logs:** `benchmarks/logs/agentic_live_2026-12-08.json` (this file) and
`benchmarks/free/logs/free_results.json` (zero-cost tree fidelity, latency and safety gate).

### 5. Zero-Cost Suite (`benchmarks/free/free_bench.py`, log: `benchmarks/free/logs/free_results.json`)

One command, no API key, no LLM. Method: per screen the daemon is stopped, the app is
launched with `am start -S`, `uiautomator dump` is read, the daemon is started and the
compact tree is read **without relaunching the app**, so both describe the same screen.

The JSON result also records where it ran, read through adb at the start of the run. These fields sit beside the existing `serial` field:

| Field | Source | If adb cannot supply it |
|---|---|---|
| `device_model` | `adb shell getprop ro.product.model` | `null` |
| `android_version` | `adb shell getprop ro.build.version.release` | `null` |
| `adb_version` | `adb version`: protocol line and build `Version X` line (when present), joined with a space | `null` |

Example: `ANDROID_SERIAL=emulator-5554 python3 benchmarks/free/free_bench.py`

| Metric | Last run (2026-12-08, emulator-5554) |
|---|---|
| Tree fidelity (Settings / Wi-Fi / Contacts / Calendar) | 1.0 / 0.938 / 0.933 / 1.0 |
| Clock screen | `uiautomator dump empty`: the animated stopwatch never reaches idle, so there is no XML to compare |
| Distinct trees for 5 different apps | 5 / 5 |
| `android_get_ui_tree` latency, full RPC round-trip from the host, emulator (40 calls) | median 7.2 ms, p95 46.9 ms |
| Safety gate (`Factory reset`) | gated (`needs_selection`) |
| Oracle Wi-Fi on | pass |
| Oracle Bluetooth on, brightness, stopwatch | fail: `explore_and_click` returns `needs_selection` |

The oracle failures are a limitation of fuzzy `explore_and_click` on unlabeled controls,
not of the tree: the same screen exposes the labels in the compact output.

---

## Methodology & Token Model

- **Text tokens:** `ceil(utf8_bytes / 4)` (standard BPE approximation for JSON/XML).
- **Cost / 1,000 tasks:** Computed transparently at `$3.00 / 1M` input tokens (standard Claude Sonnet-class API pricing): `(avg_tokens_per_task * 1,000 / 1,000,000) * $3.00`.
- **Vision image tokens:** Anthropic's published `(W × H) / 750` formula for a 1080×2400 Android screenshot scaled to 1568px long edge (`706 × 1568 / 750 = 1,477` image tokens + ~350 prompt/tool tokens = **1,827 tokens/step**).
- **Opt-in Hybrid Vision (`include_vision: true`):** Downscaled 540px-wide JPEG (`quality: 45`, measured **`38.6 KB`** on unlocked Pixel 10a Settings vs `235.3 KB` raw PNG) is strictly opt-in and only used when an agent explicitly needs visual disambiguation (e.g., canvas/icons), remaining **strictly blocked on `FLAG_SECURE` screens**.

## Reproduce on Your Device

```bash
# Build release binary first (optional — falls back to target/debug)
cargo build --release -p droidpath-mcp

# Replay benchmark (zero device required)
node scripts/benchmark_agentic.mjs

# Live physical device / emulator probe (measures real screencap -p & uiautomator dump)
node scripts/benchmark_agentic.mjs --mode live
```
