//! Lightweight, zero-bloat OpenTelemetry OTLP/HTTP JSON trace exporter.
//!
//! Emits standard OTLP/HTTP JSON (`POST /v1/traces`, `Content-Type: application/json`)
//! to any OpenTelemetry-compatible backend:
//! - Dynatrace OTLP ingest (`https://<env>.live.dynatrace.com/api/v2/otlp/v1/traces`
//!   with `Authorization=Api-Token <token>`)
//! - Local Jaeger (`http://127.0.0.1:4318/v1/traces`)
//! - OpenTelemetry Collector / Grafana Tempo / Honeycomb / Datadog
//!
//! Privacy guarantee: spans contain only structural telemetry (tool name,
//! semantic span kind, duration, safe status word, 16-hex screen hashes, and
//! safety-gate markers). Typed text, raw URLs, tool arguments, and on-screen
//! labels are never attached to OTLP spans.
//!
//! Resilience guarantee: span emission is non-blocking (`try_send` on a bounded
//! channel). Exporter network failures are logged to stderr and never affect
//! Android tool calls.

use std::sync::Arc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use rustls_pki_types::ServerName;
use serde_json::{json, Value};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::sync::{mpsc, oneshot};
use tokio_rustls::TlsConnector;

use crate::manager::DroidPathManager;

const CHANNEL_CAPACITY: usize = 512;
const DEFAULT_BATCH_SIZE: usize = 16;
const DEFAULT_FLUSH_INTERVAL: Duration = Duration::from_millis(500);
const DEFAULT_REQUEST_TIMEOUT: Duration = Duration::from_secs(5);

/// Span kinds from the OpenTelemetry trace proto specification.
pub const SPAN_KIND_INTERNAL: u8 = 1;
pub const SPAN_KIND_SERVER: u8 = 2;
pub const SPAN_KIND_CLIENT: u8 = 3;

/// Span status codes from the OpenTelemetry trace proto specification.
pub const STATUS_CODE_UNSET: u8 = 0;
pub const STATUS_CODE_OK: u8 = 1;
pub const STATUS_CODE_ERROR: u8 = 2;

/// Generates a W3C Trace Context 16-byte trace ID (32 lowercase hex chars).
pub fn new_trace_id() -> String {
    uuid::Uuid::new_v4().simple().to_string()
}

/// Generates a W3C Trace Context 8-byte span ID (16 lowercase hex chars).
pub fn new_span_id() -> String {
    uuid::Uuid::new_v4().simple().to_string()[..16].to_string()
}

/// Current wall-clock timestamp in Unix nanoseconds.
pub fn now_unix_nanos() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos()
}

/// Maps an MCP tool name to a semantic DroidPath OpenTelemetry span name.
pub fn span_name_for_tool(tool: &str) -> &'static str {
    match tool {
        "android_get_ui_tree"
        | "android_get_screen_info"
        | "android_get_setting"
        | "android_wait_for" => "droidpath.tree_read",
        "android_navigate_to_node" => "droidpath.route",
        "android_explore_and_click"
        | "android_tap_element"
        | "android_type_text"
        | "android_swipe"
        | "android_keyevent"
        | "android_launch_app"
        | "android_open_url"
        | "android_set_slider"
        | "android_long_press"
        | "android_batch_actions"
        | "android_run_skill"
        | "android_screenshot" => "droidpath.action",
        "android_graph_stats" | "android_list_devices" => "droidpath.telemetry",
        _ => "droidpath.tool",
    }
}

/// Returns true when a tool status represents a deliberate DroidPath safety stop.
pub fn is_safety_gate_status(status: &str) -> bool {
    matches!(status, "requires_confirmation" | "secure_screen_active")
}

/// Typed OpenTelemetry attribute value.
#[derive(Clone, Debug, PartialEq)]
pub enum OtlpAttrValue {
    String(String),
    Int(i64),
    Bool(bool),
}

impl OtlpAttrValue {
    fn to_otlp_json(&self) -> Value {
        match self {
            Self::String(s) => json!({ "stringValue": s }),
            // OTLP/HTTP JSON encodes int64 values as decimal strings per protobuf JSON mapping.
            Self::Int(i) => json!({ "intValue": i.to_string() }),
            Self::Bool(b) => json!({ "boolValue": b }),
        }
    }
}

/// A single key/value span attribute.
#[derive(Clone, Debug, PartialEq)]
pub struct OtlpAttribute {
    pub key: String,
    pub value: OtlpAttrValue,
}

