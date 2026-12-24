use std::path::PathBuf;
use std::sync::Arc;
use std::time::Instant;

use droidpath_core::mcp::trace::{preview, redact_arguments};
use droidpath_core::{
    DroidPathAdbRunner, DroidPathManager, DroidPathMcpServerCore, ShadowUINode, TraceEvent,
    TraceWriter, WireMessage, WireSnapshotPayload,
};
use serde_json::{json, Map};

fn tempdir_unique() -> PathBuf {
    std::env::temp_dir().join(format!("droidpath_trace_{}", uuid::Uuid::new_v4()))
}

fn test_manager() -> Arc<DroidPathManager> {
    let tmp = std::env::temp_dir().join(format!("droidpath_trace_g_{}.json", uuid::Uuid::new_v4()));
    // Disabled runner: tests must never reach a real adb or phone.
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    DroidPathManager::new(0, tmp, None, adb, None, None)
}

fn read_events(writer: &TraceWriter) -> Vec<TraceEvent> {
    std::fs::read_to_string(writer.path())
        .unwrap()
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

#[test]
fn test_trace_redacts_typed_text_and_card_numbers() {
    let mut args = Map::new();
    args.insert("text".into(), json!("hunter2"));
    let red = redact_arguments("android_type_text", &args);
    assert_eq!(red["text"], json!("***"));
    assert!(!preview("card 4111 1111 1111 1111 ok").contains("4111 1111"));
}

#[test]
fn test_trace_redacts_nested_strings_and_caps_preview() {
    let mut args = Map::new();
    args.insert(
        "nested".into(),
        json!({"a": ["pay 4111 1111 1111 1111"], "n": 5}),
    );
    let red = redact_arguments("android_tap_element", &args);
    assert!(!red.to_string().contains("4111 1111"));
    assert_eq!(red["nested"]["n"], json!(5));
    assert!(preview(&"x".repeat(5000)).chars().count() <= 2000);
}

#[tokio::test]
async fn test_trace_writes_one_line_per_call() {
    let dir = tempdir_unique();
    let writer = Arc::new(TraceWriter::create(&dir).unwrap());
    let core = DroidPathMcpServerCore::new(test_manager()).with_trace(writer.clone());
    core.execute_tool("android_graph_stats", &Map::new()).await;
    core.execute_tool("android_launch_app", &Map::new()).await;
    let lines = read_events(&writer);
    assert_eq!(lines.len(), 2);
    assert_eq!(lines[0].seq, 1);
    assert_eq!(lines[1].tool, "android_launch_app");
    assert!(lines[1].is_error);
}

#[cfg(unix)]
#[tokio::test]
async fn test_trace_file_is_private() {
    use std::os::unix::fs::PermissionsExt;
    let dir = tempdir_unique();
    let writer = TraceWriter::create(&dir).unwrap();
    let mode = std::fs::metadata(writer.path())
        .unwrap()
        .permissions()
        .mode();
    assert_eq!(mode & 0o777, 0o600);
}

#[tokio::test]
async fn test_trace_never_contains_typed_text_even_if_result_echoes_it() {
    let dir = tempdir_unique();
    let writer = Arc::new(TraceWriter::create(&dir).unwrap());
    let core = DroidPathMcpServerCore::new(test_manager()).with_trace(writer.clone());
    let mut args = Map::new();
    args.insert("text".into(), json!("hunter2-secret"));
    let r = core.execute_tool("android_type_text", &args).await;
    // The tool result may echo the text (e.g. in an error message).
    let _ = r;
    let raw = std::fs::read_to_string(writer.path()).unwrap();
    assert!(!raw.contains("hunter2-secret"), "{raw}");
    assert!(raw.contains("***"));
}

#[tokio::test]
async fn test_trace_seq_unique_and_lines_intact_under_concurrency() {
    let dir = tempdir_unique();
    let writer = Arc::new(TraceWriter::create(&dir).unwrap());
    let core = Arc::new(DroidPathMcpServerCore::new(test_manager()).with_trace(writer.clone()));
    let mut handles = Vec::new();
    for _ in 0..16 {
        let core = core.clone();
        handles.push(tokio::spawn(async move {
            core.execute_tool("android_graph_stats", &Map::new()).await;
        }));
    }
    for h in handles {
        h.await.unwrap();
    }
    let mut seqs: Vec<u64> = read_events(&writer).iter().map(|e| e.seq).collect();
    seqs.sort_unstable();
    assert_eq!(seqs, (1..=16).collect::<Vec<u64>>());
}

#[tokio::test]
async fn test_trace_failure_does_not_break_calls() {
    let dir = tempdir_unique();
    let writer = Arc::new(TraceWriter::create(&dir).unwrap());
    let core = DroidPathMcpServerCore::new(test_manager()).with_trace(writer);
    std::fs::remove_dir_all(&dir).unwrap();
    let r = core.execute_tool("android_graph_stats", &Map::new()).await;
    assert!(!r.is_error);
}

fn median(mut v: Vec<u128>) -> u128 {
    v.sort_unstable();
    v[v.len() / 2]
}

#[tokio::test]
async fn test_trace_does_not_slow_down_calls() {
    let dir = tempdir_unique();
    let writer = Arc::new(TraceWriter::create(&dir).unwrap());
    let plain = DroidPathMcpServerCore::new(test_manager());
    let traced = DroidPathMcpServerCore::new(test_manager()).with_trace(writer);
    let mut a = Vec::new();
    let mut b = Vec::new();
    for _ in 0..20 {
        let t = Instant::now();
        plain.execute_tool("android_graph_stats", &Map::new()).await;
        a.push(t.elapsed().as_micros());
        let t = Instant::now();
        traced
            .execute_tool("android_graph_stats", &Map::new())
            .await;
        b.push(t.elapsed().as_micros());
    }
    let total_extra = b
        .iter()
        .sum::<u128>()
        .saturating_sub(a.iter().sum::<u128>());
    let median_extra = median(b).saturating_sub(median(a));
    assert!(
        median_extra <= 25_000 || total_extra <= 500_000,
        "median extra {median_extra}us, total extra {total_extra}us"
    );
}

fn node(id: i64, text: &str, editable: bool) -> ShadowUINode {
    ShadowUINode {
        index: id as i32,
        text: text.to_string(),
        resource_id: String::new(),
        content_desc: String::new(),
        class_name: if editable { "EditText" } else { "TextView" }.to_string(),
        clickable: false,
        scrollable: false,
        bounds: "[0,0,100,40]".to_string(),
        center_x: 50,
        center_y: 20,
        node_id: id,
        parent_id: None,
        window_id: 1,
        child_index: id as i32,
        depth: 1,
        package_name: "com.example.app".to_string(),
        editable,
        focused: editable,
        checked: false,
        enabled: true,
        visible: true,
    }
}

/// Injects a snapshot into the dom state, as the daemon stream would.
async fn inject_tree(manager: &DroidPathManager, seq: u64, labels: &[(&str, bool)]) {
    let nodes: Vec<ShadowUINode> = labels
        .iter()
        .enumerate()
        .map(|(i, (t, e))| node(i as i64 + 1, t, *e))
        .collect();
    manager
        .bridge
        .dom_state
        .handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq,
            timestamp_ms: 1000,
            reason: "test".to_string(),
            active_package: "com.example.app".to_string(),
            active_window_id: 1,
            node_count: nodes.len(),
            nodes,
            secure_screen_active: None,
        }))
        .await;
}

