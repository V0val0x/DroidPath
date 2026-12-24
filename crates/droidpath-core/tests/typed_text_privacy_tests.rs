//! Typed text never reaches `shadow_graph.json`: not from the typing action,
//! not from the text a field shows, and not from a file of an older version.

use std::path::PathBuf;
use std::sync::Arc;

use async_trait::async_trait;
use droidpath_core::*;
use serde_json::{json, Value};
use tokio::sync::Mutex;

const PKG: &str = "com.notes";
const SECRET: &str = "meet Ada at noon";

fn node(id: i64, class: &str, rid: &str, text: &str, y: i32) -> ShadowUINode {
    ShadowUINode {
        index: id as i32,
        text: text.to_string(),
        resource_id: rid.to_string(),
        content_desc: String::new(),
        class_name: class.to_string(),
        clickable: true,
        scrollable: false,
        bounds: format!("[0,{}][1000,{}]", y - 40, y + 40),
        center_x: 500,
        center_y: y,
        node_id: id,
        parent_id: None,
        window_id: 1,
        child_index: id as i32,
        depth: 1,
        package_name: PKG.to_string(),
        editable: class == "EditText",
        focused: class == "EditText",
        checked: false,
        enabled: true,
        visible: true,
    }
}

fn editor(text: &str) -> Vec<ShadowUINode> {
    vec![
        node(1, "TextView", "", "New note", 100),
        node(2, "EditText", "com.notes:id/body", text, 300),
        node(3, "Button", "com.notes:id/pin", "Pin", 500),
    ]
}

fn list() -> Vec<ShadowUINode> {
    vec![
        node(4, "TextView", "", "All notes", 100),
        node(5, "Button", "com.notes:id/add", "Add", 300),
        node(6, "Button", "com.notes:id/sort", "Sort", 500),
    ]
}

fn index(seq: u64, nodes: Vec<ShadowUINode>) -> ShadowTreeIndex {
    ShadowTreeIndex::new(seq, seq as i64 * 100, PKG, 1, nodes)
}

fn update(seq: u64, nodes: Vec<ShadowUINode>) -> ShadowDOMUpdate {
    ShadowDOMUpdate {
        inserted_count: nodes.len(),
        index: Arc::new(index(seq, nodes)),
        is_full_snapshot: true,
        updated_count: 0,
        removed_count: 0,
        event_type: None,
        event_package: None,
        is_secure_screen_active: false,
    }
}

fn snapshot(seq: u64, nodes: Vec<ShadowUINode>) -> WireMessage {
    WireMessage::Snapshot(WireSnapshotPayload {
        seq,
        timestamp_ms: seq as i64 * 100,
        reason: "test".to_string(),
        active_package: PKG.to_string(),
        active_window_id: 1,
        node_count: nodes.len(),
        nodes,
        secure_screen_active: None,
    })
}

fn hash(nodes: Vec<ShadowUINode>) -> u64 {
    ScreenLayoutHasher::default()
        .fingerprint(&index(1, nodes))
        .layout_hash
}

fn temp_graph() -> PathBuf {
    std::env::temp_dir().join(format!("droidpath-typed-{}.json", uuid::Uuid::new_v4()))
}

fn mentions_secret(text: &str) -> bool {
    // Whole words only: a random id such as "B6DB-ADA1-12E3" must not count as a leak of "Ada".
    let lower = text.to_lowercase();
    lower
        .split(|c: char| !c.is_alphanumeric())
        .any(|word| ["ada", "noon", "meet"].contains(&word))
}

#[tokio::test]
async fn neither_the_action_nor_the_field_is_exported() {
    let engine = SpatialGraphEngine::default();
    engine.process(&update(1, editor(SECRET))).await;
    engine
        .record_pending_action(AttributedUIAction::type_text(SECRET, true))
        .await;
    let edge = engine.process(&update(2, list())).await.expect("an edge");
    assert_eq!(edge.action_signature, "typeText:<TYPED_TEXT>");
    let action = edge.action.unwrap();
    assert!(action.needs_text());
    assert_eq!(action.press_enter, Some(true));

    // A tap on the filled field names the field, not its text.
    let tap =
        index(3, editor(SECRET)).attributed_tap_action(500, 300, time::OffsetDateTime::now_utc());
    assert_eq!(tap.target_description, "com.notes:id/body");
    assert_eq!(tap.selector_text, None);

    let saved = String::from_utf8(engine.export_graph_json(true).await.unwrap()).unwrap();
    assert!(!mentions_secret(&saved), "{saved}");
    assert!(saved.contains("Pin"), "{saved}");
}

