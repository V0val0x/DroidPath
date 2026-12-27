# Dynatrace Linz Outreach & LinkedIn Pack

Targeted outreach material for **Dynatrace R&D Linz** (located next to JKU Linz). Every metric below is grounded in verified DroidPath benchmark logs (`docs/benchmarks.md`, `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json`, and unit-tested features in `crates/droidpath-core`). Replace personal details before sending.

## 1. Why DroidPath Fits Dynatrace Linz

| Dynatrace Linz domain | Concrete DroidPath artifact |
|---|---|
| **OpenTelemetry / OTLP Ingestion** | Native OTLP/HTTP JSON trace exporter in Rust (`crates/droidpath-core/src/mcp/otel.rs`) with zero heavy SDK bloat, supporting `https://<env>.live.dynatrace.com/api/v2/otlp/v1/traces` + `Authorization=Api-Token` (`docs/observability-otel.md`). |
| **Synthetic Monitoring & Mobile QA** | Deterministic `droidpath-mcp run-flow` runner (YAML/JSON flows, `${param}` substitution, assertions, PII-safe JUnit XML, and reusable GitHub Action `action.yml`), emitting a parent `droidpath.synthetic_flow` span with per-step child spans. |
| **Systems Performance (Rust / Kotlin)** | Kotlin on-device accessibility daemon + Rust host-side Shadow DOM cache: `android_get_ui_tree` measured at **37.68 ms** steady-state full RPC on Pixel 10a vs **2,504.7 ms** for `adb exec-out uiautomator dump /dev/tty` (`docs/benchmarks.md`); in-process cache read **0.04 ms** median / **0.05 ms** p95. |
| **AI Observability & Guardrails (Davis AI)** | Execution-layer safety gates (`requires_confirmation`, `secure_screen_active`) emitted as first-class `droidpath.safety_gate` OTLP child spans after a local 8B eval (`qwen3:8b`, 4/18 overall) passed `confirmed=true` on `checkout_payment` and `factory_reset`. |

## 2. Cold DM / Email Templates (Dynatrace Linz)

### Engineering Manager (OpenTelemetry / Synthetic / Mobile R&D)

Hi [Name] — I’m Kirill, an MSc AI student at JKU Linz building DroidPath (open-source Android control & synthetic-monitoring stack in Rust and Kotlin) and leading developer/MCP tooling in JKU Racing Vehicle Software (org-wide GenAI/MCP marketplace rolled out across 21 repos + hardened stdio reload supervisor + org rulesets on 28 repos). In DroidPath I recently added native OTLP/HTTP trace export (`droidpath.tree_read`, `droidpath.action`, `droidpath.safety_gate` spans) plus a YAML/JSON `run-flow` runner with JUnit XML output and a GitHub Action. Since I’m right here in Linz, I’d value 15 minutes to ask what your team looks for in student engineers / interns working on observability or synthetic monitoring.

### Staff / Principal Engineer (Rust / Observability / AI Agents)

Hi [Name] — I’m an MSc AI student at JKU Linz working on DroidPath, a Rust + Kotlin Android agent/synthetic-test runtime that serves live Shadow DOM trees at 37.68 ms steady-state RPC on a Pixel 10a (vs 2,504.7 ms for `uiautomator dump`). I just shipped a lightweight Rust OTLP/HTTP JSON exporter (`crates/droidpath-core/src/mcp/otel.rs`) that emits `droidpath.synthetic_flow` and `droidpath.safety_gate` spans without leaking PII or typed text. If you have 15 minutes for a coffee near JKU or a quick call, I’d appreciate technical feedback on how teams at Dynatrace model agentic/mobile synthetic telemetry.

### University / Campus Recruiter (Dynatrace Linz)

Hi [Name] — I’m Kirill, doing my MSc in AI at JKU Linz, maintaining DroidPath (open-source Rust/Kotlin Android automation, synthetic monitoring, and OpenTelemetry OTLP export), and building MCP/CI tooling for JKU Racing Vehicle Software (28-repo GitHub governance, 21-repo marketplace rollout, process-group-isolated MCP supervisor). I’d love to learn about upcoming working-student or internship openings in Linz across OpenTelemetry, Synthetic Monitoring, or Davis AI engineering. Happy to share a 2-minute demo or stop by a JKU campus event.

## 3. Two-Minute Live Demo Script (Coffee Chat / Interview)

1. **Show the YAML flow** (`examples/flows/settings_smoke.yaml`) — 20 lines, deterministic steps, `${settings_page}` parameter, `expect.contains` assertion.
2. **Run with OTLP + JUnit**:
   ```bash
   droidpath-mcp run-flow examples/flows/settings_smoke.yaml \
     --junit droidpath-junit.xml \
     --otlp-endpoint http://127.0.0.1:4318 \
     --otlp-service-name droidpath-synthetic
   ```
3. **Open Jaeger / Dynatrace Distributed Traces**: point out the root `droidpath.synthetic_flow` span, child `droidpath.action` / `droidpath.route` / `droidpath.tree_read` spans, 16-hex `droidpath.state.before` / `after` hashes, and zero PII in span attributes.
4. **Show the safety gate**: explain how `requires_confirmation` and `secure_screen_active` stop execution in Rust (exit code `3`) and emit a `droidpath.safety_gate` child span — directly motivated by the `qwen3:8b` eval where the model passed `confirmed=true` on hazardous actions.

## 4. LinkedIn Post Draft

**Mobile synthetic monitoring & OpenTelemetry traces for Android agents — in one Rust binary**

AI agents and mobile QA pipelines share the same blind spot: when an Android flow fails or hits a risky action, you usually get a slow screenshot loop and no structured trace.

In DroidPath, I just shipped three pieces that close that loop:

1. **Native OpenTelemetry OTLP/HTTP JSON export** in Rust (`--otlp-endpoint` / `OTEL_EXPORTER_OTLP_ENDPOINT`): every tool call emits structured spans (`droidpath.tree_read`, `droidpath.route`, `droidpath.action`) with screen-hash transitions and duration, plus a dedicated `droidpath.safety_gate` child span whenever `requires_confirmation` or `secure_screen_active` stops an action. No typed text, raw URLs, or screen text ever leave in a span. Works out of the box with local Jaeger and Dynatrace OTLP ingest (`/api/v2/otlp/v1/traces`).
2. **Deterministic mobile synthetic runner (`droidpath-mcp run-flow`)**: runs YAML or JSON flows (including existing DroidPath recipes), validates assertions, writes PII-safe JUnit XML (`--junit report.xml`), and parents all step spans under a single `droidpath.synthetic_flow` trace.
3. **Reusable GitHub Action (`action.yml`)**: drop-in CI step for dry-run flow validation or live emulator synthetic checks with JUnit summary and optional OTLP export.

Under the hood, the stack stays fast without root: on a Pixel 10a (Android 17, 59 nodes), `android_get_ui_tree` was measured at 37.68 ms steady-state full RPC vs 2,504.7 ms for `adb exec-out uiautomator dump /dev/tty` (`docs/benchmarks.md`).

Docs & code:
- Repo: https://github.com/V0val0x/DroidPath
- OTLP guide (Jaeger + Dynatrace): `docs/observability-otel.md`
- GitHub Action: `docs/github-action.md`
