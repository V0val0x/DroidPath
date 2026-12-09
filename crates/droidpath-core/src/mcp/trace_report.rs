//! Self-contained HTML report for a JSONL tool-call trace (`droidpath-mcp trace view`).
//!
//! The page is a single document with inline CSS, no JavaScript and no external
//! resources. Every dynamic value goes through [`escape_html`].

use std::fmt::Write as _;
use std::path::Path;

use super::trace::TraceEvent;

/// Rendered result previews and arguments are capped so huge traces stay usable.
const MAX_PREVIEW_CHARS: usize = 2000;
const MAX_ARGS_CHARS: usize = 1000;

/// Events parsed from a trace file plus the number of lines that were not usable.
#[derive(Debug, Default)]
pub struct LoadedTrace {
    pub events: Vec<TraceEvent>,
    /// Blank, truncated, non-JSON or wrongly shaped lines.
    pub skipped: usize,
}

/// Extra, non-event data shown in the report header.
#[derive(Debug, Default, Clone)]
pub struct ReportMeta {
    /// Shown in `<title>` and the heading (typically the trace file name).
    pub title: String,
    pub skipped: usize,
}

/// Escapes `& < > " '` so a string is safe in element text and quoted attributes.
pub fn escape_html(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + s.len() / 8);
    push_escaped(&mut out, s);
    out
}

fn push_escaped(out: &mut String, s: &str) {
    for c in s.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#39;"),
            c => out.push(c),
        }
    }
}

/// Truncates to `max` chars, marking the cut.
fn clip(s: &str, max: usize) -> String {
    match s.char_indices().nth(max) {
        Some((idx, _)) => format!("{}…", &s[..idx]),
        None => s.to_string(),
    }
}

fn plural(n: usize, one: &str, many: &str) -> String {
    format!("{n} {}", if n == 1 { one } else { many })
}

fn fmt_duration(ms: u64) -> String {
    if ms >= 1000 {
        format!("{:.2} s", ms as f64 / 1000.0)
    } else {
        format!("{ms} ms")
    }
}

/// Reads a trace, skipping (and counting) lines that are not a valid `TraceEvent`.
/// Only an unreadable file is an error.
pub fn load_trace_with_stats(path: &Path) -> Result<LoadedTrace, String> {
    let bytes =
        std::fs::read(path).map_err(|e| format!("Cannot read trace '{}': {e}", path.display()))?;
    // Lossy: a crash can cut a multi-byte char; that line is then skipped as bad JSON.
    let text = String::from_utf8_lossy(&bytes);
    let mut loaded = LoadedTrace::default();
    for line in text.lines() {
        match serde_json::from_str::<TraceEvent>(line) {
            Ok(ev) => loaded.events.push(ev),
            Err(_) => loaded.skipped += 1,
        }
    }
    Ok(loaded)
}

/// Convenience wrapper that drops the skipped count; use
/// [`load_trace_with_stats`] when it is needed.
pub fn load_trace(path: &Path) -> Result<Vec<TraceEvent>, String> {
    load_trace_with_stats(path).map(|l| l.events)
}

pub fn render_html(events: &[TraceEvent]) -> String {
    render_html_with(events, &ReportMeta::default())
}

pub fn render_html_with(events: &[TraceEvent], meta: &ReportMeta) -> String {
    let errors = events.iter().filter(|e| e.is_error).count();
    let total_ms: u64 = events
        .iter()
        .fold(0u64, |a, e| a.saturating_add(e.duration_ms));
    let screen_changes = events
        .iter()
        .filter(|e| matches!((&e.state_before, &e.state_after), (Some(a), Some(b)) if a != b))
        .count();
    let title = if meta.title.is_empty() {
        "DroidPath trace".to_string()
    } else {
        format!("DroidPath trace: {}", meta.title)
    };

    let mut h = String::with_capacity(2048 + events.len() * 700);
    h.push_str("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>");
    push_escaped(&mut h, &title);
    h.push_str("</title><style>");
    h.push_str(CSS);
    h.push_str("</style></head><body><h1>");
    push_escaped(&mut h, &title);
    h.push_str("</h1><p class=\"summary\"><span>");
    push_escaped(&mut h, &plural(events.len(), "call", "calls"));
    h.push_str("</span><span class=\"");
    h.push_str(if errors > 0 { "bad" } else { "ok" });
    h.push_str("\">");
    push_escaped(&mut h, &plural(errors, "error", "errors"));
    h.push_str("</span><span>total time ");
    push_escaped(&mut h, &fmt_duration(total_ms));
    h.push_str("</span><span>");
    push_escaped(
        &mut h,
        &plural(screen_changes, "screen change", "screen changes"),
    );
    h.push_str("</span>");
    if meta.skipped > 0 {
        h.push_str("<span class=\"bad\">");
        push_escaped(&mut h, &plural(meta.skipped, "line", "lines"));
        h.push_str(" skipped</span>");
    }
    h.push_str("</p>");

    if events.is_empty() {
        h.push_str("<p>No tool calls recorded.</p>");
    } else {
        h.push_str(
            "<table><thead><tr><th>#</th><th>Time (UTC)</th><th>Tool</th><th>Arguments</th>\
             <th>Duration</th><th>Screen</th><th>Result</th></tr></thead><tbody>",
        );
        for e in events {
            row(&mut h, e);
        }
        h.push_str("</tbody></table>");
    }
    h.push_str("</body></html>\n");
    h
}

fn row(h: &mut String, e: &TraceEvent) {
    h.push_str(if e.is_error {
        "<tr class=\"err\"><td>"
    } else {
        "<tr><td>"
    });
    let _ = write!(h, "{}", e.seq);
    h.push_str("</td><td>");
    push_escaped(h, &e.ts.format("%Y-%m-%d %H:%M:%S%.3f").to_string());
    h.push_str("</td><td>");
    push_escaped(h, &e.tool);
    if e.is_error {
        h.push_str(" <strong class=\"flag\">ERROR</strong>");
    }
    h.push_str("</td><td><code>");
    push_escaped(h, &clip(&e.arguments.to_string(), MAX_ARGS_CHARS));
    h.push_str("</code></td><td>");
    push_escaped(h, &fmt_duration(e.duration_ms));
    h.push_str("</td><td>");
    push_escaped(h, e.state_before.as_deref().unwrap_or("?"));
    h.push_str(" → ");
    push_escaped(h, e.state_after.as_deref().unwrap_or("?"));
    if !e.top_labels.is_empty() {
        h.push_str("<div class=\"labels\">");
        push_escaped(h, &clip(&e.top_labels.join(" | "), MAX_ARGS_CHARS));
        h.push_str("</div>");
    }
    h.push_str("</td><td><details><summary>show</summary><pre>");
    push_escaped(h, &clip(&e.result_preview, MAX_PREVIEW_CHARS));
    h.push_str("</pre></details></td></tr>");
}

const CSS: &str = "body{font:14px/1.4 system-ui,sans-serif;margin:1.5rem;color:#222}\
h1{font-size:1.2rem}.summary span{display:inline-block;margin-right:1.2rem;font-weight:600}\
.ok{color:#2a7a2a}.bad{color:#b00020}\
table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #ddd;padding:4px 8px;\
text-align:left;vertical-align:top}th{background:#f4f4f4}\
tr.err td{background:#fdecea}.flag{color:#b00020}\
code,pre{font:12px/1.3 ui-monospace,monospace;white-space:pre-wrap;word-break:break-all}\
.labels{color:#666;font-size:12px}";