fn traced_core() -> (
    DroidPathMcpServerCore,
    Arc<TraceWriter>,
    Arc<DroidPathManager>,
) {
    let writer = Arc::new(TraceWriter::create(&tempdir_unique()).unwrap());
    let manager = test_manager();
    let core = DroidPathMcpServerCore::new(manager.clone()).with_trace(writer.clone());
    (core, writer, manager)
}

fn type_args(text: &str) -> Map<String, serde_json::Value> {
    let mut args = Map::new();
    args.insert("text".into(), json!(text));
    args
}

fn assert_absent(ev: &TraceEvent, secret: &str) {
    let escaped = serde_json::to_string(secret).unwrap();
    let escaped = &escaped[1..escaped.len() - 1];
    let whole = serde_json::to_string(ev).unwrap();
    let haystacks = [
        whole.clone(),
        ev.result_preview.clone(),
        ev.top_labels.join("\u{1}"),
        ev.arguments.to_string(),
    ];
    for h in haystacks {
        assert!(!h.contains(secret), "leaked {secret:?} in {h}");
        assert!(!h.contains(escaped), "leaked escaped {escaped:?} in {h}");
    }
    // The raw JSONL line holds the doubly-escaped form.
    let twice = serde_json::to_string(escaped).unwrap();
    assert!(!whole.contains(&twice[1..twice.len() - 1]) || twice.len() <= 2);
}

