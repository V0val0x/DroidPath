use std::sync::Arc;
use std::time::Duration;

use droidpath_core::{
    AgenticFeedbackBuilder, DaemonCommand, DaemonEndpointConfiguration, DaemonTcpClient,
    DroidPathAdbRunner, DroidPathHttpServer, DroidPathManager, DroidPathMcpServerCore,
    NdjsonWireCodec, ShadowTreeIndex, ShadowUINode, ToolSchemaExporter, ToolSchemaFormat,
    WireCodec, WireMessage,
};
use serde_json::{json, Map, Value};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{TcpListener, TcpStream};

fn sample_node(
    node_id: i64,
    text: &str,
    resource_id: &str,
    clickable: bool,
    scrollable: bool,
    x: i32,
    y: i32,
) -> ShadowUINode {
    ShadowUINode {
        index: node_id as i32,
        text: text.to_string(),
        resource_id: resource_id.to_string(),
        content_desc: String::new(),
        class_name: "TextView".to_string(),
        clickable,
        scrollable,
        bounds: format!("[{},{},{} ,{}]", x - 50, y - 20, x + 50, y + 20).replace(" ,", ","),
        center_x: x,
        center_y: y,
        node_id,
        parent_id: None,
        window_id: 1,
        child_index: node_id as i32,
        depth: 1,
        package_name: "com.android.settings".to_string(),
        editable: false,
        focused: false,
        checked: false,
        enabled: true,
        visible: true,
    }
}

#[tokio::test]
async fn test_standardized_tool_schemas_and_http_endpoints() {
    let openai = ToolSchemaExporter::export(ToolSchemaFormat::OpenAi);
    let anthropic = ToolSchemaExporter::export(ToolSchemaFormat::Anthropic);
    let mcp = ToolSchemaExporter::export(ToolSchemaFormat::Mcp);
    let all = ToolSchemaExporter::export(ToolSchemaFormat::All);

    let oa_arr = openai.as_array().expect("openai array");
    let an_arr = anthropic.as_array().expect("anthropic array");
    let mcp_arr = mcp["tools"].as_array().expect("mcp tools array");
    assert_eq!(oa_arr.len(), 16);
    assert_eq!(an_arr.len(), 16);
    assert_eq!(mcp_arr.len(), 16);
    assert_eq!(all["tool_count"].as_u64(), Some(16));

    for item in oa_arr {
        assert_eq!(item["type"], "function");
        assert!(item["function"]["name"]
            .as_str()
            .unwrap()
            .starts_with("android_"));
        assert_eq!(item["function"]["parameters"]["type"], "object");
    }
    for item in an_arr {
        assert!(item["name"].as_str().unwrap().starts_with("android_"));
        assert_eq!(item["input_schema"]["type"], "object");
    }

    // Verify android_get_ui_tree exposes opt-in hybrid vision parameters
    let ui_tree_an = an_arr
        .iter()
        .find(|t| t["name"] == "android_get_ui_tree")
        .expect("android_get_ui_tree schema");
    assert_eq!(
        ui_tree_an["input_schema"]["properties"]["include_vision"]["default"],
        json!(false)
    );
    assert_eq!(
        ui_tree_an["input_schema"]["properties"]["vision_max_width"]["default"],
        json!(540)
    );
    assert_eq!(
        ui_tree_an["input_schema"]["properties"]["vision_quality"]["default"],
        json!(50)
    );

    // Live HTTP /schemas endpoints with auth enforcement
    let tmp = std::env::temp_dir().join(format!(
        "droidpath_schemas_test_{}.json",
        uuid::Uuid::new_v4()
    ));
    let manager = DroidPathManager::new(0, tmp, None, DroidPathAdbRunner::default(), None, None);
    let core = Arc::new(DroidPathMcpServerCore::new(manager));
    let http = DroidPathHttpServer::new(core);
    let port = http
        .start(0, Some("secret-tok".to_string()))
        .await
        .expect("start http");

    async fn http_get(port: u16, path: &str, token: Option<&str>) -> String {
        let mut s = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
        let auth = token
            .map(|t| format!("Authorization: Bearer {t}\r\n"))
            .unwrap_or_default();
        let req = format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{auth}\r\n");
        s.write_all(req.as_bytes()).await.unwrap();
        let mut resp = Vec::new();
        s.read_to_end(&mut resp).await.unwrap();
        String::from_utf8_lossy(&resp).into_owned()
    }

    let unauth = http_get(port, "/schemas/openai.json", None).await;
    assert!(unauth.starts_with("HTTP/1.1 401 Unauthorized"));

    let oa_resp = http_get(port, "/schemas/openai.json", Some("secret-tok")).await;
    assert!(oa_resp.starts_with("HTTP/1.1 200 OK"));
    let body = oa_resp.split("\r\n\r\n").nth(1).unwrap();
    let parsed: Value = serde_json::from_str(body).unwrap();
    assert_eq!(parsed, openai);

    let an_resp = http_get(port, "/schemas/anthropic.json", Some("secret-tok")).await;
    assert!(an_resp.starts_with("HTTP/1.1 200 OK"));
    let parsed_an: Value = serde_json::from_str(an_resp.split("\r\n\r\n").nth(1).unwrap()).unwrap();
    assert_eq!(parsed_an, anthropic);

    let all_resp = http_get(port, "/schemas", Some("secret-tok")).await;
    assert!(all_resp.starts_with("HTTP/1.1 200 OK"));
    let parsed_all: Value =
        serde_json::from_str(all_resp.split("\r\n\r\n").nth(1).unwrap()).unwrap();
    assert_eq!(parsed_all["tool_count"], json!(16));

    http.stop().await;
    assert!(http.bound_addr().await.is_none());
    assert_eq!(http.port().await, 0);
}

