//! JNI bridge between the Android Companion app and the Rust core.
//!
//! The app loads `libdroidpath_android.so` and calls the `NativeRouter`
//! methods. Every function is defensive: JNI failures return a fallback value
//! instead of panicking across the FFI boundary.

use droidpath_core::{
    AStarCostConfiguration, AStarPathfinder, ScreenLayoutHasher, ShadowTreeIndex, ShadowUINode,
    SpatialGraphSnapshot,
};
use jni::objects::{JClass, JString};
use jni::sys::{jint, jlong, jstring};
use jni::JNIEnv;
use serde_json::json;

/// Kotlin: `com.droidpath.companion.native.NativeRouter.nativeVersion()`
#[no_mangle]
pub extern "system" fn Java_com_droidpath_companion_native_NativeRouter_nativeVersion(
    env: JNIEnv,
    _class: JClass,
) -> jstring {
    match env.new_string(env!("CARGO_PKG_VERSION")) {
        Ok(value) => value.into_raw(),
        Err(_) => std::ptr::null_mut(),
    }
}

/// Kotlin: `com.droidpath.companion.native.NativeRouter.nativeAdd(a, b)`
#[no_mangle]
pub extern "system" fn Java_com_droidpath_companion_native_NativeRouter_nativeAdd(
    _env: JNIEnv,
    _class: JClass,
    a: jint,
    b: jint,
) -> jint {
    a.saturating_add(b)
}

/// Kotlin: `NativeRouter.nativeShortestPath(graphJson, startHash, targetHash)`///
/// Runs the core A* over a persisted Spatial Graph snapshot on the device and
/// returns a compact JSON result (path hops, cost, expanded nodes) or
/// `{"found":false}`.
#[no_mangle]
pub extern "system" fn Java_com_droidpath_companion_native_NativeRouter_nativeShortestPath(
    mut env: JNIEnv,
    _class: JClass,
    graph_json: JString,
    start_hash: jlong,
    target_hash: jlong,
) -> jstring {
    let raw: String = match env.get_string(&graph_json) {
        Ok(value) => value.into(),
        Err(_) => return std::ptr::null_mut(),
    };
    let output = shortest_path_json(&raw, start_hash as u64, target_hash as u64);
    match env.new_string(output) {
        Ok(value) => value.into_raw(),
        Err(_) => std::ptr::null_mut(),
    }
}

/// Kotlin: `NativeRouter.nativeScreenHash(nodesJson, activePackage)`
///
/// Hashes one accessibility screen with the core `ScreenLayoutHasher`, so the
/// Companion stores exactly the same layout hashes as the host-side engine.
#[no_mangle]
pub extern "system" fn Java_com_droidpath_companion_native_NativeRouter_nativeScreenHash(
    mut env: JNIEnv,
    _class: JClass,
    nodes_json: JString,
    active_package: JString,
) -> jstring {
    let nodes_raw: String = match env.get_string(&nodes_json) {
        Ok(value) => value.into(),
        Err(_) => return std::ptr::null_mut(),
    };
    let package: String = match env.get_string(&active_package) {
        Ok(value) => value.into(),
        Err(_) => return std::ptr::null_mut(),
    };
    let output = screen_hash_json(&nodes_raw, &package);
    match env.new_string(output) {
        Ok(value) => value.into_raw(),
        Err(_) => std::ptr::null_mut(),
    }
}

/// Subset of `ShadowUINode` the Companion snapshot carries, with defaults so
/// standalone and daemon snapshots both deserialize.
#[derive(serde::Deserialize)]
struct HashNodePayload {
    #[serde(default)]
    index: i32,
    #[serde(default)]
    text: String,
    #[serde(default)]
    resource_id: String,
    #[serde(default)]
    content_desc: String,
    #[serde(default, rename = "class")]
    class_name: String,
    #[serde(default)]
    clickable: bool,
    #[serde(default)]
    scrollable: bool,
    #[serde(default)]
    bounds: String,
    #[serde(default)]
    center_x: i32,
    #[serde(default)]
    center_y: i32,
    #[serde(default)]
    package_name: String,
    #[serde(default)]
    editable: bool,
    #[serde(default)]
    focused: bool,
    #[serde(default)]
    checked: bool,
    #[serde(default = "default_true")]
    enabled: bool,
    #[serde(default = "default_true")]
    visible: bool,
}

