# Proposal: android_get_ui_tree must not serve a stale tree (NOT applied, untested)

## Evidence
benchmarks/free/logs/trees: 5 different foreground apps (focus verified by dumpsys), 4 byte-identical get_ui_tree results, one trailing by a screen.

## Root cause found by reading the code
1. `crates/droidpath-core/src/mcp/protocol.rs` (`android_get_ui_tree`): calls `fast_compact_tree_if_fresh(0.8, 15.0)`.
2. `bridge/mod.rs` `fast_compact_tree_if_fresh`: returns the cached tree whenever `dom_state.is_fresh(15.0)`.
3. `shadow_dom/state.rs` `is_fresh`: only checks that the last snapshot arrived <= 15 s ago, not that it matches the current screen.
4. `wait_for_snapshot` returns immediately if ANY snapshot exists; it does not wait for a newer one.
So "fresh" means "stream was alive in the last 15 s". An agent acting every 1-3 s after a tap or app switch reads the previous screen unless the daemon happened to push a new snapshot first. The daemon does collect on WINDOW_STATE_CHANGED (AccessibilityEventListener.kt), but nothing in get_ui_tree waits for it.
The same 15 s window is used by find_node_by_text / find_node_by_resource_id (manager/mod.rs), so explore_and_click and navigate_to_node can also match against old nodes.

## Proposed change (sketch)
- Record a monotonically increasing `snapshot_seq` in dom_state, incremented on every received snapshot.
- In android_get_ui_tree: read `seq0`, call `client.request_snapshot()` (the daemon already supports the `snapshot` command), then wait up to ~800 ms until `snapshot_seq > seq0`; on timeout fall back to the cache and add `"stale": true, "age_ms": N` to the output.
- Reduce the cache window used by find_node_* to ~1 s, or apply the same seq check.
- Optional: include `age_ms` in every tree response so agents can see staleness.

## Tests (free, no LLM)
- Rust: unit test with a fake client that pushes snapshot B 300 ms after request_snapshot; get_ui_tree must return B.
- Emulator regression: benchmarks/free/free_bench.py fidelity section; the 5 trees must differ and recall must rise.

## Risks
- +50-300 ms per get_ui_tree call (current median 17 ms from cache), still far below screenshot+VLM.
- Needs a Rust build to verify; I could not compile in my sandbox.
