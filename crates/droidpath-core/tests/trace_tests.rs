use std::path::PathBuf;
use std::sync::Arc;
use std::time::Instant;

use droidpath_core::mcp::trace::{preview, redact_arguments};
use droidpath_core::{
    DroidPathAdbRunner, DroidPathManager, DroidPathMcpServerCore, TraceEvent, TraceWriter,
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
    // Echo scrubbing directly: result text that mentions the typed text.
    let echoed = droidpath_core::mcp::trace::preview_for_tool_public(
        "android_type_text",
        &args,
        "typed hunter2-secret into field",
    );
    assert!(!echoed.contains("hunter2-secret"));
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
