//! Argument validation, timeout and hazard-gate coverage for
//! `android_launch_app`, `android_wait_for` and `android_set_slider`,
//! driven through a small fake TCP daemon. No device is involved.

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use droidpath_core::mcp::SettleConfig;
use droidpath_core::{DroidPathAdbRunner, DroidPathManager, DroidPathMcpServerCore};
use serde_json::{json, Map, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpListener;

const SERIAL: &str = "mock-serial";

fn node(text: &str, content_desc: &str, resource_id: &str, bounds: &str) -> Value {
    json!({
        "index": 0, "text": text, "resource_id": resource_id,
        "content_desc": content_desc, "class": "SeekBar",
        "clickable": true, "scrollable": false, "bounds": bounds,
        "center_x": 200, "center_y": 450, "node_id": 1, "parent_id": null,
        "window_id": 1, "child_index": 0, "depth": 1,
        "package_name": "com.android.settings", "editable": false,
        "focused": false, "checked": false, "enabled": true, "visible": true
    })
}

fn frame(seq: u64, nodes: &[Value]) -> String {
    format!(
        "{{\"type\":\"snapshot\",\"seq\":{seq},\"ts_ms\":{},\"reason\":\"initial\",\
         \"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":false,\
         \"node_count\":{},\"nodes\":{}}}\n",
        1000 + seq,
        nodes.len(),
        Value::Array(nodes.to_vec())
    )
}

struct Fake {
    port: u16,
    received: Arc<Mutex<Vec<Value>>>,
}

impl Fake {
    fn named(&self, cmd: &str) -> Vec<Value> {
        let all = self.received.lock().unwrap();
        all.iter().filter(|v| v["cmd"] == cmd).cloned().collect()
    }
}

async fn spawn(nodes: Vec<Value>) -> Fake {
    let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let received = Arc::new(Mutex::new(Vec::new()));
    let log = Arc::clone(&received);
    tokio::spawn(async move {
        let Ok((socket, _)) = listener.accept().await else {
            return;
        };
        let (read, mut write) = socket.into_split();
        let hello = "{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\
                     \"sdk_int\":34,\"device_model\":\"Fake\",\"pid\":1,\
                     \"capabilities\":[\"input\"]}\n";
        let _ = write.write_all(hello.as_bytes()).await;
        let mut seq = 1;
        let _ = write.write_all(frame(seq, &nodes).as_bytes()).await;
        let mut lines = BufReader::new(read).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            let Ok(value) = serde_json::from_str::<Value>(&line) else {
                continue;
            };
            let cmd = value["cmd"].as_str().unwrap_or("").to_string();
            let id = value["id"].as_u64().unwrap_or(0);
            log.lock().unwrap().push(value);
            let reply = match cmd.as_str() {
                "snapshot" => {
                    seq += 1;
                    Some(frame(seq, &nodes))
                }
                "tap" | "swipe" => Some(format!(
                    "{{\"type\":\"input_result\",\"id\":{id},\"cmd\":\"{cmd}\",\
                     \"ok\":true,\"elapsed_ms\":2,\"ts_ms\":1000}}\n"
                )),
                _ => None,
            };
            if let Some(reply) = reply {
                let _ = write.write_all(reply.as_bytes()).await;
            }
        }
    });
    Fake { port, received }
}

