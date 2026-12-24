//! v2.6 input variation (`natural_timing`) and `auto_vision_fallback`, driven
//! through a fake TCP daemon that records commands and answers like a device.

use std::io::Cursor;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use base64::engine::general_purpose::STANDARD;
use base64::Engine;
use droidpath_core::mcp::SettleConfig;
use droidpath_core::{
    DroidPathAdbRunner, DroidPathManager, DroidPathMcpServerCore, ShadowTreeIndex,
};
use image::{codecs::jpeg::JpegEncoder, Rgb, RgbImage};
use serde_json::{json, Map, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpListener;

const SERIAL: &str = "mock-serial";

fn node_json(text: &str, bounds: &str, center_x: i32, center_y: i32) -> String {
    json!({
        "index": 0,
        "text": text,
        "resource_id": "com.android.settings:id/node",
        "content_desc": "",
        "class": "TextView",
        "clickable": true,
        "scrollable": false,
        "bounds": bounds,
        "center_x": center_x,
        "center_y": center_y,
        "node_id": 1,
        "parent_id": null,
        "window_id": 1,
        "child_index": 0,
        "depth": 1,
        "package_name": "com.android.settings",
        "editable": false,
        "focused": false,
        "checked": false,
        "enabled": true,
        "visible": true
    })
    .to_string()
}

fn nodes_json(nodes: &[String]) -> String {
    format!("[{}]", nodes.join(","))
}

fn jpeg_base64() -> String {
    let mut out = Cursor::new(Vec::new());
    JpegEncoder::new_with_quality(&mut out, 80)
        .encode_image(&RgbImage::from_pixel(270, 480, Rgb([210; 3])))
        .expect("encode a tiny JPEG");
    STANDARD.encode(out.into_inner())
}

struct DaemonOptions {
    capabilities: Vec<&'static str>,
    nodes: String,
    initial_snapshot: bool,
    respond_to_snapshots: bool,
    vision_jpeg: Option<String>,
    secure: bool,
    /// Snapshots with a null root before the window draws its first frame.
    blank_snapshots: u64,
    /// The same, counted from the first tap.
    blank_after_touch: u64,
    /// The screen shown from this long after a tap or the first swipe.
    after_touch: Option<(Duration, String)>,
}

impl DaemonOptions {
    fn frame(&self, seq: u64) -> String {
        if seq <= self.blank_snapshots {
            // The status bar is still there, as on a real phone.
            let status_bar = nodes_json(&[node_json("9:41", "[0,0][1080,142]", 540, 71)]);
            return snapshot_frame(seq, &status_bar, true)
                .replace("com.android.settings", "com.android.systemui");
        }
        snapshot_frame(seq, &self.nodes, self.secure)
    }
}

impl Default for DaemonOptions {
    fn default() -> Self {
        Self {
            capabilities: vec!["input"],
            nodes: nodes_json(&[node_json("OK", "[100,200][300,400]", 200, 300)]),
            initial_snapshot: true,
            respond_to_snapshots: true,
            vision_jpeg: None,
            secure: false,
            blank_snapshots: 0,
            blank_after_touch: 0,
            after_touch: None,
        }
    }
}

struct FakeDaemon {
    port: u16,
    received: Arc<Mutex<Vec<String>>>,
}

impl FakeDaemon {
    fn commands(&self) -> Vec<Value> {
        self.received
            .lock()
            .unwrap()
            .iter()
            .filter_map(|line| serde_json::from_str(line).ok())
            .collect()
    }

    fn commands_named(&self, name: &str) -> Vec<Value> {
        self.commands()
            .into_iter()
            .filter(|value| value["cmd"] == name)
            .collect()
    }

    fn clear(&self) {
        self.received.lock().unwrap().clear();
    }
}

fn snapshot_frame(seq: u64, nodes: &str, secure: bool) -> String {
    let count = serde_json::from_str::<Vec<Value>>(nodes)
        .map(|nodes| nodes.len())
        .unwrap_or(0);
    format!(
        "{{\"type\":\"snapshot\",\"seq\":{seq},\"ts_ms\":{},\"reason\":\"initial\",\
         \"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":{secure},\
         \"node_count\":{count},\"nodes\":{nodes}}}\n",
        1000 + seq
    )
}

fn vision_frame(id: u64, data: &str) -> String {
    let byte_length = STANDARD.decode(data).map(|bytes| bytes.len()).unwrap_or(0);
    format!(
        "{{\"type\":\"vision_frame\",\"id\":{id},\"ok\":true,\"mime_type\":\"image/jpeg\",\
         \"width\":270,\"height\":480,\"quality\":50,\"byte_length\":{byte_length},\
         \"data_base64\":\"{data}\",\"elapsed_ms\":3,\"ts_ms\":1000}}\n"
    )
}

async fn spawn_fake_daemon(options: DaemonOptions) -> FakeDaemon {
    spawn_fake_daemon_on(0, options).await
}

async fn spawn_fake_daemon_on(port: u16, options: DaemonOptions) -> FakeDaemon {
    let listener = TcpListener::bind(("127.0.0.1", port)).await.expect("bind");
    let port = listener.local_addr().unwrap().port();
    let received = Arc::new(Mutex::new(Vec::<String>::new()));
    let received_server = Arc::clone(&received);

    tokio::spawn(async move {
        let Ok((socket, _)) = listener.accept().await else {
            return;
        };
        let (read_half, mut write_half) = socket.into_split();
        let capabilities: Vec<String> = options
            .capabilities
            .iter()
            .map(|capability| format!("\"{capability}\""))
            .collect();
        let hello = format!(
            "{{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\
             \"sdk_int\":34,\"device_model\":\"FakePixel\",\"pid\":42,\
             \"capabilities\":[{}]}}\n",
            capabilities.join(",")
        );
        let _ = write_half.write_all(hello.as_bytes()).await;
        let mut seq = 0u64;
        if options.initial_snapshot {
            seq += 1;
            let frame = options.frame(seq);
            let _ = write_half.write_all(frame.as_bytes()).await;
        }
        let _ = write_half.flush().await;

        let mut options = options;
        let mut touched_at: Option<std::time::Instant> = None;
        let mut lines = BufReader::new(read_half).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            received_server.lock().unwrap().push(line.clone());
            let Ok(value) = serde_json::from_str::<Value>(&line) else {
                continue;
            };
            let command = value["cmd"].as_str().unwrap_or("");
            let id = value["id"].as_u64().unwrap_or(0);
            if command == "tap" && options.blank_after_touch > 0 && touched_at.is_none() {
                options.blank_snapshots = seq.saturating_add(options.blank_after_touch);
            }
            if command == "tap" || (command == "swipe" && touched_at.is_none()) {
                touched_at = Some(std::time::Instant::now());
            }
            if let (Some(at), Some((delay, nodes))) = (touched_at, options.after_touch.clone()) {
                if at.elapsed() >= delay {
                    options.nodes = nodes;
                }
            }
            let response = match command {
                "snapshot" if options.respond_to_snapshots => {
                    seq += 1;
                    Some(options.frame(seq))
                }
                "tap" if options.blank_after_touch > 0 => {
                    seq += 1;
                    Some(format!(
                        "{}{{\"type\":\"input_result\",\"id\":{id},\"cmd\":\"tap\",\
                         \"ok\":true,\"elapsed_ms\":2,\"ts_ms\":1000}}\n",
                        options.frame(seq)
                    ))
                }
                "tap" | "swipe" | "type_text" => Some(format!(
                    "{{\"type\":\"input_result\",\"id\":{id},\"cmd\":\"{command}\",\
                     \"ok\":true,\"elapsed_ms\":2,\"ts_ms\":1000}}\n"
                )),
                "capture_vision" => Some(match &options.vision_jpeg {
                    Some(data) => vision_frame(id, data),
                    None => format!(
                        "{{\"type\":\"vision_frame\",\"id\":{id},\"ok\":false,\
                         \"blocked_reason\":\"FLAG_SECURE\",\"elapsed_ms\":1,\"ts_ms\":1000}}\n"
                    ),
                }),
                _ => None,
            };
            if let Some(response) = response {
                let _ = write_half.write_all(response.as_bytes()).await;
                let _ = write_half.flush().await;
            }
        }
    });

    FakeDaemon { port, received }
}