impl OtlpAttribute {
    pub fn str(key: impl Into<String>, value: impl Into<String>) -> Self {
        Self {
            key: key.into(),
            value: OtlpAttrValue::String(value.into()),
        }
    }

    pub fn int(key: impl Into<String>, value: i64) -> Self {
        Self {
            key: key.into(),
            value: OtlpAttrValue::Int(value),
        }
    }

    pub fn bool(key: impl Into<String>, value: bool) -> Self {
        Self {
            key: key.into(),
            value: OtlpAttrValue::Bool(value),
        }
    }

    fn to_otlp_json(&self) -> Value {
        json!({
            "key": self.key,
            "value": self.value.to_otlp_json(),
        })
    }
}

/// A single completed OpenTelemetry span ready for OTLP/HTTP JSON export.
#[derive(Clone, Debug)]
pub struct OtlpSpan {
    pub trace_id: String,
    pub span_id: String,
    pub parent_span_id: Option<String>,
    pub name: String,
    pub kind: u8,
    pub start_time_unix_nano: u128,
    pub end_time_unix_nano: u128,
    pub attributes: Vec<OtlpAttribute>,
    pub status_code: u8,
    pub status_message: Option<String>,
}

impl OtlpSpan {
    fn to_otlp_json(&self) -> Value {
        let mut obj = serde_json::Map::new();
        obj.insert("traceId".into(), json!(self.trace_id));
        obj.insert("spanId".into(), json!(self.span_id));
        if let Some(parent) = &self.parent_span_id {
            obj.insert("parentSpanId".into(), json!(parent));
        }
        obj.insert("name".into(), json!(self.name));
        obj.insert("kind".into(), json!(self.kind));
        obj.insert(
            "startTimeUnixNano".into(),
            json!(self.start_time_unix_nano.to_string()),
        );
        obj.insert(
            "endTimeUnixNano".into(),
            json!(self.end_time_unix_nano.to_string()),
        );
        obj.insert(
            "attributes".into(),
            Value::Array(
                self.attributes
                    .iter()
                    .map(OtlpAttribute::to_otlp_json)
                    .collect(),
            ),
        );
        let mut status = serde_json::Map::new();
        status.insert("code".into(), json!(self.status_code));
        if let Some(msg) = &self.status_message {
            status.insert("message".into(), json!(msg));
        }
        obj.insert("status".into(), Value::Object(status));
        Value::Object(obj)
    }
}

/// Configuration for the OTLP/HTTP JSON trace exporter.
#[derive(Clone, Debug)]
pub struct OtlpConfig {
    pub endpoint: String,
    pub service_name: String,
    pub service_version: String,
    pub headers: Vec<(String, String)>,
    pub batch_size: usize,
    pub flush_interval: Duration,
    pub request_timeout: Duration,
}

impl OtlpConfig {
    /// Builds a validated configuration. If `append_v1_traces` is true and the
    /// endpoint path does not already end with `/v1/traces`, `/v1/traces` is
    /// appended per the OpenTelemetry OTLP/HTTP specification.
    pub fn new(
        endpoint: &str,
        service_name: Option<&str>,
        headers: Vec<(String, String)>,
        append_v1_traces: bool,
    ) -> Result<Self, String> {
        let normalized = normalize_traces_endpoint(endpoint, append_v1_traces)?;
        // Validate URL structure eagerly so misconfiguration fails fast at startup.
        parse_http_endpoint(&normalized)?;
        let sanitized_headers = sanitize_headers(headers)?;
        let service = service_name
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .unwrap_or("droidpath-mcp")
            .to_string();
        Ok(Self {
            endpoint: normalized,
            service_name: service,
            service_version: env!("CARGO_PKG_VERSION").to_string(),
            headers: sanitized_headers,
            batch_size: DEFAULT_BATCH_SIZE,
            flush_interval: DEFAULT_FLUSH_INTERVAL,
            request_timeout: DEFAULT_REQUEST_TIMEOUT,
        })
    }
}

