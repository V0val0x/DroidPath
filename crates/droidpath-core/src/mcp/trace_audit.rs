//! Flat audit-table export for a JSONL tool-call trace (`droidpath-mcp trace export`).
//!
//! One row per tool call: seq, timestamp, tool, duration, error flag and a status
//! word. Arguments, labels and result previews never reach the output.

use std::fmt::Write as _;

use chrono::SecondsFormat;
use serde_json::{json, Value};

use super::trace::TraceEvent;
use super::trace_junit::skip_status;

/// Status of one call: a stop status, `error`, or `ok`. Same logic as the JUnit export.
pub fn audit_status(e: &TraceEvent) -> &'static str {
    match skip_status(e) {
        Some(s) => s,
        None if e.is_error => "error",
        None => "ok",
    }
}

/// Renders the audit table as JSON (`schemas/trace-audit.schema.json`).
pub fn render_audit_json(events: &[TraceEvent], name: &str) -> String {
    let calls: Vec<Value> = events
        .iter()
        .map(|e| {
            json!({
                "seq": e.seq,
                "timestamp": e.ts.to_rfc3339_opts(SecondsFormat::Millis, true),
                "tool": e.tool,
                "duration_ms": e.duration_ms,
                "is_error": e.is_error,
                "status": audit_status(e),
            })
        })
        .collect();
    let doc = json!({ "trace": name, "calls": calls });
    let mut s = serde_json::to_string_pretty(&doc).unwrap_or_else(|_| "{}".to_string());
    s.push('\n');
    s
}

/// Makes a text cell inert for spreadsheets and quotes it for CSV when needed.
pub fn csv_cell(s: &str) -> String {
    let mut cell = String::with_capacity(s.len() + 2);
    if matches!(s.chars().next(), Some('=' | '+' | '-' | '@' | '\t' | '\r')) {
        cell.push('\'');
    }
    cell.push_str(s);
    if cell.contains([',', '"', '\n', '\r']) {
        format!("\"{}\"", cell.replace('"', "\"\""))
    } else {
        cell
    }
}

/// Renders the audit table as CSV with a header row.
pub fn render_audit_csv(events: &[TraceEvent]) -> String {
    let mut out = String::from("seq,timestamp,tool,duration_ms,is_error,status\n");
    for e in events {
        let _ = writeln!(
            out,
            "{},{},{},{},{},{}",
            e.seq,
            csv_cell(&e.ts.to_rfc3339_opts(SecondsFormat::Millis, true)),
            csv_cell(&e.tool),
            e.duration_ms,
            e.is_error,
            audit_status(e)
        );
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::Utc;

    fn ev(seq: u64, tool: &str, is_error: bool, preview: &str) -> TraceEvent {
        TraceEvent {
            seq,
            ts: Utc::now(),
            tool: tool.to_string(),
            arguments: json!({"secret": "ARGS_MUST_NOT_APPEAR"}),
            is_error,
            duration_ms: 7,
            result_preview: preview.to_string(),
            state_before: None,
            state_after: None,
            top_labels: vec!["LABEL_MUST_NOT_APPEAR".into()],
            status: None,
        }
    }

    #[test]
    fn recorded_status_counts_when_the_preview_is_cut() {
        let mut e = ev(1, "t", false, "{\"blocked_action\":\"Pay\",\"scr");
        e.status = Some("requires_confirmation".into());
        assert_eq!(audit_status(&e), "requires_confirmation");
    }

    #[test]
    fn statuses_match_junit_logic() {
        assert_eq!(audit_status(&ev(1, "t", false, "ok")), "ok");
        assert_eq!(audit_status(&ev(1, "t", true, "boom")), "error");
        let rc = "{\"status\":\"requires_confirmation\"}";
        assert_eq!(
            audit_status(&ev(1, "t", false, rc)),
            "requires_confirmation"
        );
        assert_eq!(audit_status(&ev(1, "t", true, rc)), "requires_confirmation");
        assert_eq!(
            audit_status(&ev(1, "t", false, "secure_screen_active")),
            "secure_screen_active"
        );
    }

    #[test]
    fn csv_escapes_and_neutralises_formulas() {
        assert_eq!(csv_cell("plain"), "plain");
        assert_eq!(csv_cell("a,b"), "\"a,b\"");
        assert_eq!(csv_cell("a\"b"), "\"a\"\"b\"");
        assert_eq!(csv_cell("a\nb"), "\"a\nb\"");
        for f in ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"] {
            assert!(
                csv_cell(f).starts_with('\'') || csv_cell(f).starts_with("\"'"),
                "{f}"
            );
        }
        assert_eq!(
            csv_cell("=HYPERLINK(\"x\",\"y\")"),
            "\"'=HYPERLINK(\"\"x\"\",\"\"y\"\")\""
        );
    }

    #[test]
    fn outputs_never_contain_arguments_labels_or_previews() {
        let events = [ev(1, "=cmd", true, "PREVIEW_MUST_NOT_APPEAR")];
        let j = render_audit_json(&events, "t.jsonl");
        let c = render_audit_csv(&events);
        for out in [&j, &c] {
            assert!(!out.contains("MUST_NOT_APPEAR"), "{out}");
        }
        assert!(c.lines().nth(1).unwrap().contains(",'=cmd,"));
        assert!(c.starts_with("seq,timestamp,tool,duration_ms,is_error,status\n"));
    }
}
