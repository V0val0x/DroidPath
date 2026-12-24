//! Measures one thing only: an in-process read of the local Shadow DOM cache.
//!
//! No device, no TCP, no JSON-RPC. An agent never sees this number on its own;
//! the end-to-end cost of a tool call is the "full RPC round-trip" in
//! `docs/benchmarks.md`.
//!
//! Run: `cargo run --release -p droidpath-core --example shadow_cache_bench`

use std::time::Instant;

use droidpath_core::{ShadowDomState, ShadowUINode, WireMessage, WireSnapshotPayload};

const NODES: i32 = 59;
const ITERATIONS: usize = 20_000;

fn node(i: i32) -> ShadowUINode {
    let top = 40 * i;
    ShadowUINode {
        index: i,
        text: format!("Row label {i}"),
        resource_id: format!("com.android.settings:id/row_{i}"),
        content_desc: String::new(),
        class_name: "TextView".to_string(),
        clickable: i % 2 == 0,
        scrollable: false,
        bounds: format!("[0,{top}][1080,{}]", top + 40),
        center_x: 540,
        center_y: top + 20,
        node_id: i as i64 + 1,
        parent_id: None,
        window_id: 1,
        child_index: i,
        depth: 1,
        package_name: "com.android.settings".to_string(),
        editable: false,
        focused: false,
        checked: false,
        enabled: true,
        visible: true,
    }
}

#[tokio::main]
async fn main() {
    let dom = ShadowDomState::new(1.0, None);
    dom.handle_message(WireMessage::Snapshot(WireSnapshotPayload {
        seq: 1,
        timestamp_ms: 0,
        reason: "bench".to_string(),
        active_package: "com.android.settings".to_string(),
        active_window_id: 1,
        node_count: NODES as usize,
        nodes: (0..NODES).map(node).collect(),
        secure_screen_active: Some(false),
    }))
    .await;

    let mut micros = Vec::with_capacity(ITERATIONS);
    for _ in 0..ITERATIONS {
        let started = Instant::now();
        let tree = dom.get_compact_tree().await;
        let json = serde_json::to_string(&tree).expect("serializable tree");
        micros.push(started.elapsed().as_nanos() as f64 / 1000.0);
        assert!(tree.len() == NODES as usize && !json.is_empty());
    }
    micros.sort_by(f64::total_cmp);
    let at = |q: f64| micros[((ITERATIONS - 1) as f64 * q) as usize] / 1000.0;
    println!(
        "{}",
        serde_json::json!({
            "method": "in-process local Shadow DOM cache read + JSON serialization; no device, no TCP, no RPC",
            "nodes": NODES,
            "iterations": ITERATIONS,
            "median_ms": at(0.5),
            "p95_ms": at(0.95),
            "os": std::env::consts::OS,
            "arch": std::env::consts::ARCH,
            "date": time::OffsetDateTime::now_utc().date().to_string(),
        })
    );
}
