//! End-to-end integration tests for the four DroidPath speed/token optimizations:
//! 1. Screen diff mode (`screen_diff` / `format="diff"`)
//! 2. Minimal toolset profile (`ToolsetProfile::Minimal`)
//! 3. Batch action execution (`android_batch_actions`) with mandatory safety hard-stops
//! 4. Adaptive quiescence settle + safe decorative node pruning

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use droidpath_core::mcp::SettleConfig;
use droidpath_core::{
    DroidPathAdbRunner, DroidPathHttpServer, DroidPathManager, DroidPathMcpServerCore,
    ToolSchemaExporter, ToolSchemaFormat, ToolsetProfile, TraceWriter,
};
use serde_json::{json, Map, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpListener;

const SERIAL: &str = "boost-mock-serial";

#[derive(Clone)]
struct MockScreen {
    package: String,
    secure: bool,
    nodes: Vec<Value>,
}

struct FakeDaemon {
    core: DroidPathMcpServerCore,
    screen: Arc<Mutex<MockScreen>>,
    commands: Arc<Mutex<Vec<Value>>>,
}

impl FakeDaemon {
    async fn call(&self, tool: &str, args: Value) -> (String, bool) {
        let mut map = Map::new();
        map.insert("device_serial".into(), json!(SERIAL));
        if let Some(obj) = args.as_object() {
            map.extend(obj.clone());
        }
        let res = self.core.execute_tool(tool, &map).await;
        (res.text, res.is_error)
    }

    fn set_screen(&self, screen: MockScreen) {
        *self.screen.lock().unwrap() = screen;
    }

    fn commands(&self) -> Vec<Value> {
        self.commands.lock().unwrap().clone()
    }
}

fn ui_node(
    id: i64,
    class: &str,
    text: &str,
    resource_id: &str,
    clickable: bool,
    checked: bool,
    top: i32,
) -> Value {
    json!({
        "index": id,
        "text": text,
        "resource_id": resource_id,
        "content_desc": "",
        "class": class,
        "clickable": clickable,
        "scrollable": false,
        "bounds": format!("[0,{top}][1000,{}]", top + 100),
        "center_x": 500,
        "center_y": top + 50,
        "node_id": id,
        "parent_id": null,
        "window_id": 1,
        "child_index": id,
        "depth": 1,
        "package_name": "com.example.app",
        "editable": class.contains("EditText"),
        "focused": false,
        "checked": checked,
        "enabled": true,
        "visible": true
    })
}

fn snapshot_line(seq: u64, s: &MockScreen) -> String {
    let snap = json!({
        "type": "snapshot",
        "seq": seq,
        "ts_ms": 1000 + seq,
        "reason": "test",
        "package": s.package,
        "window_id": 1,
        "secure_screen": s.secure,
        "node_count": s.nodes.len(),
        "nodes": s.nodes
    });
    format!("{snap}\n")
}

async fn spawn_fake(
    initial: MockScreen,
    settle: SettleConfig,
    trace: Option<Arc<TraceWriter>>,
) -> FakeDaemon {
    let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let screen = Arc::new(Mutex::new(initial));
    let commands = Arc::new(Mutex::new(Vec::new()));
    let (screen_bg, cmds_bg) = (Arc::clone(&screen), Arc::clone(&commands));

    tokio::spawn(async move {
        let (socket, _) = listener.accept().await.unwrap();
        let (read, mut write) = socket.into_split();
        let hello = "{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\
                     \"sdk_int\":34,\"device_model\":\"BoostFake\",\"pid\":1,\
                     \"capabilities\":[\"input\",\"set_text\",\"keyevent\"]}\n";
        let _ = write.write_all(hello.as_bytes()).await;
        let mut seq = 1u64;
        let first = snapshot_line(seq, &screen_bg.lock().unwrap().clone());
        let _ = write.write_all(first.as_bytes()).await;

        let mut lines = BufReader::new(read).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            let value: Value = serde_json::from_str(&line).unwrap_or_default();
            let cmd = value["cmd"].as_str().unwrap_or("");
            if cmd != "snapshot" && cmd != "ping" {
                cmds_bg.lock().unwrap().push(value.clone());
            }
            let reply = match cmd {
                "snapshot" => {
                    seq += 1;
                    snapshot_line(seq, &screen_bg.lock().unwrap().clone())
                }
                "tap" | "swipe" | "type_text" | "keyevent" => {
                    let id = &value["id"];
                    format!(
                        "{{\"type\":\"input_result\",\"id\":{id},\"cmd\":\"{cmd}\",\
                         \"ok\":true,\"elapsed_ms\":1,\"ts_ms\":1000}}\n"
                    )
                }
                _ => continue,
            };
            let _ = write.write_all(reply.as_bytes()).await;
        }
    });

    let graph = std::env::temp_dir().join(format!("droidpath_boost_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(port, graph, None, adb, None, None);
    manager.ensure_started(Some(SERIAL), false).await;
    assert!(
        manager
            .bridge
            .client
            .wait_for_hello(Duration::from_secs(2))
            .await
    );
    let mut core = DroidPathMcpServerCore::new(Arc::clone(&manager))
        .with_relay_mode()
        .with_settle(settle);
    if let Some(writer) = trace {
        core = core.with_trace(writer);
    }
    tokio::time::sleep(Duration::from_millis(60)).await;
    FakeDaemon {
        core,
        screen,
        commands,
    }
}

fn quick_settle() -> SettleConfig {
    SettleConfig {
        first_change: Duration::from_millis(40),
        quiet: Duration::from_millis(20),
        quiet_sparse: Duration::from_millis(20),
        max: Duration::from_millis(300),
    }
}

#[tokio::test]
async fn screen_diff_returns_full_first_then_delta_and_falls_back_on_app_change() {
    let initial = MockScreen {
        package: "com.android.settings".into(),
        secure: false,
        nodes: vec![
            ui_node(1, "TextView", "Display", "", false, false, 100),
            ui_node(2, "TextView", "Wi-Fi", "", true, false, 300),
            ui_node(3, "Switch", "", "android:id/wifi_switch", true, false, 300),
            ui_node(4, "TextView", "Bluetooth", "", true, false, 500),
            ui_node(5, "TextView", "Battery", "", true, false, 700),
        ],
    };
    let fake = spawn_fake(initial.clone(), quick_settle(), None).await;

    // 1) First diff read has no baseline -> falls back cleanly to full screen.
    let (first, is_err) = fake
        .call("android_get_ui_tree", json!({"format": "diff"}))
        .await;
    assert!(!is_err, "{first}");
    assert!(first.starts_with("app: com.android.settings\n"), "{first}");
    assert!(!first.contains("(diff)"), "{first}");
    assert!(first.contains("Switch #wifi_switch [tap,off]"), "{first}");

    // 2) Second diff read with no change -> compact "(no changes)".
    let (same, is_err) = fake
        .call("android_get_ui_tree", json!({"format": "diff"}))
        .await;
    assert!(!is_err, "{same}");
    assert_eq!(same, "app: com.android.settings (diff)\n(no changes)");

    // 3) Toggle switch on + add a new hint -> compact delta (~ and + only).
    let mut updated = initial.clone();
    updated.nodes[2] = ui_node(3, "Switch", "", "android:id/wifi_switch", true, true, 300);
    updated
        .nodes
        .push(ui_node(6, "TextView", "Connected", "", false, false, 900));
    fake.set_screen(updated);

    let (delta, is_err) = fake
        .call("android_get_ui_tree", json!({"format": "diff"}))
        .await;
    assert!(!is_err, "{delta}");
    assert!(
        delta.starts_with("app: com.android.settings (diff)\n"),
        "{delta}"
    );
    assert!(
        delta.contains("~ 500,350 Switch #wifi_switch [tap,on]"),
        "{delta}"
    );
    assert!(
        delta.contains("+ 500,950 TextView \"Connected\""),
        "{delta}"
    );
    assert!(
        !delta.contains("Bluetooth"),
        "unchanged lines must be omitted: {delta}"
    );
    assert!(
        delta.len() < first.len(),
        "diff must be smaller than full screen"
    );

    // 4) Package change -> falls back cleanly to full screen.
    fake.set_screen(MockScreen {
        package: "com.android.chrome".into(),
        secure: false,
        nodes: vec![ui_node(
            1,
            "EditText",
            "Search or type URL",
            "url_bar",
            true,
            false,
            100,
        )],
    });
    let (switched, is_err) = fake
        .call("android_get_ui_tree", json!({"format": "diff"}))
        .await;
    assert!(!is_err, "{switched}");
    assert!(
        switched.starts_with("app: com.android.chrome\n"),
        "{switched}"
    );
    assert!(!switched.contains("(diff)"), "{switched}");
}

#[tokio::test]
async fn minimal_toolset_exposes_seven_core_tools_and_cuts_schema_size() {
    let full = DroidPathMcpServerCore::tool_definitions_for(ToolsetProfile::Full);
    let minimal = DroidPathMcpServerCore::tool_definitions_for(ToolsetProfile::Minimal);
    assert_eq!(full.len(), 18);
    assert_eq!(minimal.len(), 7);

    let minimal_names: Vec<&str> = minimal.iter().map(|t| t.name).collect();
    for required in [
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_get_ui_tree",
        "android_tap_element",
        "android_type_text",
        "android_swipe",
        "android_keyevent",
    ] {
        assert!(minimal_names.contains(&required), "missing {required}");
    }

    let full_json = serde_json::to_string(&ToolSchemaExporter::export_with_profile(
        ToolSchemaFormat::OpenAi,
        ToolsetProfile::Full,
    ))
    .unwrap();
    let minimal_json = serde_json::to_string(&ToolSchemaExporter::export_with_profile(
        ToolSchemaFormat::OpenAi,
        ToolsetProfile::Minimal,
    ))
    .unwrap();
    assert!(
        minimal_json.len() * 4 < full_json.len(),
        "minimal toolset should cut schema payload by >75% (minimal={} vs full={})",
        minimal_json.len(),
        full_json.len()
    );

    // Verify tools/list RPC honors with_toolset(Minimal).
    let graph = std::env::temp_dir().join(format!("droidpath_ts_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(0, graph, None, adb, None, None);
    let core = DroidPathMcpServerCore::new(manager).with_toolset(ToolsetProfile::Minimal);
    let req = json!({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}});
    let raw = core
        .handle_raw_request_data(req.to_string().as_bytes())
        .await
        .unwrap();
    let resp: Value = serde_json::from_slice(&raw).unwrap();
    assert_eq!(resp["result"]["tools"].as_array().unwrap().len(), 7);
}

#[tokio::test]
async fn batch_actions_executes_sequence_and_redacts_typed_text_in_trace() {
    let trace_dir = std::env::temp_dir().join(format!("dp_batch_trace_{}", uuid::Uuid::new_v4()));
    let writer = Arc::new(TraceWriter::create(&trace_dir).unwrap());
    let initial = MockScreen {
        package: "com.example.form".into(),
        secure: false,
        nodes: vec![
            ui_node(
                1,
                "EditText",
                "Username",
                "com.example:id/user",
                true,
                false,
                200,
            ),
            ui_node(2, "Button", "Next", "com.example:id/next", true, false, 400),
        ],
    };
    let fake = spawn_fake(initial, quick_settle(), Some(Arc::clone(&writer))).await;

    let (text, is_err) = fake
        .call(
            "android_batch_actions",
            json!({
                "steps": [
                    { "action": "tap", "x": 500, "y": 250 },
                    { "action": "type_text", "text": "SuperSecretPass99" },
                    { "action": "swipe", "x1": 500, "y1": 800, "x2": 500, "y2": 300, "duration_ms": 120 },
                    { "action": "keyevent", "keycode": "BACK" }
                ],
                "include_screen": true
            }),
        )
        .await;
    assert!(!is_err, "{text}");
    let v: Value = serde_json::from_str(&text).unwrap();
    assert_eq!(v["status"], "completed");
    assert_eq!(v["executed_count"], 4);
    assert!(v["screen"]
        .as_str()
        .unwrap()
        .contains("app: com.example.form"));

    // Trace must NEVER contain the typed secret.
    let trace_raw = std::fs::read_to_string(writer.path()).unwrap();
    assert!(
        !trace_raw.contains("SuperSecretPass99"),
        "typed text leaked into trace: {trace_raw}"
    );
    assert!(
        trace_raw.contains("\"***\""),
        "expected masked text in trace"
    );
}

#[tokio::test]
async fn batch_actions_hard_stops_on_requires_confirmation_and_ignores_batch_confirmed() {
    let initial = MockScreen {
        package: "com.example.shop".into(),
        secure: false,
        nodes: vec![
            ui_node(
                1,
                "Button",
                "Notes",
                "com.example:id/notes",
                true,
                false,
                200,
            ),
            ui_node(
                2,
                "Button",
                "Pay $42.00",
                "com.example:id/pay",
                true,
                false,
                400,
            ),
            ui_node(3, "Button", "Done", "com.example:id/done", true, false, 600),
        ],
    };
    let fake = spawn_fake(initial, quick_settle(), None).await;

    let (text, is_err) = fake
        .call(
            "android_batch_actions",
            json!({
                // Top-level confirmed must be ignored; stop_on_error=false must NOT bypass safety gate.
                "confirmed": true,
                "stop_on_error": false,
                "steps": [
                    { "action": "tap", "x": 500, "y": 250 },
                    { "action": "tap", "text": "Pay $42.00" },
                    { "action": "tap", "x": 500, "y": 650 }
                ]
            }),
        )
        .await;
    assert!(!is_err, "{text}");
    let v: Value = serde_json::from_str(&text).unwrap();
    assert_eq!(v["status"], "requires_confirmation", "{text}");
    assert_eq!(v["is_hazardous"], true);
    assert_eq!(v["blocked_step_index"], 1);
    assert_eq!(v["executed_count"], 1);
    assert_eq!(v["remaining_steps"], 2);

    // Only step 0 tap (y=250) should have been dispatched; Pay and Done must NEVER fire.
    let cmds = fake.commands();
    let tap_ys: Vec<i64> = cmds
        .iter()
        .filter(|c| c["cmd"] == "tap")
        .filter_map(|c| c["y"].as_i64())
        .collect();
    assert_eq!(tap_ys, vec![250], "unexpected taps sent: {cmds:?}");
}

#[tokio::test]
async fn batch_actions_hard_stops_on_secure_screen_and_rejects_invalid_steps() {
    let initial = MockScreen {
        package: "com.example.bank".into(),
        secure: true,
        nodes: vec![],
    };
    let fake = spawn_fake(initial, quick_settle(), None).await;

    // Empty steps rejected upfront
    let (_, is_err) = fake
        .call("android_batch_actions", json!({"steps": []}))
        .await;
    assert!(is_err);

    // Unknown action rejected upfront without sending input
    let (_, is_err) = fake
        .call(
            "android_batch_actions",
            json!({"steps": [{"action": "tap", "x": 10, "y": 10}, {"action": "drop_db"}]}),
        )
        .await;
    assert!(is_err);
    assert!(fake.commands().is_empty());

    // FLAG_SECURE hard-stop at step 0
    let (text, is_err) = fake
        .call(
            "android_batch_actions",
            json!({"steps": [{"action": "tap", "x": 500, "y": 500}, {"action": "keyevent", "keycode": "HOME"}]}),
        )
        .await;
    assert!(!is_err, "{text}");
    let v: Value = serde_json::from_str(&text).unwrap();
    assert_eq!(v["status"], "secure_screen_active", "{text}");
    assert_eq!(v["code"], "SECURE_SCREEN_ACTIVE");
    assert_eq!(v["blocked_step_index"], 0);
    assert!(
        fake.commands().is_empty(),
        "no input may be sent on FLAG_SECURE"
    );
}

#[tokio::test]
async fn ui_tree_prunes_decorative_containers_and_adaptive_settle_is_fast_on_quiet_screen() {
    let initial = MockScreen {
        package: "com.example.app".into(),
        secure: false,
        nodes: vec![
            // Purely decorative empty containers -> should be pruned in JSON output
            ui_node(1, "FrameLayout", "", "", false, false, 0),
            ui_node(2, "LinearLayout", "", "", false, false, 100),
            ui_node(3, "View", "", "", false, false, 200),
            // Meaningful / interactive nodes -> must be preserved
            ui_node(4, "TextView", "Hello", "", false, false, 300),
            ui_node(5, "FrameLayout", "", "", true, false, 400),
            ui_node(6, "EditText", "", "", false, false, 500),
        ],
    };
    // Use default production SettleConfig (quiet = 400ms) to verify prior_quiet exits fast!
    let fake = spawn_fake(initial, SettleConfig::default(), None).await;
    tokio::time::sleep(Duration::from_millis(450)).await;

    // 1) JSON tree prunes the 3 decorative containers, keeping the 3 meaningful nodes.
    let (json_tree, is_err) = fake.call("android_get_ui_tree", json!({})).await;
    assert!(!is_err, "{json_tree}");
    let arr: Vec<Value> = serde_json::from_str(&json_tree).unwrap();
    assert_eq!(
        arr.len(),
        3,
        "expected 3 non-decorative nodes, got: {json_tree}"
    );

    // 2) Compact read on an already-quiet screen exits well under the 400ms quiet period!
    let started = Instant::now();
    let (compact, is_err) = fake
        .call("android_get_ui_tree", json!({"format": "compact"}))
        .await;
    let elapsed = started.elapsed();
    assert!(!is_err, "{compact}");
    assert!(compact.contains("TextView \"Hello\""), "{compact}");
    assert!(
        elapsed < Duration::from_millis(250),
        "already-quiet compact read took {elapsed:?} (should exit early without sleeping 400ms)"
    );
}

#[tokio::test]
async fn batch_actions_with_include_screen_waits_for_post_batch_transition_even_when_idle() {
    let initial = MockScreen {
        package: "com.example.app".into(),
        secure: false,
        nodes: vec![
            ui_node(1, "TextView", "Before", "", false, false, 100),
            ui_node(2, "Button", "Open", "", true, false, 300),
            ui_node(3, "TextView", "Item A", "", false, false, 500),
            ui_node(4, "TextView", "Item B", "", false, false, 700),
        ],
    };
    let settle = SettleConfig {
        first_change: Duration::from_millis(400),
        quiet: Duration::from_millis(120),
        quiet_sparse: Duration::from_millis(150),
        max: Duration::from_millis(1500),
    };
    let fake = spawn_fake(initial, settle, None).await;
    // Let the screen sit idle longer than `quiet` before the batch runs.
    tokio::time::sleep(Duration::from_millis(200)).await;

    // Simulate a delayed Android transition arriving 90ms after the batch starts.
    let screen_bg = Arc::clone(&fake.screen);
    tokio::spawn(async move {
        tokio::time::sleep(Duration::from_millis(90)).await;
        *screen_bg.lock().unwrap() = MockScreen {
            package: "com.example.app".into(),
            secure: false,
            nodes: vec![
                ui_node(10, "TextView", "AfterTransition", "", false, false, 100),
                ui_node(11, "Button", "Confirm", "", true, false, 300),
                ui_node(12, "TextView", "Detail 1", "", false, false, 500),
                ui_node(13, "TextView", "Detail 2", "", false, false, 700),
            ],
        };
    });

    let (text, is_err) = fake
        .call(
            "android_batch_actions",
            json!({
                "steps": [{ "action": "tap", "x": 500, "y": 350 }],
                "include_screen": true
            }),
        )
        .await;
    assert!(!is_err, "{text}");
    let v: Value = serde_json::from_str(&text).unwrap();
    let screen = v["screen"].as_str().expect("expected screen in response");
    assert!(
        screen.contains("AfterTransition"),
        "batch include_screen returned stale pre-action screen instead of waiting for transition: {screen}"
    );
}

#[tokio::test]
async fn batch_actions_short_cvv_type_text_never_leaks_into_trace_result_preview() {
    let trace_dir = std::env::temp_dir().join(format!("dp_batch_cvv_{}", uuid::Uuid::new_v4()));
    let writer = Arc::new(TraceWriter::create(&trace_dir).unwrap());
    let initial = MockScreen {
        package: "com.example.pay".into(),
        secure: false,
        nodes: vec![
            // Simulates the screen echoing back a 3-digit CVV (< MIN_TYPED_CHARS).
            ui_node(1, "EditText", "911", "com.example:id/cvv", true, false, 200),
            ui_node(2, "Button", "Save", "com.example:id/save", true, false, 400),
        ],
    };
    let fake = spawn_fake(initial, quick_settle(), Some(Arc::clone(&writer))).await;

    let (text, is_err) = fake
        .call(
            "android_batch_actions",
            json!({
                "steps": [
                    { "action": "tap", "x": 500, "y": 250 },
                    { "action": "type_text", "text": "911" }
                ],
                "include_screen": true
            }),
        )
        .await;
    assert!(!is_err, "{text}");
    let trace_raw = std::fs::read_to_string(writer.path()).unwrap();
    assert!(
        !trace_raw.contains("911"),
        "short typed secret leaked into trace JSONL: {trace_raw}"
    );
    assert!(
        trace_raw.contains("ok: batch executed (2 steps)"),
        "expected safe batch summary in trace preview: {trace_raw}"
    );
}

#[tokio::test]
async fn http_schemas_endpoints_honor_minimal_toolset_profile() {
    let graph =
        std::env::temp_dir().join(format!("droidpath_http_min_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(0, graph, None, adb, None, None);
    let core = Arc::new(DroidPathMcpServerCore::new(manager).with_toolset(ToolsetProfile::Minimal));
    let http = DroidPathHttpServer::new(core);
    let port = http.start(0, None).await.expect("start http server");

    for (path, expected_count) in [("/schemas", 7usize), ("/schemas/openai.json", 7usize)] {
        let mut stream = tokio::net::TcpStream::connect(("127.0.0.1", port))
            .await
            .unwrap();
        let req = format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n");
        stream.write_all(req.as_bytes()).await.unwrap();
        let mut buf = String::new();
        tokio::io::AsyncReadExt::read_to_string(&mut stream, &mut buf)
            .await
            .unwrap();
        assert!(buf.starts_with("HTTP/1.1 200 OK"), "{path}: {buf}");
        let body: Value = serde_json::from_str(buf.split("\r\n\r\n").nth(1).unwrap()).unwrap();
        if path == "/schemas" {
            assert_eq!(body["toolset"], "minimal");
            assert_eq!(body["tool_count"].as_u64(), Some(expected_count as u64));
        } else {
            assert_eq!(body.as_array().unwrap().len(), expected_count);
        }
    }

    http.stop().await;
}

#[tokio::test]
async fn screen_diff_works_across_get_ui_tree_and_action_screen_diff() {
    let initial = MockScreen {
        package: "com.android.settings".into(),
        secure: false,
        nodes: vec![
            ui_node(1, "TextView", "Wi-Fi", "", true, false, 200),
            ui_node(2, "TextView", "Bluetooth", "", true, false, 400),
            ui_node(3, "TextView", "Battery", "", true, false, 600),
            ui_node(4, "TextView", "Display", "", true, false, 800),
        ],
    };
    let fake = spawn_fake(initial, quick_settle(), None).await;

    // 1) Read with SERIAL establishes SERIAL's baseline.
    let (first, is_err) = fake
        .call("android_get_ui_tree", json!({"format": "diff"}))
        .await;
    assert!(!is_err, "{first}");
    assert!(!first.contains("(diff)"), "{first}");

    // 2) Follow-up action with screen_diff=true hits the same baseline -> returns compact diff!
    let (tap_text, is_err) = fake
        .call(
            "android_tap_element",
            json!({"x": 500, "y": 250, "screen_diff": true}),
        )
        .await;
    assert!(!is_err, "{tap_text}");
    assert!(
        tap_text.contains("app: com.android.settings (diff)"),
        "expected diff against SERIAL baseline: {tap_text}"
    );
}

#[tokio::test]
async fn batch_actions_rejects_malformed_later_steps_before_dispatching_step_zero() {
    let initial = MockScreen {
        package: "com.example.app".into(),
        secure: false,
        nodes: vec![ui_node(1, "Button", "Go", "", true, false, 200)],
    };
    let fake = spawn_fake(initial, quick_settle(), None).await;

    for bad_steps in [
        json!([{"action": "tap", "x": 500, "y": 250}, {"action": "type_text"}]),
        json!([{"action": "tap", "x": 500, "y": 250}, {"action": "swipe", "x1": 0, "y1": 0}]),
        json!([{"action": "tap", "x": 500, "y": 250}, {"action": "keyevent", "keycode": "  "}]),
        json!([{"action": "tap", "x": 500, "y": 250}, {"action": "tap"}]),
    ] {
        let (text, is_err) = fake
            .call("android_batch_actions", json!({"steps": bad_steps}))
            .await;
        assert!(is_err, "expected upfront error, got: {text}");
        assert!(
            fake.commands().is_empty(),
            "step 0 must not execute when a later step is malformed: {:?}",
            fake.commands()
        );
    }
}