#[tokio::test]
async fn test_hybrid_vision_wire_codec_and_flag_secure_blocking() {
    let codec = NdjsonWireCodec::new();
    let encoded = codec
        .encode_command(DaemonCommand::CaptureVision {
            id: 7,
            max_width: 9999,
            quality: 5,
        })
        .unwrap();
    assert_eq!(
        String::from_utf8(encoded).unwrap(),
        "{\"cmd\":\"capture_vision\",\"id\":7,\"max_width\":1080,\"quality\":10}\n"
    );

    let frame_json = br#"{"type":"vision_frame","id":7,"ok":true,"mime_type":"image/jpeg","width":540,"height":1170,"quality":50,"byte_length":6,"data_base64":"/9j/4AAQ","elapsed_ms":14,"ts_ms":1700000000000}"#;
    let decoded = codec.decode_frame(frame_json).unwrap();
    match decoded {
        WireMessage::VisionFrame(f) => {
            assert_eq!(f.id, 7);
            assert!(f.ok);
            assert_eq!(f.width, 540);
            assert_eq!(f.data_base64.as_deref(), Some("/9j/4AAQ"));
        }
        other => panic!("expected VisionFrame, got {other:?}"),
    }

    // Live mock loopback daemon supporting hybrid_vision
    let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let capture_calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let capture_calls_srv = Arc::clone(&capture_calls);

    let server_task = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        let (reader, mut writer) = stream.into_split();
        writer
            .write_all(
                b"{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\"sdk_int\":34,\"device_model\":\"Pixel\",\"pid\":100,\"capabilities\":[\"input\",\"hybrid_vision\"]}\n",
            )
            .await
            .unwrap();
        let snapshot_a: &[u8] = b"{\"type\":\"snapshot\",\"seq\":1,\"ts_ms\":1000,\"reason\":\"initial\",\"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":false,\"node_count\":1,\"nodes\":[{\"index\":0,\"text\":\"Display\",\"resource_id\":\"com.android.settings:id/title\",\"content_desc\":\"\",\"class\":\"TextView\",\"clickable\":true,\"scrollable\":false,\"bounds\":\"[0,100][1080,220]\",\"center_x\":540,\"center_y\":160,\"node_id\":1,\"parent_id\":null,\"window_id\":1,\"child_index\":0,\"depth\":1,\"package_name\":\"com.android.settings\",\"editable\":false,\"focused\":false,\"checked\":false,\"enabled\":true,\"visible\":true}]}\n";
        writer.write_all(snapshot_a).await.unwrap();
        writer.flush().await.unwrap();
        let snapshot_template = String::from_utf8(snapshot_a.to_vec()).unwrap();
        let mut next_seq: u64 = 1;

        let mut lines = BufReader::new(reader).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            if line.contains("\"cmd\":\"snapshot\"") {
                // A forced refresh gets a newer sequence number, which is what
                // android_get_ui_tree must wait for instead of serving the cache.
                tokio::time::sleep(Duration::from_millis(300)).await;
                next_seq += 1;
                let text = if next_seq == 2 { "Wi-Fi" } else { "Display" };
                let msg = snapshot_template
                    .replace("\"seq\":1", &format!("\"seq\":{next_seq}"))
                    .replace("\"reason\":\"initial\"", "\"reason\":\"refresh\"")
                    .replace("\"text\":\"Display\"", &format!("\"text\":\"{text}\""));
                writer.write_all(msg.as_bytes()).await.unwrap();
                writer.flush().await.unwrap();
            }
            if line.contains("\"capture_vision\"") {
                capture_calls_srv.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                let v: Value = serde_json::from_str(&line).unwrap();
                let id = v["id"].as_u64().unwrap();
                let resp = format!(
                    "{{\"type\":\"vision_frame\",\"id\":{id},\"ok\":true,\"mime_type\":\"image/jpeg\",\"width\":540,\"height\":1170,\"quality\":45,\"byte_length\":6,\"data_base64\":\"/9j/4AAQ\",\"elapsed_ms\":12,\"ts_ms\":1005}}\n"
                );
                writer.write_all(resp.as_bytes()).await.unwrap();
                writer.flush().await.unwrap();
            }
        }
    });

    let tmp = std::env::temp_dir().join(format!(
        "droidpath_vision_test_{}.json",
        uuid::Uuid::new_v4()
    ));
    let manager = DroidPathManager::new(port, tmp, None, DroidPathAdbRunner::default(), None, None);
    manager.ensure_started(Some("mock-serial"), false).await;
    assert!(
        manager
            .bridge
            .client
            .wait_for_hello(Duration::from_secs(2))
            .await
    );
    assert!(manager.bridge.ensure_shadow_stream_ready(2.0, 15.0).await);

    let core = DroidPathMcpServerCore::new(Arc::clone(&manager));

    // 1) Default include_vision=false returns plain node array (1 text block, no image)
    let mut args = Map::new();
    args.insert("device_serial".to_string(), json!("mock-serial"));
    let res_plain = core.execute_tool("android_get_ui_tree", &args).await;
    assert!(!res_plain.is_error);
    let plain_json = res_plain.to_json_value();
    assert_eq!(plain_json["content"].as_array().unwrap().len(), 1);
    assert_eq!(capture_calls.load(std::sync::atomic::Ordering::SeqCst), 0);
    // The daemon answered the forced snapshot 300 ms later with seq 2, so the
    // tool must return that screen, not the cached first one.
    let plain_text = res_plain.text.clone();
    assert!(
        serde_json::from_str::<Value>(&plain_text)
            .unwrap()
            .is_array(),
        "a fresh tree keeps the plain array shape: {plain_text}"
    );
    assert!(
        plain_text.contains("Wi-Fi") && !plain_text.contains("Display"),
        "android_get_ui_tree served the stale screen: {plain_text}"
    );

    // 2) Opt-in include_vision=true returns multimodal [text, image] blocks
    let mut args_vis = Map::new();
    args_vis.insert("device_serial".to_string(), json!("mock-serial"));
    args_vis.insert("include_vision".to_string(), json!(true));
    args_vis.insert("vision_quality".to_string(), json!(45));
    let res_vis = core.execute_tool("android_get_ui_tree", &args_vis).await;
    assert!(!res_vis.is_error);
    let vis_json = res_vis.to_json_value();
    let blocks = vis_json["content"].as_array().unwrap();
    assert_eq!(blocks.len(), 2);
    assert_eq!(blocks[0]["type"], "text");
    assert_eq!(blocks[1]["type"], "image");
    assert_eq!(blocks[1]["mimeType"], "image/jpeg");
    assert_eq!(blocks[1]["data"], "/9j/4AAQ");
    assert_eq!(capture_calls.load(std::sync::atomic::Ordering::SeqCst), 1);

    // 3) FLAG_SECURE active strictly blocks vision capture without calling daemon
    manager
        .bridge
        .dom_state
        .handle_message(WireMessage::SecureScreen(
            droidpath_core::WireSecureScreenPayload {
                code: "SECURE_SCREEN_ACTIVE".to_string(),
                active: true,
                reason: "flag_secure".to_string(),
                active_package: "com.bank.app".to_string(),
                timestamp_ms: 2000,
            },
        ))
        .await;
    let res_sec = core.execute_tool("android_get_ui_tree", &args_vis).await;
    assert!(!res_sec.is_error);
    let sec_json = res_sec.to_json_value();
    assert_eq!(sec_json["content"].as_array().unwrap().len(), 1);
    let sec_payload: Value = serde_json::from_str(&res_sec.text).unwrap();
    assert_eq!(sec_payload["vision"]["included"], json!(false));
    assert_eq!(
        sec_payload["vision"]["blocked_reason"],
        json!("FLAG_SECURE")
    );
    // Still 1 — never sent capture_vision to daemon while FLAG_SECURE!
    assert_eq!(capture_calls.load(std::sync::atomic::Ordering::SeqCst), 1);

    manager.stop().await;
    server_task.abort();
}

