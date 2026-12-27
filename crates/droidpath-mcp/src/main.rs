use std::collections::BTreeMap;
use std::path::PathBuf;
use std::process::ExitCode;
use std::sync::Arc;

use droidpath_core::mcp::trace_audit::{render_audit_csv, render_audit_json};
use droidpath_core::mcp::trace_junit::render_junit;
use droidpath_core::mcp::trace_report::{load_trace_with_stats, render_html_with, ReportMeta};
use droidpath_core::{
    parse_flow_str, parse_otlp_header_arg, parse_otlp_headers_env, render_flow_junit, resolve_flow,
    run_flow, DroidPathAdbRunner, DroidPathHttpServer, DroidPathManager, DroidPathMcpServerCore,
    DroidPathPersistenceCoordinator, DroidPathStdioTransport, OtlpConfig, OtlpExporter,
    ScrcpyBridge, ToolSchemaExporter, ToolSchemaFormat, ToolsetProfile, TraceWriter,
};
use serde_json::json;
use tokio::io::{AsyncReadExt, AsyncWriteExt};

/// Verifies that an actual NDJSON `android-daemon` process is alive behind `127.0.0.1:<port>`,
/// rather than a stale `adb forward` tunnel that accepts TCP and immediately sends EOF.
async fn probe_daemon_alive(port: u16) -> bool {
    let Ok(Ok(mut stream)) = tokio::time::timeout(
        std::time::Duration::from_millis(350),
        tokio::net::TcpStream::connect(("127.0.0.1", port)),
    )
    .await
    else {
        return false;
    };
    let _ = stream.write_all(b"{\"cmd\":\"ping\"}\n").await;
    let _ = stream.flush().await;
    let mut buf = [0u8; 64];
    matches!(
        tokio::time::timeout(std::time::Duration::from_millis(350), stream.read(&mut buf)).await,
        Ok(Ok(n)) if n > 0 && buf[..n].contains(&b'{')
    )
}

#[derive(Debug)]
enum CommandMode {
    Stdio,
    Http,
    Deploy {
        serial: Option<String>,
    },
    StopDaemon {
        serial: Option<String>,
    },
    Devices,
    Stats,
    Doctor,
    Schemas {
        format: ToolSchemaFormat,
    },
    RunFlow {
        flow_path: PathBuf,
        params: BTreeMap<String, String>,
        junit_out: Option<PathBuf>,
        dry_run: bool,
        serial: Option<String>,
    },
    Help,
    Version,
}

struct CliConfig {
    mode: CommandMode,
    bind_host: String,
    port: u16,
    daemon_port: u16,
    graph_path: PathBuf,
    daemon_jar_path: Option<PathBuf>,
    auth_token: Option<String>,
    relay_url: Option<String>,
    relay_token: Option<String>,
    relay_device_id: Option<String>,
    trace_dir: Option<PathBuf>,
    otlp_endpoint: Option<String>,
    otlp_append_v1_traces: bool,
    otlp_headers: Vec<(String, String)>,
    otlp_service_name: Option<String>,
    toolset: ToolsetProfile,
    toolset_explicit: bool,
}