/// Normalizes an OTLP/HTTP endpoint URL, optionally appending `/v1/traces`.
pub fn normalize_traces_endpoint(raw: &str, append_v1_traces: bool) -> Result<String, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err("OTLP endpoint must not be empty".to_string());
    }
    if !(trimmed.starts_with("http://") || trimmed.starts_with("https://")) {
        return Err(format!(
            "OTLP endpoint must start with http:// or https:// (got '{}')",
            super::trace::redact_url(trimmed)
        ));
    }
    if !append_v1_traces {
        return Ok(trimmed.to_string());
    }
    // Split off optional query string so `/v1/traces` is appended to the path.
    let (base, query) = match trimmed.split_once('?') {
        Some((b, q)) => (b, Some(q)),
        None => (trimmed, None),
    };
    let base_no_slash = base.trim_end_matches('/');
    let with_path = if base_no_slash.ends_with("/v1/traces") {
        base_no_slash.to_string()
    } else {
        format!("{base_no_slash}/v1/traces")
    };
    Ok(match query {
        Some(q) => format!("{with_path}?{q}"),
        None => with_path,
    })
}

/// Parses an `OTEL_EXPORTER_OTLP_HEADERS` string (`k1=v1,k2=v2`) per the
/// OpenTelemetry specification, supporting percent-encoded values.
pub fn parse_otlp_headers_env(raw: &str) -> Vec<(String, String)> {
    let mut out = Vec::new();
    for pair in raw.split(',') {
        let trimmed = pair.trim();
        if trimmed.is_empty() {
            continue;
        }
        if let Some((k, v)) = trimmed.split_once('=') {
            let key = k.trim();
            let val = percent_decode(v.trim());
            if !key.is_empty() {
                out.push((key.to_string(), val));
            }
        }
    }
    out
}

/// Parses a single CLI `--otlp-header key=value` argument.
pub fn parse_otlp_header_arg(raw: &str) -> Result<(String, String), String> {
    let Some((k, v)) = raw.split_once('=') else {
        return Err("Invalid --otlp-header (expected key=value)".to_string());
    };
    let key = k.trim();
    if key.is_empty() {
        return Err("Invalid --otlp-header: header name must not be empty".to_string());
    }
    Ok((key.to_string(), v.trim().to_string()))
}

fn sanitize_headers(headers: Vec<(String, String)>) -> Result<Vec<(String, String)>, String> {
    let mut out = Vec::with_capacity(headers.len());
    for (k, v) in headers {
        if k.bytes().any(|b| b == b'\r' || b == b'\n' || b == b':') {
            return Err(format!("Invalid OTLP header name: '{k}'"));
        }
        if v.bytes().any(|b| b == b'\r' || b == b'\n') {
            return Err(format!(
                "Invalid OTLP header value for '{k}' (contains CR/LF)"
            ));
        }
        out.push((k, v));
    }
    Ok(out)
}