/// The fake device answers at once, so there is no transition to wait for.
fn quick_settle() -> SettleConfig {
    SettleConfig {
        first_change: Duration::from_millis(60),
        quiet: Duration::from_millis(20),
        quiet_sparse: Duration::from_millis(20),
        max: Duration::from_millis(400),
    }
}

async fn setup(daemon: &FakeDaemon) -> (Arc<DroidPathManager>, DroidPathMcpServerCore) {
    let tmp = std::env::temp_dir().join(format!("droidpath_v26_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(daemon.port, tmp, None, adb, None, None);
    manager.ensure_started(Some(SERIAL), false).await;
    assert!(
        manager
            .bridge
            .client
            .wait_for_hello(Duration::from_secs(2))
            .await
    );
    let core = DroidPathMcpServerCore::new(Arc::clone(&manager))
        .with_relay_mode()
        .with_settle(quick_settle());
    (manager, core)
}

fn base_args() -> Map<String, Value> {
    let mut args = Map::new();
    args.insert("device_serial".into(), json!(SERIAL));
    args
}

fn swipe_args() -> Map<String, Value> {
    let mut args = base_args();
    args.insert("x1".into(), json!(100));
    args.insert("y1".into(), json!(800));
    args.insert("x2".into(), json!(100));
    args.insert("y2".into(), json!(200));
    args
}

#[tokio::test]
async fn tap_element_is_centred_by_default_and_bounded_with_natural_timing() {
    let daemon = spawn_fake_daemon(DaemonOptions::default()).await;
    let (_manager, core) = setup(&daemon).await;

    let mut args = base_args();
    args.insert("x".into(), json!(200));
    args.insert("y".into(), json!(300));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let taps = daemon.commands_named("tap");
    assert_eq!(taps.len(), 1);
    assert_eq!(
        (taps[0]["x"].as_i64(), taps[0]["y"].as_i64()),
        (Some(200), Some(300))
    );
    assert!(daemon.commands_named("swipe").is_empty());

    daemon.clear();
    args.insert("natural_timing".into(), json!(true));
    args.insert("timing_seed".into(), json!(42));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert!(result.text.contains("seed=42"), "{}", result.text);
    let swipes = daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 1);
    let swipe = &swipes[0];
    assert_eq!(swipe["x1"], swipe["x2"], "zero-length swipe: {swipe}");
    assert_eq!(swipe["y1"], swipe["y2"], "zero-length swipe: {swipe}");
    let x = swipe["x1"].as_i64().unwrap() as i32;
    let y = swipe["y1"].as_i64().unwrap() as i32;
    assert!((100..300).contains(&x), "{swipe}");
    assert!((200..400).contains(&y), "{swipe}");

    // The same seed must reproduce the same point.
    daemon.clear();
    for _ in 0..2 {
        let result = core.execute_tool("android_tap_element", &args).await;
        assert!(!result.is_error, "{}", result.text);
    }
    let swipes = daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 2);
    assert_eq!(
        (swipes[0]["x1"].clone(), swipes[0]["y1"].clone()),
        (swipes[1]["x1"].clone(), swipes[1]["y1"].clone())
    );

    // Every seed stays strictly inside the node bounds.
    daemon.clear();
    for seed in 0..50 {
        args.insert("timing_seed".into(), json!(seed));
        let result = core.execute_tool("android_tap_element", &args).await;
        assert!(!result.is_error, "seed {seed}: {}", result.text);
    }
    let swipes = daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 50);
    for swipe in swipes {
        let x = swipe["x1"].as_i64().unwrap() as i32;
        let y = swipe["y1"].as_i64().unwrap() as i32;
        assert!((100..300).contains(&x), "{swipe}");
        assert!((200..400).contains(&y), "{swipe}");
    }
}

