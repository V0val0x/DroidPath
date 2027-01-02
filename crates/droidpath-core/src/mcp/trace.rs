//! Redacted JSONL trace of every MCP tool call.
//!
//! Recorded per call: tool name, arguments, duration, error flag, the screen
//! hash before/after, up to five on-screen labels, and a preview of the tool
//! result (<= 2000 chars).
//!
//! What is redacted: the text of `android_type_text` is never recorded
//! (arguments become `"***"`, the result is replaced by a summary and no
//! screen labels are kept for that call). Strings typed earlier in the session
//! (at least 3 characters; case-insensitive, also JSON-escaped and `%s`-encoded
//! forms) are scrubbed from later labels, previews and arguments. All strings
//! additionally go through `ScreenLayoutHasher::redact_pii` (card numbers, OTP
//! codes).
//!
//! What is NOT redacted: other on-screen labels and tool results (app names,
//! messages, addresses, ...) are recorded as they are after PII redaction.
//! Review a trace before attaching it to a public issue.
//!
//! Trace failures never affect tool calls: errors only go to stderr.

use std::collections::VecDeque;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use time::OffsetDateTime;

use crate::manager::DroidPathManager;
use crate::spatial_graph::ScreenLayoutHasher;

const PREVIEW_MAX_CHARS: usize = 2000;
const MAX_TYPED: usize = 64;
/// Candidate labels in explore results are cut to this many characters.
const CANDIDATE_PREFIX_CHARS: usize = 64;
/// Typed strings shorter than this are not scrubbed from later lines.
const MIN_TYPED_CHARS: usize = 3;

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct TraceEvent {
    pub seq: u64,
    #[serde(with = "crate::timestamp::serde_auto")]
    pub ts: OffsetDateTime,
    pub tool: String,
    pub arguments: Value,
    pub is_error: bool,
    pub duration_ms: u64,
    pub result_preview: String,
    pub state_before: Option<String>,
    pub state_after: Option<String>,
    #[serde(default)]
    pub top_labels: Vec<String>,
    /// The `status` of a JSON result. The preview may be cut before that field,
    /// and then a reader could not tell a blocked or failed call from a good one.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub status: Option<String>,
}

pub struct TraceWriter {
    path: PathBuf,
    file: tokio::sync::Mutex<std::fs::File>,
    seq: AtomicU64,
    typed: std::sync::Mutex<VecDeque<String>>,
}

impl TraceWriter {
    pub fn create(dir: &Path) -> std::io::Result<Self> {
        std::fs::create_dir_all(dir)?;
        let name = format!(
            "trace-{}-{}.jsonl",
            crate::timestamp::file_stamp(&OffsetDateTime::now_utc()),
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
            typed: std::sync::Mutex::new(VecDeque::new()),
        })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Monotonic, unique sequence number (1-based), safe under concurrency.
    pub fn next_seq(&self) -> u64 {
        self.seq.fetch_add(1, Ordering::SeqCst) + 1
    }

    /// Remembers a string typed through `android_type_text` so later labels,
    /// previews and arguments are scrubbed against it. Bounded to the newest
    /// `MAX_TYPED` entries. Strings shorter than `MIN_TYPED_CHARS` characters
    /// are ignored: scrubbing them would wipe common letters from every line.
    pub fn remember_typed(&self, text: &str) {
        if text.chars().count() < MIN_TYPED_CHARS {
            return;
        }
        let mut typed = self.typed.lock().unwrap_or_else(|e| e.into_inner());
        typed.retain(|t| t != text);
        typed.push_back(text.to_string());
        while typed.len() > MAX_TYPED {
            typed.pop_front();
        }
    }

