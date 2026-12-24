//! The text of saved timestamps must not change between releases: graph files, traces
//! and exports written by older versions are read back and written out unchanged.
//! The literals follow the text that releases up to 2.7.1 wrote; most timestamps are
//! copied from recorded traces and from graph fixtures in this repository.

use droidpath_core::mcp::trace_audit::{render_audit_csv, render_audit_json};
use droidpath_core::mcp::trace_report::render_html;
use droidpath_core::timestamp::{
    display_millis, file_stamp, parse_rfc3339, rfc3339_auto, rfc3339_millis, rfc3339_secs,
};
use droidpath_core::{
    AttributedUIAction, ScreenStateVertex, ScreenTransitionEdge, SpatialGraphSnapshot, TraceEvent,
};
use serde::{de::DeserializeOwned, Serialize};
use serde_json::{json, Value};
use time::OffsetDateTime;

/// 2026-12-24T15:37:00.123456789Z
const NANOS: i128 = 1_798_126_620_123_456_789;

fn at(nanos: i128) -> OffsetDateTime {
    OffsetDateTime::from_unix_timestamp_nanos(nanos).unwrap()
}

/// Reads a saved value and checks that writing it gives the same JSON.
fn round_trip<T: Serialize + DeserializeOwned>(saved: &Value) -> T {
    let value: T = serde_json::from_value(saved.clone()).unwrap();
    assert_eq!(&serde_json::to_value(&value).unwrap(), saved);
    value
}

fn saved_action() -> Value {
    json!({
        "kind": "tap", "targetDescription": "Display", "x": 540, "y": 1200,
        "selectorText": "Display", "timestamp": "2026-12-07T00:00:00Z"
    })
}

fn saved_vertex(hash: u64) -> Value {
    json!({
        "layoutHash": hash, "activePackage": "com.android.settings",
        "sampleInteractiveLabels": ["Settings"], "semanticTokens": [],
        "firstSeenAt": "2023-11-14T22:13:20Z", "lastSeenAt": "2026-12-07T00:00:00Z",
        "visitCount": 1, "discoveryDepth": 0
    })
}

fn saved_edge() -> Value {
    json!({
        "id": "11111111-2222-3333-4444-555555555555", "fromHash": 1, "toHash": 2,
        "action": saved_action(), "actionSignature": "tap:Display", "traversalCount": 1,
        "averageTransitionMs": 50.0, "isSpanningTreeEdge": false,
        "lastTraversedAt": "2023-11-14T22:13:30Z", "isHazardous": false,
        "consecutiveFailures": 0
    })
}

fn trace_line(ts: &str) -> String {
    format!(
        concat!(
            r#"{{"seq":1,"ts":"{}","tool":"android_launch_app","#,
            r#""arguments":{{"package":"com.android.settings"}},"is_error":false,"#,
            r#""duration_ms":1832,"result_preview":"ok","state_before":null,"#,
            r#""state_after":null,"top_labels":[]}}"#
        ),
        ts
    )
}

#[test]
fn every_text_style_matches_the_saved_format() {
    let t = at(NANOS);
    assert_eq!(rfc3339_auto(&t), "2026-12-24T15:37:00.123456789Z");
    assert_eq!(rfc3339_millis(&t), "2026-12-24T15:37:00.123Z");
    assert_eq!(rfc3339_secs(&t), "2026-12-24T15:37:00Z");
    assert_eq!(display_millis(&t), "2026-12-24 15:37:00.123");
    assert_eq!(file_stamp(&t), "20261224T153700");
}

#[test]
fn fraction_is_cut_off_and_keeps_its_zeros() {
    let base = NANOS - 123_456_789;
    for (nanos, auto, millis) in [
        (0, "00Z", "00.000Z"),
        (100_000_000, "00.100Z", "00.100Z"),
        (807_010_000, "00.807010Z", "00.807Z"),
        (1_000, "00.000001Z", "00.000Z"),
        (100, "00.000000100Z", "00.000Z"),
        (999_999_999, "00.999999999Z", "00.999Z"),
    ] {
        let t = at(base + nanos);
        assert_eq!(rfc3339_auto(&t), format!("2026-12-24T15:37:{auto}"));
        assert_eq!(rfc3339_millis(&t), format!("2026-12-24T15:37:{millis}"));
        assert_eq!(rfc3339_secs(&t), "2026-12-24T15:37:00Z");
        assert_eq!(parse_rfc3339(&rfc3339_auto(&t)).unwrap(), t);
    }
}