#[test]
fn test_agentic_feedback_delta_ranking_pii_redaction_and_secure_masking() {
    let prev = ShadowTreeIndex::new(
        1,
        1000,
        "com.android.settings".to_string(),
        1,
        vec![
            sample_node(
                1,
                "Network & internet",
                "com.android.settings:id/net",
                true,
                false,
                540,
                300,
            ),
            sample_node(
                2,
                "Display",
                "com.android.settings:id/display",
                true,
                false,
                540,
                500,
            ),
        ],
    );
    let curr = ShadowTreeIndex::new(
        2,
        1100,
        "com.android.settings".to_string(),
        1,
        vec![
            sample_node(
                2,
                "Display & brightness",
                "com.android.settings:id/display",
                true,
                true,
                540,
                500,
            ),
            sample_node(
                3,
                "Night Light",
                "com.android.settings:id/night_light",
                true,
                false,
                540,
                700,
            ),
            sample_node(
                4,
                "OTP code 482910 for card 4532 0151 1283 0366",
                "com.android.settings:id/banner",
                false,
                false,
                540,
                900,
            ),
        ],
    );

    let fb = AgenticFeedbackBuilder::build(
        "element_not_found",
        Some("Night Mode"),
        Some(&prev),
        Some(&curr),
        false,
    );
    assert_eq!(fb.failure_code, "element_not_found");
    assert!(!fb.is_secure_screen);
    assert!(fb.scrollable_available);
    assert_eq!(fb.closest_candidates[0].label, "Night Light");

    let delta = fb.screen_delta.as_ref().expect("screen delta");
    assert_eq!(delta.removed_count, 1);
    assert_eq!(delta.added_count, 2);
    assert_eq!(delta.updated_count, 1);

    // Ensure zero PII leakage in candidates and changed_nodes
    let serialized = serde_json::to_string(&fb).unwrap();
    assert!(
        !serialized.contains("482910"),
        "OTP leaked in feedback: {serialized}"
    );
    assert!(
        !serialized.contains("4532 0151"),
        "Card PAN leaked in feedback: {serialized}"
    );

    // Ensure FLAG_SECURE suppresses all candidates & delta
    let sec_fb = AgenticFeedbackBuilder::build(
        "route_deviation",
        Some("Pay"),
        Some(&prev),
        Some(&curr),
        true,
    );
    assert!(sec_fb.is_secure_screen);
    assert!(sec_fb.closest_candidates.is_empty());
    assert!(sec_fb.screen_delta.is_none());
}

#[test]
fn test_static_schema_files_match_exporter_without_drift() {
    let repo_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .parent()
        .unwrap();
    let checks = [
        ("schemas/openai-tools.json", ToolSchemaFormat::OpenAi),
        ("schemas/anthropic-tools.json", ToolSchemaFormat::Anthropic),
        ("schemas/mcp-tools.json", ToolSchemaFormat::Mcp),
        (
            "packages/droidpath-cli/assets/schemas/openai-tools.json",
            ToolSchemaFormat::OpenAi,
        ),
        (
            "packages/droidpath-cli/assets/schemas/anthropic-tools.json",
            ToolSchemaFormat::Anthropic,
        ),
        (
            "packages/droidpath-cli/assets/schemas/mcp-tools.json",
            ToolSchemaFormat::Mcp,
        ),
    ];
    for (rel, fmt) in checks {
        let path = repo_root.join(rel);
        let raw = std::fs::read_to_string(&path)
            .unwrap_or_else(|e| panic!("Failed to read {}: {e}", path.display()));
        let on_disk: Value = serde_json::from_str(&raw).expect("valid json");
        let live = ToolSchemaExporter::export(fmt);
        assert_eq!(
            on_disk, live,
            "Static schema file {rel} drifted from ToolSchemaExporter"
        );
    }
}