#[tokio::test]
async fn test_trace_type_text_never_records_screen_echo() {
    for typed in [
        "hello my address is Hauptstrasse",
        "pa\"ss word",
        "C:\\temp",
        "line1\nline2 secret",
    ] {
        let (core, writer, manager) = traced_core();
        inject_tree(&manager, 1, &[("Search", false), (typed, true)]).await;
        core.execute_tool("android_type_text", &type_args(typed))
            .await;
        let events = read_events(&writer);
        assert_eq!(events.len(), 1);
        assert_absent(&events[0], typed);
        let raw = std::fs::read_to_string(writer.path()).unwrap();
        assert!(!raw.contains(typed), "{raw}");
        assert!(
            events[0].top_labels.is_empty(),
            "{:?}",
            events[0].top_labels
        );
    }
}

#[tokio::test]
async fn test_trace_later_calls_scrub_previously_typed_text() {
    let (core, writer, manager) = traced_core();
    inject_tree(&manager, 1, &[("Search", false), ("x", true)]).await;
    core.execute_tool("android_type_text", &type_args("hunter2pass"))
        .await;
    inject_tree(
        &manager,
        2,
        &[
            ("Settings", false),
            ("hunter2pass", true),
            ("Hunter2Pass", false),
        ],
    )
    .await;
    core.execute_tool("android_get_ui_tree", &Map::new()).await;
    // android_keyevent echoes its argument in the error text, and the disabled
    // adb keeps the ui tree tool from succeeding, so this is the closest real
    // path for a result that echoes screen/typed text.
    let mut key = Map::new();
    key.insert("keycode".into(), json!("Hunter2Pass"));
    let r = core.execute_tool("android_keyevent", &key).await;
    assert!(
        r.text.contains("Hunter2Pass"),
        "tool result itself stays intact"
    );
    let events = read_events(&writer);
    let ev = &events[1];
    assert_eq!(ev.tool, "android_get_ui_tree");
    assert_absent(ev, "hunter2pass");
    assert!(ev
        .top_labels
        .iter()
        .all(|l| !l.to_lowercase().contains("hunter2pass")));
    assert!(ev.top_labels.iter().any(|l| l == "Settings"));
    let ev = &events[2];
    assert_eq!(ev.tool, "android_keyevent");
    assert!(
        !ev.result_preview.to_lowercase().contains("hunter2pass"),
        "{ev:?}"
    );
    assert!(
        !ev.arguments
            .to_string()
            .to_lowercase()
            .contains("hunter2pass"),
        "{ev:?}"
    );
}

#[tokio::test]
async fn test_trace_scrubs_percent_s_encoded_form() {
    let (core, writer, manager) = traced_core();
    core.execute_tool("android_type_text", &type_args("my secret phrase"))
        .await;
    inject_tree(&manager, 1, &[("my%ssecret%sphrase", false), ("Ok", false)]).await;
    core.execute_tool("android_get_ui_tree", &Map::new()).await;
    let mut key = Map::new();
    key.insert("keycode".into(), json!("my%ssecret%sphrase"));
    core.execute_tool("android_keyevent", &key).await;
    let events = read_events(&writer);
    let raw = std::fs::read_to_string(writer.path()).unwrap();
    assert!(!raw.contains("my%ssecret%sphrase"), "{raw}");
    assert!(events[1].top_labels.iter().any(|l| l == "Ok"));
}