fn default_true() -> bool {
    true
}

impl HashNodePayload {
    fn into_node(self) -> ShadowUINode {
        ShadowUINode {
            node_id: i64::from(self.index),
            parent_id: None,
            window_id: 0,
            child_index: 0,
            depth: 0,
            index: self.index,
            text: self.text,
            resource_id: self.resource_id,
            content_desc: self.content_desc,
            class_name: self.class_name,
            clickable: self.clickable,
            scrollable: self.scrollable,
            bounds: self.bounds,
            center_x: self.center_x,
            center_y: self.center_y,
            package_name: self.package_name,
            editable: self.editable,
            focused: self.focused,
            checked: self.checked,
            enabled: self.enabled,
            visible: self.visible,
        }
    }
}

/// Pure hash entry point. `layoutHash` is a decimal string because a u64
/// does not survive a JSON double in the Kotlin parser.
pub fn screen_hash_json(nodes_json: &str, active_package: &str) -> String {
    let payload: Vec<HashNodePayload> = match serde_json::from_str(nodes_json) {
        Ok(value) => value,
        Err(error) => return json!({"error": error.to_string()}).to_string(),
    };
    let nodes: Vec<ShadowUINode> = payload
        .into_iter()
        .map(HashNodePayload::into_node)
        .collect();
    let index = ShadowTreeIndex::new(0, 0, active_package, 0, nodes);
    let fingerprint = ScreenLayoutHasher::default().fingerprint(&index);
    json!({
        "layoutHash": fingerprint.layout_hash.to_string(),
        "activePackage": fingerprint.active_package,
        "sampleInteractiveLabels": fingerprint.sample_interactive_labels,
        "tokens": fingerprint.tokens.into_iter().collect::<Vec<_>>(),
    })
    .to_string()
}