#[test]
fn test_headless_ephemeral_port_allocation() {
    let p1 = DroidPathAdbRunner::allocate_ephemeral_port().expect("ephemeral port 1");
    let p2 = DroidPathAdbRunner::allocate_ephemeral_port().expect("ephemeral port 2");
    assert!(p1 >= 1024);
    assert!(p2 >= 1024);
    let _cfg = DaemonEndpointConfiguration::new("127.0.0.1", p1);
    let _client = DaemonTcpClient::new(_cfg);
}

#[tokio::test]
async fn test_http_bind_host_loopback_default_and_auth_gated_container_bind() {
    assert!(DroidPathHttpServer::is_loopback_bind_host("127.0.0.1"));
    assert!(DroidPathHttpServer::is_loopback_bind_host("::1"));
    assert!(DroidPathHttpServer::is_loopback_bind_host("[::1]"));
    assert!(DroidPathHttpServer::is_loopback_bind_host("localhost"));
    assert!(!DroidPathHttpServer::is_loopback_bind_host("0.0.0.0"));
    assert!(!DroidPathHttpServer::is_loopback_bind_host("::"));
    assert!(!DroidPathHttpServer::is_loopback_bind_host("172.17.0.2"));
    assert!(!DroidPathHttpServer::is_loopback_bind_host(""));

    let tmp = std::env::temp_dir().join(format!(
        "droidpath_bind_host_test_{}.json",
        uuid::Uuid::new_v4()
    ));
    let manager = DroidPathManager::new(0, tmp, None, DroidPathAdbRunner::default(), None, None);
    let core = Arc::new(DroidPathMcpServerCore::new(manager));
    let http = DroidPathHttpServer::new(core);

    // 1. Default start() binds strict 127.0.0.1 loopback without requiring an auth token.
    let loopback_port = http.start(0, None).await.expect("default loopback start");
    let bound = http.bound_addr().await.expect("bound addr");
    assert_eq!(
        bound.ip(),
        std::net::IpAddr::V4(std::net::Ipv4Addr::LOCALHOST)
    );
    assert_eq!(bound.port(), loopback_port);

    // 2. Non-loopback bind without auth token (or whitespace-only token) is refused.
    let err_no_tok = http
        .start_on("0.0.0.0", 0, None)
        .await
        .expect_err("non-loopback without token must fail");
    assert_eq!(err_no_tok.kind(), std::io::ErrorKind::PermissionDenied);

    let err_blank_tok = http
        .start_on("0.0.0.0", 0, Some("   ".to_string()))
        .await
        .expect_err("non-loopback with blank token must fail");
    assert_eq!(err_blank_tok.kind(), std::io::ErrorKind::PermissionDenied);

    // 3. Invalid bind host strings are rejected.
    let err_empty = http
        .start_on("   ", 0, Some("tok".to_string()))
        .await
        .expect_err("empty bind host must fail");
    assert_eq!(err_empty.kind(), std::io::ErrorKind::InvalidInput);

    let err_bracket = http
        .start_on("[::1", 0, Some("tok".to_string()))
        .await
        .expect_err("malformed bracketed host must fail");
    assert_eq!(err_bracket.kind(), std::io::ErrorKind::InvalidInput);

    // 4. Auth-gated 0.0.0.0 container bind succeeds and enforces Bearer auth + Host check.
    let container_port = http
        .start_on("0.0.0.0", 0, Some("container-secret".to_string()))
        .await
        .expect("auth-gated 0.0.0.0 bind");
    let container_bound = http.bound_addr().await.expect("container bound addr");
    assert_eq!(
        container_bound.ip(),
        std::net::IpAddr::V4(std::net::Ipv4Addr::UNSPECIFIED)
    );
    assert_eq!(container_bound.port(), container_port);

    async fn raw_get(port: u16, host: &str, token: Option<&str>) -> String {
        let mut s = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
        let auth = token
            .map(|t| format!("Authorization: Bearer {t}\r\n"))
            .unwrap_or_default();
        let req = format!("GET /health HTTP/1.1\r\nHost: {host}\r\n{auth}\r\n");
        s.write_all(req.as_bytes()).await.unwrap();
        let mut resp = Vec::new();
        s.read_to_end(&mut resp).await.unwrap();
        String::from_utf8_lossy(&resp).into_owned()
    }

    let unauth = raw_get(container_port, &format!("127.0.0.1:{container_port}"), None).await;
    assert!(unauth.starts_with("HTTP/1.1 401 Unauthorized"));

    let bad_host = raw_get(container_port, "evil.example.com", Some("container-secret")).await;
    assert!(bad_host.starts_with("HTTP/1.1 403 Forbidden"));

    let ok = raw_get(
        container_port,
        &format!("127.0.0.1:{container_port}"),
        Some("container-secret"),
    )
    .await;
    assert!(ok.starts_with("HTTP/1.1 200 OK"));

    http.stop().await;
    assert!(http.bound_addr().await.is_none());
    assert_eq!(http.port().await, 0);
}