#[tokio::test]
async fn test_trace_short_typed_strings_are_not_used_for_scrubbing() {
    let (core, writer, manager) = traced_core();
    core.execute_tool("android_type_text", &type_args("a"))
        .await;
    inject_tree(&manager, 1, &[("Search", false)]).await;
    core.execute_tool("android_get_ui_tree", &Map::new()).await;
    let events = read_events(&writer);
    assert!(events[1].top_labels.iter().any(|l| l == "Search"));
}

#[tokio::test]
async fn test_trace_scrubs_typed_text_before_pii_redaction_in_labels() {
    let typed = "door code 4711 Hauptstrasse 5";
    let (core, writer, manager) = traced_core();
    core.execute_tool("android_type_text", &type_args(typed))
        .await;
    inject_tree(&manager, 2, &[("Settings", false), (typed, true)]).await;
    core.execute_tool("android_get_ui_tree", &Map::new()).await;
    let events = read_events(&writer);
    let ev = &events[1];
    let joined = ev.top_labels.join("|");
    for bad in ["4711", "Hauptstrasse", "<OTP>", "door code"] {
        assert!(!joined.contains(bad), "leaked {bad:?}: {joined}");
    }
    assert!(ev.top_labels.iter().any(|l| l == "Settings"));
}

#[tokio::test]
async fn test_trace_scrubs_truncated_copy_of_long_typed_text() {
    let typed = "Hi Anna, my new address is Hauptstrasse 5, Linz, call me after six";
    assert!(typed.chars().count() > 64);
    let prefix: String = typed.chars().take(64).collect();
    let (core, writer, _manager) = traced_core();
    core.execute_tool("android_type_text", &type_args(typed))
        .await;
    // android_keyevent echoes its argument in the error text, standing in for
    // the 64-char needs_selection candidate labels.
    let mut key = Map::new();
    key.insert("keycode".into(), json!(prefix));
    core.execute_tool("android_keyevent", &key).await;
    let events = read_events(&writer);
    let raw = std::fs::read_to_string(writer.path()).unwrap();
    assert!(!raw.contains("Hauptstrasse"), "{raw}");
    assert!(
        !events[1].result_preview.contains("Anna"),
        "{:?}",
        events[1]
    );
}

// ---- HTML report (Task 5) ----

use droidpath_core::mcp::trace_report::{
    escape_html, load_trace, load_trace_with_stats, render_html, render_html_with, ReportMeta,
};

fn sample_event(seq: u64, tool: &str, result: &str) -> TraceEvent {
    TraceEvent {
        seq,
        ts: time::OffsetDateTime::now_utc(),
        tool: tool.to_string(),
        arguments: json!({"target": "Wi-Fi"}),
        is_error: false,
        duration_ms: 120,
        result_preview: result.to_string(),
        state_before: Some("aaaa".into()),
        state_after: Some("bbbb".into()),
        top_labels: vec!["Settings".into()],
        status: None,
    }
}

fn sample_error(seq: u64, tool: &str) -> TraceEvent {
    let mut e = sample_event(seq, tool, "boom");
    e.is_error = true;
    e
}

fn tmp_file(name: &str, content: &[u8]) -> PathBuf {
    let dir = tempdir_unique();
    std::fs::create_dir_all(&dir).unwrap();
    let p = dir.join(name);
    std::fs::write(&p, content).unwrap();
    p
}

#[test]
fn test_trace_report_escapes_html() {
    let ev = sample_event(1, "android_tap_element", "<script>alert(1)</script>");
    let html = render_html(&[ev]);
    assert!(!html.contains("<script>alert(1)</script>"));
    assert!(html.contains("&lt;script&gt;"));
}