async fn core_for(fake: &Fake) -> DroidPathMcpServerCore {
    let tmp = std::env::temp_dir().join(format!("droidpath_lws_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(fake.port, tmp, None, adb, None, None);
    manager.ensure_started(Some(SERIAL), false).await;
    assert!(
        manager
            .bridge
            .client
            .wait_for_hello(Duration::from_secs(2))
            .await
    );
    DroidPathMcpServerCore::new(Arc::clone(&manager))
        .with_relay_mode()
        .with_settle(SettleConfig {
            first_change: Duration::from_millis(60),
            quiet: Duration::from_millis(20),
            quiet_sparse: Duration::from_millis(20),
            max: Duration::from_millis(400),
        })
}

fn args(pairs: Value) -> Map<String, Value> {
    let mut map = Map::new();
    map.insert("device_serial".into(), json!(SERIAL));
    map.extend(pairs.as_object().unwrap().clone());
    map
}

fn status(text: &str) -> Value {
    serde_json::from_str::<Value>(text).unwrap_or_default()["status"].clone()
}

fn slider() -> Value {
    node("Brightness", "", "android:id/seekbar", "[100,400][300,500]")
}

// ---------------------------------------------------------------- set_slider

#[tokio::test]
async fn set_slider_reaches_both_ends_and_finds_by_every_selector() {
    let fake = spawn(vec![node(
        "Brightness",
        "Volume slider",
        "android:id/seekbar",
        "[100,400][300,500]",
    )])
    .await;
    let core = core_for(&fake).await;

    // (selector, fraction, expected target x)
    let cases = [
        (json!({"text": "Brightness"}), 0.0, 100),
        (json!({"resource_id": "android:id/seekbar"}), 1.0, 300),
        (json!({"content_desc": "Volume slider"}), 0.25, 150),
    ];
    for (selector, fraction, expected_x) in cases {
        let before = fake.named("swipe").len();
        let mut call = args(selector.clone());
        call.insert("fraction".into(), json!(fraction));
        let result = core.execute_tool("android_set_slider", &call).await;
        assert!(!result.is_error, "{selector}: {}", result.text);
        let payload: Value = serde_json::from_str(&result.text).unwrap();
        assert_eq!(payload["x"], json!(expected_x), "{selector}");
        let swipes = fake.named("swipe");
        assert_eq!(swipes.len(), before + 1, "{selector}");
        assert_eq!(swipes[before]["x2"], json!(expected_x + 1), "{selector}");
    }
}

#[tokio::test]
async fn set_slider_by_content_desc_finds_a_slider_that_exposes_the_label_as_text() {
    // The compact screen prints one label and not which field it came from.
    let fake = spawn(vec![slider()]).await;
    let core = core_for(&fake).await;
    let call = args(json!({"content_desc": "Brightness", "fraction": 0.5}));
    let result = core.execute_tool("android_set_slider", &call).await;
    assert!(!result.is_error, "{}", result.text);
    assert_eq!(fake.named("swipe").len(), 1);
}

#[tokio::test]
async fn set_slider_rejects_bad_arguments_without_touching_the_screen() {
    let fake = spawn(vec![slider()]).await;
    let core = core_for(&fake).await;

    let bad = [
        json!({"text": "Brightness", "fraction": -0.1}),
        json!({"text": "Brightness", "fraction": 1.01}),
        json!({"text": "Brightness", "fraction": "half"}),
        json!({"text": "Brightness"}),
        json!({"fraction": 0.5}),
    ];
    for call in bad {
        let result = core
            .execute_tool("android_set_slider", &args(call.clone()))
            .await;
        assert!(result.is_error, "{call}: {}", result.text);
    }
    let missing = core
        .execute_tool(
            "android_set_slider",
            &args(json!({"text": "NoSuchSlider", "fraction": 0.5})),
        )
        .await;
    assert!(missing.is_error, "{}", missing.text);
    assert!(missing.text.contains("not found"), "{}", missing.text);
    // What is on screen instead, so that the next call can be right.
    assert!(missing.text.contains("Brightness"), "{}", missing.text);
    assert!(fake.named("swipe").is_empty());
}

#[tokio::test]
async fn set_slider_with_unusable_bounds_is_an_error_not_a_swipe() {
    let fake = spawn(vec![node(
        "Brightness",
        "",
        "android:id/seekbar",
        "[300,400][100,500]",
    )])
    .await;
    let core = core_for(&fake).await;
    let result = core
        .execute_tool(
            "android_set_slider",
            &args(json!({"text": "Brightness", "fraction": 0.5})),
        )
        .await;
    assert!(result.is_error, "{}", result.text);
    assert!(result.text.contains("Cannot compute"), "{}", result.text);
    assert!(fake.named("swipe").is_empty());
}

#[tokio::test]
async fn set_slider_hazard_gate_blocks_until_confirmed() {
    let fake = spawn(vec![node(
        "Slide to pay",
        "",
        "app:id/pay_slider",
        "[100,400][300,500]",
    )])
    .await;
    let core = core_for(&fake).await;
    let call = args(json!({"text": "Slide to pay", "fraction": 1.0}));

    let blocked = core.execute_tool("android_set_slider", &call).await;
    assert_eq!(
        status(&blocked.text),
        json!("requires_confirmation"),
        "{}",
        blocked.text
    );
    assert!(fake.named("swipe").is_empty());

    let mut confirmed = call.clone();
    confirmed.insert("confirmed".into(), json!(true));
    let done = core.execute_tool("android_set_slider", &confirmed).await;
    assert!(!done.is_error, "{}", done.text);
    assert_eq!(fake.named("swipe").len(), 1);
}

// ------------------------------------------------------------------ wait_for

#[tokio::test]
async fn wait_for_matches_content_desc_and_reports_disappeared() {
    let fake = spawn(vec![node(
        "",
        "Close dialog",
        "app:id/close",
        "[0,0][100,100]",
    )])
    .await;
    let core = core_for(&fake).await;

    let seen = core
        .execute_tool("android_wait_for", &args(json!({"content_desc": "close"})))
        .await;
    assert_eq!(status(&seen.text), json!("appeared"), "{}", seen.text);

    let gone = core
        .execute_tool(
            "android_wait_for",
            &args(json!({"text": "Spinner", "state": "disappeared"})),
        )
        .await;
    assert_eq!(status(&gone.text), json!("disappeared"), "{}", gone.text);

    // Still on screen, so waiting for it to vanish times out.
    let stays = core
        .execute_tool(
            "android_wait_for",
            &args(
                json!({"content_desc": "Close dialog", "state": "disappeared", "timeout_ms": 300}),
            ),
        )
        .await;
    assert_eq!(status(&stays.text), json!("timeout"), "{}", stays.text);
    assert_eq!(
        serde_json::from_str::<Value>(&stays.text).unwrap()["matched"],
        json!(true)
    );
}

#[tokio::test]
async fn wait_for_without_a_query_is_an_error() {
    let fake = spawn(vec![slider()]).await;
    let core = core_for(&fake).await;
    for call in [
        json!({}),
        json!({"text": "   "}),
        json!({"content_desc": ""}),
    ] {
        let result = core
            .execute_tool("android_wait_for", &args(call.clone()))
            .await;
        assert!(result.is_error, "{call}: {}", result.text);
        assert!(
            result.text.contains("'text' or 'content_desc'"),
            "{}",
            result.text
        );
    }
}

#[tokio::test]
async fn wait_for_clamps_a_negative_timeout_instead_of_hanging() {
    let fake = spawn(vec![slider()]).await;
    let core = core_for(&fake).await;
    for timeout in [-5000, 0] {
        let started = Instant::now();
        let result = core
            .execute_tool(
                "android_wait_for",
                &args(json!({"text": "NoSuchLabel", "timeout_ms": timeout})),
            )
            .await;
        assert_eq!(status(&result.text), json!("timeout"), "{}", result.text);
        let payload: Value = serde_json::from_str(&result.text).unwrap();
        assert_eq!(payload["timeout_ms"], json!(100));
        assert!(started.elapsed() < Duration::from_secs(3), "{timeout}");
    }
}

// ---------------------------------------------------------------- launch_app

#[tokio::test]
async fn launch_app_rejects_blank_and_malformed_packages() {
    let tmp = std::env::temp_dir().join(format!("droidpath_lws_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let core = DroidPathMcpServerCore::new(DroidPathManager::new(0, tmp, None, adb, None, None));

    for blank in ["", "   "] {
        let mut call = Map::new();
        call.insert("package".into(), json!(blank));
        let result = core.execute_tool("android_launch_app", &call).await;
        assert!(result.is_error);
        assert!(
            result.text.contains("Missing 'package'"),
            "{:?}: {}",
            blank,
            result.text
        );
    }
    for bad in [
        "settings",
        "com..x",
        "com.android settings",
        "com.app/.Main",
    ] {
        let mut call = Map::new();
        call.insert("package".into(), json!(bad));
        let result = core.execute_tool("android_launch_app", &call).await;
        assert!(result.is_error, "{bad}: {}", result.text);
        assert!(
            result.text.contains("Invalid Android package"),
            "{bad}: {}",
            result.text
        );
    }
}

#[tokio::test]
async fn launch_app_hazard_gate_passes_once_confirmed() {
    let tmp = std::env::temp_dir().join(format!("droidpath_lws_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let core = DroidPathMcpServerCore::new(DroidPathManager::new(0, tmp, None, adb, None, None));

    let mut call = Map::new();
    call.insert("package".into(), json!("com.pay.app"));
    call.insert("first_page".into(), json!(true));
    let blocked = core.execute_tool("android_launch_app", &call).await;
    assert_eq!(
        status(&blocked.text),
        json!("requires_confirmation"),
        "{}",
        blocked.text
    );

    call.insert("confirmed".into(), json!(true));
    let allowed = core.execute_tool("android_launch_app", &call).await;
    // Past the gate the launch reaches adb, which is disabled in this mock
    // setup, so the real result is the adb-disabled error, not a confirmation prompt.
    assert!(allowed.is_error, "{}", allowed.text);
    assert!(
        allowed.text.contains("local adb dispatch is disabled"),
        "{}",
        allowed.text
    );
    assert!(
        !allowed.text.contains("requires_confirmation"),
        "{}",
        allowed.text
    );
}

/// A stand-in adb whose notification shade covers every app until it is collapsed.
#[cfg(unix)]
async fn launch_with_focus(covering: &str, first_page: Option<bool>) -> (Value, String) {
    use std::os::unix::fs::PermissionsExt;
    let dir = std::env::temp_dir().join(format!("droidpath_shade_{}", uuid::Uuid::new_v4()));
    std::fs::create_dir_all(&dir).unwrap();
    let (script, log) = (dir.join("adb"), dir.join("calls.log"));
    std::fs::write(
        &script,
        format!(
            "#!/bin/sh\necho \"$*\" >> '{log}'\ncase \"$*\" in\n\
             *resolve-activity*) echo 'com.notes/.Main';;\n\
             *devices*) printf 'List of devices attached\\nfake-1\\tdevice\\n';;\n\
             *'dumpsys window'*) if grep -q 'statusbar collapse' '{log}'; \
             then echo 'mCurrentFocus=Window{{1 u0 com.notes/com.notes.Main}}'; \
             else echo 'mCurrentFocus=Window{{2 u0 {covering}}}'; fi;;\nesac\n",
            log = log.display()
        ),
    )
    .unwrap();
    std::fs::set_permissions(&script, std::fs::Permissions::from_mode(0o755)).unwrap();
    let core = DroidPathMcpServerCore::new(DroidPathManager::new(
        0,
        dir.join("graph.json"),
        None,
        DroidPathAdbRunner::new(Some(script)),
        None,
        None,
    ));
    let mut call = Map::new();
    call.insert("device_serial".into(), json!("fake-1"));
    call.insert("package".into(), json!("com.notes"));
    if let Some(value) = first_page {
        call.insert("first_page".into(), json!(value));
    }
    let result = core.execute_tool("android_launch_app", &call).await;
    assert!(!result.is_error, "{}", result.text);
    let calls = std::fs::read_to_string(&log).unwrap();
    let _ = std::fs::remove_dir_all(&dir);
    (serde_json::from_str(&result.text).unwrap(), calls)
}

#[cfg(unix)]
#[tokio::test]
async fn launch_app_closes_a_notification_shade_that_covers_the_app() {
    let (payload, calls) = launch_with_focus("NotificationShade", None).await;
    assert_eq!(payload["foreground_confirmed"], json!(true), "{payload}");
    assert_eq!(calls.matches("statusbar collapse").count(), 1, "{calls}");
}

#[cfg(unix)]
#[tokio::test]
async fn launch_app_leaves_other_windows_alone() {
    let (payload, calls) = launch_with_focus("com.other/com.other.Dialog", None).await;
    assert_eq!(payload["foreground_confirmed"], json!(false), "{payload}");
    assert!(!calls.contains("statusbar"), "{calls}");
}

#[cfg(unix)]
#[tokio::test]
async fn launch_app_closes_open_pages_only_when_asked() {
    for (asked, expected) in [(None, false), (Some(false), false), (Some(true), true)] {
        let (_, calls) = launch_with_focus("com.other/com.other.Dialog", asked).await;
        assert_eq!(calls.contains("--activity-clear-task"), expected, "{calls}");
        assert!(!calls.contains("force-stop"), "{calls}");
    }
}