#[tokio::test]
async fn test_tap_element_returns_feedback_when_shadow_dom_fresh_without_uiautomator_fallback() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let server_task = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        let (reader, mut writer) = stream.into_split();
        writer
            .write_all(
                b"{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\"sdk_int\":34,\"device_model\":\"Pixel\",\"pid\":100,\"capabilities\":[\"input\",\"hybrid_vision\"]}\n",
            )
            .await
            .unwrap();
        writer
            .write_all(
                b"{\"type\":\"snapshot\",\"seq\":1,\"ts_ms\":1000,\"reason\":\"initial\",\"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":false,\"node_count\":1,\"nodes\":[{\"index\":0,\"text\":\"Display\",\"resource_id\":\"com.android.settings:id/title\",\"content_desc\":\"\",\"class\":\"TextView\",\"clickable\":true,\"scrollable\":false,\"bounds\":\"[0,100][1080,220]\",\"center_x\":540,\"center_y\":160,\"node_id\":1,\"parent_id\":null,\"window_id\":1,\"child_index\":0,\"depth\":1,\"package_name\":\"com.android.settings\",\"editable\":false,\"focused\":false,\"checked\":false,\"enabled\":true,\"visible\":true}]}\n",
            )
            .await
            .unwrap();
        writer.flush().await.unwrap();
        let mut lines = BufReader::new(reader).lines();
        while let Ok(Some(_)) = lines.next_line().await {}
    });

    let tmp = std::env::temp_dir().join(format!(
        "droidpath_tap_fb_test_{}.json",
        uuid::Uuid::new_v4()
    ));
    let manager = DroidPathManager::new(port, tmp, None, DroidPathAdbRunner::default(), None, None);
    manager.ensure_started(Some("mock-serial"), false).await;
    assert!(manager.bridge.ensure_shadow_stream_ready(2.0, 15.0).await);

    let core = DroidPathMcpServerCore::new(Arc::clone(&manager));
    let mut args = Map::new();
    args.insert("device_serial".to_string(), json!("mock-serial"));
    args.insert("text".to_string(), json!("__nonexistent_button__"));

    let res = core.execute_tool("android_tap_element", &args).await;
    assert!(res.is_error);
    let payload: Value = serde_json::from_str(&res.text).expect("structured json feedback");
    assert_eq!(payload["status"], json!("element_not_found"));
    assert_eq!(
        payload["feedback"]["failure_code"],
        json!("element_not_found")
    );
    assert_eq!(
        payload["feedback"]["closest_candidates"][0]["label"],
        json!("Display")
    );

    manager.stop().await;
    server_task.abort();
}

#[tokio::test]
async fn test_launch_app_validates_package_before_touching_adb() {
    let tmp = std::env::temp_dir().join(format!(
        "droidpath_launch_test_{}.json",
        uuid::Uuid::new_v4()
    ));
    let manager = DroidPathManager::new(0, tmp, None, DroidPathAdbRunner::default(), None, None);
    let core = DroidPathMcpServerCore::new(manager);
    let mut args = Map::new();

    let missing = core.execute_tool("android_launch_app", &args).await;
    assert!(missing.is_error);
    assert!(missing.text.contains("Missing 'package'"));

    args.insert(
        "package".to_string(),
        json!("com.android.settings; rm -rf /"),
    );
    let invalid = core.execute_tool("android_launch_app", &args).await;
    assert!(invalid.is_error);
    assert!(invalid.text.contains("Invalid Android package name"));

    args.insert("package".to_string(), json!("com.android.settings"));
    let ok = core.execute_tool("android_launch_app", &args).await;
    assert!(!ok.text.contains("Invalid Android package name"));

    // A hazardous package stops at the gate before any adb call.
    args.insert("package".to_string(), json!("com.pay.app"));
    let gated = core.execute_tool("android_launch_app", &args).await;
    let payload: Value = serde_json::from_str(&gated.text).unwrap();
    assert_eq!(
        payload["status"],
        json!("requires_confirmation"),
        "{}",
        gated.text
    );
}

#[tokio::test]
async fn test_get_ui_tree_marks_stale_when_refresh_times_out() {
    let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();

    let server_task = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        let (reader, mut writer) = stream.into_split();
        writer
            .write_all(
                b"{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\"sdk_int\":34,\"device_model\":\"Pixel\",\"pid\":100,\"capabilities\":[\"input\"]}\n",
            )
            .await
            .unwrap();
        writer
            .write_all(
                b"{\"type\":\"snapshot\",\"seq\":1,\"ts_ms\":1000,\"reason\":\"initial\",\"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":false,\"node_count\":1,\"nodes\":[{\"index\":0,\"text\":\"Display\",\"resource_id\":\"com.android.settings:id/title\",\"content_desc\":\"\",\"class\":\"TextView\",\"clickable\":true,\"scrollable\":false,\"bounds\":\"[0,100][1080,220]\",\"center_x\":540,\"center_y\":160,\"node_id\":1,\"parent_id\":null,\"window_id\":1,\"child_index\":0,\"depth\":1,\"package_name\":\"com.android.settings\",\"editable\":false,\"focused\":false,\"checked\":false,\"enabled\":true,\"visible\":true}]}\n",
            )
            .await
            .unwrap();
        writer.flush().await.unwrap();
        // Drain the client's snapshot request without answering it: the tool
        // must time out and mark the cached tree as stale.
        let mut lines = BufReader::new(reader).lines();
        while let Ok(Some(_)) = lines.next_line().await {}
    });

    let tmp = std::env::temp_dir().join(format!(
        "droidpath_stale_test_{}.json",
        uuid::Uuid::new_v4()
    ));
    let manager = DroidPathManager::new(port, tmp, None, DroidPathAdbRunner::default(), None, None);
    manager.ensure_started(Some("mock-serial"), false).await;
    assert!(
        manager
            .bridge
            .client
            .wait_for_hello(Duration::from_secs(2))
            .await
    );
    assert!(manager.bridge.ensure_shadow_stream_ready(2.0, 15.0).await);

    let core = DroidPathMcpServerCore::new(Arc::clone(&manager));
    let mut args = Map::new();
    args.insert("device_serial".to_string(), json!("mock-serial"));
    let res = core.execute_tool("android_get_ui_tree", &args).await;
    assert!(!res.is_error);
    let payload: Value = serde_json::from_str(&res.text).unwrap();
    assert_eq!(
        payload["stale"],
        json!(true),
        "a timed-out refresh must be marked stale: {}",
        res.text
    );
    assert!(payload["age_ms"].as_u64().is_some());
    assert_eq!(payload["nodes"].as_array().unwrap().len(), 1);
    server_task.abort();
}