#[test]
fn report_summarises_calls_errors_and_time() {
    let html = render_html(&[sample_event(1, "a", "x"), sample_error(2, "b")]);
    assert!(html.contains("2 calls"));
    assert!(html.contains("1 error"));
    assert!(!html.contains("http://") && !html.contains("https://")); // no external resources
}

#[test]
fn report_pluralisation_and_screen_changes() {
    let html = render_html(&[sample_event(1, "a", "x")]);
    assert!(html.contains("1 call<"));
    assert!(html.contains("0 errors"));
    assert!(html.contains("1 screen change<"));
    let mut same = sample_event(1, "a", "x");
    same.state_after = same.state_before.clone();
    let mut none = sample_event(2, "a", "x");
    none.state_after = None;
    let html = render_html(&[same, none]);
    assert!(html.contains("0 screen changes"));
    assert!(html.contains("2 calls"));
    assert!(html.contains("total time 240 ms"));
    assert!(html.contains("aaaa → ?"));
}

#[test]
fn report_empty_trace_is_valid_page() {
    let html = render_html(&[]);
    assert!(html.starts_with("<!DOCTYPE html>"));
    assert!(html.contains("0 calls") && html.contains("0 errors"));
    assert!(html.trim_end().ends_with("</html>"));
}

const HOSTILE: &[&str] = &[
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "\" onmouseover=\"alert(1)",
    "' onmouseover='alert(1)",
    "</details></td><script>x</script>",
];

#[test]
fn report_escapes_every_dynamic_field_against_hostile_payloads() {
    for p in HOSTILE {
        let mut ev = sample_event(1, p, p);
        ev.arguments = json!({ "k": p, *p: 1 });
        ev.top_labels = vec![p.to_string()];
        ev.state_before = Some(p.to_string());
        ev.state_after = Some(p.to_string());
        let meta = ReportMeta {
            title: p.to_string(),
            skipped: 0,
        };
        let html = render_html_with(&[ev], &meta);
        assert!(!html.contains(p), "raw payload leaked: {p}");
        // Arguments are JSON-encoded before escaping, so check that form too.
        let json_form = serde_json::to_string(p).unwrap();
        let inner = &json_form[1..json_form.len() - 1];
        if inner != *p {
            assert!(!html.contains(inner), "json-encoded payload leaked: {p}");
        }
        // Static markup only: no script element and no event-handler attribute opened.
        assert!(!html.contains("<script"));
        assert!(!html.contains("<img"));
        assert!(!html.contains("\" onmouseover=\""));
        assert!(!html.contains("' onmouseover='"));
        assert!(!html.contains("http://") && !html.contains("https://"));
        assert!(!html.contains("<link"));
    }
}

#[test]
fn report_has_no_javascript_or_external_resources() {
    let html = render_html(&[sample_event(1, "a", "x"), sample_error(2, "b")]);
    let lower = html.to_lowercase();
    for bad in [
        "<script",
        "javascript:",
        "<link",
        "<img",
        "<iframe",
        "src=",
        "href=",
        "@import",
        "url(",
    ] {
        assert!(!lower.contains(bad), "unexpected {bad}");
    }
}

#[test]
fn test_escape_html_covers_all_five_characters() {
    assert_eq!(escape_html("&<>\"'"), "&amp;&lt;&gt;&quot;&#39;");
    assert_eq!(escape_html("plain"), "plain");
}

#[test]
fn report_marks_errors_and_skipped_lines_in_header() {
    let meta = ReportMeta {
        title: "t.jsonl".into(),
        skipped: 3,
    };
    let html = render_html_with(&[sample_error(1, "b")], &meta);
    assert!(html.contains("3 lines skipped"));
    assert!(html.contains("class=\"err\""));
    assert!(html.contains("<title>DroidPath trace: t.jsonl</title>"));
    let one = render_html_with(
        &[],
        &ReportMeta {
            title: String::new(),
            skipped: 1,
        },
    );
    assert!(one.contains("1 line skipped"));
    assert!(!render_html(&[]).contains("skipped"));
}

#[test]
fn report_caps_oversized_preview() {
    let html = render_html(&[sample_event(1, "a", &"y".repeat(100_000))]);
    assert!(html.len() < 20_000);
}