#[test]
fn the_screen_hash_does_not_depend_on_what_a_field_holds() {
    assert_eq!(hash(editor("")), hash(editor(SECRET)));
    assert_ne!(hash(editor("")), hash(list()));
}

#[test]
fn words_suggested_by_the_keyboard_are_not_kept() {
    let mut nodes = editor(SECRET);
    for (id, text) in [(7, "Ada"), (8, "a")] {
        let mut key = node(id, "TextView", "", text, 1500 + id as i32 * 100);
        key.package_name = "com.google.android.inputmethod.latin".into();
        nodes.push(key);
    }
    let print = ScreenLayoutHasher::default().fingerprint(&index(1, nodes));
    let saved = format!("{:?} {:?}", print.tokens, print.sample_interactive_labels);
    assert!(!mentions_secret(&saved), "{saved}");
    assert!(print.tokens.contains("TextView||a"), "{saved}");
}

#[test]
fn clearing_a_field_stays_replayable() {
    let saved = AttributedUIAction::type_text("", false).redacted_for_storage();
    assert_eq!(saved.text_input.as_deref(), Some(""));
    assert!(!saved.needs_text());
}

/// The file as versions up to 2.6 wrote it.
fn old_graph(from: u64, to: u64) -> Value {
    let at = "2026-12-01T10:00:00Z";
    let vertex = |hash: u64, labels: Value, tokens: Value, depth: i32| {
        json!({
            "layoutHash": hash, "activePackage": PKG, "sampleInteractiveLabels": labels,
            "semanticTokens": tokens, "firstSeenAt": at, "lastSeenAt": at,
            "visitCount": 1, "discoveryDepth": depth
        })
    };
    let edge = |from: u64, to: u64, signature: &str, action: Value, hazard: Option<&str>| {
        json!({
            "id": uuid::Uuid::new_v4().to_string().to_uppercase(),
            "fromHash": from, "toHash": to, "action": action, "actionSignature": signature,
            "traversalCount": 1, "averageTransitionMs": 100.0, "isSpanningTreeEdge": false,
            "lastTraversedAt": at, "isHazardous": hazard.is_some(), "hazardReason": hazard
        })
    };
    json!({
        "rootStateHash": from,
        "currentStateHash": from,
        "vertices": [
            vertex(from, json!(["New note", SECRET, "Pin"]), json!([
                "TextView||New note",
                format!("EditText|com.notes:id/body|{SECRET}"),
                "TextView|com.google.android.inputmethod.latin:id/suggestion|noon",
                "Button|com.notes:id/pin|Pin"
            ]), 0),
            vertex(to, json!(["All notes", "Add", "Sort"]), json!([
                "TextView||All notes",
                "Button|com.notes:id/add|Add",
                "Button|com.notes:id/sort|Sort"
            ]), 0),
        ],
        "edges": [
            edge(from, to, &format!("typeText:{SECRET}"), json!({
                "kind": "typeText", "targetDescription": SECRET, "textInput": SECRET,
                "pressEnter": true, "timestamp": at
            }), Some(&format!("Blocked destructive action '{SECRET}'"))),
            edge(from, to, &format!("tap:{SECRET}"), json!({
                "kind": "tap", "targetDescription": SECRET, "x": 500, "y": 300,
                "selectorText": SECRET, "selectorResourceId": "com.notes:id/body",
                "timestamp": at
            }), None),
            edge(to, from, "tap:Add", json!({
                "kind": "tap", "targetDescription": "Add", "x": 500, "y": 300,
                "selectorText": "Add", "selectorResourceId": "com.notes:id/add",
                "timestamp": at
            }), None),
        ]
    })
}