#[tokio::test]
async fn swipe_only_sends_curve_px_when_natural_timing_and_the_daemon_supports_it() {
    let daemon = spawn_fake_daemon(DaemonOptions::default()).await;
    let (_manager, core) = setup(&daemon).await;
    let result = core.execute_tool("android_swipe", &swipe_args()).await;
    assert!(!result.is_error, "{}", result.text);
    let swipes = daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 1);
    assert!(swipes[0].get("curve_px").is_none(), "{}", swipes[0]);

    let curved_daemon = spawn_fake_daemon(DaemonOptions {
        capabilities: vec!["input", "curved_swipe"],
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, curved_core) = setup(&curved_daemon).await;
    let mut args = swipe_args();
    args.insert("natural_timing".into(), json!(true));
    args.insert("timing_seed".into(), json!(5));
    let result = curved_core.execute_tool("android_swipe", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert!(result.text.contains("curved"), "{}", result.text);
    let swipes = curved_daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 1);
    assert!(swipes[0].get("curve_px").is_some(), "{}", swipes[0]);

    let straight_daemon = spawn_fake_daemon(DaemonOptions::default()).await;
    let (_manager, straight_core) = setup(&straight_daemon).await;
    let result = straight_core.execute_tool("android_swipe", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert!(result.text.contains("straight"), "{}", result.text);
    let swipes = straight_daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 1);
    assert!(swipes[0].get("curve_px").is_none(), "{}", swipes[0]);
}