#[test]
fn load_trace_skips_and_counts_bad_lines() {
    let good = serde_json::to_string(&sample_event(1, "a", "x")).unwrap();
    let good2 = serde_json::to_string(&sample_event(2, "b", "y")).unwrap();
    let truncated = &good2[..good2.len() / 2];
    let content =
        format!("{good}\n\nnot json\n{{\"seq\":\"wrong shape\"}}\n[1,2]\n{good2}\n{truncated}");
    let p = tmp_file("t.jsonl", content.as_bytes());
    let l = load_trace_with_stats(&p).unwrap();
    assert_eq!(l.events.len(), 2);
    assert_eq!(l.skipped, 5); // blank, non-json, wrong shape, array, truncated
    assert_eq!(load_trace(&p).unwrap().len(), 2);
}

#[test]
fn load_trace_tolerates_empty_invalid_utf8_and_missing_files() {
    let p = tmp_file("e.jsonl", b"");
    let l = load_trace_with_stats(&p).unwrap();
    assert!(l.events.is_empty() && l.skipped == 0);
    let p = tmp_file("g.jsonl", b"\xff\xfe garbage\n\x00\x01\n");
    let l = load_trace_with_stats(&p).unwrap();
    assert!(l.events.is_empty() && l.skipped == 2);
    let html = render_html_with(
        &l.events,
        &ReportMeta {
            title: "g".into(),
            skipped: l.skipped,
        },
    );
    assert!(html.contains("0 calls") && html.contains("2 lines skipped"));
    let err = load_trace(&p.with_file_name("missing.jsonl")).unwrap_err();
    assert!(err.contains("missing.jsonl"));
}

#[test]
fn report_roundtrips_a_written_trace() {
    let dir = tempdir_unique();
    let writer = TraceWriter::create(&dir).unwrap();
    let line = serde_json::to_string(&sample_event(1, "android_graph_stats", "ok")).unwrap();
    std::fs::write(writer.path(), format!("{line}\n")).unwrap();
    let events = load_trace(writer.path()).unwrap();
    assert!(render_html(&events).contains("android_graph_stats"));
}

#[test]
fn report_with_5000_events_renders_quickly() {
    let events: Vec<TraceEvent> = (0..5000)
        .map(|i| {
            let mut e = sample_event(i, "android_tap_element", &"<p>".repeat(1500));
            if i % 7 == 0 {
                e.is_error = true;
            }
            e
        })
        .collect();
    let start = Instant::now();
    let html = render_html(&events);
    assert!(
        start.elapsed().as_secs_f64() < 5.0,
        "too slow: {:?}",
        start.elapsed()
    );
    assert!(html.contains("5000 calls"));
    assert!(html.contains("715 errors"));
}

fn url_args(url: &str, confirmed: bool) -> Map<String, serde_json::Value> {
    let mut args = Map::new();
    args.insert("url".into(), json!(url));
    if confirmed {
        args.insert("confirmed".into(), json!(true));
    }
    args
}

#[tokio::test]
async fn test_trace_open_url_never_records_credentials_query_or_fragment() {
    let (core, writer, _manager) = traced_core();
    // Gated checkout URL: the requires_confirmation result echoes the URL.
    core.execute_tool(
        "android_open_url",
        &url_args("https://user:pw@example.com/checkout?token=abc#frag", false),
    )
    .await;
    // Confirmed: passes the gate and fails at the disabled adb runner.
    core.execute_tool(
        "android_open_url",
        &url_args("https://user:pw@example.com/checkout?token=abc#frag", true),
    )
    .await;
    // Not gated.
    core.execute_tool(
        "android_open_url",
        &url_args("https://user:pw@example.com/p?token=abc#frag", false),
    )
    .await;
    let raw = std::fs::read_to_string(writer.path()).unwrap();
    for secret in ["pw", "abc", "frag", "user:"] {
        assert!(!raw.contains(secret), "{secret:?} leaked in trace: {raw}");
    }
    let events = read_events(&writer);
    assert_eq!(events.len(), 3);
    for ev in &events {
        let url = ev.arguments["url"].as_str().unwrap();
        assert!(url.starts_with("https://example.com/"), "{url}");
        assert!(url.contains("?***"), "{url}");
    }
    let html = droidpath_core::mcp::trace_report::render_html(&events);
    for secret in ["pw", "abc", "frag", "user:"] {
        assert!(
            !html.contains(&format!(":{secret}@")) && !html.contains(&format!("={secret}")),
            "{secret:?} leaked in report"
        );
    }
    assert!(!html.contains("token=abc") && !html.contains("#frag") && !html.contains("user:pw"));
}