#[tokio::test]
async fn test_wait_for_appears_and_times_out() {
    let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let server_task = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        let (reader, mut writer) = stream.into_split();
        writer
            .write_all(
                b"{\"type\":\"hello\",\"protocol_version\":1,\"format\":\"ndjson/1\",\"sdk_int\":34,\"device_model\":\"Pixel\",\"pid\":100,\"capabilities\":[\"input\"]}\n",
            )
            .await
            .unwrap();
        writer
            .write_all(
                b"{\"type\":\"snapshot\",\"seq\":1,\"ts_ms\":1000,\"reason\":\"initial\",\"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":false,\"node_count\":1,\"nodes\":[{\"index\":0,\"text\":\"Display\",\"resource_id\":\"com.android.settings:id/title\",\"content_desc\":\"\",\"class\":\"TextView\",\"clickable\":true,\"scrollable\":false,\"bounds\":\"[0,100][1080,220]\",\"center_x\":540,\"center_y\":160,\"node_id\":1,\"parent_id\":null,\"window_id\":1,\"child_index\":0,\"depth\":1,\"package_name\":\"com.android.settings\",\"editable\":false,\"focused\":false,\"checked\":false,\"enabled\":true,\"visible\":true}]}\n",
            )
            .await
            .unwrap();
        writer.flush().await.unwrap();
        let mut lines = BufReader::new(reader).lines();
        let mut seq = 1u64;
        while let Ok(Some(line)) = lines.next_line().await {
            if line.contains("\"cmd\":\"snapshot\"") {
                seq += 1;
                let msg = format!(
                    "{{\"type\":\"snapshot\",\"seq\":{seq},\"ts_ms\":1000,\"reason\":\"refresh\",\"package\":\"com.android.settings\",\"window_id\":1,\"secure_screen\":false,\"node_count\":1,\"nodes\":[{{\"index\":0,\"text\":\"Display\",\"resource_id\":\"com.android.settings:id/title\",\"content_desc\":\"\",\"class\":\"TextView\",\"clickable\":true,\"scrollable\":false,\"bounds\":\"[0,100][1080,220]\",\"center_x\":540,\"center_y\":160,\"node_id\":1,\"parent_id\":null,\"window_id\":1,\"package_name\":\"com.android.settings\",\"editable\":false,\"focused\":false,\"checked\":false,\"enabled\":true,\"visible\":true}}]}}\n"
                );
                writer.write_all(msg.as_bytes()).await.unwrap();
                writer.flush().await.unwrap();
            }
        }
    });

    let tmp =
        std::env::temp_dir().join(format!("droidpath_wait_test_{}.json", uuid::Uuid::new_v4()));
    let manager = DroidPathManager::new(port, tmp, None, DroidPathAdbRunner::default(), None, None);
    manager.ensure_started(Some("mock-serial"), false).await;
    assert!(
        manager
            .bridge
            .client
            .wait_for_hello(Duration::from_secs(2))
            .await
    );
    assert!(manager.bridge.ensure_shadow_stream_ready(2.0, 15.0).await);
    let core = DroidPathMcpServerCore::new(Arc::clone(&manager));

    let mut args = Map::new();
    args.insert("text".to_string(), json!("Display"));
    args.insert("device_serial".to_string(), json!("mock-serial"));
    let appeared = core.execute_tool("android_wait_for", &args).await;
    assert!(!appeared.is_error);
    let appeared_json: Value = serde_json::from_str(&appeared.text).unwrap();
    assert_eq!(appeared_json["status"], json!("appeared"));

    let mut miss = Map::new();
    miss.insert("text".to_string(), json!("NoSuchLabel"));
    miss.insert("timeout_ms".to_string(), json!(300));
    miss.insert("device_serial".to_string(), json!("mock-serial"));
    let timed_out = core.execute_tool("android_wait_for", &miss).await;
    assert!(!timed_out.is_error);
    let timed_out_json: Value = serde_json::from_str(&timed_out.text).unwrap();
    assert_eq!(timed_out_json["status"], json!("timeout"));

    server_task.abort();
}

#[tokio::test]
async fn test_long_press_validates_inputs_before_adb() {
    let tmp = std::env::temp_dir().join(format!("droidpath_lp_{}.json", uuid::Uuid::new_v4()));
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(0, tmp, None, adb, None, None);
    let core = DroidPathMcpServerCore::new(manager);
    let mut args = Map::new();

    let missing = core.execute_tool("android_long_press", &args).await;
    assert!(missing.is_error);
    assert!(missing.text.contains("Provide 'label' or both 'x' and 'y'"));

    args.insert("x".into(), json!(-5));
    args.insert("y".into(), json!(100));
    let neg = core.execute_tool("android_long_press", &args).await;
    assert!(neg.is_error && neg.text.contains("Coordinates must be >= 0"));

    args.insert("x".into(), json!(100));
    args.insert("duration_ms".into(), json!(10_000));
    let long = core.execute_tool("android_long_press", &args).await;
    assert!(
        long.is_error
            && long
                .text
                .contains("duration_ms must be between 300 and 5000")
    );
}

fn open_url_core() -> DroidPathMcpServerCore {
    let tmp = std::env::temp_dir().join(format!("droidpath_url_{}.json", uuid::Uuid::new_v4()));
    // Disabled runner: tests must never reach a real adb or phone.
    let adb = DroidPathAdbRunner::default();
    adb.set_disabled(true);
    let manager = DroidPathManager::new(0, tmp, None, adb, None, None);
    DroidPathMcpServerCore::new(manager)
}

#[tokio::test]
async fn test_open_url_validates_and_gates_before_adb() {
    let core = open_url_core();
    let mut args = Map::new();

    let missing = core.execute_tool("android_open_url", &args).await;
    assert!(missing.is_error);
    assert!(missing.text.contains("Missing 'url'"));

    for bad in ["file:///sdcard/x", "https://a.b/;reboot", "https://a.b/'x"] {
        args.insert("url".into(), json!(bad));
        let r = core.execute_tool("android_open_url", &args).await;
        assert!(r.is_error, "{bad}: {}", r.text);
        assert!(!r.text.contains("requires_confirmation"), "{bad}");
    }

    // A checkout-like URL stops at the gate before any adb call.
    args.insert(
        "url".into(),
        json!("https://shop.example.com/checkout?cart=1"),
    );
    let gated = core.execute_tool("android_open_url", &args).await;
    assert!(!gated.is_error, "{}", gated.text);
    let payload: Value = serde_json::from_str(&gated.text).unwrap();
    assert_eq!(
        payload["status"],
        json!("requires_confirmation"),
        "{}",
        gated.text
    );
    assert_eq!(payload["is_hazardous"], json!(true));
}