#[tokio::test]
async fn type_text_natural_sends_growing_prefixes_while_the_default_sends_once() {
    let daemon = spawn_fake_daemon(DaemonOptions::default()).await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("text".into(), json!("abc"));

    let result = core.execute_tool("android_type_text", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let typed = daemon.commands_named("type_text");
    assert_eq!(typed.len(), 1);
    assert_eq!(typed[0]["text"], "abc");

    daemon.clear();
    args.insert("natural_timing".into(), json!(true));
    args.insert("timing_seed".into(), json!(3));
    let result = core.execute_tool("android_type_text", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let texts: Vec<String> = daemon
        .commands_named("type_text")
        .iter()
        .map(|value| value["text"].as_str().unwrap().to_string())
        .collect();
    assert_eq!(texts.len(), 3);
    assert_eq!(texts[0], "a");
    assert_eq!(texts[1], "ab");
    assert_eq!(texts[2], "abc");
    assert!(texts.windows(2).all(|pair| pair[1].starts_with(&pair[0])));
}

#[tokio::test]
async fn an_empty_text_clears_the_field_and_cannot_be_appended() {
    let daemon = spawn_fake_daemon(DaemonOptions::default()).await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    let missing = core.execute_tool("android_type_text", &args).await;
    assert!(missing.is_error, "{}", missing.text);

    args.insert("text".into(), json!(""));
    args.insert("natural_timing".into(), json!(true));
    let result = core.execute_tool("android_type_text", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert!(result.text.contains("Cleared"), "{}", result.text);
    let typed = daemon.commands_named("type_text");
    assert_eq!(typed.len(), 1);
    assert_eq!(typed[0]["text"], "");

    args.insert("append".into(), json!(true));
    let result = core.execute_tool("android_type_text", &args).await;
    assert!(result.is_error, "{}", result.text);
    assert_eq!(daemon.commands_named("type_text").len(), 1);
}

#[tokio::test]
async fn get_ui_tree_keeps_the_array_shape_and_adds_marked_vision_only_when_asked() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        capabilities: vec!["input", "hybrid_vision"],
        vision_jpeg: Some(jpeg_base64()),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();

    let result = core.execute_tool("android_get_ui_tree", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let payload: Value = serde_json::from_str(&result.text).unwrap();
    assert!(
        payload.is_array(),
        "sparse tree keeps the array: {}",
        result.text
    );
    assert_eq!(payload.as_array().unwrap().len(), 1);
    assert!(daemon.commands_named("capture_vision").is_empty());

    args.insert("auto_vision_fallback".into(), json!(true));
    let result = core.execute_tool("android_get_ui_tree", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let payload: Value = serde_json::from_str(&result.text).unwrap();
    assert!(payload.is_object(), "{}", result.text);
    assert_eq!(payload["vision"]["included"], json!(true));
    assert!(
        !payload["vision"]["marks"].as_array().unwrap().is_empty(),
        "{}",
        result.text
    );
    let content = result.to_json_value();
    let blocks = content["content"].as_array().unwrap();
    assert_eq!(blocks.len(), 2);
    assert_eq!(blocks[1]["type"], "image");
    let raw = STANDARD
        .decode(blocks[1]["data"].as_str().unwrap())
        .unwrap();
    assert!(raw.starts_with(&[0xff, 0xd8]), "image block is not a JPEG");
    assert_eq!(daemon.commands_named("capture_vision").len(), 1);
}

#[tokio::test]
async fn get_ui_tree_on_a_secure_screen_never_captures_vision() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        capabilities: vec!["input", "hybrid_vision"],
        vision_jpeg: Some(jpeg_base64()),
        secure: true,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("auto_vision_fallback".into(), json!(true));

    let result = core.execute_tool("android_get_ui_tree", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let payload: Value = serde_json::from_str(&result.text).unwrap();
    assert_eq!(payload["vision"]["included"], json!(false));
    assert_eq!(payload["vision"]["blocked_reason"], json!("FLAG_SECURE"));
    assert!(daemon.commands_named("capture_vision").is_empty());
}

#[tokio::test]
async fn two_tap_misses_attach_vision_only_to_the_second() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        capabilities: vec!["input", "hybrid_vision"],
        vision_jpeg: Some(jpeg_base64()),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("text".into(), json!("NoSuchButton"));
    args.insert("auto_vision_fallback".into(), json!(true));

    let first = core.execute_tool("android_tap_element", &args).await;
    assert!(first.is_error, "{}", first.text);
    let first_payload: Value = serde_json::from_str(&first.text).unwrap();
    assert_eq!(first_payload["status"], json!("element_not_found"));
    assert!(first_payload.get("vision").is_none(), "{}", first.text);

    let second = core.execute_tool("android_tap_element", &args).await;
    assert!(second.is_error, "{}", second.text);
    let second_payload: Value = serde_json::from_str(&second.text).unwrap();
    assert_eq!(second_payload["vision"]["included"], json!(true));
    assert!(!second_payload["vision"]["marks"]
        .as_array()
        .unwrap()
        .is_empty());
    assert_eq!(daemon.commands_named("capture_vision").len(), 1);
}

#[tokio::test]
async fn wait_for_disappeared_without_a_tree_times_out_without_a_tree() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        initial_snapshot: false,
        respond_to_snapshots: false,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("text".into(), json!("NeverThere"));
    args.insert("state".into(), json!("disappeared"));
    args.insert("timeout_ms".into(), json!(100));

    let result = core.execute_tool("android_wait_for", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let payload: Value = serde_json::from_str(&result.text).unwrap();
    assert_eq!(payload["status"], json!("timeout"));
    assert_eq!(payload["has_ui_tree"], json!(false));
}

#[tokio::test]
async fn set_slider_swipes_at_the_computed_x_and_rejects_an_out_of_range_fraction() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: nodes_json(&[node_json("Brightness", "[100,400][300,500]", 200, 450)]),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("fraction".into(), json!(0.5));
    args.insert("text".into(), json!("Brightness"));

    let result = core.execute_tool("android_set_slider", &args).await;
    assert!(!result.is_error, "{}", result.text);
    let payload: Value = serde_json::from_str(&result.text).unwrap();
    assert_eq!(
        (payload["x"].as_i64(), payload["y"].as_i64()),
        (Some(200), Some(450))
    );
    let swipes = daemon.commands_named("swipe");
    assert_eq!(swipes.len(), 1);
    assert_eq!(swipes[0]["x1"], json!(199));
    assert_eq!(swipes[0]["x2"], json!(201));
    assert_eq!(swipes[0]["y1"], json!(450));
    assert_eq!(swipes[0]["y2"], json!(450));

    daemon.clear();
    args.insert("fraction".into(), json!(1.5));
    let result = core.execute_tool("android_set_slider", &args).await;
    assert!(result.is_error, "{}", result.text);
    assert!(daemon.commands_named("swipe").is_empty());
}

fn status_of(text: &str) -> Value {
    serde_json::from_str::<Value>(text).unwrap_or_default()["status"].clone()
}

fn row_json(text: &str, bounds: &str, clickable: bool, resource_id: &str) -> String {
    let mut node: Value = serde_json::from_str(&node_json(text, bounds, 200, 300)).unwrap();
    node["clickable"] = json!(clickable);
    node["resource_id"] = json!(resource_id);
    node.to_string()
}

#[tokio::test]
async fn tap_by_text_finds_a_node_on_a_still_screen() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: nodes_json(&[row_json("Details", "[100,200][300,400]", true, "app:id/d")]),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    // No diffs arrive while nothing on the screen moves.
    tokio::time::sleep(std::time::Duration::from_millis(1300)).await;
    let mut args = base_args();
    args.insert("text".into(), json!("Details"));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert_eq!(daemon.commands_named("tap").len(), 1);
}

#[tokio::test]
async fn direct_taps_on_hazardous_targets_wait_for_confirmation() {
    // A bare clickable container whose label sits in a child, as in many apps.
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: nodes_json(&[
            row_json("", "[100,200][300,400]", true, "app:id/row"),
            row_json("Pay now", "[120,280][280,320]", false, "app:id/label"),
            row_json("Send feedback", "[100,500][300,600]", true, "app:id/fb"),
            // An icon font: a symbol as text, the meaning in the description.
            row_json("x", "[100,700][300,800]", true, "app:id/icon")
                .replace("\"content_desc\":\"\"", "\"content_desc\":\"Delete\""),
        ]),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;

    for (tool, selector) in [
        ("android_tap_element", json!({"x": 200, "y": 750})),
        ("android_tap_element", json!({"content_desc": "Delete"})),
        ("android_tap_element", json!({"x": 110, "y": 210})),
        ("android_tap_element", json!({"text": "Pay now"})),
        ("android_tap_element", json!({"resource_id": "app:id/row"})),
        ("android_long_press", json!({"x": 110, "y": 210})),
        ("android_long_press", json!({"label": "Pay now"})),
        (
            "android_set_slider",
            json!({"text": "Pay now", "fraction": 1.0}),
        ),
    ] {
        let mut args = base_args();
        args.extend(selector.as_object().unwrap().clone());
        let result = core.execute_tool(tool, &args).await;
        assert_eq!(
            status_of(&result.text),
            json!("requires_confirmation"),
            "{tool} {selector}: {}",
            result.text
        );
        assert!(result.text.contains("confirmed: true"), "{}", result.text);
        assert!(daemon.commands_named("tap").is_empty(), "{tool}");
        assert!(daemon.commands_named("swipe").is_empty(), "{tool}");
    }

    let mut args = base_args();
    args.insert("x".into(), json!(110));
    args.insert("y".into(), json!(210));
    args.insert("confirmed".into(), json!(true));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(result.text.starts_with("Tapped"), "{}", result.text);

    let mut args = base_args();
    args.insert("x".into(), json!(200));
    args.insert("y".into(), json!(550));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(result.text.starts_with("Tapped"), "{}", result.text);
    assert_eq!(daemon.commands_named("tap").len(), 2);
}

#[tokio::test]
async fn submit_keys_wait_for_confirmation_while_a_send_button_is_on_screen() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: nodes_json(&[
            row_json("Send", "[100,200][300,400]", true, "app:id/send"),
            row_json("Message", "[100,500][900,600]", false, "app:id/field"),
        ]),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;

    for (tool, extra) in [
        ("android_keyevent", json!({"keycode": "ENTER"})),
        // The device reads leading zeros as the same key.
        ("android_keyevent", json!({"keycode": "066"})),
        ("android_keyevent", json!({"keycode": "SPACE"})),
        (
            "android_type_text",
            json!({"text": "hello", "press_enter": true}),
        ),
    ] {
        let mut args = base_args();
        args.extend(extra.as_object().unwrap().clone());
        let result = core.execute_tool(tool, &args).await;
        assert_eq!(
            status_of(&result.text),
            json!("requires_confirmation"),
            "{tool}: {}",
            result.text
        );
        assert!(daemon.commands_named("keyevent").is_empty(), "{tool}");
        assert!(daemon.commands_named("type_text").is_empty(), "{tool}");
    }

    let mut args = base_args();
    args.insert("keycode".into(), json!("ENTER"));
    args.insert("confirmed".into(), json!(true));
    let result = core.execute_tool("android_keyevent", &args).await;
    assert_ne!(
        status_of(&result.text),
        json!("requires_confirmation"),
        "{}",
        result.text
    );

    daemon.clear();
    let mut args = base_args();
    args.insert("text".into(), json!("hello"));
    args.insert("press_enter".into(), json!(true));
    args.insert("confirmed".into(), json!(true));
    let result = core.execute_tool("android_type_text", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert_eq!(daemon.commands_named("type_text").len(), 1);

    // BACK never submits, so a Send button does not block it.
    let mut args = base_args();
    args.insert("keycode".into(), json!("BACK"));
    let result = core.execute_tool("android_keyevent", &args).await;
    assert_ne!(
        status_of(&result.text),
        json!("requires_confirmation"),
        "{}",
        result.text
    );

    // A harmless button on screen leaves ENTER free.
    let harmless = spawn_fake_daemon(DaemonOptions {
        nodes: nodes_json(&[row_json("OK", "[100,200][300,400]", true, "app:id/ok")]),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&harmless).await;
    let mut args = base_args();
    args.insert("keycode".into(), json!("ENTER"));
    let result = core.execute_tool("android_keyevent", &args).await;
    assert_ne!(
        status_of(&result.text),
        json!("requires_confirmation"),
        "{}",
        result.text
    );
}

fn dialog_nodes(question: &str, question_window: i32) -> String {
    let mut text: Value = serde_json::from_str(&row_json(
        question,
        "[100,200][900,300]",
        false,
        "app:id/message",
    ))
    .unwrap();
    text["window_id"] = json!(question_window);
    let mut nodes = vec![text];
    for (index, label, bounds, x) in [
        (1, "Cancel", "[100,400][300,500]", 200),
        (2, "OK", "[400,400][600,500]", 500),
    ] {
        let mut node: Value = serde_json::from_str(&node_json(label, bounds, x, 450)).unwrap();
        node["index"] = json!(index);
        node["node_id"] = json!(index + 1);
        nodes.push(node);
    }
    Value::from(nodes).to_string()
}

#[tokio::test]
async fn the_ok_of_an_uninstall_dialog_waits_for_confirmation() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: dialog_nodes("Do you want to uninstall this app?", 1),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    for (tool, extra) in [
        ("android_tap_element", json!({"x": 500, "y": 450})),
        ("android_tap_element", json!({"text": "OK"})),
        ("android_long_press", json!({"x": 500, "y": 450})),
        ("android_long_press", json!({"label": "OK"})),
        ("android_explore_and_click", json!({"target": "OK"})),
        ("android_keyevent", json!({"keycode": "ENTER"})),
    ] {
        let mut args = base_args();
        args.extend(extra.as_object().unwrap().clone());
        let result = core.execute_tool(tool, &args).await;
        assert_eq!(
            status_of(&result.text),
            json!("requires_confirmation"),
            "{tool} {extra}: {}",
            result.text
        );
        for command in ["tap", "swipe", "keyevent"] {
            assert!(daemon.commands_named(command).is_empty(), "{tool}");
        }
    }

    for extra in [
        json!({"text": "Cancel"}),
        json!({"text": "OK", "confirmed": true}),
    ] {
        let mut args = base_args();
        args.extend(extra.as_object().unwrap().clone());
        let result = core.execute_tool("android_tap_element", &args).await;
        assert!(result.text.starts_with("Tapped"), "{}", result.text);
    }
}

#[tokio::test]
async fn the_ok_of_other_dialogs_stays_free() {
    // A harmless question, then a dangerous one that belongs to another window.
    for (question, window) in [
        ("Turn on location?", 1),
        ("Do you want to uninstall this app?", 7),
    ] {
        let daemon = spawn_fake_daemon(DaemonOptions {
            nodes: dialog_nodes(question, window),
            ..DaemonOptions::default()
        })
        .await;
        let (_manager, core) = setup(&daemon).await;
        for extra in [json!({"x": 500, "y": 450}), json!({"text": "OK"})] {
            let mut args = base_args();
            args.extend(extra.as_object().unwrap().clone());
            let result = core.execute_tool("android_tap_element", &args).await;
            assert!(result.text.starts_with("Tapped"), "{}", result.text);
        }
    }
}

#[tokio::test]
async fn the_ok_of_a_payment_dialog_waits_for_confirmation() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: dialog_nodes("Pay $20.00 to Alex?", 1),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    for (tool, extra) in [
        ("android_tap_element", json!({"x": 500, "y": 450})),
        ("android_tap_element", json!({"text": "OK"})),
        ("android_explore_and_click", json!({"target": "OK"})),
        ("android_keyevent", json!({"keycode": "ENTER"})),
    ] {
        let mut args = base_args();
        args.extend(extra.as_object().unwrap().clone());
        let result = core.execute_tool(tool, &args).await;
        let payload: Value = serde_json::from_str(&result.text).unwrap();
        assert_eq!(payload["status"], json!("requires_confirmation"), "{tool}");
        assert_eq!(payload["hazard_category"], json!("payment"), "{tool}");
        assert!(!payload["hazard_reason"].as_str().unwrap().contains("Alex"));
    }
    assert!(daemon.commands_named("tap").is_empty());

    let mut args = base_args();
    args.insert("text".into(), json!("Cancel"));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(result.text.starts_with("Tapped"), "{}", result.text);
}

