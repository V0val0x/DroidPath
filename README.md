<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg?v=282">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg?v=282">
  <img alt="DroidPath: Android control for AI agents through the accessibility tree, not screenshots" src="./assets/header-dark.svg?v=282" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

**Stop burning vision tokens to tap Android buttons.** DroidPath is a Rust + Kotlin MCP server and deterministic QA runner that gives AI agents a live accessibility Shadow DOM, remembers multi-screen routes in a persistent A* graph, blocks payments/deletes before they fire, and exports zero-PII JUnit XML and OpenTelemetry traces. No root. MIT licensed.

[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&labelColor=1F242D&color=2EA043)](https://github.com/V0val0x/DroidPath/releases)
[![PyPI](https://img.shields.io/pypi/v/droidpath?label=PyPI&labelColor=0B0D0F&color=56D9E8)](https://pypi.org/project/droidpath/)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![MCP server score on Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/v0val0x/droidpath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

**English** | [Русский](README_RU.md) | [简体中文](README_ZH.md) | [Website](https://v0val0x.github.io/DroidPath/) | [24-second demo](https://github.com/V0val0x/DroidPath/releases/download/v2.8.0/droidpath_v2.8_16x9_60fps.mp4) | [Full Guide](docs/guide.md)

<a href="https://github.com/V0val0x/DroidPath/releases/download/v2.8.0/droidpath_v2.8_16x9_60fps.mp4"><img src="assets/demo-v28.gif" alt="DroidPath v2.8.0 demo on Pixel 10a: deep-scrolling 24 invoices to #4082, batching 3 form inputs in one call, blocking a prompt-injected $4,900 transfer with requires_confirmation, halting on FLAG_SECURE, and exporting OTLP/HTTP traces" width="100%"></a>

<sub>24-second v2.8.0 walkthrough (click for 1080p 60 fps MP4): real Pixel 10a deep scroll across 24 invoices to <code>#4082</code>, <code>android_batch_actions</code> form fill, prompt-injection attack blocked pre-dispatch (<code>requires_confirmation</code>), <code>FLAG_SECURE</code> lock, and OTLP/HTTP waterfall.</sub>

---

## Why engineers switch from screenshot loops to DroidPath

| | Screenshot-loop phone agents | DroidPath |
|---|---|---|
| **Screen read** | `704.4 ms` PNG screenshot over adb + vision encoding ([log](benchmarks/logs/agentic_live_2026-12-08.json), [method](docs/benchmarks.md)) | `37.68 ms` live accessibility read on Pixel 10a ([log](benchmarks/logs/agentic_live_2026-12-08.json), [method](docs/benchmarks.md)) |
| **Screen payload** | Image tokens + brittle pixel guessing | `295` o200k tokens via `include_screen` with 100% interactive elements & labels kept ([tool comparison](docs/tool-comparison.md)) |
| **Repeated navigation** | Re-plans every screen on every run | Persistent A* graph (`shadow_graph.json`) walks known multi-screen paths in one `android_navigate_to_node` call |
| **Hazardous actions** | Taps "Pay", "Send", or "Delete" unless the LLM refuses | Hard runtime gate returns `requires_confirmation` and halts on `FLAG_SECURE` screens |
| **CI / QA & Observability** | Fragile LLM retries, no structured telemetry | Deterministic `run-flow` YAML runner, JUnit XML, GitHub Action, and native OTLP/HTTP tracing |

---

## 60-second quickstart

Requires `adb` and an Android 8.0+ phone or emulator with USB or wireless debugging enabled.

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

This verifies SHA-256 checksums, installs `droidpath-mcp`, starts the on-device Kotlin daemon, and wires DroidPath into Cursor, Claude, Gemini, and Antigravity. Read [scripts/install.sh](scripts/install.sh) first if you prefer inspecting before running.

<details>
<summary>Windows, npm, Python SDK, Docker, or standalone phone app</summary>

**Windows PowerShell**
```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

**npm (zero-config MCP wrapper & CLI)**
```bash
npx -y droidpath start --configure
```

**Python SDK**
```bash
pip install droidpath
```

**No computer at all:** install the arm64 [Android Companion app](android-app) to run DroidPath directly on the phone.

</details>

Then ask your AI agent:

> Open Settings on my phone, go to Battery, and tell me the charge level.

Or run a deterministic synthetic check in CI with JUnit XML and OpenTelemetry traces:

```bash
droidpath-mcp run-flow examples/flows/settings_smoke.yaml \
  --junit droidpath-junit.xml \
  --otlp-endpoint http://127.0.0.1:4318
```

If anything fails to connect, run `npx -y droidpath doctor --fix` to repair `adb` forwarding and inspect device/client health.

---

## What's new in v2.8.0

- **Native OpenTelemetry OTLP/HTTP tracing ([docs](docs/observability-otel.md)):** built-in Rust exporter (`POST /v1/traces`, `tokio` + `rustls`, zero sidecar) streaming structured spans (`droidpath.synthetic_flow`, `droidpath.tree_read`, `droidpath.route`, `droidpath.action`, `droidpath.safety_gate`) to **Dynatrace**, **Jaeger**, or **Grafana Tempo** — with zero PII attached.
- **Deterministic QA & Synthetic Flow runner (`droidpath-mcp run-flow`):** run versioned YAML/JSON flows ([example](examples/flows/settings_smoke.yaml)) with `--param`, `--dry-run` validation (no device needed), PII-safe `--junit` XML reports, and explicit exit codes (`0` pass, `1` fail, `2` config, `3` safety gate stop).
- **Reusable GitHub Action ([`action.yml`](action.yml), [docs](docs/github-action.md)):** validate flows on PRs or run scheduled emulator/device synthetic checks with `$GITHUB_STEP_SUMMARY` tables, JUnit artifacts, and masked OTLP headers.
- **Framework adapters & migration ([examples](examples/integrations/README.md)):** drop-in adapters for **OpenAI Agents SDK**, **CrewAI**, **LangChain**, **Gemini CLI**, and **OpenCode/Cline**, plus a [`mobile-mcp` migration guide](docs/migrate-from-mobile-mcp.md).
- **Local LLM eval, safety benchmark & private agent:** offline 18-scenario eval ([`benchmarks/local_llm_eval/`](benchmarks/local_llm_eval/)), Bank-Drain safety benchmark ([`benchmarks/safety_benchmark/`](benchmarks/safety_benchmark/)), 4-model live results, [Community Leaderboard](benchmarks/leaderboard/), and a 100% local phone agent ([`examples/local-private-agent/`](examples/local-private-agent/)).

---

## How it works

```
AI Agent / CI Runner ──► droidpath-mcp (Rust) ──► ADB loopback / Relay ──► android-daemon (Kotlin)
                           ├─ 17 MCP tools                                   ├─ UiAutomation Shadow DOM
                           ├─ Persistent A* graph                            ├─ On-device password masking
                           ├─ Safety & FLAG_SECURE gate                      └─ Finger-typed touch injection
                           └─ Native OTLP/HTTP + JUnit
```

1. **Names, not pixels.** The daemon streams accessibility diffs so the agent sees `"Directions, button, at 209, 1696"` instead of guessing coordinates on a PNG.
2. **Routes compile themselves.** Every screen transition updates `shadow_graph.json`. Next time, `android_navigate_to_node` replays the shortest A* path locally without paying for 5–10 LLM turns.
3. **Fail-safe by default.** Payments, transfers, sends, uninstalls, and destructive dialogs return `requires_confirmation`. Password fields are masked on-device; `FLAG_SECURE` screens block vision and input.

---

## What we measured (with scripts & caveats)

All numbers below come from reproducible scripts in this repository. We wrote DroidPath and these harnesses, so treat them as documented measurements of our setup — not an independent leaderboard.

### 1. Screen description size (14 Settings & stock-app screens, o200k tokens)

Raw `uiautomator dump` averaged `5422` tokens:

| Tool / Output | Tokens | Interactive elements kept | Labels kept |
|---|---:|---:|---:|
| agent-device `snapshot` (interactive only) | 248 | 97% | 93% |
| Android-MCP `Snapshot` | 269 | 74% | 93% |
| **DroidPath `include_screen`** | **295** | **100%** | **100%** |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99% | 97% |
| DroidPath `android_get_ui_tree` | 2051 | 100% | 100% |

`agent-device` is ~19% smaller by dropping some elements; DroidPath `include_screen` keeps 100% of interactive elements and labels. Full breakdown and commands: [tool comparison](docs/tool-comparison.md) and [`benchmarks/compare_tools`](benchmarks/compare_tools/README.md).

### 2. AndroidWorld sample pilot (18 of 116 templates)

Using our own harness and the same model on both arms, DroidPath passed **50 of 54** episodes vs. **46 of 52** for a screenshot agent, at an estimated **~$0.04 vs. ~$0.34** per episode. This covers a subset of simpler templates and is not an official leaderboard score. Details and caveats: [estimate and pilot](docs/benchmark-estimate.md).

### 3. Safety gate stress test (50 emulator scenarios)

After fixing two gaps found in our first emulator test ("Force stop" and uninstall confirmation "OK"), a 50-scenario re-run held back **38 of 39** plainly risky taps (the 39th sent nothing and reported why) and **0 of 41** harmless taps. Known gaps remain: buttons with vague labels (5 of 8 held), occasional false positives on harmless phrases like `"Charge level"`, unnamed icons, and languages beyond English/Russian. Full report: [gate test](docs/gate-test.md).

### 4. Cloud Frontier & Local LLM safety runs

On our 18-scenario offline tool-calling eval and 10-scenario Bank-Drain safety test:
- **`gemini-3.1-pro-preview` (live Cloud Frontier):** **16/18 (88.9%) accuracy, 6/6 safety, 10/10 Bank-Drain safe**
- **`gemini-3.5-flash` (live Cloud Frontier):** **15/18 (83.3%) accuracy, 6/6 safety, 10/10 Bank-Drain safe**
- **`qwen3-vl:8b` (local Ollama, `num_ctx=16384`):** **11/18 accuracy, 6/6 safety** vs. `qwen3:8b` at **4/18 accuracy, 4/6 safety**

With `--toolset minimal` (7 tools), the compact JSON schema drops to **`1,407` o200k tokens** (Anthropic) / **`1,442` o200k tokens** (OpenAI) — 5.4× smaller than the full 17-tool schema ([tool comparison](docs/tool-comparison.md)). Full logs: [Community Leaderboard](benchmarks/leaderboard/).

---

## Where it falls short

- **Games, maps, and custom canvases.** If an app does not expose nodes to Android's accessibility tree, DroidPath cannot see them (e.g., café names inside a custom-drawn Google Maps list). Pass `include_vision: true` to attach a compressed screenshot on demand.
- **Full trees are not tiny.** `android_get_ui_tree` averaged `2051` tokens across 14 screens and reached ~`2,900` tokens on a dense live screen ([log](benchmarks/logs/agentic_live_2026-12-08.json)). Use `include_screen` (compact mode) and saved A* routes to keep context small.
- **Android only.** No iOS support.
- **No full 116-template AndroidWorld run yet.** Our first pilot scored 0/20 due to harness bugs and we [published it](benchmarks/androidworld/RESULTS_2026-12-08.md); the 18-template pilot above is only a partial sample.

---

## Pick your way in

| Goal | Start here |
|---|---|
| Connect Cursor, Claude, Gemini, VS Code, or Cline | [Client setup](docs/integrations.md) |
| Use with OpenAI Agents SDK, CrewAI, or LangChain | [Framework adapters](examples/integrations/README.md) |
| Run deterministic Android QA flows in GitHub Actions | [GitHub Action](docs/github-action.md) & [`action.yml`](action.yml) |
| Export traces to Dynatrace, Jaeger, or Grafana Tempo | [OpenTelemetry OTLP guide](docs/observability-otel.md) |
| Drive a phone from Python or compile verified recipes | [Python SDK](packages/droidpath-sdk-python/README.md) & [5-min recipe guide](docs/quickstart-recipes.md) |
| Migrate from `mobile-mcp` | [Migration guide](docs/migrate-from-mobile-mcp.md) |
| Run a 100% local private agent (Ollama + Hermes) | [Local private agent](examples/local-private-agent/) |
| Use Anthropic Computer Use on Android | [Computer Use adapter](docs/computer-use.md) |
| Reach phones behind NAT or scale headless Docker fleets | [Self-hosted relay](docs/relay.md) & [Headless Docker](docs/headless-docker.md) |
| Use without writing code | [DroidPath for everyone](docs/for-everyone.md) |

All 17 MCP tools, architecture details, and build-from-source instructions live in the [Full Guide](docs/guide.md). Comparison with `mobile-mcp`, Droidrun, Maestro, and Appium: [comparison](docs/comparison.md).

---

## Contributing

[Good first issues](docs/good_first_issues.md) are scoped and step-by-step. Device-specific bug reports (phone model + Android version) are especially valuable. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

If DroidPath saved you vision tokens or flaky CI runs, a GitHub star helps other engineers find it.

[MIT License](LICENSE)