fn usage_text() -> String {
    format!(
        r#"droidpath-mcp v{} — Cross-Platform Persistent A* Symbolic UI Router & Shadow DOM MCP Server

USAGE:
  droidpath-mcp [--stdio | --http] [OPTIONS]
  droidpath-mcp <SUBCOMMAND> [OPTIONS]

SUBCOMMANDS:
  deploy                  Auto-inject android-daemon.jar (SHA-256 cached adb push + forward + app_process)
  stop-daemon             Stop running android-daemon on device and remove adb port forward
  devices                 List connected USB & Wireless ADB Android devices (JSON)
  stats                   Show persisted Spatial Graph telemetry (JSON)
  doctor                  Run environment & device diagnostics (ADB, daemon JAR, TCP :27189, scrcpy)
  schemas                 Export standardized JSON tool schemas (OpenAI, Anthropic, MCP, or all)
  run-flow <file.yaml|json> [--param k=v] [--junit <file.xml>] [--dry-run]
                          Execute a deterministic mobile synthetic/QA flow with optional JUnit XML & OTLP trace export
  trace view <file.jsonl> [--out <file.html>]
                          Render a recorded trace as a self-contained HTML report (default: next to the trace, .html)
  trace junit <file.jsonl> [--out <file.xml>]
                          Export a recorded trace as JUnit XML (default: next to the trace, .xml)
  trace export <file.jsonl> [--format json|csv] [--out <file>]
                          Export a recorded trace as a flat audit table: seq, timestamp, tool, duration, status (default: json, next to the trace, .audit.json)

OPTIONS:
  --stdio                 Run JSON-RPC 2.0 MCP server over stdin/stdout (default)
  --http                  Run HTTP/SSE MCP server (default bind: 127.0.0.1:<port>)
  --bind-host <addr>      HTTP/SSE bind address; non-loopback requires --auth-token (default: 127.0.0.1, or DROIDPATH_BIND_HOST)
  --port <port>           HTTP/SSE listen port (default: 8766)
  --daemon-port <port>    Android Shadow DOM daemon TCP forward port; 0 = dynamic ephemeral port (default: 27189)
  --format <fmt>          Schema export format for 'schemas': openai | anthropic | mcp | all (default: all)
  --export-schemas <fmt>  Shorthand to export JSON tool schemas and exit (openai | anthropic | mcp | all)
  --toolset <profile>     MCP tool catalog profile: full | minimal (default: full, or DROIDPATH_TOOLSET)
  --serial <serial>       Target ADB device serial (for deploy / stop-daemon)
  --graph-path <path>     Spatial Graph JSON persistence path (default: ~/.droidpath/shadow_graph.json)
  --daemon-jar <path>     Path to single-DEX android-daemon.jar
  --auth-token <token>    Optional Bearer token for HTTP/SSE requests (mandatory for non-loopback --bind-host; or DROIDPATH_AUTH_TOKEN)
  --relay <url>           Tunnel the daemon stream through a WebSocket relay (ws:// or wss://; or DROIDPATH_RELAY_URL)
  --relay-token <token>   Consumer token for the relay (or DROIDPATH_RELAY_CLIENT_TOKEN)
  --device-id <id>        Device id registered on the relay (or DROIDPATH_RELAY_DEVICE_ID)
  --trace <dir>           Record every tool call to a redacted JSONL trace in <dir> (or DROIDPATH_TRACE_DIR)
  --otlp-endpoint <url>   Export OpenTelemetry OTLP/HTTP trace spans to <url> (or OTEL_EXPORTER_OTLP_TRACES_ENDPOINT / OTEL_EXPORTER_OTLP_ENDPOINT)
  --otlp-header <k=v>     Extra HTTP header for OTLP export, repeatable (or OTEL_EXPORTER_OTLP_HEADERS)
  --otlp-service-name <s> OpenTelemetry service.name attribute (default: droidpath-mcp, or OTEL_SERVICE_NAME)
  --param <k=v>           Flow parameter for 'run-flow', repeatable (also reads DROIDPATH_PARAM_<K>)
  --junit <file.xml>      Write PII-safe JUnit XML report for 'run-flow'
  --dry-run               Validate 'run-flow' file and print resolved plan without touching a device
  -v, --version           Print version
  -h, --help              Show this help
"#,
        DroidPathMcpServerCore::SERVER_VERSION
    )
}

fn parse_args(args: &[String]) -> Result<CliConfig, String> {
    let env_bind_host = std::env::var("DROIDPATH_BIND_HOST").ok();
    let env_auth_token = std::env::var("DROIDPATH_AUTH_TOKEN").ok();
    let env_relay_url = std::env::var("DROIDPATH_RELAY_URL").ok();
    let env_relay_token = std::env::var("DROIDPATH_RELAY_CLIENT_TOKEN").ok();
    let env_relay_device_id = std::env::var("DROIDPATH_RELAY_DEVICE_ID").ok();
    let env_trace_dir = std::env::var("DROIDPATH_TRACE_DIR").ok();
    let env_otlp_traces_endpoint = std::env::var("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT").ok();
    let env_otlp_endpoint = std::env::var("OTEL_EXPORTER_OTLP_ENDPOINT").ok();
    let env_otlp_headers = std::env::var("OTEL_EXPORTER_OTLP_TRACES_HEADERS")
        .ok()
        .filter(|s| !s.trim().is_empty())
        .or_else(|| std::env::var("OTEL_EXPORTER_OTLP_HEADERS").ok());
    let env_otlp_service = std::env::var("OTEL_SERVICE_NAME").ok();
    let env_toolset = std::env::var("DROIDPATH_TOOLSET").ok();
    parse_args_with_env_full(
        args,
        env_bind_host.as_deref(),
        env_auth_token.as_deref(),
        env_relay_url.as_deref(),
        env_relay_token.as_deref(),
        env_relay_device_id.as_deref(),
    )
    .map(|cfg| apply_trace_env(cfg, env_trace_dir.as_deref()))
    .map(|cfg| {
        apply_otlp_env(
            cfg,
            env_otlp_traces_endpoint.as_deref(),
            env_otlp_endpoint.as_deref(),
            env_otlp_headers.as_deref(),
            env_otlp_service.as_deref(),
        )
    })
    .and_then(|cfg| apply_toolset_env(cfg, env_toolset.as_deref()))
}

/// Applies `DROIDPATH_TOOLSET` when `--toolset` was not passed explicitly.
fn apply_toolset_env(mut cfg: CliConfig, env_toolset: Option<&str>) -> Result<CliConfig, String> {
    if !cfg.toolset_explicit {
        if let Some(raw) = env_toolset.map(str::trim).filter(|s| !s.is_empty()) {
            cfg.toolset = ToolsetProfile::parse(raw).ok_or_else(|| {
                format!("Invalid DROIDPATH_TOOLSET '{raw}' (expected: full | minimal)")
            })?;
        }
    }
    Ok(cfg)
}

/// `DROIDPATH_TRACE_DIR` is only a default: `--trace` wins, blank values are ignored.
fn apply_trace_env(mut cfg: CliConfig, env_trace_dir: Option<&str>) -> CliConfig {
    if cfg.trace_dir.is_none() {
        cfg.trace_dir = env_trace_dir
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(PathBuf::from);
    }
    cfg
}

/// Applies `OTEL_*` environment defaults without overriding explicit CLI flags.
/// Per the OpenTelemetry OTLP/HTTP spec, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` is
/// used as-is (no `/v1/traces` auto-append), whereas `OTEL_EXPORTER_OTLP_ENDPOINT`
/// and `--otlp-endpoint` auto-append `/v1/traces` when absent.
fn apply_otlp_env(
    mut cfg: CliConfig,
    env_traces_endpoint: Option<&str>,
    env_base_endpoint: Option<&str>,
    env_headers: Option<&str>,
    env_service: Option<&str>,
) -> CliConfig {
    if cfg.otlp_endpoint.is_none() {
        if let Some(ep) = env_traces_endpoint.map(str::trim).filter(|s| !s.is_empty()) {
            cfg.otlp_endpoint = Some(ep.to_string());
            cfg.otlp_append_v1_traces = false;
        } else if let Some(ep) = env_base_endpoint.map(str::trim).filter(|s| !s.is_empty()) {
            cfg.otlp_endpoint = Some(ep.to_string());
            cfg.otlp_append_v1_traces = true;
        }
    }
    if let Some(raw_headers) = env_headers.map(str::trim).filter(|s| !s.is_empty()) {
        let mut merged = parse_otlp_headers_env(raw_headers);
        for (cli_k, cli_v) in cfg.otlp_headers {
            if let Some(existing) = merged
                .iter_mut()
                .find(|(k, _)| k.eq_ignore_ascii_case(&cli_k))
            {
                *existing = (cli_k, cli_v);
            } else {
                merged.push((cli_k, cli_v));
            }
        }
        cfg.otlp_headers = merged;
    }
    if cfg.otlp_service_name.is_none() {
        cfg.otlp_service_name = env_service
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(ToString::to_string);
    }
    cfg
}

/// Starts the async OTLP/HTTP trace exporter if configured. Never logs header values.
fn open_otlp(cfg: &CliConfig) -> Result<Option<Arc<OtlpExporter>>, String> {
    let Some(endpoint) = cfg.otlp_endpoint.as_deref() else {
        return Ok(None);
    };
    let otlp_cfg = OtlpConfig::new(
        endpoint,
        cfg.otlp_service_name.as_deref(),
        cfg.otlp_headers.clone(),
        cfg.otlp_append_v1_traces,
    )?;
    let exporter = OtlpExporter::start(otlp_cfg)?;
    DroidPathManager::log_stderr(&format!(
        "OpenTelemetry OTLP export active: {} (service.name={})",
        exporter.endpoint_redacted(),
        exporter.service_name()
    ));
    Ok(Some(Arc::new(exporter)))
}

/// Creates the trace file (if requested) and prints its path to stderr only;
/// stdout is the MCP stdio channel.
fn open_trace(cfg: &CliConfig) -> Result<Option<Arc<TraceWriter>>, String> {
    let Some(dir) = cfg.trace_dir.as_deref() else {
        return Ok(None);
    };
    let writer = TraceWriter::create(dir)
        .map_err(|e| format!("Cannot create trace in '{}': {e}", dir.display()))?;
    DroidPathManager::log_stderr(&format!("Tool-call trace: {} (typed text is never recorded; other on-screen labels and tool results are, after PII redaction: review before sharing)", writer.path().display()));
    Ok(Some(Arc::new(writer)))
}

#[cfg(test)]
fn parse_args_with_env(
    args: &[String],
    env_bind_host: Option<&str>,
    env_auth_token: Option<&str>,
) -> Result<CliConfig, String> {
    parse_args_with_env_full(args, env_bind_host, env_auth_token, None, None, None)
}

fn parse_args_with_env_full(
    args: &[String],
    env_bind_host: Option<&str>,
    env_auth_token: Option<&str>,
    env_relay_url: Option<&str>,
    env_relay_token: Option<&str>,
    env_relay_device_id: Option<&str>,
) -> Result<CliConfig, String> {
    let default_bind_host = env_bind_host
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .unwrap_or("127.0.0.1")
        .to_string();
    let default_auth_token = env_auth_token
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(ToString::to_string);

    let mut cfg = CliConfig {
        mode: CommandMode::Stdio,
        bind_host: default_bind_host,
        port: 8766,
        daemon_port: 27189,
        graph_path: DroidPathPersistenceCoordinator::default_storage_path(),
        daemon_jar_path: None,
        auth_token: default_auth_token,
        relay_url: env_relay_url
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(ToString::to_string),
        relay_token: env_relay_token
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(ToString::to_string),
        relay_device_id: env_relay_device_id
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(ToString::to_string),
        trace_dir: None,
        otlp_endpoint: None,
        otlp_append_v1_traces: true,
        otlp_headers: Vec::new(),
        otlp_service_name: None,
        toolset: ToolsetProfile::Full,
        toolset_explicit: false,
    };

    let mut serial: Option<String> = None;
    let mut subcommand: Option<&str> = None;
    let mut schema_format = ToolSchemaFormat::All;
    let mut flow_path: Option<PathBuf> = None;
    let mut flow_params: BTreeMap<String, String> = BTreeMap::new();
    let mut junit_out: Option<PathBuf> = None;
    let mut dry_run = false;
    let mut i = 1;

    while i < args.len() {
        let arg = args[i].as_str();
        match arg {
            "deploy" | "stop-daemon" | "devices" | "stats" | "doctor" | "schemas" | "run-flow"
                if subcommand.is_none() =>
            {
                subcommand = Some(arg);
            }
            "--stdio" => cfg.mode = CommandMode::Stdio,
            "--http" => cfg.mode = CommandMode::Http,
            "--bind-host" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --bind-host".to_string())?;
                let trimmed = raw.trim();
                if trimmed.is_empty() {
                    return Err("--bind-host must not be empty".to_string());
                }
                cfg.bind_host = trimmed.to_string();
                i += 1;
            }
            "--format" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --format".to_string())?;
                schema_format = ToolSchemaFormat::parse(raw).ok_or_else(|| {
                    format!("Invalid --format '{raw}' (expected: openai | anthropic | mcp | all)")
                })?;
                i += 1;
            }
            "--toolset" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --toolset".to_string())?;
                cfg.toolset = ToolsetProfile::parse(raw).ok_or_else(|| {
                    format!("Invalid --toolset '{raw}' (expected: full | minimal)")
                })?;
                cfg.toolset_explicit = true;
                i += 1;
            }
            "--export-schemas" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --export-schemas".to_string())?;
                schema_format = ToolSchemaFormat::parse(raw).ok_or_else(|| {
                    format!("Invalid --export-schemas '{raw}' (expected: openai | anthropic | mcp | all)")
                })?;
                cfg.mode = CommandMode::Schemas {
                    format: schema_format,
                };
                return Ok(cfg);
            }
            "--port" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --port".to_string())?;
                let p: u16 = raw
                    .parse()
                    .map_err(|_| format!("Invalid value for --port: '{raw}'"))?;
                if p == 0 {
                    return Err("--port must be > 0".to_string());
                }
                cfg.port = p;
                i += 1;
            }
            "--daemon-port" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --daemon-port".to_string())?;
                let p: u16 = raw
                    .parse()
                    .map_err(|_| format!("Invalid value for --daemon-port: '{raw}'"))?;
                cfg.daemon_port = p;
                i += 1;
            }
            "--serial" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --serial".to_string())?;
                serial = Some(raw.clone());
                i += 1;
            }
            "--graph-path" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --graph-path".to_string())?;
                cfg.graph_path = PathBuf::from(raw);
                i += 1;
            }
            "--daemon-jar" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --daemon-jar".to_string())?;
                cfg.daemon_jar_path = Some(PathBuf::from(raw));
                i += 1;
            }
            "--auth-token" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --auth-token".to_string())?;
                cfg.auth_token = Some(raw.clone());
                i += 1;
            }
            "--trace" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --trace".to_string())?;
                if raw.trim().is_empty() {
                    return Err("--trace must not be empty".to_string());
                }
                if raw.starts_with("--") {
                    return Err(format!(
                        "--trace needs a directory, but got the flag '{raw}'; pass a directory path"
                    ));
                }
                cfg.trace_dir = Some(PathBuf::from(raw));
                i += 1;
            }
            "--otlp-endpoint" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --otlp-endpoint".to_string())?;
                let trimmed = raw.trim();
                if trimmed.is_empty() {
                    return Err("--otlp-endpoint must not be empty".to_string());
                }
                cfg.otlp_endpoint = Some(trimmed.to_string());
                i += 1;
            }
            "--otlp-header" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --otlp-header".to_string())?;
                cfg.otlp_headers.push(parse_otlp_header_arg(raw)?);
                i += 1;
            }
            "--otlp-service-name" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --otlp-service-name".to_string())?;
                let trimmed = raw.trim();
                if trimmed.is_empty() {
                    return Err("--otlp-service-name must not be empty".to_string());
                }
                cfg.otlp_service_name = Some(trimmed.to_string());
                i += 1;
            }
            "--param" | "-p" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --param (expected key=value)".to_string())?;
                let Some((k, v)) = raw.split_once('=') else {
                    return Err(format!("Invalid --param '{raw}' (expected key=value)"));
                };
                let key = k.trim();
                if key.is_empty() {
                    return Err("Invalid --param: key must not be empty".to_string());
                }
                flow_params.insert(key.to_string(), v.to_string());
                i += 1;
            }
            "--junit" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --junit".to_string())?;
                if raw.trim().is_empty() {
                    return Err("--junit must not be empty".to_string());
                }
                junit_out = Some(PathBuf::from(raw));
                i += 1;
            }
            "--dry-run" => {
                dry_run = true;
            }
            "--relay" | "--relay-url" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --relay".to_string())?;
                if !(raw.starts_with("ws://") || raw.starts_with("wss://")) {
                    return Err("--relay must be a ws:// or wss:// URL".to_string());
                }
                cfg.relay_url = Some(raw.clone());
                i += 1;
            }
            "--relay-token" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --relay-token".to_string())?;
                cfg.relay_token = Some(raw.clone());
                i += 1;
            }
            "--device-id" | "--relay-device-id" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --device-id".to_string())?;
                cfg.relay_device_id = Some(raw.clone());
                i += 1;
            }
            "-h" | "--help" => {
                cfg.mode = CommandMode::Help;
                return Ok(cfg);
            }
            "-v" | "--version" => {
                cfg.mode = CommandMode::Version;
                return Ok(cfg);
            }
            other
                if subcommand == Some("run-flow")
                    && !other.starts_with('-')
                    && flow_path.is_none() =>
            {
                flow_path = Some(PathBuf::from(other));
            }
            other => {
                return Err(format!("Unknown argument: '{other}'"));
            }
        }
        i += 1;
    }

    if cfg.relay_url.is_some() {
        if cfg.relay_token.as_deref().unwrap_or("").is_empty() {
            return Err(
                "--relay requires --relay-token (or DROIDPATH_RELAY_CLIENT_TOKEN)".to_string(),
            );
        }
        if cfg.relay_device_id.as_deref().unwrap_or("").is_empty() {
            return Err("--relay requires --device-id (or DROIDPATH_RELAY_DEVICE_ID)".to_string());
        }
    }

    if let Some(sub) = subcommand {
        cfg.mode = match sub {
            "deploy" => CommandMode::Deploy { serial },
            "stop-daemon" => CommandMode::StopDaemon { serial },
            "devices" => CommandMode::Devices,
            "stats" => CommandMode::Stats,
            "doctor" => CommandMode::Doctor,
            "schemas" => CommandMode::Schemas {
                format: schema_format,
            },
            "run-flow" => {
                let path = flow_path.ok_or_else(|| {
                    "Missing flow file path. Usage: droidpath-mcp run-flow <file.yaml|json> [--param k=v] [--junit <file.xml>] [--dry-run]".to_string()
                })?;
                CommandMode::RunFlow {
                    flow_path: path,
                    params: flow_params,
                    junit_out,
                    dry_run,
                    serial,
                }
            }
            _ => unreachable!(),
        };
    }

    Ok(cfg)
}

