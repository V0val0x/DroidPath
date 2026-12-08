//! Redacted JSONL trace of every MCP tool call.
//!
//! One line per call: tool, redacted arguments, duration, result preview and
//! the screen-hash before/after. Typed text is never recorded, and every string
//! goes through `ScreenLayoutHasher::redact_pii`. Trace failures never affect
//! tool calls: errors only go to stderr.

use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::spatial_graph::ScreenLayoutHasher;

const PREVIEW_MAX_CHARS: usize = 2000;

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct TraceEvent {
    pub seq: u64,
    pub ts: DateTime<Utc>,
    pub tool: String,
    pub arguments: Value,
    pub is_error: bool,
    pub duration_ms: u64,
    pub result_preview: String,
    pub state_before: Option<String>,
    pub state_after: Option<String>,
    #[serde(default)]
    pub top_labels: Vec<String>,
}

pub struct TraceWriter {
    path: PathBuf,
    file: tokio::sync::Mutex<std::fs::File>,
    seq: AtomicU64,
}

impl TraceWriter {
    pub fn create(dir: &Path) -> std::io::Result<Self> {
        std::fs::create_dir_all(dir)?;
        let name = format!(
            "trace-{}-{}.jsonl",
            Utc::now().format("%Y%m%dT%H%M%S"),
            &uuid::Uuid::new_v4().simple().to_string()[..8]
        );
        let path = dir.join(name);
        let mut opts = std::fs::OpenOptions::new();
        opts.create_new(true).append(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            opts.mode(0o600);
        }
        let file = opts.open(&path)?;
        Ok(Self {
            path,
            file: tokio::sync::Mutex::new(file),
            seq: AtomicU64::new(0),
        })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Monotonic, unique sequence number (1-based), safe under concurrency.
    pub fn next_seq(&self) -> u64 {
        self.seq.fetch_add(1, Ordering::SeqCst) + 1
    }

    /// Appends one JSON line. Never panics or returns an error: failures are
    /// reported on stderr only.
    pub async fn record(&self, event: TraceEvent) {
        let mut line = match serde_json::to_string(&event) {
            Ok(l) => l,
            Err(err) => {
                eprintln!("droidpath trace: serialize failed: {err}");
                return;
            }
        };
        line.push('\n');
        let mut file = self.file.lock().await;
        if let Err(err) = file.write_all(line.as_bytes()).and_then(|_| file.flush()) {
            eprintln!("droidpath trace: write failed: {err}");
        }
    }
}

fn redact_value(value: &Value) -> Value {
    match value {
        Value::String(s) => Value::String(ScreenLayoutHasher::redact_pii(s)),
        Value::Array(items) => Value::Array(items.iter().map(redact_value).collect()),
        Value::Object(map) => Value::Object(
            map.iter()
                .map(|(k, v)| (k.clone(), redact_value(v)))
                .collect(),
        ),
        other => other.clone(),
    }
}

/// Redacts tool arguments: `android_type_text.text` becomes `"***"`, and all
/// other string values (recursively) go through `redact_pii`.
pub fn redact_arguments(tool: &str, args: &Map<String, Value>) -> Value {
    let mut out = Map::new();
    for (k, v) in args {
        if tool == "android_type_text" && k == "text" {
            out.insert(k.clone(), Value::String("***".to_string()));
        } else {
            out.insert(k.clone(), redact_value(v));
        }
    }
    Value::Object(out)
}

/// At most 2000 characters, after PII redaction.
pub fn preview(text: &str) -> String {
    ScreenLayoutHasher::redact_pii(text)
        .chars()
        .take(PREVIEW_MAX_CHARS)
        .collect()
}

/// Preview of a tool result with any typed text scrubbed (tools may echo it).
pub(crate) fn preview_for_tool(tool: &str, args: &Map<String, Value>, text: &str) -> String {
    if tool == "android_type_text" {
        if let Some(typed) = args.get("text").and_then(Value::as_str) {
            if !typed.is_empty() {
                return preview(&text.replace(typed, "***"));
            }
        }
    }
    preview(text)
}

pub(crate) fn hash_hex(hash: u64) -> String {
    format!("{hash:016x}")
}

/// Public wrapper so integration tests can pin the echo-scrubbing behaviour.
pub fn preview_for_tool_public(tool: &str, args: &Map<String, Value>, text: &str) -> String {
    preview_for_tool(tool, args, text)
}