    /// Replaces every remembered typed string (case-insensitive, plus its
    /// JSON-escaped and `%s`-encoded forms) with `***`.
    pub fn scrub(&self, text: &str) -> String {
        let mut variants: Vec<String> = Vec::new();
        {
            let typed = self.typed.lock().unwrap_or_else(|e| e.into_inner());
            for t in typed.iter() {
                // Base forms: the raw text, its PII-redacted form (tool output
                // may already be redacted), and their 64-char prefixes (the
                // needs_selection candidates truncate labels to 64 chars).
                let redacted = ScreenLayoutHasher::redact_pii(t);
                let mut bases: Vec<String> = vec![t.clone(), redacted.clone()];
                for src in [t.as_str(), redacted.as_str()] {
                    if src.chars().count() > CANDIDATE_PREFIX_CHARS {
                        bases.push(src.chars().take(CANDIDATE_PREFIX_CHARS).collect());
                    }
                }
                bases.push(ScreenLayoutHasher::redact_pii(
                    &t.chars().take(CANDIDATE_PREFIX_CHARS).collect::<String>(),
                ));
                for base in bases {
                    if base.chars().count() < MIN_TYPED_CHARS {
                        continue;
                    }
                    let json = serde_json::to_string(&base).unwrap_or_default();
                    let escaped = json
                        .get(1..json.len().saturating_sub(1))
                        .unwrap_or("")
                        .to_string();
                    for v in [base.clone(), escaped, base.replace(' ', "%s")] {
                        if !v.is_empty() && !variants.contains(&v) {
                            variants.push(v);
                        }
                    }
                }
            }
        }
        if variants.is_empty() {
            return text.to_string();
        }
        variants.sort_by_key(|v| std::cmp::Reverse(v.len()));
        let pattern = format!(
            "(?i)(?:{})",
            variants
                .iter()
                .map(|v| fancy_regex::escape(v).into_owned())
                .collect::<Vec<_>>()
                .join("|")
        );
        match fancy_regex::Regex::new(&pattern) {
            Ok(re) => re.replace_all(text, "***").into_owned(),
            Err(_) => "***".to_string(),
        }
    }

    /// Scrubs every string inside a JSON value.
    pub fn scrub_value(&self, value: &Value) -> Value {
        match value {
            Value::String(s) => Value::String(self.scrub(s)),
            Value::Array(a) => Value::Array(a.iter().map(|v| self.scrub_value(v)).collect()),
            Value::Object(m) => Value::Object(
                m.iter()
                    .map(|(k, v)| (k.clone(), self.scrub_value(v)))
                    .collect(),
            ),
            other => other.clone(),
        }
    }

