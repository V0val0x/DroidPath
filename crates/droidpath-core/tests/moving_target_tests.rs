//! Taps on a screen that is still moving, driven through a fake TCP daemon whose
//! tree is a function of time. No device is involved.

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use droidpath_core::mcp::SettleConfig;
use droidpath_core::{DroidPathAdbRunner, DroidPathManager, DroidPathMcpServerCore};
use serde_json::{json, Map, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpListener;

const SERIAL: &str = "mock-serial";
const ROW: i32 = 100;

/// Labels with the top edge of their row.
type Rows = Vec<(&'static str, i32)>;
type Scene = Arc<dyn Fn(Duration) -> Rows + Send + Sync>;

fn frame(seq: u64, rows: &Rows) -> String {
    let nodes: Vec<Value> = rows
        .iter()
        .enumerate()
        .map(|(i, (text, top))| {
            json!({
                "index": i, "text": text, "resource_id": "", "content_desc": "",
                "class": "TextView", "clickable": true, "scrollable": false,
                "bounds": format!("[0,{top}][1000,{}]", top + ROW),
                "center_x": 500, "center_y": top + ROW / 2, "node_id": i + 1,
                "parent_id": null, "window_id": 1, "child_index": i, "depth": 1,
                "package_name": "com.example.list", "editable": false, "focused": false,
                "checked": false, "enabled": true, "visible": true
            })
        })
        .collect();
    let snapshot = json!({
        "type": "snapshot", "seq": seq, "ts_ms": 1000 + seq, "reason": "initial",
        "package": "com.example.list", "window_id": 1, "secure_screen": false,
        "node_count": nodes.len(), "nodes": nodes
    });
    format!("{snapshot}\n")
}

struct Fake {
    core: DroidPathMcpServerCore,
    start: Arc<Mutex<Instant>>,
    /// The label under each touch at the moment it arrived.
    hits: Arc<Mutex<Vec<String>>>,
    reads: Arc<Mutex<usize>>,
}

impl Fake {
    /// Runs `tool` right when the scene starts to move.
    async fn call(&self, tool: &str, pairs: Value) -> (String, bool) {
        let mut args = Map::new();
        args.insert("device_serial".into(), json!(SERIAL));
        args.extend(pairs.as_object().unwrap().clone());
        *self.start.lock().unwrap() = Instant::now();
        let result = self.core.execute_tool(tool, &args).await;
        (result.text, result.is_error)
    }

    fn hits(&self) -> Vec<String> {
        self.hits.lock().unwrap().clone()
    }
}

async fn spawn(scene: Scene) -> Fake {
    let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let start = Arc::new(Mutex::new(Instant::now()));
    let hits = Arc::new(Mutex::new(Vec::new()));
    let reads = Arc::new(Mutex::new(0));
    let (clock, touched, read_count) = (Arc::clone(&start), Arc::clone(&hits), Arc::clone(&reads));
    tokio::spawn(async move {
        let (socket, _) = listener.accept().await.unwrap();
        let (read, mut write) = socket.into_split();
        let hello = "{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\
                     \"sdk_int\":34,\"device_model\":\"Fake\",\"pid\":1,\
                     \"capabilities\":[\"input\"]}\n";
        let _ = write.write_all(hello.as_bytes()).await;
        let mut seq = 1;
        let _ = write
            .write_all(frame(seq, &scene(Duration::ZERO)).as_bytes())
            .await;
        let mut lines = BufReader::new(read).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            let value: Value = serde_json::from_str(&line).unwrap_or_default();
            let rows = scene(clock.lock().unwrap().elapsed());
            let cmd = value["cmd"].as_str().unwrap_or("");
            let reply = match cmd {
                "snapshot" => {
                    seq += 1;
                    *read_count.lock().unwrap() += 1;
                    frame(seq, &rows)
                }
                "tap" | "swipe" => {
                    let y = value["y"].as_i64().or(value["y1"].as_i64()).unwrap() as i32;
                    let hit = rows.iter().find(|(_, top)| (*top..top + ROW).contains(&y));
                    let label = hit.map_or("nothing", |(label, _)| *label);
                    touched.lock().unwrap().push(label.to_string());
                    let id = &value["id"];
                    format!(
                        "{{\"type\":\"input_result\",\"id\":{id},\"cmd\":\"{cmd}\",\
                         \"ok\":true,\"elapsed_ms\":2,\"ts_ms\":1000}}\n"
                    )
                }
                _ => continue,
            };
            let _ = write.write_all(reply.as_bytes()).await;
        }
    });

    let graph = std::env::temp_dir().join(format!("droidpath_mt_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(port, graph, None, adb, None, None);
    manager.ensure_started(Some(SERIAL), false).await;
    let client = &manager.bridge.client;
    assert!(client.wait_for_hello(Duration::from_secs(2)).await);
    let core = DroidPathMcpServerCore::new(Arc::clone(&manager))
        .with_relay_mode()
        .with_settle(SettleConfig {
            first_change: Duration::from_millis(60),
            quiet: Duration::from_millis(20),
            quiet_sparse: Duration::from_millis(20),
            max: Duration::from_millis(400),
        });
    // The screen has been at rest for longer than the guard asks for.
    tokio::time::sleep(Duration::from_millis(400)).await;
    Fake {
        core,
        start,
        hits,
        reads,
    }
}

fn list(shift: i32) -> Rows {
    ["Apps", "Battery", "Storage", "Sound", "Display", "About"]
        .iter()
        .enumerate()
        .map(|(i, label)| (*label, 1000 + i as i32 * ROW - shift))
        .collect()
}

/// The list slides up by three rows within 600 ms and then stays.
fn sliding() -> Scene {
    Arc::new(|t| list((t.as_millis().min(600) / 2) as i32))
}

#[tokio::test]
async fn every_tool_that_finds_its_target_taps_it_after_the_list_stopped() {
    for (tool, args) in [
        ("android_explore_and_click", json!({"target": "Battery"})),
        ("android_tap_element", json!({"text": "Battery"})),
        ("android_long_press", json!({"label": "Battery"})),
    ] {
        let fake = spawn(sliding()).await;
        let (text, is_error) = fake.call(tool, args).await;
        assert!(!is_error, "{tool}: {text}");
        assert_eq!(fake.hits(), ["Battery"], "{tool}: {text}");
        assert!(text.contains("850"), "{tool}: {text}");
    }
}

#[tokio::test]
async fn a_saved_route_waits_for_its_target_too() {
    let fake = spawn(sliding()).await;
    let args = json!({"target": "Battery", "auto_explore": true});
    let (text, is_error) = fake.call("android_navigate_to_node", args).await;
    assert!(!is_error, "{text}");
    assert_eq!(fake.hits(), ["Battery"], "{text}");
}

#[tokio::test]
async fn a_row_pushed_down_by_late_content_is_tapped_in_its_new_place() {
    let fake = spawn(Arc::new(|t| {
        let ms = t.as_millis();
        list(if ms < 150 { (ms / 10) as i32 } else { -ROW })
    }))
    .await;
    let args = json!({"target": "Battery"});
    let (text, _) = fake.call("android_explore_and_click", args).await;
    assert_eq!(fake.hits(), ["Battery"], "{text}");
}

#[tokio::test]
async fn a_target_that_never_stops_is_not_tapped() {
    for (tool, args) in [
        ("android_explore_and_click", json!({"target": "Battery"})),
        ("android_tap_element", json!({"text": "Battery"})),
    ] {
        let fake = spawn(Arc::new(|t| list(t.as_millis() as i32 * 2 % 700))).await;
        let started = Instant::now();
        let (text, is_error) = fake.call(tool, args).await;
        assert!(is_error, "{tool}: {text}");
        assert!(text.contains("still moving"), "{tool}: {text}");
        assert!(fake.hits().is_empty(), "{tool}: {text}");
        assert!(started.elapsed() < Duration::from_secs(8), "{tool}");
    }
}

#[tokio::test]
async fn a_pulsing_target_is_tapped() {
    let fake = spawn(Arc::new(|t| list((t.as_millis() / 7 % 12) as i32))).await;
    let (text, is_error) = fake
        .call("android_tap_element", json!({"text": "Battery"}))
        .await;
    assert!(!is_error, "{text}");
    assert_eq!(fake.hits(), ["Battery"], "{text}");
}

#[tokio::test]
async fn motion_elsewhere_does_not_hold_back_a_resting_target() {
    let fake = spawn(Arc::new(|t| {
        let mut rows = list(0);
        rows[5].1 += t.as_millis() as i32 / 3;
        rows
    }))
    .await;
    let started = Instant::now();
    let (text, is_error) = fake
        .call("android_tap_element", json!({"text": "Battery"}))
        .await;
    assert!(!is_error, "{text}");
    assert_eq!(fake.hits(), ["Battery"]);
    assert!(started.elapsed() < Duration::from_millis(1500));
}

#[tokio::test]
async fn a_screen_at_rest_costs_two_reads() {
    let fake = spawn(Arc::new(|_| list(0))).await;
    let before = *fake.reads.lock().unwrap();
    let (text, is_error) = fake
        .call("android_long_press", json!({"label": "Battery"}))
        .await;
    assert!(!is_error, "{text}");
    // The third read describes the screen after the action.
    assert_eq!(*fake.reads.lock().unwrap(), before + 3);
}

#[tokio::test]
async fn the_confirmation_gate_judges_the_screen_that_is_tapped() {
    // The button is there first, the question it answers appears while it moves.
    for (tool, args) in [
        ("android_explore_and_click", json!({"target": "OK"})),
        ("android_tap_element", json!({"text": "OK"})),
        ("android_long_press", json!({"label": "OK"})),
    ] {
        let fake = spawn(Arc::new(|t| {
            let ms = t.as_millis().min(300) as i32;
            let mut rows = vec![("OK", 1000 - ms), ("Cancel", 1200 - ms)];
            rows.extend([("Notes", 100), ("Version 2", 200)]);
            if ms > 200 {
                rows.push(("Do you want to uninstall this app?", 500));
            }
            rows
        }))
        .await;
        let (text, _) = fake.call(tool, args).await;
        assert!(text.contains("requires_confirmation"), "{tool}: {text}");
        assert!(fake.hits().is_empty(), "{tool}: {text}");
    }
}