async fn wait_for_shutdown_signal() {
    #[cfg(unix)]
    {
        use tokio::signal::unix::{signal, SignalKind};
        let mut sigterm = signal(SignalKind::terminate()).ok();
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {}
            _ = async {
                if let Some(ref mut s) = sigterm {
                    s.recv().await;
                } else {
                    std::future::pending::<()>().await;
                }
            } => {}
        }
    }
    #[cfg(not(unix))]
    {
        let _ = tokio::signal::ctrl_c().await;
    }
}

/// Handles `droidpath-mcp trace view <file.jsonl> [--out <file.html>]`.
/// Returns the written path. Never derives the output path from trace content.
fn run_trace_view(args: &[String]) -> Result<PathBuf, String> {
    run_trace_export(args, TraceKind::View)
}

/// Handles `droidpath-mcp trace junit <file.jsonl> [--out <file.xml>]`.
fn run_trace_junit(args: &[String]) -> Result<PathBuf, String> {
    run_trace_export(args, TraceKind::Junit)
}

/// Handles `droidpath-mcp trace export <file.jsonl> [--format json|csv] [--out <file>]`.
fn run_trace_audit(args: &[String]) -> Result<PathBuf, String> {
    run_trace_export(args, TraceKind::Audit)
}

#[derive(Clone, Copy, PartialEq)]
enum TraceKind {
    View,
    Junit,
    Audit,
}