/// A popup menu as Android reports it: a list whose rows are not clickable.
/// The page behind it holds a clickable element under the "Share" row.
fn popup_menu_nodes() -> String {
    let node = |id: i64, parent: Option<i64>, class: &str, text: &str, bounds: &str| {
        let mut node: Value = serde_json::from_str(&row_json(text, bounds, false, "")).unwrap();
        let rect = ShadowTreeIndex::parse_bounds_rect(bounds).unwrap();
        node["index"] = json!(id - 1);
        node["node_id"] = json!(id);
        node["parent_id"] = json!(parent);
        node["class"] = json!(class);
        node["center_x"] = json!((rect.min_x + rect.max_x) / 2);
        node["center_y"] = json!((rect.min_y + rect.max_y) / 2);
        node
    };
    let mut page = node(7, None, "Button", "Call", "[0,100][1000,900]");
    page["clickable"] = json!(true);
    page["window_id"] = json!(5);
    Value::from(vec![
        node(1, None, "FrameLayout", "", "[500,100][1000,500]"),
        node(2, Some(1), "ListView", "", "[500,100][1000,500]"),
        node(3, Some(2), "LinearLayout", "", "[500,100][1000,200]"),
        node(4, Some(3), "TextView", "Delete", "[540,120][700,180]"),
        node(5, Some(2), "LinearLayout", "", "[500,200][1000,300]"),
        node(6, Some(5), "TextView", "Share", "[540,220][700,280]"),
        page,
    ])
    .to_string()
}