    /// Appends one JSON line. Never panics or returns an error: failures are
    /// reported on stderr only.
    pub async fn record(&self, event: TraceEvent) {
        let mut line = match serde_json::to_string(&event) {
            Ok(l) => l,
            Err(err) => {
                DroidPathManager::log_stderr(&format!("trace: serialize failed: {err}"));
                return;
            }
        };
        line.push('\n');
        let mut file = self.file.lock().await;
        if let Err(err) = file.write_all(line.as_bytes()).and_then(|_| file.flush()) {
            DroidPathManager::log_stderr(&format!("trace: write failed: {err}"));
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

/// Keeps the useful part of a URL for the trace: userinfo is dropped, a query
/// becomes `?***` and a fragment `#***`. For `mailto:`, `tel:` and `sms:` the
/// whole opaque part (address or number) becomes `***`.
pub fn redact_url(url: &str) -> String {
    let (before_fragment, has_fragment) = match url.split_once('#') {
        Some((head, _)) => (head, true),
        None => (url, false),
    };
    let (before_query, has_query) = match before_fragment.split_once('?') {
        Some((head, _)) => (head, true),
        None => (before_fragment, false),
    };
    let mut base = match before_query.split_once("://") {
        Some((scheme, rest)) => {
            let (authority, path) = match rest.find('/') {
                Some(i) => rest.split_at(i),
                None => (rest, ""),
            };
            let host = authority.rsplit('@').next().unwrap_or("");
            format!("{scheme}://{host}{path}")
        }
        None => match before_query.split_once(':') {
            Some((scheme, _))
                if ["mailto", "tel", "sms"].contains(&scheme.to_ascii_lowercase().as_str()) =>
            {
                format!("{scheme}:***")
            }
            _ => before_query.to_string(),
        },
    };
    if has_query {
        base.push_str("?***");
    }
    if has_fragment {
        base.push_str("#***");
    }
    base
}

/// Redacts every URL in `text` that `android_open_url` may have echoed: the
/// raw `url` argument (literal and JSON-escaped, which also covers opaque
/// schemes) and anything shaped like `scheme://...`.
pub fn redact_open_url_text(text: &str, raw_url: Option<&str>) -> String {
    let mut out = text.to_string();
    if let Some(raw) = raw_url.filter(|u| !u.is_empty()) {
        let redacted = redact_url(raw);
        let json = serde_json::to_string(raw).unwrap_or_default();
        let escaped = json.get(1..json.len().saturating_sub(1)).unwrap_or("");
        if !escaped.is_empty() {
            out = out.replace(escaped, &redacted);
        }
        out = out.replace(raw, &redacted);
    }
    static URL_RE: std::sync::OnceLock<fancy_regex::Regex> = std::sync::OnceLock::new();
    let re = URL_RE.get_or_init(|| {
        fancy_regex::Regex::new(r#"[A-Za-z][A-Za-z0-9+.\-]*://[^\s"'\\<>]+"#).expect("url regex")
    });
    re.replace_all(&out, |caps: &fancy_regex::Captures| redact_url(&caps[0]))
        .into_owned()
}

/// Redacts tool arguments: `android_type_text.text`, `android_batch_actions`
/// `type_text` step `text`, and `android_run_skill.params` values become `"***"`,
/// `android_open_url.url` goes through [`redact_url`], and all other string
/// values (recursively) go through `redact_pii`.
pub fn redact_arguments(tool: &str, args: &Map<String, Value>) -> Value {
    let mut out = Map::new();
    for (k, v) in args {
        if tool == "android_type_text" && k == "text" {
            out.insert(k.clone(), Value::String("***".to_string()));
        } else if tool == "android_run_skill" && k == "params" {
            if let Some(params) = v.as_object() {
                let mut redacted = Map::new();
                for pk in params.keys() {
                    redacted.insert(pk.clone(), Value::String("***".to_string()));
                }
                out.insert(k.clone(), Value::Object(redacted));
            } else {
                out.insert(k.clone(), redact_value(v));
            }
        } else if tool == "android_batch_actions" && k == "steps" {
            if let Some(steps) = v.as_array() {
                let redacted_steps: Vec<Value> = steps
                    .iter()
                    .map(|step| {
                        let Some(obj) = step.as_object() else {
                            return redact_value(step);
                        };
                        let is_type =
                            obj.get("action").and_then(Value::as_str) == Some("type_text");
                        let mut step_out = Map::new();
                        for (sk, sv) in obj {
                            if is_type && sk == "text" {
                                step_out.insert(sk.clone(), Value::String("***".to_string()));
                            } else {
                                step_out.insert(sk.clone(), redact_value(sv));
                            }
                        }
                        Value::Object(step_out)
                    })
                    .collect();
                out.insert(k.clone(), Value::Array(redacted_steps));
            } else {
                out.insert(k.clone(), redact_value(v));
            }
        } else if tool == "android_open_url" && k == "url" {
            match v.as_str() {
                Some(u) => out.insert(k.clone(), Value::String(redact_url(u))),
                None => out.insert(k.clone(), redact_value(v)),
            };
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

/// The `status` word of a tool result. Anything that is not a plain word such as
/// `needs_selection` is left out, so no screen text gets into the trace this way.
pub fn result_status(text: &str) -> Option<String> {
    let status = match serde_json::from_str::<Value>(text) {
        Ok(value) => value.get("status")?.as_str()?.to_string(),
        Err(_) if text.starts_with("secure_screen_active") => "secure_screen_active".to_string(),
        Err(_) => return None,
    };
    let is_word = !status.is_empty()
        && status.len() <= 40
        && status.bytes().all(|b| b.is_ascii_lowercase() || b == b'_');
    is_word.then_some(status)
}

pub(crate) fn hash_hex(hash: u64) -> String {
    format!("{hash:016x}")
}