#[tokio::test]
async fn test_open_url_gates_on_path_or_query_keywords_not_on_host_alone() {
    let core = open_url_core();
    let gated = [
        "https://shop.example.com/checkout",
        "https://example.com/pay",
        "https://example.com/?action=buy",
        "https://example.com/%63heckout",
        "https://example.com/x?step=Billing&id=1",
        "https://example.com/my_orders/12",
        "https://example.com/cart",
        "https://example.com/plans?subscribe=1",
        "https://user:pw@example.com/purchase#top",
    ];
    for url in gated {
        let mut args = Map::new();
        args.insert("url".into(), json!(url));
        let r = core.execute_tool("android_open_url", &args).await;
        assert!(!r.is_error, "{url}: {}", r.text);
        let payload: Value = serde_json::from_str(&r.text).unwrap();
        assert_eq!(payload["status"], json!("requires_confirmation"), "{url}");
        assert!(payload["message"].is_string(), "{url}");
    }
    // Not gated: reaches the disabled adb runner instead of the confirmation gate.
    // Behaviour chosen: only path and query are inspected by the new rule, a host
    // such as payroll.example.com is not a keyword hit; a fragment is ignored too.
    let open = [
        "https://example.com/docs",
        "https://payroll.example.com/home",
        "https://example.com/docs#checkout",
        "https://example.com/dispatch?mode=orderly",
    ];
    for url in open {
        let mut args = Map::new();
        args.insert("url".into(), json!(url));
        let r = core.execute_tool("android_open_url", &args).await;
        assert!(
            r.text.contains("local adb dispatch is disabled"),
            "{url} should pass the gate, got: {}",
            r.text
        );
    }
}

#[tokio::test]
async fn test_open_url_confirmed_passes_the_gate() {
    let core = open_url_core();
    let mut args = Map::new();
    args.insert(
        "url".into(),
        json!("https://shop.example.com/checkout?cart=1"),
    );
    args.insert("confirmed".into(), json!(true));
    let r = core.execute_tool("android_open_url", &args).await;
    // The disabled runner rejects the adb call, which proves the gate was passed.
    assert!(r.is_error, "{}", r.text);
    assert!(
        r.text.contains("local adb dispatch is disabled"),
        "expected the disabled-adb error, got: {}",
        r.text
    );
    assert!(!r.text.contains("requires_confirmation"), "{}", r.text);
}

#[tokio::test]
async fn test_screen_info_is_read_only_and_stays_off_real_adb() {
    // Disabled runner: tests must never reach a real adb or phone.
    let core = open_url_core();
    let defs = DroidPathMcpServerCore::tool_definitions();
    let def = defs
        .iter()
        .find(|d| d.name == "android_get_screen_info")
        .expect("tool is listed");
    assert!(def.annotations.read_only_hint);
    assert!(!def.annotations.destructive_hint);

    let r = core
        .execute_tool("android_get_screen_info", &Map::new())
        .await;
    // The disabled runner rejects the first adb call; no hazard gating applies.
    assert!(r.is_error, "{}", r.text);
    assert!(
        r.text.contains("local adb dispatch is disabled"),
        "expected the disabled-adb error, got: {}",
        r.text
    );
    assert!(!r.text.contains("requires_confirmation"), "{}", r.text);
}

#[tokio::test]
async fn test_screen_info_in_relay_mode_needs_local_adb() {
    let core = open_url_core().with_relay_mode();
    let r = core
        .execute_tool("android_get_screen_info", &Map::new())
        .await;
    assert!(r.is_error);
    assert!(
        r.text
            .contains("android_get_screen_info needs a local adb connection"),
        "{}",
        r.text
    );
}

#[tokio::test]
async fn test_open_url_and_launch_app_in_relay_mode_return_a_clear_error() {
    let core = open_url_core().with_relay_mode();
    for (tool, key, value) in [
        ("android_open_url", "url", "https://example.com/docs"),
        ("android_launch_app", "package", "com.android.settings"),
    ] {
        let mut args = Map::new();
        args.insert(key.into(), json!(value));
        let r = core.execute_tool(tool, &args).await;
        assert!(r.is_error, "{tool}: {}", r.text);
        assert!(
            r.text
                .contains(&format!("{tool} needs a local adb connection")),
            "{tool}: {}",
            r.text
        );
        assert!(
            !r.text.contains("disabled"),
            "{tool} reached adb: {}",
            r.text
        );
    }
}

#[cfg(unix)]
#[tokio::test]
async fn test_launch_app_quotes_inner_class_activities_for_the_device_shell() {
    use std::os::unix::fs::PermissionsExt;
    let dir = std::env::temp_dir().join(format!("droidpath_adb_{}", uuid::Uuid::new_v4()));
    std::fs::create_dir_all(&dir).unwrap();
    let adb = dir.join("adb");
    let log = dir.join("calls.log");
    // Logs each call; `resolve-activity` answers with an inner-class activity.
    std::fs::write(
        &adb,
        format!(
            "#!/bin/sh\necho \"$*\" >> '{}'\ncase \"$*\" in\n  *resolve-activity*) echo 'com.video/.app.Shell$HomeActivity';;\n  *devices*) printf 'List of devices attached\\nfake-1\\tdevice\\n';;\nesac\n",
            log.display()
        ),
    )
    .unwrap();
    std::fs::set_permissions(&adb, std::fs::Permissions::from_mode(0o755)).unwrap();

    let runner = DroidPathAdbRunner::new(Some(adb));
    let manager = DroidPathManager::new(0, dir.join("graph.json"), None, runner, None, None);
    let core = DroidPathMcpServerCore::new(manager);
    let mut args = Map::new();
    args.insert("package".to_string(), json!("com.video"));
    args.insert("serial".to_string(), json!("fake-1"));
    core.execute_tool("android_launch_app", &args).await;

    let calls = std::fs::read_to_string(&log).unwrap();
    assert!(
        calls.contains("am start -W -n 'com.video/.app.Shell$HomeActivity'"),
        "{calls}"
    );
    let _ = std::fs::remove_dir_all(&dir);
}