#[tokio::test]
async fn unmarked_rows_of_a_popup_menu_are_judged_by_their_label() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: popup_menu_nodes(),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    // On the text, and on the empty part of the row.
    for x in [620, 950] {
        for tool in ["android_tap_element", "android_long_press"] {
            let mut args = base_args();
            args.insert("x".into(), json!(x));
            args.insert("y".into(), json!(150));
            let result = core.execute_tool(tool, &args).await;
            assert_eq!(
                status_of(&result.text),
                json!("requires_confirmation"),
                "{tool} {x}: {}",
                result.text
            );
        }
    }
    assert!(daemon.commands_named("tap").is_empty());

    // The row next to it, and the frame of the menu below its rows.
    for (x, y) in [(620, 250), (950, 250), (800, 450)] {
        let mut args = base_args();
        args.insert("x".into(), json!(x));
        args.insert("y".into(), json!(y));
        let result = core.execute_tool("android_tap_element", &args).await;
        assert!(result.text.starts_with("Tapped"), "{}", result.text);
    }
    let mut args = base_args();
    args.insert("x".into(), json!(620));
    args.insert("y".into(), json!(150));
    args.insert("confirmed".into(), json!(true));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(result.text.starts_with("Tapped"), "{}", result.text);
}

#[tokio::test]
async fn text_inside_a_clickable_row_adds_no_stop() {
    // The row is judged by its first label, as before, not by its summary.
    let mut nodes: Vec<Value> = [
        ("", "[0,100][1000,300]", true),
        ("Battery", "[40,110][500,190]", false),
        ("Tap to charge faster", "[40,200][500,290]", false),
    ]
    .iter()
    .map(|(text, bounds, clickable)| {
        serde_json::from_str(&row_json(text, bounds, *clickable, "")).unwrap()
    })
    .collect();
    for (i, node) in nodes.iter_mut().enumerate() {
        node["index"] = json!(i);
        node["node_id"] = json!(i + 1);
        node["parent_id"] = if i == 0 { Value::Null } else { json!(1) };
    }
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: Value::from(nodes).to_string(),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("x".into(), json!(200));
    args.insert("y".into(), json!(240));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(result.text.starts_with("Tapped"), "{}", result.text);
}