fn percent_decode(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let (Some(hi), Some(lo)) = (hex_val(bytes[i + 1]), hex_val(bytes[i + 2])) {
                out.push((hi << 4) | lo);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn hex_val(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

#[derive(Debug, PartialEq, Eq)]
struct ParsedEndpoint {
    https: bool,
    host: String,
    port: u16,
    path_and_query: String,
}

fn parse_http_endpoint(url: &str) -> Result<ParsedEndpoint, String> {
    if url.bytes().any(|b| b == b'\r' || b == b'\n') {
        return Err("OTLP endpoint must not contain CR/LF characters".to_string());
    }
    let (https, rest) = if let Some(r) = url.strip_prefix("https://") {
        (true, r)
    } else if let Some(r) = url.strip_prefix("http://") {
        (false, r)
    } else {
        return Err("OTLP endpoint must use http:// or https://".to_string());
    };
    let (authority, path_and_query) = match rest.find(['/', '?']) {
        Some(idx) if rest.as_bytes()[idx] == b'?' => (&rest[..idx], format!("/{}", &rest[idx..])),
        Some(idx) => (&rest[..idx], rest[idx..].to_string()),
        None => (rest, "/".to_string()),
    };
    // Strip optional userinfo if any (never sent in Host header).
    let host_port = authority.rsplit('@').next().unwrap_or("");
    if host_port.is_empty() {
        return Err("OTLP endpoint is missing a host".to_string());
    }
    let default_port = if https { 443 } else { 80 };
    let (host, port) = if let Some(after_open) = host_port.strip_prefix('[') {
        let Some((ipv6, tail)) = after_open.split_once(']') else {
            return Err("OTLP endpoint has malformed IPv6 host".to_string());
        };
        let port = if let Some(p_str) = tail.strip_prefix(':') {
            p_str
                .parse::<u16>()
                .map_err(|_| format!("Invalid port in OTLP endpoint: '{p_str}'"))?
        } else if tail.is_empty() {
            default_port
        } else {
            return Err("OTLP endpoint has unexpected characters after IPv6 host".to_string());
        };
        (ipv6.to_string(), port)
    } else if let Some((h, p_str)) = host_port.rsplit_once(':') {
        let port = p_str
            .parse::<u16>()
            .map_err(|_| format!("Invalid port in OTLP endpoint: '{p_str}'"))?;
        (h.to_string(), port)
    } else {
        (host_port.to_string(), default_port)
    };
    if host.is_empty() {
        return Err("OTLP endpoint host must not be empty".to_string());
    }
    Ok(ParsedEndpoint {
        https,
        host,
        port,
        path_and_query,
    })
}

/// Tool-call metadata recorded as OpenTelemetry spans (strictly PII-free).
#[derive(Clone, Debug)]
pub struct ToolSpanRecord {
    pub tool: String,
    pub seq: u64,
    pub start_time_unix_nano: u128,
    pub end_time_unix_nano: u128,
    pub duration_ms: u64,
    pub is_error: bool,
    pub status: Option<String>,
    pub state_before: Option<String>,
    pub state_after: Option<String>,
    pub relay_mode: bool,
    /// Optional parent trace context (used by `run-flow` to link steps under one trace).
    pub parent_trace_id: Option<String>,
    pub parent_span_id: Option<String>,
}

enum ExporterMsg {
    Span(OtlpSpan),
    Flush(oneshot::Sender<Result<(), String>>),
}

/// Async, non-blocking OTLP/HTTP JSON exporter.
pub struct OtlpExporter {
    tx: mpsc::Sender<ExporterMsg>,
    endpoint_redacted: String,
    service_name: String,
}

impl OtlpExporter {
    /// Spawns the background batch-flushing exporter task on the current Tokio runtime.
    pub fn start(config: OtlpConfig) -> Result<Self, String> {
        let parsed = parse_http_endpoint(&config.endpoint)?;
        let endpoint_redacted = super::trace::redact_url(&config.endpoint);
        let service_name = config.service_name.clone();
        let (tx, rx) = mpsc::channel(CHANNEL_CAPACITY);
        tokio::spawn(exporter_loop(config, parsed, rx));
        Ok(Self {
            tx,
            endpoint_redacted,
            service_name,
        })
    }

    pub fn endpoint_redacted(&self) -> &str {
        &self.endpoint_redacted
    }

    pub fn service_name(&self) -> &str {
        &self.service_name
    }

    /// Enqueues a span without blocking. Drops the span if the channel is full.
    pub fn emit(&self, span: OtlpSpan) {
        let _ = self.tx.try_send(ExporterMsg::Span(span));
    }

    /// Emits a structured tool-call span (plus a `droidpath.safety_gate` child
    /// span whenever `requires_confirmation` or `secure_screen_active` fires).
    pub fn record_tool_call(&self, rec: ToolSpanRecord) {
        let trace_id = rec.parent_trace_id.unwrap_or_else(new_trace_id);
        let span_id = new_span_id();
        let status_word =
            rec.status
                .as_deref()
                .unwrap_or(if rec.is_error { "error" } else { "ok" });
        let safety_gate = is_safety_gate_status(status_word);

        let mut attrs = vec![
            OtlpAttribute::str("droidpath.tool.name", rec.tool.clone()),
            OtlpAttribute::int("droidpath.tool.seq", rec.seq as i64),
            OtlpAttribute::int("droidpath.tool.duration_ms", rec.duration_ms as i64),
            OtlpAttribute::str("droidpath.tool.status", status_word),
            OtlpAttribute::bool("droidpath.tool.is_error", rec.is_error),
            OtlpAttribute::bool("droidpath.device.relay_mode", rec.relay_mode),
        ];
        if let Some(before) = &rec.state_before {
            attrs.push(OtlpAttribute::str("droidpath.state.before", before.clone()));
        }
        if let Some(after) = &rec.state_after {
            attrs.push(OtlpAttribute::str("droidpath.state.after", after.clone()));
        }
        if let (Some(before), Some(after)) = (&rec.state_before, &rec.state_after) {
            attrs.push(OtlpAttribute::bool(
                "droidpath.state.changed",
                before != after,
            ));
        }

        let (status_code, status_message) = if rec.is_error && !safety_gate {
            (
                STATUS_CODE_ERROR,
                Some("tool call returned an error".to_string()),
            )
        } else {
            (STATUS_CODE_OK, None)
        };

        self.emit(OtlpSpan {
            trace_id: trace_id.clone(),
            span_id: span_id.clone(),
            parent_span_id: rec.parent_span_id,
            name: span_name_for_tool(&rec.tool).to_string(),
            kind: SPAN_KIND_SERVER,
            start_time_unix_nano: rec.start_time_unix_nano,
            end_time_unix_nano: rec.end_time_unix_nano,
            attributes: attrs,
            status_code,
            status_message,
        });

        if safety_gate {
            self.emit(OtlpSpan {
                trace_id,
                span_id: new_span_id(),
                parent_span_id: Some(span_id),
                name: "droidpath.safety_gate".to_string(),
                kind: SPAN_KIND_INTERNAL,
                start_time_unix_nano: rec.start_time_unix_nano,
                end_time_unix_nano: rec.end_time_unix_nano,
                attributes: vec![
                    OtlpAttribute::str("droidpath.safety.gate", status_word),
                    OtlpAttribute::bool("droidpath.safety.blocked", true),
                    OtlpAttribute::str("droidpath.tool.name", rec.tool),
                ],
                status_code: STATUS_CODE_OK,
                status_message: None,
            });
        }
    }

    /// Flushes all queued spans to the OTLP endpoint and waits for completion.
    pub async fn flush(&self) -> Result<(), String> {
        let (tx, rx) = oneshot::channel();
        self.tx
            .send(ExporterMsg::Flush(tx))
            .await
            .map_err(|_| "OTLP exporter task is closed".to_string())?;
        rx.await
            .map_err(|_| "OTLP exporter flush cancelled".to_string())?
    }
}

/// Builds the OTLP/HTTP JSON `ExportTraceServiceRequest` payload.
pub fn build_otlp_payload(config: &OtlpConfig, spans: &[OtlpSpan]) -> Value {
    json!({
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        { "key": "service.name", "value": { "stringValue": config.service_name } },
                        { "key": "service.version", "value": { "stringValue": config.service_version } },
                        { "key": "telemetry.sdk.name", "value": { "stringValue": "droidpath-otlp" } },
                        { "key": "telemetry.sdk.language", "value": { "stringValue": "rust" } }
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {
                            "name": "droidpath.mcp",
                            "version": config.service_version
                        },
                        "spans": spans.iter().map(OtlpSpan::to_otlp_json).collect::<Vec<_>>()
                    }
                ]
            }
        ]
    })
}