#[test]
fn test_redact_url_keeps_scheme_host_and_path_only() {
    use droidpath_core::mcp::trace::{redact_open_url_text, redact_url};
    assert_eq!(
        redact_url("https://user:pw@example.com/p?token=abc#frag"),
        "https://example.com/p?***#***"
    );
    assert_eq!(
        redact_url("https://example.com/docs"),
        "https://example.com/docs"
    );
    assert_eq!(redact_url("https://a@b@example.com"), "https://example.com");
    assert_eq!(
        redact_url("mailto:me@example.com?subject=x"),
        "mailto:***?***"
    );
    assert_eq!(redact_url("tel:+4912345"), "tel:***");
    assert_eq!(redact_url("geo:48.3,14.3?q=home"), "geo:48.3,14.3?***");
    // Echoed in an `am start` line, JSON-escaped and as a literal.
    let text = r#"{"url":"https://user:pw@example.com/p?token=abc#frag","am_output":"Starting: Intent { dat=https://user:pw@example.com/p?token=abc }"}"#;
    let out = redact_open_url_text(text, Some("https://user:pw@example.com/p?token=abc#frag"));
    for secret in ["pw", "abc", "frag"] {
        assert!(!out.contains(secret), "{secret}: {out}");
    }
    assert!(out.contains("https://example.com/p?***"));
}

#[tokio::test]
async fn test_trace_blocked_type_text_keeps_stop_status_and_junit_skips_it() {
    let (core, writer, manager) = traced_core();
    let core = core.with_relay_mode();
    let mut send = node(2, "Send", false);
    send.clickable = true;
    let nodes = vec![node(1, "Message", true), send];
    manager
        .bridge
        .dom_state
        .handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq: 1,
            timestamp_ms: 1000,
            reason: "test".to_string(),
            active_package: "com.example.app".to_string(),
            active_window_id: 1,
            node_count: nodes.len(),
            nodes,
            secure_screen_active: None,
        }))
        .await;
    let mut args = type_args("zq9typedsecret");
    args.insert("press_enter".into(), json!(true));
    let result = core.execute_tool("android_type_text", &args).await;
    assert!(
        result.text.contains("requires_confirmation"),
        "{}",
        result.text
    );
    let events = read_events(&writer);
    assert_eq!(events.len(), 1);
    assert_absent(&events[0], "zq9typedsecret");
    let xml = droidpath_core::mcp::trace_junit::render_junit(&events, "t.jsonl");
    assert!(xml.contains("skipped=\"1\""), "{xml}");
    assert!(xml.contains("<skipped"), "{xml}");
}

