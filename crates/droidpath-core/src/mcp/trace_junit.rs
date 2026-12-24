//! JUnit XML export for a JSONL tool-call trace (`droidpath-mcp trace junit`).
//!
//! One `testsuite` per trace, one `testcase` per tool call. Only the tool name,
//! a status word and a fixed short message are written: arguments, labels and
//! result previews never reach the XML.

use std::fmt::Write as _;

use super::trace::TraceEvent;

/// Statuses that mean "stopped on purpose", reported as `skipped`.
const SKIP_STATUSES: [&str; 2] = ["requires_confirmation", "secure_screen_active"];

/// Escapes `& < > " '` and drops characters that are not allowed in XML 1.0.
pub fn escape_xml(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + s.len() / 8);
    for c in s.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&apos;"),
            '\t' | '\n' | '\r' => out.push(c),
            c if (c as u32) < 0x20 => {}
            '\u{FFFE}' | '\u{FFFF}' => {}
            c => out.push(c),
        }
    }
    out
}

pub(crate) fn skip_status(e: &TraceEvent) -> Option<&'static str> {
    if let Some(status) = &e.status {
        return SKIP_STATUSES.iter().copied().find(|s| s == status);
    }
    let preview = e.result_preview.trim();
    // Prefer the JSON `status` field; the preview may be cut, so also accept the
    // compact `"status":"<word>"` form (optional spaces). A bare word only counts
    // when it is the whole preview, so screen text cannot hide a failure.
    let json_status = serde_json::from_str::<serde_json::Value>(preview)
        .ok()
        .and_then(|v| v.get("status").and_then(|s| s.as_str().map(str::to_string)));
    SKIP_STATUSES.iter().copied().find(|s| {
        if let Some(st) = &json_status {
            return st == s;
        }
        preview == *s || has_status_pair(preview, s)
    })
}

fn has_status_pair(preview: &str, word: &str) -> bool {
    let squeezed: String = preview.chars().filter(|c| !c.is_whitespace()).collect();
    squeezed.contains(&format!("\"status\":\"{word}\""))
}

fn secs(ms: u64) -> String {
    format!("{:.3}", ms as f64 / 1000.0)
}

/// Renders the trace as JUnit XML. `name` is typically the trace file name.
pub fn render_junit(events: &[TraceEvent], name: &str) -> String {
    let skipped = events.iter().filter(|e| skip_status(e).is_some()).count();
    let failures = events
        .iter()
        .filter(|e| e.is_error && skip_status(e).is_none())
        .count();
    let total_ms: u64 = events
        .iter()
        .fold(0u64, |a, e| a.saturating_add(e.duration_ms));
    let suite = if name.is_empty() {
        "droidpath-trace"
    } else {
        name
    };

    let mut x = String::with_capacity(256 + events.len() * 200);
    x.push_str("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<testsuites>\n");
    let _ = writeln!(
        x,
        "  <testsuite name=\"{}\" tests=\"{}\" failures=\"{}\" errors=\"0\" skipped=\"{}\" time=\"{}\">",
        escape_xml(suite),
        events.len(),
        failures,
        skipped,
        secs(total_ms)
    );
    for e in events {
        let _ = write!(
            x,
            "    <testcase classname=\"droidpath\" name=\"{} {}\" time=\"{}\"",
            e.seq,
            escape_xml(&e.tool),
            secs(e.duration_ms)
        );
        if let Some(status) = skip_status(e) {
            let _ = writeln!(
                x,
                "><skipped message=\"{}\"/></testcase>",
                escape_xml(status)
            );
        } else if e.is_error {
            let _ = writeln!(
                x,
                "><failure message=\"tool call returned an error\" type=\"error\"/></testcase>"
            );
        } else {
            x.push_str("/>\n");
        }
    }
    x.push_str("  </testsuite>\n</testsuites>\n");
    x
}

#[cfg(test)]
mod tests {
    use super::*;
    use time::OffsetDateTime;

    fn ev(seq: u64, tool: &str, is_error: bool, ms: u64, preview: &str) -> TraceEvent {
        TraceEvent {
            seq,
            ts: OffsetDateTime::now_utc(),
            tool: tool.to_string(),
            arguments: serde_json::json!({"secret": "ARGS_MUST_NOT_APPEAR"}),
            is_error,
            duration_ms: ms,
            result_preview: preview.to_string(),
            state_before: None,
            state_after: None,
            top_labels: vec!["LABEL_MUST_NOT_APPEAR".into()],
            status: None,
        }
    }

    #[test]
    fn escapes_special_and_control_chars() {
        assert_eq!(escape_xml("a&b<c>\"d'e"), "a&amp;b&lt;c&gt;&quot;d&apos;e");
        assert_eq!(escape_xml("x\u{0}\u{8}y"), "xy");
        let xml = render_junit(&[ev(1, "t<\"&>", false, 5, "ok")], "n\"<&>.jsonl");
        assert!(xml.contains("name=\"n&quot;&lt;&amp;&gt;.jsonl\""));
        assert!(xml.contains("name=\"1 t&lt;&quot;&amp;&gt;\""));
    }

    #[test]
    fn failure_skipped_and_pass_are_counted() {
        let events = [
            ev(1, "android_tap", false, 1500, "ok"),
            ev(2, "android_tap", true, 250, "boom"),
            ev(
                3,
                "android_send",
                false,
                10,
                "{\"status\":\"requires_confirmation\"}",
            ),
            ev(4, "android_get_ui_tree", true, 10, "secure_screen_active"),
        ];
        let xml = render_junit(&events, "t.jsonl");
        assert!(
            xml.contains("tests=\"4\" failures=\"1\" errors=\"0\" skipped=\"2\" time=\"1.770\"")
        );
        assert!(xml.contains("time=\"1.500\"/>"));
        assert!(xml.contains("<failure message=\"tool call returned an error\""));
        assert!(xml.contains("<skipped message=\"requires_confirmation\"/>"));
        assert!(xml.contains("<skipped message=\"secure_screen_active\"/>"));
        assert_eq!(xml.matches("<failure").count(), 1);
    }

    #[test]
    fn screen_text_with_status_word_stays_a_failure() {
        let e = ev(1, "t", true, 1, "label: requires_confirmation settings");
        let xml = render_junit(&[e], "x");
        assert!(xml.contains("failures=\"1\"") && xml.contains("skipped=\"0\""));
        let cut = ev(
            2,
            "t",
            false,
            1,
            "{\"a\":1,\"status\": \"secure_screen_active\",\"x\":\"cut",
        );
        assert!(render_junit(&[cut], "x").contains("skipped=\"1\""));
    }

    #[test]
    fn never_leaks_arguments_labels_or_previews() {
        let xml = render_junit(&[ev(1, "t", true, 1, "PREVIEW_MUST_NOT_APPEAR")], "x");
        assert!(!xml.contains("MUST_NOT_APPEAR"));
    }

    #[test]
    fn empty_trace_is_valid_empty_suite() {
        let xml = render_junit(&[], "");
        assert!(xml.contains("name=\"droidpath-trace\" tests=\"0\" failures=\"0\""));
        assert!(!xml.contains("<testcase"));
        assert!(xml.ends_with("</testsuites>\n"));
    }
}
