//! JNI bridge between the Android Companion app and the Rust core.
//!
//! The app loads `libdroidpath_android.so` and calls the `NativeRouter`
//! methods. Every function is defensive: JNI failures return a fallback value
//! instead of panicking across the FFI boundary.

use droidpath_core::{AStarCostConfiguration, AStarPathfinder, SpatialGraphSnapshot};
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

/// Kotlin: `NativeRouter.nativeShortestPath(graphJson, startHash, targetHash)`
///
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
                 "visitCount": 1, "discoveryDepth": 1}
            ],
            "edges": [
                {"id": "00000000-0000-0000-0000-000000000001", "fromHash": 1, "toHash": 2,
                 "action": {"kind": "tap", "timestamp": "2026-12-07T00:00:00Z", "targetDescription": "Display", "x": 540, "y": 1200,
                            "selectorText": "Display"},
                 "actionSignature": "tap:Display", "traversalCount": 1,
                 "averageTransitionMs": 50.0, "isSpanningTreeEdge": false,
                 "lastTraversedAt": "2026-12-07T00:00:00Z"}
            ]
        })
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