async fn exporter_loop(
    config: OtlpConfig,
    endpoint: ParsedEndpoint,
    mut rx: mpsc::Receiver<ExporterMsg>,
) {
    let mut batch: Vec<OtlpSpan> = Vec::with_capacity(config.batch_size);
    let mut interval = tokio::time::interval(config.flush_interval);
    interval.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);

    loop {
        tokio::select! {
            maybe_msg = rx.recv() => {
                match maybe_msg {
                    Some(ExporterMsg::Span(span)) => {
                        batch.push(span);
                        if batch.len() >= config.batch_size {
                            let to_send = std::mem::take(&mut batch);
                            if let Err(err) = send_batch(&config, &endpoint, &to_send).await {
                                DroidPathManager::log_stderr(&format!("otlp: export failed: {err}"));
                            }
                        }
                    }
                    Some(ExporterMsg::Flush(reply)) => {
                        let res = if batch.is_empty() {
                            Ok(())
                        } else {
                            let to_send = std::mem::take(&mut batch);
                            send_batch(&config, &endpoint, &to_send).await
                        };
                        let _ = reply.send(res);
                    }
                    None => {
                        if !batch.is_empty() {
                            let _ = send_batch(&config, &endpoint, &batch).await;
                        }
                        break;
                    }
                }
            }
            _ = interval.tick() => {
                if !batch.is_empty() {
                    let to_send = std::mem::take(&mut batch);
                    if let Err(err) = send_batch(&config, &endpoint, &to_send).await {
                        DroidPathManager::log_stderr(&format!("otlp: export failed: {err}"));
                    }
                }
            }
        }
    }
}