/// Minimal JSON Schema check for the subset used by `schemas/trace-audit.schema.json`
/// (type, required, properties, additionalProperties, items, enum, minimum); no validator crate is in the tree.
fn check_schema(schema: &serde_json::Value, v: &serde_json::Value, path: &str) {
    use serde_json::Value;
    if let Some(t) = schema.get("type").and_then(Value::as_str) {
        let ok = match t {
            "object" => v.is_object(),
            "array" => v.is_array(),
            "string" => v.is_string(),
            "boolean" => v.is_boolean(),
            "integer" => v.is_u64() || v.is_i64(),
            other => panic!("unsupported type {other}"),
        };
        assert!(ok, "{path}: expected {t}, got {v}");
    }
    if let Some(e) = schema.get("enum").and_then(Value::as_array) {
        assert!(e.contains(v), "{path}: {v} not in enum");
    }
    if let (Some(min), Some(n)) = (schema.get("minimum").and_then(Value::as_i64), v.as_i64()) {
        assert!(n >= min, "{path}: below minimum");
    }
    if let Some(obj) = v.as_object() {
        let props = schema.get("properties").and_then(Value::as_object);
        for r in schema
            .get("required")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
        {
            let k = r.as_str().unwrap();
            assert!(obj.contains_key(k), "{path}: missing required {k}");
        }
        for (k, val) in obj {
            match props.and_then(|p| p.get(k)) {
                Some(s) => check_schema(s, val, &format!("{path}.{k}")),
                None => assert!(
                    schema.get("additionalProperties") != Some(&Value::Bool(false)),
                    "{path}: unexpected key {k}"
                ),
            }
        }
    }
    if let (Some(items), Some(arr)) = (schema.get("items"), v.as_array()) {
        for (i, x) in arr.iter().enumerate() {
            check_schema(items, x, &format!("{path}[{i}]"));
        }
    }
}

#[test]
fn test_trace_audit_json_validates_against_schema() {
    use droidpath_core::mcp::trace::TraceEvent;
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let schema: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(root.join("schemas/trace-audit.schema.json")).unwrap(),
    )
    .unwrap();
    let mk = |seq, is_error, preview: &str| TraceEvent {
        seq,
        ts: time::OffsetDateTime::now_utc(),
        tool: "android_tap".into(),
        arguments: serde_json::json!({"x": 1}),
        is_error,
        duration_ms: 12,
        result_preview: preview.into(),
        state_before: None,
        state_after: None,
        top_labels: vec![],
        status: None,
    };
    let events = [
        mk(1, false, "ok"),
        mk(2, true, "boom"),
        mk(3, false, "{\"status\":\"requires_confirmation\"}"),
        mk(4, false, "secure_screen_active"),
    ];
    let out = droidpath_core::mcp::trace_audit::render_audit_json(&events, "t.jsonl");
    let v: serde_json::Value = serde_json::from_str(&out).unwrap();
    check_schema(&schema, &v, "$");
    let statuses: Vec<_> = v["calls"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c["status"].as_str().unwrap())
        .collect();
    assert_eq!(
        statuses,
        [
            "ok",
            "error",
            "requires_confirmation",
            "secure_screen_active"
        ]
    );
    // The checker must reject a broken document.
    let call = |k: &str, val: serde_json::Value| {
        let mut c = v["calls"][0].clone();
        if k == "extra" {
            c["extra"] = val;
        } else {
            c[k] = val;
        }
        serde_json::json!({"trace":"t","calls":[c]})
    };
    let bad_docs = [
        serde_json::json!({"trace":"t","calls":[{"seq":1}]}), // required
        call("extra", serde_json::json!(1)),                  // additionalProperties
        call("status", serde_json::json!("bogus")),           // enum
        call("seq", serde_json::json!(-1)),                   // minimum
        call("duration_ms", serde_json::json!("12")),         // type
        call("is_error", serde_json::json!("no")),            // type
    ];
    for bad in &bad_docs {
        assert!(
            std::panic::catch_unwind(|| check_schema(&schema, bad, "$")).is_err(),
            "validator accepted {bad}"
        );
    }
}

#[test]
fn test_trace_result_status_is_a_plain_word_only() {
    use droidpath_core::mcp::trace::result_status;
    let long = format!(
        r#"{{"candidates":"{}","status":"needs_selection"}}"#,
        "x".repeat(5000)
    );
    assert_eq!(result_status(&long).as_deref(), Some("needs_selection"));
    assert_eq!(
        result_status("secure_screen_active\nUnlock the phone").as_deref(),
        Some("secure_screen_active")
    );
    assert_eq!(result_status(r#"{"status":"Dear Ada, hello"}"#), None);
    assert_eq!(result_status("Tapped at (1, 2)."), None);
}