#[tokio::test]
async fn sideways_slides_from_a_hazardous_label_wait_for_confirmation() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: nodes_json(&[node_json("Slide to pay", "[100,700][400,800]", 250, 750)]),
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;

    let mut args = base_args();
    args.insert("x1".into(), json!(150));
    args.insert("y1".into(), json!(750));
    args.insert("x2".into(), json!(350));
    args.insert("y2".into(), json!(750));
    let result = core.execute_tool("android_swipe", &args).await;
    assert_eq!(
        status_of(&result.text),
        json!("requires_confirmation"),
        "{}",
        result.text
    );
    assert!(daemon.commands_named("swipe").is_empty());

    args.insert("confirmed".into(), json!(true));
    let result = core.execute_tool("android_swipe", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert_eq!(daemon.commands_named("swipe").len(), 1);

    // A vertical swipe only scrolls past the label, so it is never blocked.
    daemon.clear();
    let mut args = base_args();
    args.insert("x1".into(), json!(150));
    args.insert("y1".into(), json!(750));
    args.insert("x2".into(), json!(150));
    args.insert("y2".into(), json!(300));
    let result = core.execute_tool("android_swipe", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert_eq!(daemon.commands_named("swipe").len(), 1);
}

#[tokio::test]
async fn direct_input_stops_on_a_secure_screen() {
    let daemon = spawn_fake_daemon(DaemonOptions {
        secure: true,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;

    for (tool, extra) in [
        (
            "android_tap_element",
            json!({"x": 200, "y": 300, "confirmed": true}),
        ),
        ("android_tap_element", json!({"text": "OK"})),
        ("android_long_press", json!({"x": 200, "y": 300})),
        (
            "android_swipe",
            json!({"x1": 10, "y1": 900, "x2": 10, "y2": 100}),
        ),
        ("android_type_text", json!({"text": "abc"})),
        ("android_keyevent", json!({"keycode": "ENTER"})),
        ("android_set_slider", json!({"text": "OK", "fraction": 0.5})),
    ] {
        let mut args = base_args();
        args.extend(extra.as_object().unwrap().clone());
        let result = core.execute_tool(tool, &args).await;
        assert_eq!(
            status_of(&result.text),
            json!("secure_screen_active"),
            "{tool}: {}",
            result.text
        );
    }
    for command in ["tap", "swipe", "type_text", "keyevent"] {
        assert!(daemon.commands_named(command).is_empty(), "{command}");
    }

    // Leaving the screen must stay possible.
    let mut args = base_args();
    args.insert("keycode".into(), json!("BACK"));
    let result = core.execute_tool("android_keyevent", &args).await;
    assert_ne!(
        status_of(&result.text),
        json!("secure_screen_active"),
        "{}",
        result.text
    );
}

#[tokio::test]
async fn wait_for_outlasts_a_window_that_is_still_drawing() {
    let wait_args = || {
        let mut args = base_args();
        args.insert("text".into(), json!("OK"));
        args.insert("timeout_ms".into(), json!(15_000));
        args
    };

    let drawing = spawn_fake_daemon(DaemonOptions {
        blank_snapshots: 3,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&drawing).await;
    let result = core.execute_tool("android_wait_for", &wait_args()).await;
    assert_eq!(
        status_of(&result.text),
        json!("appeared"),
        "{}",
        result.text
    );

    // A window that stays blank is still reported as secure, well before the timeout.
    let blank = spawn_fake_daemon(DaemonOptions {
        blank_snapshots: u64::MAX,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&blank).await;
    let started = std::time::Instant::now();
    let result = core.execute_tool("android_wait_for", &wait_args()).await;
    assert_eq!(status_of(&result.text), json!("secure_screen_active"));
    assert!(started.elapsed() < Duration::from_secs(10));

    // A biometric prompt (secure, but with visible nodes) stops at once.
    let prompt = spawn_fake_daemon(DaemonOptions {
        secure: true,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&prompt).await;
    let started = std::time::Instant::now();
    let result = core.execute_tool("android_wait_for", &wait_args()).await;
    assert_eq!(status_of(&result.text), json!("secure_screen_active"));
    assert!(started.elapsed() < Duration::from_secs(2));
}

#[tokio::test]
async fn a_json_result_says_when_its_screen_is_old() {
    for responds in [false, true] {
        let daemon = spawn_fake_daemon(DaemonOptions {
            respond_to_snapshots: responds,
            ..DaemonOptions::default()
        })
        .await;
        let (_manager, core) = setup(&daemon).await;
        let mut args = base_args();
        args.insert("text".into(), json!("OK"));
        args.insert("include_screen".into(), json!(true));
        let result = core.execute_tool("android_wait_for", &args).await;
        let payload: Value = serde_json::from_str(&result.text).unwrap();
        assert_eq!(payload["status"], json!("appeared"));
        assert!(payload["screen"].is_string(), "{payload}");
        assert_eq!(payload["stale"] == true, !responds, "{payload}");
    }
}

#[tokio::test]
async fn an_action_outlasts_the_moment_without_a_window() {
    // The tap closes a window; the next three trees have no root.
    let daemon = spawn_fake_daemon(DaemonOptions {
        blank_after_touch: 3,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.extend(
        json!({"x": 200, "y": 300, "include_screen": true})
            .as_object()
            .unwrap()
            .clone(),
    );
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(!result.text.contains("secure_screen"), "{}", result.text);
    assert!(
        result.text.contains("app: com.android.settings"),
        "{}",
        result.text
    );
}

#[tokio::test]
async fn a_window_that_stays_blank_is_still_reported_as_secure() {
    let blank = spawn_fake_daemon(DaemonOptions {
        blank_after_touch: u64::MAX,
        ..DaemonOptions::default()
    })
    .await;
    let (_manager, core) = setup(&blank).await;
    let mut args = base_args();
    args.extend(
        json!({"x": 200, "y": 300, "include_screen": true})
            .as_object()
            .unwrap()
            .clone(),
    );
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(
        result.text.contains("\"secure_screen\":true"),
        "{}",
        result.text
    );
    assert!(!result.text.contains("screen:\n"), "{}", result.text);

    // The compact tree says so too, and the next input is still refused.
    let mut args = base_args();
    args.insert("format".into(), json!("compact"));
    let result = core.execute_tool("android_get_ui_tree", &args).await;
    assert!(
        result.text.starts_with("secure_screen_active: "),
        "{}",
        result.text
    );
    let mut args = base_args();
    args.extend(json!({"x": 200, "y": 300}).as_object().unwrap().clone());
    let result = core.execute_tool("android_tap_element", &args).await;
    assert_eq!(status_of(&result.text), json!("secure_screen_active"));
    assert_eq!(blank.commands_named("tap").len(), 1);
}

/// Nothing listens until the launcher runs, as on the first call of a session.
async fn setup_unstarted(nodes: String) -> (DroidPathMcpServerCore, Arc<Mutex<Vec<FakeDaemon>>>) {
    let free = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = free.local_addr().unwrap().port();
    drop(free);
    let launched = Arc::new(Mutex::new(Vec::new()));
    let launched_by_hook = Arc::clone(&launched);
    let launcher: droidpath_core::manager::DaemonLauncherHook = Arc::new(move |_, port| {
        let launched = Arc::clone(&launched_by_hook);
        let options = DaemonOptions {
            nodes: nodes.clone(),
            ..DaemonOptions::default()
        };
        Box::pin(async move {
            let daemon = spawn_fake_daemon_on(port, options).await;
            launched.lock().unwrap().push(daemon);
            Ok(())
        })
    });
    let tmp = std::env::temp_dir().join(format!("droidpath_v26_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(port, tmp, None, adb, None, Some(launcher));
    (
        DroidPathMcpServerCore::new(manager)
            .with_relay_mode()
            .with_settle(quick_settle()),
        launched,
    )
}

#[tokio::test]
async fn the_first_call_of_a_session_connects_before_it_waits_or_taps() {
    let (core, launched) = setup_unstarted(DaemonOptions::default().nodes).await;
    let mut args = base_args();
    args.insert("text".into(), json!("OK"));
    let result = core.execute_tool("android_wait_for", &args).await;
    assert_eq!(
        status_of(&result.text),
        json!("appeared"),
        "{}",
        result.text
    );
    assert_eq!(launched.lock().unwrap().len(), 1);

    let pay = nodes_json(&[node_json("Pay", "[100,200][300,400]", 200, 300)]);
    let (core, launched) = setup_unstarted(pay).await;
    let mut args = base_args();
    args.extend(json!({"x": 200, "y": 300}).as_object().unwrap().clone());
    let result = core.execute_tool("android_tap_element", &args).await;
    assert_eq!(
        status_of(&result.text),
        json!("requires_confirmation"),
        "{}",
        result.text
    );
    assert!(launched.lock().unwrap()[0].commands_named("tap").is_empty());
}

#[tokio::test]
async fn an_action_reports_the_screen_that_follows_a_slow_transition() {
    let next = nodes_json(&[
        node_json("Details", "[100,200][300,400]", 200, 300),
        node_json("Delete", "[100,500][300,700]", 200, 600)
            .replace("\"node_id\":1", "\"node_id\":2"),
    ]);
    let daemon = spawn_fake_daemon(DaemonOptions {
        after_touch: Some((Duration::from_millis(10), next)),
        ..DaemonOptions::default()
    })
    .await;
    let (manager, core) = setup(&daemon).await;
    // Without a screen from before the tap the answer would be "unknown".
    assert!(manager
        .bridge
        .dom_state
        .wait_for_snapshot_after(0, 2.0)
        .await
        .is_some());
    let mut args = base_args();
    args.insert("x".into(), json!(200));
    args.insert("y".into(), json!(300));
    args.insert("include_screen".into(), json!(true));
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(!result.is_error, "{}", result.text);
    assert!(
        result.text.contains("\"tree_hash_changed\":true"),
        "{}",
        result.text
    );
    assert!(
        result
            .text
            .contains("200,600 TextView \"Delete\" #node [tap]"),
        "{}",
        result.text
    );

    // The same tap again changes nothing, and says so.
    args.remove("include_screen");
    let result = core.execute_tool("android_tap_element", &args).await;
    assert!(
        result.text.contains("\"tree_hash_changed\":false"),
        "{}",
        result.text
    );
    assert!(!result.text.contains("screen:"), "{}", result.text);
}

#[tokio::test]
async fn get_ui_tree_has_a_compact_text_format() {
    let daemon = spawn_fake_daemon(DaemonOptions::default()).await;
    let (_manager, core) = setup(&daemon).await;
    let mut args = base_args();
    args.insert("format".into(), json!("compact"));
    let result = core.execute_tool("android_get_ui_tree", &args).await;
    assert_eq!(
        result.text,
        "app: com.android.settings\n200,300 TextView \"OK\" #node [tap]"
    );
}

#[tokio::test]
async fn the_search_waits_for_a_list_that_scrolls_late() {
    let screen = |row: &str| {
        let list = node_json("", "[0,200][1000,2000]", 500, 1100)
            .replace("\"scrollable\":false", "\"scrollable\":true");
        let row = node_json(row, "[0,900][1000,1100]", 500, 1000)
            .replace("\"node_id\":1", "\"node_id\":2")
            .replace("\"parent_id\":null", "\"parent_id\":1");
        nodes_json(&[list, row])
    };
    let daemon = spawn_fake_daemon(DaemonOptions {
        nodes: screen("Battery"),
        after_touch: Some((Duration::from_millis(1900), screen("Display"))),
        ..DaemonOptions::default()
    })
    .await;
    let (manager, core) = setup(&daemon).await;
    assert!(manager
        .bridge
        .dom_state
        .wait_for_snapshot_after(0, 2.0)
        .await
        .is_some());
    let mut args = base_args();
    args.insert("target".into(), json!("Display"));
    args.insert("max_scrolls".into(), json!(1));
    args.insert("prefer_graph_route".into(), json!(false));
    let result = core.execute_tool("android_explore_and_click", &args).await;
    assert!(
        result.text.contains("explored_and_clicked"),
        "{}",
        result.text
    );
    assert_eq!(daemon.commands_named("swipe").len(), 1);
}

#[tokio::test]
async fn typed_text_never_reaches_the_saved_graph() {
    let screen = |label: &str| {
        nodes_json(
            &[row_json(label, "[100,200][900,300]", true, "app:id/field")
                .replace("\"editable\":false", "\"editable\":true")
                .replace("\"focused\":false", "\"focused\":true")],
        )
    };
    let next = nodes_json(&[
        row_json("Welcome", "[100,200][900,300]", true, "app:id/welcome"),
        row_json("Inbox", "[100,400][900,500]", true, "app:id/inbox"),
    ]);
    // For an ordinary field the graph knows that text was typed, but not which.
    for (label, step_kept) in [("Title", true), ("Password", false), ("Пароль", false)] {
        let daemon = spawn_fake_daemon(DaemonOptions {
            nodes: screen(label),
            after_touch: Some((Duration::ZERO, next.clone())),
            ..DaemonOptions::default()
        })
        .await;
        let (manager, core) = setup(&daemon).await;
        let mut args = base_args();
        args.insert("text".into(), json!("correct horse"));
        let result = core.execute_tool("android_type_text", &args).await;
        assert!(result.text.starts_with("Typed"), "{}", result.text);
        // The next screen arrives; a direct swipe records no action of its own.
        manager
            .bridge
            .client
            .inject_swipe(500, 900, 500, 100, 100, 0)
            .await
            .unwrap();
        manager.bridge.client.request_snapshot().await.unwrap();
        tokio::time::sleep(Duration::from_millis(500)).await;
        manager.flush_persisted_graph().await;
        let saved = std::fs::read_to_string(manager.storage_path()).unwrap_or_default();
        assert!(saved.contains("inbox"), "{label}: {saved}");
        assert!(!saved.contains("correct horse"), "{label}: {saved}");
        assert_eq!(saved.contains("<TYPED_TEXT>"), step_kept, "{label}");
    }
}