/// A core on a fake adb that logs each call and answers `settings get` with
/// `answer`. Nothing here can reach a real adb or phone.
#[cfg(unix)]
fn settings_core(answer: &str) -> (DroidPathMcpServerCore, std::path::PathBuf) {
    use std::os::unix::fs::PermissionsExt;
    let dir = std::env::temp_dir().join(format!("droidpath_set_{}", uuid::Uuid::new_v4()));
    std::fs::create_dir_all(&dir).unwrap();
    let adb = dir.join("adb");
    std::fs::write(
        &adb,
        format!(
            "#!/bin/sh\necho \"$*\" >> '{}'\ncase \"$*\" in\n  *'settings get'*) echo '{answer}';;\n  *devices*) printf 'List of devices attached\\nfake-1\\tdevice\\n';;\nesac\n",
            dir.join("calls.log").display()
        ),
    )
    .unwrap();
    std::fs::set_permissions(&adb, std::fs::Permissions::from_mode(0o755)).unwrap();
    let runner = DroidPathAdbRunner::new(Some(adb));
    let manager = DroidPathManager::new(0, dir.join("graph.json"), None, runner, None, None);
    (DroidPathMcpServerCore::new(manager), dir)
}

#[cfg(unix)]
#[tokio::test]
async fn test_get_setting_reads_the_stored_value_of_the_chosen_device() {
    for (key, namespace, answer, value, on) in [
        ("bluetooth_on", "global", "1", json!("1"), json!(true)),
        ("wifi_on", "global", "0", json!("0"), json!(false)),
        (
            "airplane_mode_on",
            "global",
            "null",
            json!(null),
            json!(null),
        ),
        (
            "screen_brightness",
            "system",
            "102",
            json!("102"),
            json!(null),
        ),
    ] {
        let (core, dir) = settings_core(answer);
        let mut args = Map::new();
        args.insert("key".into(), json!(key));
        args.insert("device_serial".into(), json!("fake-2"));
        let r = core.execute_tool("android_get_setting", &args).await;
        assert!(!r.is_error, "{key}: {}", r.text);
        assert_eq!(
            serde_json::from_str::<Value>(&r.text).unwrap(),
            json!({"key": key, "value": value, "on": on, "device": "fake-2"})
        );
        // One adb call, a read, and no daemon was started for it.
        let calls = std::fs::read_to_string(dir.join("calls.log")).unwrap();
        assert_eq!(
            calls,
            format!("-s fake-2 shell settings get {namespace} {key}\n")
        );
        let _ = std::fs::remove_dir_all(&dir);
    }
}

#[cfg(unix)]
#[tokio::test]
async fn test_get_setting_refuses_everything_outside_the_allow_list_before_adb() {
    let (core, dir) = settings_core("private");
    for key in [
        json!("android_id"),
        json!("bluetooth_on; settings put global wifi_on 0"),
        json!("$(reboot)"),
        json!("bluetooth_on 1"),
        json!("BLUETOOTH_ON"),
        json!(""),
        json!(1),
        json!(["bluetooth_on"]),
        json!(null),
    ] {
        let mut args = Map::new();
        args.insert("key".into(), key.clone());
        // `confirmed` opens nothing here.
        args.insert("confirmed".into(), json!(true));
        let r = core.execute_tool("android_get_setting", &args).await;
        assert!(r.is_error, "{key}: {}", r.text);
        assert_eq!(
            r.text,
            "'key' must be one of: bluetooth_on, wifi_on, airplane_mode_on, screen_brightness."
        );
    }
    let mut args = Map::new();
    args.insert("key".into(), json!("wifi_on"));
    args.insert("device_serial".into(), json!("a; reboot"));
    let r = core.execute_tool("android_get_setting", &args).await;
    assert!(r.is_error, "{}", r.text);
    assert!(
        !dir.join("calls.log").exists(),
        "a refused call reached adb"
    );

    // Output that is no stored number is not passed on.
    args.insert("device_serial".into(), json!("fake-1"));
    let r = core.execute_tool("android_get_setting", &args).await;
    assert!(r.is_error, "{}", r.text);
    assert!(!r.text.contains("private"), "{}", r.text);
    let _ = std::fs::remove_dir_all(&dir);
}

#[tokio::test]
async fn test_get_setting_is_read_only_and_needs_local_adb() {
    let defs = DroidPathMcpServerCore::tool_definitions();
    let def = defs
        .iter()
        .find(|d| d.name == "android_get_setting")
        .expect("tool is listed");
    assert!(def.annotations.read_only_hint && !def.annotations.destructive_hint);
    assert!(def.input_schema["properties"].get("confirmed").is_none());

    let mut args = Map::new();
    args.insert("key".into(), json!("wifi_on"));
    let disabled = open_url_core()
        .execute_tool("android_get_setting", &args)
        .await;
    assert!(disabled.is_error);
    assert!(
        disabled.text.contains("local adb dispatch is disabled"),
        "{}",
        disabled.text
    );
    let relay = open_url_core()
        .with_relay_mode()
        .execute_tool("android_get_setting", &args)
        .await;
    assert!(relay.is_error);
    assert_eq!(
        relay.text,
        "android_get_setting needs a local adb connection"
    );
}
