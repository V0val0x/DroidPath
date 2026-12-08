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