#[test]
fn offsets_become_utc_and_bad_text_is_an_error() {
    let t = parse_rfc3339("2026-12-24T18:37:00.5+03:00").unwrap();
    assert_eq!(rfc3339_auto(&t), "2026-12-24T15:37:00.500Z");
    let t = parse_rfc3339("2026-12-14T00:00:00+00:00").unwrap();
    assert_eq!(rfc3339_secs(&t), "2026-12-14T00:00:00Z");
    for bad in [
        "",
        "yesterday",
        "2026-12-24",
        "2026-12-24T15:37:00",
        "2026-13-01T00:00:00Z",
        "9999-12-31T23:59:59-01:00",
    ] {
        assert!(parse_rfc3339(bad).is_err(), "{bad}");
    }
}

#[test]
fn action_keeps_its_saved_text() {
    let mut action: AttributedUIAction = round_trip(&saved_action());
    action.timestamp = at(NANOS);
    let written = serde_json::to_value(&action).unwrap();
    assert_eq!(written["timestamp"], "2026-12-24T15:37:00Z");
    round_trip::<AttributedUIAction>(&written);
}

#[test]
fn vertex_keeps_its_saved_text() {
    let mut vertex: ScreenStateVertex = round_trip(&saved_vertex(1));
    vertex.last_seen_at = at(NANOS);
    let written = serde_json::to_value(&vertex).unwrap();
    assert_eq!(written["firstSeenAt"], "2023-11-14T22:13:20Z");
    assert_eq!(written["lastSeenAt"], "2026-12-24T15:37:00Z");
    round_trip::<ScreenStateVertex>(&written);
}

#[test]
fn edge_keeps_its_saved_text() {
    let mut edge: ScreenTransitionEdge = round_trip(&saved_edge());
    edge.last_traversed_at = at(NANOS);
    let written = serde_json::to_value(&edge).unwrap();
    assert_eq!(written["lastTraversedAt"], "2026-12-24T15:37:00Z");
    round_trip::<ScreenTransitionEdge>(&written);
}

#[test]
fn graph_file_keeps_its_saved_text() {
    let saved = json!({
        "rootStateHash": 1, "currentStateHash": 2,
        "vertices": [saved_vertex(1), saved_vertex(2)],
        "edges": [saved_edge()],
        "spanningChildren": [1, [2]]
    });
    let graph: SpatialGraphSnapshot = round_trip(&saved);
    let text = serde_json::to_string(&graph).unwrap();
    let again: SpatialGraphSnapshot = serde_json::from_str(&text).unwrap();
    assert_eq!(again, graph);
}

#[test]
fn trace_line_is_byte_identical_after_a_round_trip() {
    for ts in [
        "2026-12-23T18:14:39.088061Z",
        "2026-12-23T18:14:46.807010Z",
        "2026-12-08T15:22:08.508Z",
        "2026-12-22T10:00:00Z",
        "2026-12-24T15:37:00.123456700Z",
    ] {
        let line = trace_line(ts);
        let event: TraceEvent = serde_json::from_str(&line).unwrap();
        assert_eq!(serde_json::to_string(&event).unwrap(), line);
    }
}

#[test]
fn trace_exports_keep_their_timestamp_text() {
    let event: TraceEvent =
        serde_json::from_str(&trace_line("2026-12-23T18:14:46.807910Z")).unwrap();
    let events = [event];
    let audit: Value = serde_json::from_str(&render_audit_json(&events, "t.jsonl")).unwrap();
    assert_eq!(audit["calls"][0]["timestamp"], "2026-12-23T18:14:46.807Z");
    let csv = render_audit_csv(&events);
    assert!(csv.contains("\n1,2026-12-23T18:14:46.807Z,android_launch_app,"));
    assert!(render_html(&events).contains("<td>2026-12-23 18:14:46.807</td>"));
}