async fn send_batch(
    config: &OtlpConfig,
    endpoint: &ParsedEndpoint,
    spans: &[OtlpSpan],
) -> Result<(), String> {
    let payload = build_otlp_payload(config, spans);
    let body = serde_json::to_vec(&payload).map_err(|e| format!("serialize failed: {e}"))?;
    let host_header =
        if (endpoint.https && endpoint.port == 443) || (!endpoint.https && endpoint.port == 80) {
            endpoint.host.clone()
        } else if endpoint.host.contains(':') {
            format!("[{}]:{}", endpoint.host, endpoint.port)
        } else {
            format!("{}:{}", endpoint.host, endpoint.port)
        };

    let mut req = format!(
        "POST {} HTTP/1.1\r\nHost: {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nUser-Agent: droidpath-otlp/{}\r\nConnection: close\r\n",
        endpoint.path_and_query,
        host_header,
        body.len(),
        config.service_version,
    );
    for (k, v) in &config.headers {
        req.push_str(k);
        req.push_str(": ");
        req.push_str(v);
        req.push_str("\r\n");
    }
    req.push_str("\r\n");

    let addr = if endpoint.host.contains(':') {
        format!("[{}]:{}", endpoint.host, endpoint.port)
    } else {
        format!("{}:{}", endpoint.host, endpoint.port)
    };

    let fut = async {
        let tcp = TcpStream::connect(&addr)
            .await
            .map_err(|e| format!("connect {addr}: {e}"))?;
        let resp_buf = if endpoint.https {
            let tls_cfg = build_tls_client_config()?;
            let connector = TlsConnector::from(Arc::new(tls_cfg));
            let server_name = ServerName::try_from(endpoint.host.clone())
                .map_err(|_| format!("invalid TLS server name '{}'", endpoint.host))?;
            let mut tls = connector
                .connect(server_name, tcp)
                .await
                .map_err(|e| format!("TLS handshake: {e}"))?;
            tls.write_all(req.as_bytes())
                .await
                .map_err(|e| format!("write headers: {e}"))?;
            tls.write_all(&body)
                .await
                .map_err(|e| format!("write body: {e}"))?;
            tls.flush().await.map_err(|e| format!("flush: {e}"))?;
            read_http_status_line(&mut tls).await
        } else {
            let mut tcp = tcp;
            tcp.write_all(req.as_bytes())
                .await
                .map_err(|e| format!("write headers: {e}"))?;
            tcp.write_all(&body)
                .await
                .map_err(|e| format!("write body: {e}"))?;
            tcp.flush().await.map_err(|e| format!("flush: {e}"))?;
            read_http_status_line(&mut tcp).await
        };
        parse_http_status(&resp_buf)
    };

    tokio::time::timeout(config.request_timeout, fut)
        .await
        .map_err(|_| format!("request timed out after {:?}", config.request_timeout))?
}

fn build_tls_client_config() -> Result<rustls::ClientConfig, String> {
    let mut root_store = rustls::RootCertStore::empty();
    root_store.extend(webpki_roots::TLS_SERVER_ROOTS.iter().cloned());
    rustls::ClientConfig::builder_with_provider(Arc::new(rustls::crypto::ring::default_provider()))
        .with_safe_default_protocol_versions()
        .map_err(|e| format!("TLS config error: {e}"))
        .map(|b| b.with_root_certificates(root_store).with_no_client_auth())
}

/// Reads only the HTTP status line (bounded at 512 bytes, stopping at `\n`) so
/// HTTP/1.1 keep-alive collectors or large error bodies never stall or OOM.
async fn read_http_status_line<R: tokio::io::AsyncRead + Unpin>(reader: &mut R) -> Vec<u8> {
    const MAX_STATUS_BYTES: usize = 512;
    let mut buf = Vec::with_capacity(128);
    let mut chunk = [0u8; 128];
    while buf.len() < MAX_STATUS_BYTES {
        let to_read = chunk.len().min(MAX_STATUS_BYTES - buf.len());
        match reader.read(&mut chunk[..to_read]).await {
            Ok(0) | Err(_) => break,
            Ok(n) => {
                buf.extend_from_slice(&chunk[..n]);
                if buf.contains(&b'\n') {
                    break;
                }
            }
        }
    }
    buf
}