fn run_trace_export(args: &[String], kind: TraceKind) -> Result<PathBuf, String> {
    let (verb, mut ext, usage) = match kind {
        TraceKind::Junit => (
            "junit",
            "xml",
            "Usage: droidpath-mcp trace junit <file.jsonl> [--out <file.xml>]",
        ),
        TraceKind::View => (
            "view",
            "html",
            "Usage: droidpath-mcp trace view <file.jsonl> [--out <file.html>]",
        ),
        TraceKind::Audit => (
            "export",
            "audit.json",
            "Usage: droidpath-mcp trace export <file.jsonl> [--format json|csv] [--out <file>]",
        ),
    };
    let usage_all = "Usage: droidpath-mcp trace view|junit|export <file.jsonl> [--out <file>]";
    if args.first().map(String::as_str) != Some(verb) {
        return Err(usage_all.to_string());
    }
    let mut csv = false;
    let mut input: Option<PathBuf> = None;
    let mut out: Option<PathBuf> = None;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--out" => {
                let raw = args
                    .get(i + 1)
                    .ok_or_else(|| "Missing value for --out".to_string())?;
                if raw.is_empty() {
                    return Err("--out must not be empty".to_string());
                }
                out = Some(PathBuf::from(raw));
                i += 1;
            }
            "--format" if kind == TraceKind::Audit => {
                match args.get(i + 1).map(String::as_str) {
                    Some("json") => csv = false,
                    Some("csv") => csv = true,
                    _ => return Err(format!("--format must be json or csv\n{usage}")),
                }
                i += 1;
            }
            other if other.starts_with("--") => {
                return Err(format!("Unknown argument: '{other}'\n{usage}"));
            }
            other => {
                if input.is_some() {
                    return Err(format!("Unexpected extra argument: '{other}'\n{usage}"));
                }
                input = Some(PathBuf::from(other));
            }
        }
        i += 1;
    }
    let input = input.ok_or_else(|| format!("Missing trace file\n{usage}"))?;
    if csv {
        ext = "audit.csv";
    }
    let out = out.unwrap_or_else(|| input.with_extension(ext));
    let same_file = out == input
        || matches!(
            (std::fs::canonicalize(&input), std::fs::canonicalize(&out)),
            (Ok(a), Ok(b)) if a == b
        );
    if same_file {
        return Err(format!(
            "Refusing to overwrite the trace file '{}'; pass a different --out",
            input.display()
        ));
    }
    let loaded = load_trace_with_stats(&input)?;
    let title = input
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default();
    let html = match kind {
        TraceKind::Junit => render_junit(&loaded.events, &title),
        TraceKind::Audit if csv => render_audit_csv(&loaded.events),
        TraceKind::Audit => render_audit_json(&loaded.events, &title),
        TraceKind::View => render_html_with(
            &loaded.events,
            &ReportMeta {
                title,
                skipped: loaded.skipped,
            },
        ),
    };
    write_report(&out, html.as_bytes())
        .map_err(|e| format!("Cannot write report '{}': {e}", out.display()))?;
    Ok(out)
}

/// The report carries the same session content as the 0600 trace, so it is owner-only too.
fn write_report(path: &std::path::Path, bytes: &[u8]) -> std::io::Result<()> {
    use std::io::Write;
    // Never write through a symlink: it could overwrite and chmod another file.
    if std::fs::symlink_metadata(path)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "refusing to write through a symlink",
        ));
    }
    let mut opts = std::fs::OpenOptions::new();
    opts.write(true).create(true).truncate(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.mode(0o600);
    }
    let mut file = opts.open(path)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        // `mode` only applies on creation; tighten a pre-existing report as well.
        file.set_permissions(std::fs::Permissions::from_mode(0o600))?;
    }
    file.write_all(bytes)
}

/// The main future of this server is large. On Windows the main thread has a 1 MiB stack and
/// `#[tokio::main]` would run the future on it, which overflowed it. Run it on a thread with a
/// larger stack, and give the runtime's workers one too.
const SERVER_STACK_BYTES: usize = 32 * 1024 * 1024;

fn main() -> ExitCode {
    let runner = std::thread::Builder::new()
        .name("droidpath-main".into())
        .stack_size(SERVER_STACK_BYTES)
        .spawn(|| {
            tokio::runtime::Builder::new_multi_thread()
                .enable_all()
                .thread_stack_size(8 * 1024 * 1024)
                .build()
                .map(|runtime| runtime.block_on(run()))
        });
    match runner.map(|handle| handle.join()) {
        Ok(Ok(Ok(code))) => code,
        Ok(Ok(Err(err))) => {
            eprintln!("[DroidPath] could not start the async runtime: {err}");
            ExitCode::FAILURE
        }
        Ok(Err(_)) => ExitCode::FAILURE,
        Err(err) => {
            eprintln!("[DroidPath] could not start the server thread: {err}");
            ExitCode::FAILURE
        }
    }
}