/// Pure A* entry point, kept free of JNI so it is testable on any host.
pub fn shortest_path_json(graph_json: &str, start: u64, target: u64) -> String {
    let graph: SpatialGraphSnapshot = match serde_json::from_str(graph_json) {
        Ok(value) => value,
        Err(error) => return json!({"found": false, "error": error.to_string()}).to_string(),
    };
    let finder = AStarPathfinder::new(AStarCostConfiguration::default());
    match finder.find_shortest_path(start, target, &graph) {
        Some(result) => json!({
            "found": true,
            "totalCost": result.total_cost,
            "expanded": result.expanded_node_count,
            "hops": result.edges.len(),
            "edges": result.edges.iter().map(|edge| json!({
                "from": edge.from_hash,
                "to": edge.to_hash,
                "signature": edge.action_signature,
            })).collect::<Vec<_>>(),
        })
        .to_string(),
        None => json!({"found": false}).to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn two_hop_graph() -> String {
        json!({
            "vertices": [
                {"layoutHash": 1, "activePackage": "com.android.settings",
                 "sampleInteractiveLabels": ["Settings"],
                 "firstSeenAt": "2026-12-07T00:00:00Z", "lastSeenAt": "2026-12-07T00:00:00Z",
                 "visitCount": 1, "discoveryDepth": 0},
                {"layoutHash": 2, "activePackage": "com.android.settings",
                 "sampleInteractiveLabels": ["Display"],
                 "firstSeenAt": "2026-12-07T00:00:00Z", "lastSeenAt": "2026-12-07T00:00:00Z",
                 "visitCount": 1, "discoveryDepth": 1},
                {"layoutHash": 3, "activePackage": "com.android.settings",
                 "sampleInteractiveLabels": ["Night Light"],
                 "firstSeenAt": "2026-12-07T00:00:00Z", "lastSeenAt": "2026-12-07T00:00:00Z",
                 "visitCount": 1, "discoveryDepth": 2}
            ],
            "edges": [
                {"id": "00000000-0000-0000-0000-000000000001", "fromHash": 1, "toHash": 2,
                 "action": {"kind": "tap", "timestamp": "2026-12-07T00:00:00Z", "targetDescription": "Display", "x": 540, "y": 1200,
                            "selectorText": "Display"},
                 "actionSignature": "tap:Display", "traversalCount": 1,
                 "averageTransitionMs": 50.0, "isSpanningTreeEdge": false,
                 "lastTraversedAt": "2026-12-07T00:00:00Z"},
                {"id": "00000000-0000-0000-0000-000000000002", "fromHash": 2, "toHash": 3,
                 "action": {"kind": "tap", "timestamp": "2026-12-07T00:00:00Z", "targetDescription": "Night Light", "x": 540, "y": 800,
                            "selectorText": "Night Light"},
                 "actionSignature": "tap:Night Light", "traversalCount": 1,
                 "averageTransitionMs": 40.0, "isSpanningTreeEdge": false,
                 "lastTraversedAt": "2026-12-07T00:00:00Z"}
            ]
        })
        .to_string()
    }

    fn settings_nodes() -> String {
        json!([
            {"index": 0, "text": "Settings", "resource_id": "", "content_desc": "",
             "class": "android.widget.TextView", "clickable": true,
             "bounds": "[0,0][1080,200]", "center_x": 540, "center_y": 100,
             "package_name": "com.android.settings"},
            {"index": 1, "text": "Display", "resource_id": "com.android.settings:id/display",
             "content_desc": "", "class": "android.widget.TextView", "clickable": true,
             "bounds": "[0,200][1080,400]", "center_x": 540, "center_y": 300,
             "package_name": "com.android.settings"}
        ])
        .to_string()
    }

    #[test]
    fn bridge_crate_builds() {
        assert!(!env!("CARGO_PKG_VERSION").is_empty());
    }

    #[test]
    fn finds_a_one_hop_path_on_device_graph() {
        let result = shortest_path_json(&two_hop_graph(), 1, 2);
        let parsed: serde_json::Value = serde_json::from_str(&result).unwrap();
        assert_eq!(parsed["found"], true, "result: {result}");
        assert_eq!(parsed["hops"], 1, "result: {result}");
    }

    #[test]
    fn finds_a_two_hop_path_on_device_graph() {
        let result = shortest_path_json(&two_hop_graph(), 1, 3);
        let parsed: serde_json::Value = serde_json::from_str(&result).unwrap();
        assert_eq!(parsed["found"], true, "result: {result}");
        assert_eq!(parsed["hops"], 2, "result: {result}");
        let signatures: Vec<&str> = parsed["edges"]
            .as_array()
            .unwrap()
            .iter()
            .map(|edge| edge["signature"].as_str().unwrap())
            .collect();
        assert_eq!(signatures, vec!["tap:Display", "tap:Night Light"]);
    }

    #[test]
    fn screen_hash_is_stable_and_package_sensitive() {
        let first = screen_hash_json(&settings_nodes(), "com.android.settings");
        let second = screen_hash_json(&settings_nodes(), "com.android.settings");
        assert_eq!(first, second);
        let parsed: serde_json::Value = serde_json::from_str(&first).unwrap();
        let hash = parsed["layoutHash"].as_str().expect("layoutHash string");
        assert!(hash.parse::<u64>().is_ok(), "hash: {hash}");
        assert_eq!(parsed["activePackage"], "com.android.settings");
        assert!(!parsed["sampleInteractiveLabels"]
            .as_array()
            .unwrap()
            .is_empty());
        let other: serde_json::Value =
            serde_json::from_str(&screen_hash_json(&settings_nodes(), "com.example")).unwrap();
        assert_ne!(parsed["layoutHash"], other["layoutHash"]);
    }

    #[test]
    fn malformed_nodes_fail_closed() {
        let parsed: serde_json::Value =
            serde_json::from_str(&screen_hash_json("{not json", "com.example")).unwrap();
        assert!(parsed["error"].is_string());
        assert!(parsed["layoutHash"].is_null());
    }

    #[test]
    fn reports_no_path_for_unknown_targets() {
        let result = shortest_path_json(&two_hop_graph(), 1, 99);
        let parsed: serde_json::Value = serde_json::from_str(&result).unwrap();
        assert_eq!(parsed["found"], false);
    }

    #[test]
    fn malformed_graph_fails_closed() {
        let result = shortest_path_json("{not json", 1, 2);
        let parsed: serde_json::Value = serde_json::from_str(&result).unwrap();
        assert_eq!(parsed["found"], false);
        assert!(parsed["error"].is_string());
    }
}
