# OpenTelemetry (OTLP/HTTP) Observability

`droidpath-mcp` has a built-in OpenTelemetry OTLP/HTTP JSON trace exporter (`POST /v1/traces`, `Content-Type: application/json`) implemented directly in `crates/droidpath-core/src/mcp/otel.rs` over `tokio` + `rustls` (no external collector agent or sidecar required).

Every MCP tool call and every `droidpath-mcp run-flow` synthetic check can stream structured spans to **Dynatrace**, **Jaeger**, **Grafana Tempo**, **OpenTelemetry Collector**, or any OTLP/HTTP JSON backend.

## 1. Quickstart: Local Jaeger

Start Jaeger all-in-one with OTLP/HTTP enabled on port `4318`:

```bash
docker run --rm --name jaeger \
  -p 16686:16686 \
  -p 4318:4318 \
  jaegertracing/all-in-one:latest
```

Run `droidpath-mcp` (MCP server or synthetic flow runner) pointing at Jaeger:

```bash
# MCP stdio/HTTP server mode
droidpath-mcp --stdio \
  --otlp-endpoint http://127.0.0.1:4318 \
  --otlp-service-name droidpath-local

# Or Mobile Synthetic Monitoring flow mode
droidpath-mcp run-flow examples/flows/settings_smoke.yaml \
  --junit droidpath-junit.xml \
  --otlp-endpoint http://127.0.0.1:4318 \
  --otlp-service-name droidpath-synthetic
```

Open `http://127.0.0.1:16686`, select service `droidpath-local` (or `droidpath-synthetic`), and inspect the trace waterfall.

## 2. Dynatrace OTLP Ingest

Dynatrace accepts standard OTLP/HTTP JSON directly on `/api/v2/otlp/v1/traces`.

1. Create a Dynatrace API token with the **`openTelemetryTrace.ingest`** (`Ingest OpenTelemetry traces`) scope.
2. Export standard OpenTelemetry environment variables (or pass `--otlp-endpoint` / `--otlp-header`):

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="https://<your-env-id>.live.dynatrace.com/api/v2/otlp"
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Api-Token <your-dt-api-token>"
export OTEL_SERVICE_NAME="droidpath-mobile-synthetic"

droidpath-mcp run-flow examples/flows/settings_smoke.yaml \
  --junit droidpath-junit.xml
```

When `OTEL_EXPORTER_OTLP_ENDPOINT` or `--otlp-endpoint` does not already end with `/v1/traces`, DroidPath automatically appends `/v1/traces` per the OpenTelemetry OTLP/HTTP specification.

Header values (including API tokens) are never printed to stdout or stderr.

## 3. Configuration Reference

| CLI flag | Environment variable fallback | Default | Notes |
|---|---|---|---|
| `--otlp-endpoint <url>` | `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, then `OTEL_EXPORTER_OTLP_ENDPOINT` | *(disabled)* | `http://` or `https://`; `/v1/traces` appended for `--otlp-endpoint` / `OTEL_EXPORTER_OTLP_ENDPOINT`, whereas `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` is used verbatim per OTel spec |
| `--otlp-header <k=v>` | `OTEL_EXPORTER_OTLP_TRACES_HEADERS`, then `OTEL_EXPORTER_OTLP_HEADERS` | *(none)* | Repeatable CLI flag; env uses standard `k1=v1,k2=v2` with percent-decoding |
| `--otlp-service-name <s>` | `OTEL_SERVICE_NAME` | `droidpath-mcp` | Sets `service.name` resource attribute |

CLI flags always override environment variables for endpoint, service name, and matching header names (case-insensitive).

## 4. Span Taxonomy & Attributes

DroidPath maps MCP tool calls and synthetic flows to semantic span names:

| Span name | Emitted for |
|---|---|
| `droidpath.synthetic_flow` | Root span for `droidpath-mcp run-flow` (parent of all step spans in the run) |
| `droidpath.tree_read` | `android_get_ui_tree`, `android_get_screen_info`, `android_get_setting`, `android_wait_for` |
| `droidpath.route` | `android_navigate_to_node` |
| `droidpath.action` | `android_explore_and_click`, `android_tap_element`, `android_type_text`, `android_swipe`, `android_keyevent`, `android_launch_app`, `android_open_url`, `android_set_slider`, `android_long_press` |
| `droidpath.safety_gate` | Child span emitted whenever `requires_confirmation` or `secure_screen_active` stops an action |
| `droidpath.telemetry` | `android_graph_stats`, `android_list_devices` |

### Span Attributes

On tool spans:
- `droidpath.tool.name` (string): exact MCP tool name
- `droidpath.tool.seq` (int): monotonic call sequence number
- `droidpath.tool.duration_ms` (int): wall-clock duration in milliseconds
- `droidpath.tool.status` (string): safe status word (`ok`, `error`, `needs_selection`, `requires_confirmation`, `secure_screen_active`)
- `droidpath.tool.is_error` (bool)
- `droidpath.state.before` / `droidpath.state.after` (string): 16-hex structural screen hash
- `droidpath.state.changed` (bool): whether the screen hash changed during the call
- `droidpath.device.relay_mode` (bool)

On `droidpath.safety_gate` child spans:
- `droidpath.safety.gate` (string): `requires_confirmation` or `secure_screen_active`
- `droidpath.safety.blocked` (bool): `true`
- `droidpath.tool.name` (string)

On `droidpath.synthetic_flow` root spans:
- `droidpath.flow.name` (string)
- `droidpath.flow.steps_total`, `droidpath.flow.steps_passed`, `droidpath.flow.steps_failed`, `droidpath.flow.steps_skipped` (int)
- `droidpath.flow.status` (string): `passed`, `failed`, `requires_confirmation`, or `secure_screen_active`

## 5. Privacy & Resilience Guarantees

- **No PII in spans**: typed text (`android_type_text`), raw URLs, tool arguments, and on-screen text labels are never attached to OTLP spans.
- **Non-blocking**: spans are queued on a bounded async channel (`try_send`) and flushed in batches. Collector timeouts or network errors are logged to stderr and never break Android tool execution.
- **Clean shutdown flush**: `droidpath-mcp run-flow`, `--stdio`, and `--http` flush pending spans before exiting.