async fn run() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    if args.get(1).map(String::as_str) == Some("trace") {
        let res = match args.get(2).map(String::as_str) {
            Some("junit") => run_trace_junit(&args[2..]),
            Some("export") => run_trace_audit(&args[2..]),
            _ => run_trace_view(&args[2..]),
        };
        return match res {
            Ok(path) => {
                println!("{}", path.display());
                ExitCode::SUCCESS
            }
            Err(err) => {
                DroidPathManager::log_stderr(&err);
                ExitCode::from(2)
            }
        };
    }
    let mut cfg = match parse_args(&args) {
        Ok(c) => c,
        Err(err) => {
            DroidPathManager::log_stderr(&err);
            return ExitCode::from(2);
        }
    };

    match cfg.mode {
        CommandMode::Version => {
            println!("droidpath-mcp {}", DroidPathMcpServerCore::SERVER_VERSION);
            return ExitCode::SUCCESS;
        }
        CommandMode::Help => {
            print!("{}", usage_text());
            return ExitCode::SUCCESS;
        }
        CommandMode::Schemas { format } => {
            let exported = ToolSchemaExporter::export_with_profile(format, cfg.toolset);
            println!(
                "{}",
                serde_json::to_string_pretty(&exported).unwrap_or_else(|_| "{}".to_string())
            );
            return ExitCode::SUCCESS;
        }
        CommandMode::RunFlow {
            ref flow_path,
            ref params,
            dry_run: true,
            ..
        } => {
            let raw = match std::fs::read_to_string(flow_path) {
                Ok(s) => s,
                Err(err) => {
                    DroidPathManager::log_stderr(&format!(
                        "Cannot read flow file '{}': {err}",
                        flow_path.display()
                    ));
                    return ExitCode::from(2);
                }
            };
            let spec = match parse_flow_str(&raw) {
                Ok(s) => s,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            let resolved = match resolve_flow(&spec, params, |k| std::env::var(k).ok()) {
                Ok(r) => r,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            println!(
                "{}",
                serde_json::to_string_pretty(&resolved).unwrap_or_else(|_| "{}".to_string())
            );
            return ExitCode::SUCCESS;
        }
        _ => {}
    }

    if cfg.daemon_port == 0 {
        match DroidPathAdbRunner::allocate_ephemeral_port() {
            Ok(p) => {
                cfg.daemon_port = p;
                DroidPathManager::log_stderr(&format!(
                    "Allocated ephemeral daemon port 127.0.0.1:{p}"
                ));
            }
            Err(err) => {
                DroidPathManager::log_stderr(&format!(
                    "Failed to allocate ephemeral daemon port: {err}"
                ));
                return ExitCode::FAILURE;
            }
        }
    }

    // In relay mode the daemon stream is already reachable through the local
    // loopback bridge, so ADB port forwarding must be skipped.
    let relay_bridge = match cfg.relay_url.clone() {
        Some(relay_url) => {
            let config = droidpath_core::RelayBridgeConfig {
                relay_url,
                device_id: cfg.relay_device_id.clone().unwrap_or_default(),
                token: cfg.relay_token.clone().unwrap_or_default(),
            };
            match droidpath_core::start_relay_bridge(config).await {
                Ok(handle) => {
                    cfg.daemon_port = handle.addr.port();
                    DroidPathManager::log_stderr(&format!(
                        "Relay bridge listening on 127.0.0.1:{}",
                        handle.addr.port()
                    ));
                    Some(handle)
                }
                Err(err) => {
                    DroidPathManager::log_stderr(&format!("Failed to start relay bridge: {err}"));
                    return ExitCode::FAILURE;
                }
            }
        }
        None => None,
    };
    let relay_mode = relay_bridge.is_some();

    let adb = DroidPathAdbRunner::default();
    let port_forwarder: Option<droidpath_core::manager::PortForwarderHook> = if relay_mode {
        Some(std::sync::Arc::new(|_, _| Box::pin(async {})))
    } else {
        None
    };
    let daemon_launcher: Option<droidpath_core::manager::DaemonLauncherHook> = if relay_mode {
        Some(std::sync::Arc::new(|_, _| Box::pin(async { Ok(()) })))
    } else {
        None
    };
    if relay_mode {
        adb.set_disabled(true);
    }
    let manager = DroidPathManager::new_with_seed(
        cfg.daemon_port,
        cfg.graph_path.clone(),
        cfg.daemon_jar_path.clone(),
        adb.clone(),
        port_forwarder,
        daemon_launcher,
        true,
    );

    match cfg.mode {
        CommandMode::Deploy { serial } => {
            let target_serial = match adb.resolve_target_serial(serial.as_deref()).await {
                Ok(s) => s,
                Err(e) => {
                    DroidPathManager::log_stderr(&e.to_string());
                    return ExitCode::FAILURE;
                }
            };
            match manager
                .deploy_and_launch_daemon(&target_serial, cfg.daemon_port)
                .await
            {
                Ok(report) => {
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&report).unwrap_or_else(|_| "{}".to_string())
                    );
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    DroidPathManager::log_stderr(&e);
                    ExitCode::FAILURE
                }
            }
        }

        CommandMode::StopDaemon { serial } => {
            let target_serial = match adb.resolve_target_serial(serial.as_deref()).await {
                Ok(s) => s,
                Err(e) => {
                    DroidPathManager::log_stderr(&e.to_string());
                    return ExitCode::FAILURE;
                }
            };
            let _ = manager
                .stop_remote_daemon(&target_serial, cfg.daemon_port)
                .await;
            println!(
                "{}",
                json!({ "stopped": true, "serial": target_serial, "port": cfg.daemon_port })
            );
            ExitCode::SUCCESS
        }

        CommandMode::Devices => match adb.list_devices().await {
            Ok(devices) => {
                println!(
                    "{}",
                    serde_json::to_string_pretty(&devices).unwrap_or_else(|_| "[]".to_string())
                );
                ExitCode::SUCCESS
            }
            Err(e) => {
                DroidPathManager::log_stderr(&e.to_string());
                ExitCode::FAILURE
            }
        },

        CommandMode::Stats => {
            let stats = manager.graph_stats().await;
            let payload = json!({
                "vertex_count": stats.vertex_count,
                "seed_vertex_count": stats.seed_vertex_count,
                "hydrated_vertex_count": stats.hydrated_vertex_count,
                "edge_count": stats.edge_count,
                "current_state_hash": stats.current_state_hash.map(|h| format!("0x{h:016x}")),
                "current_package": stats.current_package,
                "connection_state": stats.connection_state,
                "has_fresh_shadow_dom": stats.has_fresh_shadow_dom,
                "storage_path": stats.storage_path,
            });
            println!(
                "{}",
                serde_json::to_string_pretty(&payload).unwrap_or_else(|_| "{}".to_string())
            );
            ExitCode::SUCCESS
        }

        CommandMode::Doctor => {
            let adb_path = DroidPathAdbRunner::resolve_adb_path();
            let devices = adb.list_devices().await.ok().unwrap_or_default();
            let daemon_jar = manager.resolve_daemon_jar_path();
            let scrcpy_server = ScrcpyBridge::resolve_scrcpy_server_path();
            let stats = manager.graph_stats().await;
            let tcp_reachable = probe_daemon_alive(cfg.daemon_port).await;

            let report = json!({
                "version": DroidPathMcpServerCore::SERVER_VERSION,
                "platform": format!("{}-{}", std::env::consts::OS, std::env::consts::ARCH),
                "adb": {
                    "found": adb_path.is_some(),
                    "path": adb_path.map(|p| p.to_string_lossy().into_owned()),
                },
                "devices": devices,
                "daemon_jar": {
                    "found": daemon_jar.is_some(),
                    "path": daemon_jar.map(|p| p.to_string_lossy().into_owned()),
                },
                "daemon_tcp": {
                    "port": cfg.daemon_port,
                    "reachable": tcp_reachable,
                },
                "scrcpy_server": {
                    "found": scrcpy_server.is_some(),
                    "path": scrcpy_server.map(|p| p.to_string_lossy().into_owned()),
                },
                "graph": {
                    "path": stats.storage_path,
                    "exists": cfg.graph_path.is_file(),
                    "vertex_count": stats.vertex_count,
                    "seed_vertex_count": stats.seed_vertex_count,
                    "hydrated_vertex_count": stats.hydrated_vertex_count,
                    "edge_count": stats.edge_count,
                }
            });
            println!(
                "{}",
                serde_json::to_string_pretty(&report).unwrap_or_else(|_| "{}".to_string())
            );
            ExitCode::SUCCESS
        }

        CommandMode::RunFlow {
            ref flow_path,
            ref params,
            ref junit_out,
            dry_run: _,
            ref serial,
        } => {
            let raw = match std::fs::read_to_string(flow_path) {
                Ok(s) => s,
                Err(err) => {
                    DroidPathManager::log_stderr(&format!(
                        "Cannot read flow file '{}': {err}",
                        flow_path.display()
                    ));
                    return ExitCode::from(2);
                }
            };
            let spec = match parse_flow_str(&raw) {
                Ok(s) => s,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            let resolved = match resolve_flow(&spec, params, |k| std::env::var(k).ok()) {
                Ok(r) => r,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            manager.load_persisted_graph_if_needed().await;
            let mut core = DroidPathMcpServerCore::new(Arc::clone(&manager));
            match open_trace(&cfg) {
                Ok(Some(writer)) => core = core.with_trace(writer),
                Ok(None) => {}
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::FAILURE;
                }
            }
            let otlp = match open_otlp(&cfg) {
                Ok(exp) => exp,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            if let Some(ref exporter) = otlp {
                core = core.with_otlp(Arc::clone(exporter));
            }
            if relay_mode {
                core = core.with_relay_mode();
            }
            let report = run_flow(&core, &resolved, serial.as_deref(), otlp.clone()).await;
            if let Some(junit_path) = junit_out {
                if let Some(parent) = junit_path.parent().filter(|p| !p.as_os_str().is_empty()) {
                    let _ = std::fs::create_dir_all(parent);
                }
                let xml = render_flow_junit(&report);
                if let Err(err) = write_report(junit_path, xml.as_bytes()) {
                    DroidPathManager::log_stderr(&format!(
                        "Cannot write JUnit report '{}': {err}",
                        junit_path.display()
                    ));
                    return ExitCode::FAILURE;
                }
            }
            if let Some(ref exporter) = otlp {
                if let Err(err) =
                    tokio::time::timeout(std::time::Duration::from_secs(5), exporter.flush())
                        .await
                        .unwrap_or_else(|_| Err("OTLP flush timed out".to_string()))
                {
                    DroidPathManager::log_stderr(&format!("otlp: final flush warning: {err}"));
                }
            }
            let _ =
                tokio::time::timeout(std::time::Duration::from_millis(2500), manager.stop()).await;
            println!(
                "{}",
                serde_json::to_string_pretty(&report).unwrap_or_else(|_| "{}".to_string())
            );
            ExitCode::from(report.exit_code())
        }

        CommandMode::Http => {
            manager.load_persisted_graph_if_needed().await;
            let mut core =
                DroidPathMcpServerCore::new(Arc::clone(&manager)).with_toolset(cfg.toolset);
            match open_trace(&cfg) {
                Ok(Some(writer)) => core = core.with_trace(writer),
                Ok(None) => {}
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::FAILURE;
                }
            }
            let otlp = match open_otlp(&cfg) {
                Ok(exp) => exp,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            if let Some(ref exporter) = otlp {
                core = core.with_otlp(Arc::clone(exporter));
            }
            if relay_mode {
                core = core.with_relay_mode();
            }
            let server_core = Arc::new(core);
            let http = DroidPathHttpServer::new(server_core);
            if let Err(err) = http
                .start_on(&cfg.bind_host, cfg.port, cfg.auth_token)
                .await
            {
                DroidPathManager::log_stderr(&format!("Failed to start HTTP server: {err}"));
                return ExitCode::FAILURE;
            }
            wait_for_shutdown_signal().await;
            http.stop().await;
            if let Some(ref exporter) = otlp {
                let _ =
                    tokio::time::timeout(std::time::Duration::from_secs(3), exporter.flush()).await;
            }
            let _ =
                tokio::time::timeout(std::time::Duration::from_millis(2500), manager.stop()).await;
            ExitCode::SUCCESS
        }

        CommandMode::Stdio => {
            let mut core = DroidPathMcpServerCore::new(manager).with_toolset(cfg.toolset);
            match open_trace(&cfg) {
                Ok(Some(writer)) => core = core.with_trace(writer),
                Ok(None) => {}
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::FAILURE;
                }
            }
            let otlp = match open_otlp(&cfg) {
                Ok(exp) => exp,
                Err(err) => {
                    DroidPathManager::log_stderr(&err);
                    return ExitCode::from(2);
                }
            };
            if let Some(ref exporter) = otlp {
                core = core.with_otlp(Arc::clone(exporter));
            }
            if relay_mode {
                core = core.with_relay_mode();
            }
            let server_core = Arc::new(core);
            let stdio_res = DroidPathStdioTransport::run(server_core).await;
            if let Some(ref exporter) = otlp {
                let _ =
                    tokio::time::timeout(std::time::Duration::from_secs(3), exporter.flush()).await;
            }
            if let Err(err) = stdio_res {
                DroidPathManager::log_stderr(&format!("Stdio transport error: {err}"));
                return ExitCode::FAILURE;
            }
            ExitCode::SUCCESS
        }

        CommandMode::Help | CommandMode::Version | CommandMode::Schemas { .. } => unreachable!(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn vec_args(items: &[&str]) -> Vec<String> {
        items.iter().map(|s| (*s).to_string()).collect()
    }

    #[test]
    fn usage_mentions_trace_view() {
        assert!(usage_text().contains("trace view <file.jsonl> [--out <file.html>]"));
    }

    fn trace_dir() -> PathBuf {
        static N: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
        let n = N.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
        let d = std::env::temp_dir().join(format!("dp_tv_{}_{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn trace_view_writes_default_and_explicit_output() {
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "garbage\n").unwrap();
        let out = run_trace_view(&vec_args(&["view", t.to_str().unwrap()])).unwrap();
        assert_eq!(out, d.join("t.html"));
        let html = std::fs::read_to_string(&out).unwrap();
        assert!(html.contains("0 calls") && html.contains("1 line skipped"));
        let custom = d.join("x.html");
        let out = run_trace_view(&vec_args(&[
            "view",
            t.to_str().unwrap(),
            "--out",
            custom.to_str().unwrap(),
        ]))
        .unwrap();
        assert_eq!(out, custom);
        assert!(custom.exists());
    }

    #[test]
    fn usage_mentions_trace_junit() {
        assert!(usage_text().contains("trace junit <file.jsonl> [--out <file.xml>]"));
    }

    #[test]
    fn usage_mentions_trace_export() {
        assert!(
            usage_text().contains("trace export <file.jsonl> [--format json|csv] [--out <file>]")
        );
    }

    #[test]
    fn trace_export_writes_json_and_csv_owner_only_and_guards_input() {
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "{\"seq\":1,\"ts\":\"2026-01-01T00:00:00Z\",\"tool\":\"=a,b\",\"arguments\":{\"k\":\"ARGS\"},\"is_error\":true,\"duration_ms\":15,\"result_preview\":\"PREVIEW\",\"state_before\":null,\"state_after\":null}\nnot json\n").unwrap();
        let ts = t.to_str().unwrap();
        let j = run_trace_audit(&vec_args(&["export", ts])).unwrap();
        assert_eq!(j, d.join("t.audit.json"));
        let v: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&j).unwrap()).unwrap();
        assert_eq!(v["calls"][0]["status"], "error");
        assert_eq!(v["calls"][0]["duration_ms"], 15);
        let c = run_trace_audit(&vec_args(&["export", ts, "--format", "csv"])).unwrap();
        assert_eq!(c, d.join("t.audit.csv"));
        let csv = std::fs::read_to_string(&c).unwrap();
        assert!(csv.contains("\"'=a,b\""), "{csv}");
        assert!(!csv.contains("ARGS") && !csv.contains("PREVIEW"));
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            for p in [&j, &c] {
                assert_eq!(
                    std::fs::metadata(p).unwrap().permissions().mode() & 0o777,
                    0o600
                );
            }
        }
        assert!(run_trace_audit(&vec_args(&["export", ts, "--out", ts])).is_err());
        assert!(run_trace_audit(&vec_args(&["export", ts, "--format", "xml"])).is_err());
        assert!(run_trace_audit(&vec_args(&["export", ts, "--format"])).is_err());
        assert!(run_trace_audit(&vec_args(&["junit", ts])).is_err());
        assert!(run_trace_junit(&vec_args(&["junit", ts, "--format", "csv"])).is_err());
    }

    #[test]
    fn trace_junit_writes_owner_only_xml_and_guards_input() {
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "{\"seq\":1,\"ts\":\"2026-01-01T00:00:00Z\",\"tool\":\"a<b\",\"arguments\":{},\"is_error\":true,\"duration_ms\":1500,\"result_preview\":\"x\",\"state_before\":null,\"state_after\":null}\nnot json\n").unwrap();
        let ts = t.to_str().unwrap();
        let out = run_trace_junit(&vec_args(&["junit", ts])).unwrap();
        assert_eq!(out, d.join("t.xml"));
        let xml = std::fs::read_to_string(&out).unwrap();
        assert!(
            xml.contains("failures=\"1\"")
                && xml.contains("a&lt;b")
                && xml.contains("time=\"1.500\"")
        );
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(
                std::fs::metadata(&out).unwrap().permissions().mode() & 0o777,
                0o600
            );
        }
        assert!(run_trace_junit(&vec_args(&["junit", ts, "--out", ts])).is_err());
        assert!(run_trace_junit(&vec_args(&["view", ts])).is_err());
        assert!(run_trace_junit(&vec_args(&["junit"])).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn trace_view_report_is_owner_only() {
        use std::os::unix::fs::PermissionsExt;
        let mode = |p: &std::path::Path| std::fs::metadata(p).unwrap().permissions().mode() & 0o777;
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "").unwrap();
        let out = run_trace_view(&vec_args(&["view", t.to_str().unwrap()])).unwrap();
        assert_eq!(mode(&out), 0o600);
        // Overwriting a pre-existing, looser report forces 0600 again.
        std::fs::set_permissions(&out, std::fs::Permissions::from_mode(0o644)).unwrap();
        run_trace_view(&vec_args(&["view", t.to_str().unwrap()])).unwrap();
        assert_eq!(mode(&out), 0o600);
    }

    #[test]
    fn trace_view_errors_are_clear() {
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "").unwrap();
        let ts = t.to_str().unwrap();
        assert!(run_trace_view(&vec_args(&["view"]))
            .unwrap_err()
            .contains("Missing trace file"));
        assert!(run_trace_view(&vec_args(&["nope"])).is_err());
        assert!(run_trace_view(&vec_args(&["view", ts, "--out"])).is_err());
        assert!(run_trace_view(&vec_args(&["view", ts, "--bogus"])).is_err());
        assert!(run_trace_view(&vec_args(&["view", ts, "extra"])).is_err());
        let missing = d.join("missing.jsonl");
        let err = run_trace_view(&vec_args(&["view", missing.to_str().unwrap()])).unwrap_err();
        assert!(err.contains("missing.jsonl"));
        assert!(!d.join("missing.html").exists());
    }

    #[test]
    fn trace_view_refuses_to_overwrite_input() {
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "keep\n").unwrap();
        let ts = t.to_str().unwrap();
        let err = run_trace_view(&vec_args(&["view", ts, "--out", ts])).unwrap_err();
        assert!(err.contains("Refusing to overwrite"));
        // Same file via a different spelling.
        let alias = d.join(".").join("t.jsonl");
        assert!(
            run_trace_view(&vec_args(&["view", ts, "--out", alias.to_str().unwrap()])).is_err()
        );
        // Default output equals input when the input already ends in .html.
        let h = d.join("r.html");
        std::fs::write(&h, "keep\n").unwrap();
        assert!(run_trace_view(&vec_args(&["view", h.to_str().unwrap()])).is_err());
        assert_eq!(std::fs::read_to_string(&t).unwrap(), "keep\n");
        assert_eq!(std::fs::read_to_string(&h).unwrap(), "keep\n");
    }

    #[test]
    fn default_bind_host_is_loopback() {
        let cfg = parse_args_with_env(&vec_args(&["droidpath-mcp", "--http"]), None, None).unwrap();
        assert_eq!(cfg.bind_host, "127.0.0.1");
        assert!(cfg.auth_token.is_none());
        assert!(matches!(cfg.mode, CommandMode::Http));
    }

    #[test]
    fn env_bind_host_and_auth_token_are_honored_and_overridden_by_cli_flags() {
        let from_env = parse_args_with_env(
            &vec_args(&["droidpath-mcp", "--http"]),
            Some("0.0.0.0"),
            Some("env-secret"),
        )
        .unwrap();
        assert_eq!(from_env.bind_host, "0.0.0.0");
        assert_eq!(from_env.auth_token.as_deref(), Some("env-secret"));

        let blank_env = parse_args_with_env(
            &vec_args(&["droidpath-mcp", "--http"]),
            Some("   "),
            Some("   "),
        )
        .unwrap();
        assert_eq!(blank_env.bind_host, "127.0.0.1");
        assert!(blank_env.auth_token.is_none());

        let overridden = parse_args_with_env(
            &vec_args(&[
                "droidpath-mcp",
                "--http",
                "--bind-host",
                "127.0.0.1",
                "--auth-token",
                "cli-secret",
            ]),
            Some("0.0.0.0"),
            Some("env-secret"),
        )
        .unwrap();
        assert_eq!(overridden.bind_host, "127.0.0.1");
        assert_eq!(overridden.auth_token.as_deref(), Some("cli-secret"));
    }

    #[test]
    fn trace_flag_and_env_default() {
        let flag = parse_args_with_env(
            &vec_args(&["droidpath-mcp", "--trace", "/tmp/t"]),
            None,
            None,
        )
        .unwrap();
        assert_eq!(
            flag.trace_dir.as_deref(),
            Some(std::path::Path::new("/tmp/t"))
        );
        let from_env = apply_trace_env(
            parse_args_with_env(&vec_args(&["droidpath-mcp"]), None, None).unwrap(),
            Some("/tmp/e"),
        );
        assert_eq!(
            from_env.trace_dir.as_deref(),
            Some(std::path::Path::new("/tmp/e"))
        );
        let overridden = apply_trace_env(flag, Some("/tmp/e"));
        assert_eq!(
            overridden.trace_dir.as_deref(),
            Some(std::path::Path::new("/tmp/t"))
        );
        let blank = apply_trace_env(
            parse_args_with_env(&vec_args(&["droidpath-mcp"]), None, None).unwrap(),
            Some("  "),
        );
        assert!(blank.trace_dir.is_none());
        assert!(parse_args_with_env(&vec_args(&["droidpath-mcp", "--trace"]), None, None).is_err());
    }

    #[test]
    fn empty_bind_host_is_rejected() {
        let err = parse_args_with_env(
            &vec_args(&["droidpath-mcp", "--http", "--bind-host", "   "]),
            None,
            None,
        )
        .err()
        .unwrap();
        assert!(err.contains("--bind-host"));
    }

    #[test]
    fn relay_flags_are_parsed_and_require_credentials() {
        let parsed = parse_args_with_env_full(
            &vec_args(&[
                "droidpath-mcp",
                "--stdio",
                "--relay",
                "wss://relay.example.com",
                "--relay-token",
                "secret",
                "--device-id",
                "pixel-8",
            ]),
            None,
            None,
            None,
            None,
            None,
        )
        .unwrap();
        assert_eq!(parsed.relay_url.as_deref(), Some("wss://relay.example.com"));
        assert_eq!(parsed.relay_token.as_deref(), Some("secret"));
        assert_eq!(parsed.relay_device_id.as_deref(), Some("pixel-8"));
        assert!(matches!(parsed.mode, CommandMode::Stdio));

        let missing_token = parse_args_with_env_full(
            &vec_args(&[
                "droidpath-mcp",
                "--relay",
                "wss://relay.example.com",
                "--device-id",
                "pixel-8",
            ]),
            None,
            None,
            None,
            None,
            None,
        )
        .err()
        .unwrap();
        assert!(missing_token.contains("--relay-token"), "{missing_token}");

        let missing_device = parse_args_with_env_full(
            &vec_args(&[
                "droidpath-mcp",
                "--relay",
                "wss://relay.example.com",
                "--relay-token",
                "secret",
            ]),
            None,
            None,
            None,
            None,
            None,
        )
        .err()
        .unwrap();
        assert!(missing_device.contains("--device-id"), "{missing_device}");

        let bad_url = parse_args_with_env_full(
            &vec_args(&[
                "droidpath-mcp",
                "--relay",
                "https://relay.example.com",
                "--relay-token",
                "s",
                "--device-id",
                "d",
            ]),
            None,
            None,
            None,
            None,
            None,
        )
        .err()
        .unwrap();
        assert!(bad_url.contains("ws://"), "{bad_url}");
    }

    #[test]
    fn relay_environment_defaults_are_used() {
        let parsed = parse_args_with_env_full(
            &vec_args(&["droidpath-mcp", "--stdio"]),
            None,
            None,
            Some("ws://relay.example.com"),
            Some("client-secret"),
            Some("pixel-8"),
        )
        .unwrap();
        assert_eq!(parsed.relay_url.as_deref(), Some("ws://relay.example.com"));
        assert_eq!(parsed.relay_token.as_deref(), Some("client-secret"));
        assert_eq!(parsed.relay_device_id.as_deref(), Some("pixel-8"));
    }

    #[test]
    fn trace_flag_rejects_a_flag_like_value() {
        let err = match parse_args(&vec_args(&["droidpath-mcp", "--trace", "--stdio"])) {
            Err(e) => e,
            Ok(_) => panic!("--trace --stdio must be rejected"),
        };
        assert!(err.contains("--trace") && err.contains("--stdio"), "{err}");
        assert!(parse_args(&vec_args(&["droidpath-mcp", "--trace", "/tmp/dp_trace_ok"])).is_ok());
    }

    #[cfg(unix)]
    #[test]
    fn trace_view_refuses_a_symlink_out_path() {
        use std::os::unix::fs::PermissionsExt;
        let d = trace_dir();
        let t = d.join("t.jsonl");
        std::fs::write(&t, "").unwrap();
        let victim = d.join("victim.txt");
        std::fs::write(&victim, "keep me").unwrap();
        std::fs::set_permissions(&victim, std::fs::Permissions::from_mode(0o644)).unwrap();
        let link = d.join("link.html");
        std::os::unix::fs::symlink(&victim, &link).unwrap();
        let err = run_trace_view(&vec_args(&[
            "view",
            t.to_str().unwrap(),
            "--out",
            link.to_str().unwrap(),
        ]))
        .unwrap_err();
        assert!(err.contains("symlink"), "{err}");
        assert_eq!(std::fs::read_to_string(&victim).unwrap(), "keep me");
        let mode = std::fs::metadata(&victim).unwrap().permissions().mode() & 0o777;
        assert_eq!(mode, 0o644);
        // The default `<trace>.html` path is covered too.
        let default_link = d.join("t.html");
        std::os::unix::fs::symlink(&victim, &default_link).unwrap();
        assert!(run_trace_view(&vec_args(&["view", t.to_str().unwrap()])).is_err());
        assert_eq!(std::fs::read_to_string(&victim).unwrap(), "keep me");
    }

    #[test]
    fn parses_otlp_flags_and_env_fallbacks() {
        let cfg = parse_args_with_env(
            &vec_args(&[
                "droidpath-mcp",
                "--otlp-endpoint",
                "http://127.0.0.1:4318",
                "--otlp-header",
                "Authorization=Api-Token dt0c01.test",
                "--otlp-service-name",
                "custom-svc",
            ]),
            None,
            None,
        )
        .unwrap();
        assert_eq!(cfg.otlp_endpoint.as_deref(), Some("http://127.0.0.1:4318"));
        assert_eq!(
            cfg.otlp_headers,
            vec![("Authorization".into(), "Api-Token dt0c01.test".into())]
        );
        assert_eq!(cfg.otlp_service_name.as_deref(), Some("custom-svc"));

        let env_cfg = apply_otlp_env(
            parse_args_with_env(&vec_args(&["droidpath-mcp"]), None, None).unwrap(),
            None,
            Some("https://abc.live.dynatrace.com/api/v2/otlp"),
            Some("Authorization=Api-Token%20xyz,X-Env=ci"),
            Some("dt-svc"),
        );
        assert_eq!(
            env_cfg.otlp_endpoint.as_deref(),
            Some("https://abc.live.dynatrace.com/api/v2/otlp")
        );
        assert!(env_cfg.otlp_append_v1_traces);
        assert_eq!(
            env_cfg.otlp_headers,
            vec![
                ("Authorization".into(), "Api-Token xyz".into()),
                ("X-Env".into(), "ci".into()),
            ]
        );
        assert_eq!(env_cfg.otlp_service_name.as_deref(), Some("dt-svc"));

        // Per OTel spec, OTEL_EXPORTER_OTLP_TRACES_ENDPOINT is used verbatim (no /v1/traces append)
        // and CLI --otlp-header overrides an env header with the same name case-insensitively.
        let traces_cfg = apply_otlp_env(
            parse_args_with_env(
                &vec_args(&[
                    "droidpath-mcp",
                    "--otlp-header",
                    "authorization=Api-Token override",
                ]),
                None,
                None,
            )
            .unwrap(),
            Some("https://collector.example.com/custom/traces"),
            Some("https://ignored-base.example.com"),
            Some("Authorization=Api-Token%20old,X-Env=ci"),
            None,
        );
        assert_eq!(
            traces_cfg.otlp_endpoint.as_deref(),
            Some("https://collector.example.com/custom/traces")
        );
        assert!(!traces_cfg.otlp_append_v1_traces);
        assert_eq!(
            traces_cfg.otlp_headers,
            vec![
                ("authorization".into(), "Api-Token override".into()),
                ("X-Env".into(), "ci".into()),
            ]
        );
    }

    #[test]
    fn parses_run_flow_subcommand_and_flags() {
        let cfg = parse_args_with_env(
            &vec_args(&[
                "droidpath-mcp",
                "run-flow",
                "examples/flows/settings_smoke.yaml",
                "--param",
                "settings_page=Display",
                "--junit",
                "report.xml",
                "--dry-run",
                "--serial",
                "emulator-5554",
            ]),
            None,
            None,
        )
        .unwrap();
        match cfg.mode {
            CommandMode::RunFlow {
                flow_path,
                params,
                junit_out,
                dry_run,
                serial,
            } => {
                assert_eq!(
                    flow_path,
                    PathBuf::from("examples/flows/settings_smoke.yaml")
                );
                assert_eq!(
                    params.get("settings_page").map(String::as_str),
                    Some("Display")
                );
                assert_eq!(junit_out, Some(PathBuf::from("report.xml")));
                assert!(dry_run);
                assert_eq!(serial.as_deref(), Some("emulator-5554"));
            }
            other => panic!("expected RunFlow, got {other:?}"),
        }
        assert!(usage_text().contains("run-flow <file.yaml|json>"));
        assert!(usage_text().contains("--otlp-endpoint <url>"));
        assert!(usage_text().contains("--toolset <profile>"));
    }

    #[test]
    fn parses_toolset_flag_and_env_default() {
        let base = parse_args_with_env(&vec_args(&["droidpath-mcp"]), None, None).unwrap();
        assert_eq!(base.toolset, ToolsetProfile::Full);

        let from_env = apply_toolset_env(base, Some("minimal")).unwrap();
        assert_eq!(from_env.toolset, ToolsetProfile::Minimal);

        let cli_wins = parse_args_with_env(
            &vec_args(&["droidpath-mcp", "--toolset", "full"]),
            None,
            None,
        )
        .unwrap();
        let cli_wins = apply_toolset_env(cli_wins, Some("minimal")).unwrap();
        assert_eq!(cli_wins.toolset, ToolsetProfile::Full);

        let bad_cli = parse_args_with_env(
            &vec_args(&["droidpath-mcp", "--toolset", "bogus"]),
            None,
            None,
        );
        assert!(bad_cli.is_err());

        let base2 = parse_args_with_env(&vec_args(&["droidpath-mcp"]), None, None).unwrap();
        assert!(apply_toolset_env(base2, Some("bogus")).is_err());
    }
}