#[tokio::test]
async fn an_old_file_is_cleaned_when_it_is_loaded() {
    let path = temp_graph();
    std::fs::write(&path, old_graph(11, 22).to_string()).unwrap();
    let coordinator = Arc::new(DroidPathPersistenceCoordinator::new(path.clone()));
    let engine = Arc::new(SpatialGraphEngine::default());
    coordinator.ensure_initialized(Arc::clone(&engine)).await;

    // Read before any flush: loading alone replaces the file.
    let saved = std::fs::read_to_string(&path).unwrap();
    assert!(!mentions_secret(&saved), "{saved}");
    for kept in ["New note", "Pin", "tap:Add", "tap:com.notes:id/body"] {
        assert!(saved.contains(kept), "{kept}: {saved}");
    }
    let edges = engine.neighbors(11).await;
    assert_eq!(edges.len(), 2);
    let typed = edges
        .iter()
        .find(|e| e.action_signature == "typeText:<TYPED_TEXT>")
        .unwrap();
    // A step that waited for confirmation still does.
    assert!(typed.is_hazardous);

    // The clean file loads again without another rewrite.
    let again = SpatialGraphEngine::default();
    assert!(!again.import_graph_json(saved.as_bytes()).await.unwrap());
    assert_eq!(again.edge_count().await, 3);
    let _ = std::fs::remove_file(&path);
}

#[cfg(unix)]
#[tokio::test]
async fn the_graph_file_is_readable_by_its_owner_only() {
    use std::os::unix::fs::PermissionsExt;
    let mode = |path: &PathBuf| std::fs::metadata(path).unwrap().permissions().mode() & 0o777;
    // Written by an older version, with nothing to clean.
    let mut graph = old_graph(11, 22);
    graph["vertices"].as_array_mut().unwrap().remove(0);
    let path = temp_graph();
    std::fs::write(&path, graph.to_string()).unwrap();
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o644)).unwrap();
    let engine = Arc::new(SpatialGraphEngine::default());
    let coordinator = Arc::new(DroidPathPersistenceCoordinator::new(path.clone()));
    coordinator.ensure_initialized(Arc::clone(&engine)).await;
    assert_eq!(mode(&path), 0o600);

    engine.process(&update(1, editor("x"))).await;
    engine.process(&update(2, list())).await;
    coordinator.flush(&engine).await;
    assert_eq!(mode(&path), 0o600);
    let _ = std::fs::remove_file(&path);
}

struct Recorder(Mutex<Vec<AttributedUIAction>>);

#[async_trait]
impl MacroActionExecutor for Recorder {
    async fn execute(
        &self,
        action: &AttributedUIAction,
        _serial: &str,
    ) -> Result<(), PathDeviationError> {
        self.0.lock().await.push(action.clone());
        Ok(())
    }
}

#[tokio::test]
async fn a_route_asks_for_the_text_and_goes_on_from_the_next_screen() {
    let bridge = Arc::new(ShadowGraphBridge::with_default_config());
    bridge.graph_engine.process(&update(1, editor(""))).await;
    bridge
        .record_action(AttributedUIAction::type_text(SECRET, true))
        .await;
    bridge.graph_engine.process(&update(2, list())).await;

    bridge
        .dom_state
        .handle_message(snapshot(10, editor("")))
        .await;
    let executor = Arc::new(Recorder(Mutex::new(Vec::new())));
    let options = || RouteExecuteOptions {
        target_hash: Some(hash(list())),
        ..RouteExecuteOptions::default()
    };
    let stop = bridge
        .route_and_execute("S", executor.clone(), options())
        .await
        .unwrap_err();
    assert_eq!(
        stop,
        PathDeviationError::TextRequired {
            step_index: 0,
            total_steps: 1,
            press_enter: true
        }
    );
    assert!(executor.0.lock().await.is_empty(), "nothing was typed");
    let result = DroidPathMcpServerCore::format_path_deviation_result(&stop);
    let result: Value = serde_json::from_str(&result.text).unwrap();
    assert_eq!(result["status"], "needs_text");
    assert_eq!(result["press_enter"], true);

    // Once the text was typed the same call finds itself at the target.
    bridge.dom_state.handle_message(snapshot(11, list())).await;
    let outcome = bridge
        .route_and_execute("S", executor, options())
        .await
        .unwrap();
    assert!(
        matches!(outcome, ShadowNavigationOutcome::AlreadyAtTarget { .. }),
        "{outcome:?}"
    );
}