fn parse_http_status(resp: &[u8]) -> Result<(), String> {
    let head = String::from_utf8_lossy(&resp[..resp.len().min(256)]);
    let first_line = head.lines().next().unwrap_or("");
    let code: u16 = first_line
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| format!("malformed HTTP response: '{first_line}'"))?;
    if (200..300).contains(&code) {
        Ok(())
    } else {
        Err(format!("collector returned HTTP {code}"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::net::TcpListener;

    #[test]
    fn normalizes_base_and_full_endpoints() {
        assert_eq!(
            normalize_traces_endpoint("http://127.0.0.1:4318", true).unwrap(),
            "http://127.0.0.1:4318/v1/traces"
        );
        assert_eq!(
            normalize_traces_endpoint("https://abc12345.live.dynatrace.com/api/v2/otlp/", true)
                .unwrap(),
            "https://abc12345.live.dynatrace.com/api/v2/otlp/v1/traces"
        );
        assert_eq!(
            normalize_traces_endpoint(
                "https://abc12345.live.dynatrace.com/api/v2/otlp/v1/traces",
                true
            )
            .unwrap(),
            "https://abc12345.live.dynatrace.com/api/v2/otlp/v1/traces"
        );
        assert!(normalize_traces_endpoint("ftp://bad", true).is_err());
        assert!(normalize_traces_endpoint("", true).is_err());
    }

    #[test]
    fn parses_otlp_headers_with_percent_decoding() {
        let parsed =
            parse_otlp_headers_env("Authorization=Api-Token%20dt0c01.secret, X-Custom=hello");
        assert_eq!(
            parsed,
            vec![
                ("Authorization".into(), "Api-Token dt0c01.secret".into()),
                ("X-Custom".into(), "hello".into()),
            ]
        );
    }

    #[test]
    fn rejects_crlf_in_headers() {
        let res = OtlpConfig::new(
            "http://127.0.0.1:4318",
            None,
            vec![("Authorization".into(), "ok\r\nX-Injected: bad".into())],
            true,
        );
        assert!(res.is_err());
    }

    #[test]
    fn maps_tool_names_to_semantic_spans() {
        assert_eq!(
            span_name_for_tool("android_get_ui_tree"),
            "droidpath.tree_read"
        );
        assert_eq!(
            span_name_for_tool("android_wait_for"),
            "droidpath.tree_read"
        );
        assert_eq!(
            span_name_for_tool("android_navigate_to_node"),
            "droidpath.route"
        );
        assert_eq!(
            span_name_for_tool("android_tap_element"),
            "droidpath.action"
        );
        assert_eq!(span_name_for_tool("android_type_text"), "droidpath.action");
        assert_eq!(span_name_for_tool("android_set_slider"), "droidpath.action");
        assert_eq!(
            span_name_for_tool("android_graph_stats"),
            "droidpath.telemetry"
        );
        assert_eq!(span_name_for_tool("custom_tool"), "droidpath.tool");
    }

    #[tokio::test]
    async fn exports_otlp_json_with_headers_and_safety_gate_child_span() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            let mut buf = Vec::new();
            let mut tmp = [0u8; 4096];
            loop {
                let n = sock.read(&mut tmp).await.unwrap();
                if n == 0 {
                    break;
                }
                buf.extend_from_slice(&tmp[..n]);
                if let Some(pos) = buf.windows(4).position(|w| w == b"\r\n\r\n") {
                    let head = String::from_utf8_lossy(&buf[..pos]);
                    let content_len = head
                        .lines()
                        .find_map(|l| {
                            let (k, v) = l.split_once(':')?;
                            k.eq_ignore_ascii_case("content-length")
                                .then(|| v.trim().parse::<usize>().ok())
                                .flatten()
                        })
                        .unwrap_or(0);
                    if buf.len() >= pos + 4 + content_len {
                        break;
                    }
                }
            }
            let _ = sock
                .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
                .await;
            String::from_utf8(buf).unwrap()
        });

        let cfg = OtlpConfig::new(
            &format!("http://{addr}"),
            Some("droidpath-test"),
            vec![("Authorization".into(), "Api-Token test-token".into())],
            true,
        )
        .unwrap();
        let exporter = OtlpExporter::start(cfg).unwrap();

        let start = now_unix_nanos();
        exporter.record_tool_call(ToolSpanRecord {
            tool: "android_get_ui_tree".into(),
            seq: 1,
            start_time_unix_nano: start,
            end_time_unix_nano: start + 37_000_000,
            duration_ms: 37,
            is_error: false,
            status: Some("ok".into()),
            state_before: Some("0000000000000001".into()),
            state_after: Some("0000000000000001".into()),
            relay_mode: false,
            parent_trace_id: None,
            parent_span_id: None,
        });
        exporter.record_tool_call(ToolSpanRecord {
            tool: "android_explore_and_click".into(),
            seq: 2,
            start_time_unix_nano: start + 40_000_000,
            end_time_unix_nano: start + 50_000_000,
            duration_ms: 10,
            is_error: false,
            status: Some("requires_confirmation".into()),
            state_before: Some("0000000000000001".into()),
            state_after: Some("0000000000000001".into()),
            relay_mode: false,
            parent_trace_id: None,
            parent_span_id: None,
        });

        exporter.flush().await.unwrap();
        let raw_http = server.await.unwrap();

        assert!(raw_http.starts_with("POST /v1/traces HTTP/1.1\r\n"));
        assert!(raw_http.contains("Authorization: Api-Token test-token\r\n"));
        assert!(raw_http.contains("Content-Type: application/json\r\n"));

        let (_, body) = raw_http.split_once("\r\n\r\n").unwrap();
        let json: Value = serde_json::from_str(body).unwrap();
        let spans = json["resourceSpans"][0]["scopeSpans"][0]["spans"]
            .as_array()
            .unwrap();
        // 1 tree_read + 1 action + 1 child safety_gate = 3 spans.
        assert_eq!(spans.len(), 3);
        assert_eq!(spans[0]["name"], "droidpath.tree_read");
        assert_eq!(spans[1]["name"], "droidpath.action");
        assert_eq!(spans[2]["name"], "droidpath.safety_gate");
        // Safety gate span must share traceId and be parented to the action span.
        assert_eq!(spans[2]["traceId"], spans[1]["traceId"]);
        assert_eq!(spans[2]["parentSpanId"], spans[1]["spanId"]);
    }

    #[test]
    fn parses_query_without_slash_and_rejects_crlf_in_url() {
        let parsed = parse_http_endpoint("http://127.0.0.1:4318?token=abc").unwrap();
        assert_eq!(parsed.host, "127.0.0.1");
        assert_eq!(parsed.port, 4318);
        assert_eq!(parsed.path_and_query, "/?token=abc");
        assert!(parse_http_endpoint("http://127.0.0.1:4318/v1/traces\r\nX-Bad: 1").is_err());
        assert!(build_tls_client_config().is_ok());
    }

    #[tokio::test]
    async fn completes_fast_against_keepalive_and_surfaces_http_errors() {
        // 1. Keep-alive server that sends 200 OK and never closes the socket.
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let _keepalive_server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            let mut tmp = [0u8; 4096];
            let _ = sock.read(&mut tmp).await;
            let _ = sock
                .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
                .await;
            let _ = sock.flush().await;
            tokio::time::sleep(Duration::from_secs(10)).await;
        });

        let cfg = OtlpConfig::new(&format!("http://{addr}"), None, vec![], true).unwrap();
        let exporter = OtlpExporter::start(cfg).unwrap();
        exporter.emit(OtlpSpan {
            trace_id: new_trace_id(),
            span_id: new_span_id(),
            parent_span_id: None,
            name: "droidpath.telemetry".into(),
            kind: SPAN_KIND_INTERNAL,
            start_time_unix_nano: now_unix_nanos(),
            end_time_unix_nano: now_unix_nanos(),
            attributes: vec![],
            status_code: STATUS_CODE_OK,
            status_message: None,
        });
        let started = std::time::Instant::now();
        exporter.flush().await.unwrap();
        assert!(
            started.elapsed() < Duration::from_secs(2),
            "keep-alive collector stalled flush for {:?}",
            started.elapsed()
        );

        // 2. Auth failure (401) must surface as Err("collector returned HTTP 401").
        let err_listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let err_addr = err_listener.local_addr().unwrap();
        let _err_server = tokio::spawn(async move {
            let (mut sock, _) = err_listener.accept().await.unwrap();
            let mut tmp = [0u8; 4096];
            let _ = sock.read(&mut tmp).await;
            let _ = sock
                .write_all(b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\n\r\n")
                .await;
        });

        let err_cfg = OtlpConfig::new(&format!("http://{err_addr}"), None, vec![], true).unwrap();
        let err_exporter = OtlpExporter::start(err_cfg).unwrap();
        err_exporter.emit(OtlpSpan {
            trace_id: new_trace_id(),
            span_id: new_span_id(),
            parent_span_id: None,
            name: "droidpath.telemetry".into(),
            kind: SPAN_KIND_INTERNAL,
            start_time_unix_nano: now_unix_nanos(),
            end_time_unix_nano: now_unix_nanos(),
            attributes: vec![],
            status_code: STATUS_CODE_OK,
            status_message: None,
        });
        let err = err_exporter.flush().await.unwrap_err();
        assert!(err.contains("401"), "expected HTTP 401 error, got: {err}");
    }
}
