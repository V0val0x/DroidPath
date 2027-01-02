//! Decides when the screen has finished reacting to an action.
//!
//! Android starts a transition some time after the touch: 0.7 to 2.1 s on an
//! emulator. The first tree after a tap therefore usually still shows the old
//! screen. The tracker waits for a change and then for a quiet period.

use std::hash::{Hash, Hasher};
use std::time::Duration;

use tokio::sync::broadcast;

use crate::shadow_dom::{
    check_node_actionability, ActionabilityBlocker, ActionabilityReport, ShadowDomState,
    ShadowTreeIndex,
};

/// Time limits of one wait. All of them start at the action.
#[derive(Debug, Clone, Copy)]
pub struct SettleConfig {
    /// How long to wait for the first change before calling the screen unchanged.
    pub first_change: Duration,
    /// How long the tree must stay the same after a change.
    pub quiet: Duration,
    /// The same for a nearly empty tree, which is usually a page still loading.
    pub quiet_sparse: Duration,
    /// Upper limit, for screens that never stop moving.
    pub max: Duration,
}

impl Default for SettleConfig {
    fn default() -> Self {
        Self {
            first_change: Duration::from_millis(2000),
            quiet: Duration::from_millis(400),
            quiet_sparse: Duration::from_millis(1000),
            max: Duration::from_millis(5000),
        }
    }
}

const SYSTEM_UI: &str = "com.android.systemui";
const SPARSE_NODES: usize = 4;

/// What is compared between two trees of the same screen.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ScreenSignature {
    /// Everything visible, without the system UI (clock, battery, signal).
    pub exact: u64,
    /// The same with digits masked, so that a running timer counts as quiet.
    pub shape: u64,
    pub sparse: bool,
}

impl ScreenSignature {
    pub fn of(index: &ShadowTreeIndex) -> Self {
        let mut exact = std::collections::hash_map::DefaultHasher::new();
        let mut shape = std::collections::hash_map::DefaultHasher::new();
        index.active_package.hash(&mut exact);
        index.active_package.hash(&mut shape);
        let own_ui = index.active_package == SYSTEM_UI;
        let mut count = 0;
        let mut pressable = false;
        for node in &index.ordered_nodes {
            // Panels and dialogs of the system UI matter, its status bar does not:
            // only what can be pressed there is compared.
            if node.package_name == SYSTEM_UI && !own_ui && !node.clickable {
                continue;
            }
            // An open keyboard does not mean that the page behind it has loaded.
            if !node.package_name.contains("inputmethod") {
                count += 1;
                pressable |= node.clickable;
            }
            let rest = (
                &node.resource_id,
                &node.class_name,
                &node.bounds,
                node.checked,
                node.enabled,
                node.focused && node.editable,
            );
            (&node.text, &node.content_desc, rest).hash(&mut exact);
            (
                mask_digits(&node.text),
                mask_digits(&node.content_desc),
                rest,
            )
                .hash(&mut shape);
        }
        Self {
            exact: exact.finish(),
            shape: shape.finish(),
            // The system UI in front with nothing to press is its status bar,
            // seen while the next window is on its way.
            sparse: count < SPARSE_NODES || (own_ui && !pressable),
        }
    }
}

/// A run of digits becomes one `0`: "9:59" and "10:00" have the same shape.
fn mask_digits(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        if !c.is_ascii_digit() {
            out.push(c);
        } else if !out.ends_with('0') {
            out.push('0');
        }
    }
    out
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SettleState {
    Waiting,
    /// The screen is quiet.
    Settled,
    /// The time limit passed while the screen was still changing.
    StillMoving,
}

pub struct SettleTracker {
    config: SettleConfig,
    before: Option<ScreenSignature>,
    last: Option<ScreenSignature>,
    last_change: Duration,
    /// Quiet time already accumulated before `observe()` started (used when `before.is_none()`).
    prior_quiet: Duration,
    /// When true, a non-sparse screen whose shape has already changed from `before`
    /// may exit early once quiescent for half of `config.quiet` (min 150ms), subject
    /// to fresh-snapshot confirmation.
    adaptive: bool,
    /// Set if a post-quiescence confirmation snapshot changed, forcing full `config.quiet`.
    adaptive_tripped: bool,
}

impl SettleTracker {
    /// `before` is the screen at the time of the action. Without it (the action
    /// already waited for its own result) only the quiet period is awaited.
    pub fn new(config: SettleConfig, before: Option<ScreenSignature>) -> Self {
        Self {
            config,
            before,
            last: before,
            last_change: Duration::ZERO,
            prior_quiet: Duration::ZERO,
            adaptive: false,
            adaptive_tripped: false,
        }
    }

    /// Credits quiet time already accumulated before the tracker started (only
    /// applies when `before` is `None`). Cleared immediately on any shape change.
    pub fn with_prior_quiet(mut self, prior_quiet: Duration) -> Self {
        if self.before.is_none() {
            self.prior_quiet = prior_quiet;
        }
        self
    }

    /// Enables adaptive early quiescence after `before.shape` has changed on a
    /// non-sparse screen. Always confirmed by a fresh snapshot in `settled_state`.
    pub fn with_adaptive_quiesce(mut self, enabled: bool) -> Self {
        self.adaptive = enabled;
        self
    }

    /// Disables adaptive shortening for the remainder of this settle cycle after
    /// a confirmation snapshot showed the screen was still transitioning.
    pub fn note_post_confirm_change(&mut self) {
        self.adaptive_tripped = true;
        self.prior_quiet = Duration::ZERO;
    }

    /// Feeds the current tree, `elapsed` after the action.
    pub fn observe(&mut self, now: ScreenSignature, elapsed: Duration) -> SettleState {
        if let Some(last) = self.last {
            if last.shape != now.shape {
                self.last_change = elapsed;
                self.prior_quiet = Duration::ZERO;
            }
        } else {
            self.last_change = elapsed;
        }
        self.last = Some(now);
        let quiet_elapsed = elapsed.saturating_sub(self.last_change) + self.prior_quiet;
        if elapsed >= self.config.max {
            return if quiet_elapsed >= self.config.quiet {
                SettleState::Settled
            } else {
                SettleState::StillMoving
            };
        }
        let shape_changed = self.before.is_some_and(|before| before.shape != now.shape);
        let quiet = if now.sparse {
            self.config.quiet_sparse
        } else if self.adaptive && !self.adaptive_tripped && shape_changed {
            (self.config.quiet / 2)
                .max(Duration::from_millis(150))
                .min(self.config.quiet)
        } else {
            self.config.quiet
        };
        let expected = match self.before {
            Some(before) if before.shape == now.shape => elapsed >= self.config.first_change,
            _ => true,
        };
        if expected && quiet_elapsed >= quiet {
            SettleState::Settled
        } else {
            SettleState::Waiting
        }
    }

    /// Whether the screen differs from the one before the action.
    pub fn changed(&self) -> Option<bool> {
        Some(self.before?.exact != self.last?.exact)
    }
}

/// Quiet interval with no further DOM updates that confirms a previously moving
/// node has come to rest (matches Playwright's multi-frame stability check on an
/// event-driven accessibility stream that emits no events when the UI is idle).
const ACTIONABILITY_STABILITY_QUIET: Duration = Duration::from_millis(80);

fn is_only_unstable_bounds(report: &ActionabilityReport) -> bool {
    report.blockers.len() == 1
        && matches!(
            report.blockers[0],
            ActionabilityBlocker::UnstableBounds { .. }
        )
}

/// Waits up to `timeout` for `node_id` in `dom_state` to satisfy Playwright-style
/// actionability (attached, visible, non-zero bounds, enabled, unobstructed,
/// and stable bounds across consecutive snapshots).
///
/// Returns `Ok(report)` as soon as the node is actionable, or `Err(last_report)`
/// if it remains blocked when `timeout` elapses.
pub async fn wait_until_actionable(
    dom_state: &ShadowDomState,
    node_id: i64,
    timeout: Duration,
) -> Result<ActionabilityReport, ActionabilityReport> {
    let mut update_rx = dom_state.subscribe_updates();

    let eval = |curr: Option<std::sync::Arc<ShadowTreeIndex>>,
                prev: Option<std::sync::Arc<ShadowTreeIndex>>,
                age: Option<Duration>|
     -> (ActionabilityReport, Option<Duration>) {
        let mut report = match curr {
            Some(ref idx) => check_node_actionability(idx, prev.as_deref(), node_id),
            None => ActionabilityReport {
                node_id,
                tap_x: 0,
                tap_y: 0,
                blockers: vec![ActionabilityBlocker::Detached],
            },
        };
        if is_only_unstable_bounds(&report)
            && age.is_some_and(|a| a >= ACTIONABILITY_STABILITY_QUIET)
        {
            report.blockers.clear();
        }
        (report, age)
    };

    let (curr, prev, age) = dom_state.current_and_previous_with_age().await;
    let (mut last_report, mut last_age) = eval(curr, prev, age);
    if last_report.is_actionable() {
        return Ok(last_report);
    }
    if timeout.is_zero() {
        return Err(last_report);
    }

    let deadline = tokio::time::sleep(timeout);
    tokio::pin!(deadline);
    loop {
        if is_only_unstable_bounds(&last_report) {
            let quiet_rem =
                ACTIONABILITY_STABILITY_QUIET.saturating_sub(last_age.unwrap_or(Duration::ZERO));
            let quiet_timer = tokio::time::sleep(quiet_rem);
            tokio::select! {
                _ = &mut deadline => return Err(last_report),
                _ = quiet_timer => {
                    let (curr, prev, age) = dom_state.current_and_previous_with_age().await;
                    let (rep, new_age) = eval(curr, prev, age);
                    last_report = rep;
                    last_age = new_age;
                    if last_report.is_actionable() {
                        return Ok(last_report);
                    }
                }
                res = update_rx.recv() => {
                    match res {
                        Ok(_) | Err(broadcast::error::RecvError::Lagged(_)) => {
                            let (curr, prev, age) = dom_state.current_and_previous_with_age().await;
                            let (rep, new_age) = eval(curr, prev, age);
                            last_report = rep;
                            last_age = new_age;
                            if last_report.is_actionable() {
                                return Ok(last_report);
                            }
                        }
                        Err(broadcast::error::RecvError::Closed) => return Err(last_report),
                    }
                }
            }
        } else {
            tokio::select! {
                _ = &mut deadline => return Err(last_report),
                res = update_rx.recv() => {
                    match res {
                        Ok(_) | Err(broadcast::error::RecvError::Lagged(_)) => {
                            let (curr, prev, age) = dom_state.current_and_previous_with_age().await;
                            let (rep, new_age) = eval(curr, prev, age);
                            last_report = rep;
                            last_age = new_age;
                            if last_report.is_actionable() {
                                return Ok(last_report);
                            }
                        }
                        Err(broadcast::error::RecvError::Closed) => return Err(last_report),
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::protocol::ShadowUINode;

    const OLD: ScreenSignature = ScreenSignature {
        exact: 1,
        shape: 1,
        sparse: false,
    };

    fn sig(value: u64) -> ScreenSignature {
        ScreenSignature {
            exact: value,
            shape: value,
            sparse: false,
        }
    }

    /// Feeds `(ms, signature)` pairs and returns when the tracker finished.
    fn run(
        before: Option<ScreenSignature>,
        frames: &[(u64, ScreenSignature)],
    ) -> (u64, SettleState, Option<bool>) {
        let mut tracker = SettleTracker::new(SettleConfig::default(), before);
        let mut current = before.unwrap_or(frames[0].1);
        for ms in (0..=6000).step_by(50) {
            if let Some(frame) = frames.iter().rev().find(|f| f.0 <= ms) {
                current = frame.1;
            }
            let state = tracker.observe(current, Duration::from_millis(ms));
            if state != SettleState::Waiting {
                return (ms, state, tracker.changed());
            }
        }
        panic!("never finished");
    }

    #[test]
    fn a_late_transition_is_awaited() {
        assert_eq!(
            run(Some(OLD), &[(1500, sig(2)), (1700, sig(3))]),
            (2100, SettleState::Settled, Some(true))
        );
    }

    #[test]
    fn a_dead_tap_ends_after_the_first_change_limit() {
        assert_eq!(
            run(Some(OLD), &[(0, OLD)]),
            (2000, SettleState::Settled, Some(false))
        );
    }

    #[test]
    fn a_loading_page_gets_more_time() {
        let empty = ScreenSignature {
            sparse: true,
            ..sig(2)
        };
        assert_eq!(
            run(Some(OLD), &[(700, empty), (1400, sig(3))]),
            (1800, SettleState::Settled, Some(true))
        );
    }

    #[test]
    fn a_running_timer_is_quiet_but_changed() {
        let tick = ScreenSignature { exact: 9, ..OLD };
        assert_eq!(
            run(Some(OLD), &[(300, tick)]),
            (2000, SettleState::Settled, Some(true))
        );
    }

    #[test]
    fn endless_animation_stops_at_the_limit() {
        let frames: Vec<_> = (0..120).map(|i| (i * 50, sig(i + 2))).collect();
        assert_eq!(
            run(Some(OLD), &frames),
            (5000, SettleState::StillMoving, Some(true))
        );
    }

    #[test]
    fn without_a_before_screen_only_quiet_is_awaited() {
        assert_eq!(run(None, &[(0, OLD)]), (400, SettleState::Settled, None));
    }

    fn node(id: i64, package: &str, clickable: bool) -> ShadowUINode {
        ShadowUINode {
            index: id as i32,
            text: format!("node {id}"),
            resource_id: String::new(),
            content_desc: String::new(),
            class_name: "TextView".into(),
            clickable,
            scrollable: false,
            bounds: "[0,0][10,10]".into(),
            center_x: 5,
            center_y: 5,
            node_id: id,
            parent_id: None,
            window_id: 1,
            child_index: 0,
            depth: 1,
            package_name: package.into(),
            editable: false,
            focused: false,
            checked: false,
            enabled: true,
            visible: true,
        }
    }

    fn sparse(active: &str, nodes: Vec<ShadowUINode>) -> bool {
        ScreenSignature::of(&ShadowTreeIndex::new(1, 0, active, 1, nodes)).sparse
    }

    #[test]
    fn a_status_bar_or_a_keyboard_alone_is_a_loading_page() {
        let many = |package: &str, clickable: bool| -> Vec<ShadowUINode> {
            (0..8).map(|id| node(id, package, clickable)).collect()
        };
        assert!(sparse(SYSTEM_UI, many(SYSTEM_UI, false)));
        assert!(sparse(
            "com.app",
            many("com.google.android.inputmethod.latin", true)
        ));
        // An open shade can be pressed, and an app page counts as it is.
        assert!(!sparse(SYSTEM_UI, many(SYSTEM_UI, true)));
        assert!(!sparse("com.app", many("com.app", false)));
    }

    #[test]
    fn digits_are_masked() {
        assert_eq!(mask_digits("9:59 left"), mask_digits("10:07 left"));
        assert_ne!(mask_digits("9:59 left"), mask_digits("9:59 over"));
    }

    #[test]
    fn prior_quiet_exits_immediately_on_already_quiet_screen_and_resets_on_change() {
        let mut tracker = SettleTracker::new(SettleConfig::default(), None)
            .with_prior_quiet(Duration::from_millis(500));
        assert_eq!(tracker.observe(OLD, Duration::ZERO), SettleState::Settled);
        // If a confirming snapshot shows a change, prior_quiet is cleared and full quiet is awaited.
        tracker.note_post_confirm_change();
        assert_eq!(
            tracker.observe(sig(2), Duration::from_millis(50)),
            SettleState::Waiting
        );
        assert_eq!(
            tracker.observe(sig(2), Duration::from_millis(400)),
            SettleState::Waiting
        );
        assert_eq!(
            tracker.observe(sig(2), Duration::from_millis(450)),
            SettleState::Settled
        );
    }

    #[test]
    fn adaptive_quiesce_exits_early_after_shape_change_but_not_on_sparse_or_tripped() {
        let mut tracker =
            SettleTracker::new(SettleConfig::default(), Some(OLD)).with_adaptive_quiesce(true);
        assert_eq!(
            tracker.observe(sig(2), Duration::from_millis(100)),
            SettleState::Waiting
        );
        // 200ms after change (half of 400ms default quiet) -> settles early.
        assert_eq!(
            tracker.observe(sig(2), Duration::from_millis(300)),
            SettleState::Settled
        );
        // If a confirming snapshot reveals more motion, falls back to full 400ms quiet.
        tracker.note_post_confirm_change();
        assert_eq!(
            tracker.observe(sig(3), Duration::from_millis(320)),
            SettleState::Waiting
        );
        assert_eq!(
            tracker.observe(sig(3), Duration::from_millis(600)),
            SettleState::Waiting
        );
        assert_eq!(
            tracker.observe(sig(3), Duration::from_millis(720)),
            SettleState::Settled
        );
    }

    #[tokio::test]
    async fn wait_until_actionable_waits_for_moving_bounds_to_stabilize_and_rejects_disabled() {
        use crate::protocol::{WireMessage, WireSnapshotPayload};
        use std::sync::Arc;

        let dom = Arc::new(ShadowDomState::new(0.0, None));
        let mut moving = node(7, "com.app", true);
        moving.bounds = "[0,100][200,180]".into();
        moving.center_x = 100;
        moving.center_y = 140;

        let mut moved = moving.clone();
        moved.bounds = "[0,200][200,280]".into();
        moved.center_x = 100;
        moved.center_y = 240;

        dom.handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq: 1,
            timestamp_ms: 100,
            active_package: "com.app".into(),
            active_window_id: 1,
            node_count: 1,
            reason: String::new(),
            nodes: vec![moving],
            secure_screen_active: Some(false),
        }))
        .await;
        dom.handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq: 2,
            timestamp_ms: 120,
            active_package: "com.app".into(),
            active_window_id: 1,
            node_count: 1,
            reason: String::new(),
            nodes: vec![moved.clone()],
            secure_screen_active: Some(false),
        }))
        .await;

        // Spawn a third snapshot where bounds stop moving at [0,200][200,280].
        let dom_bg = Arc::clone(&dom);
        let settled_node = moved.clone();
        tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(30)).await;
            dom_bg
                .handle_message(WireMessage::Snapshot(WireSnapshotPayload {
                    seq: 3,
                    timestamp_ms: 150,
                    active_package: "com.app".into(),
                    active_window_id: 1,
                    node_count: 1,
                    reason: String::new(),
                    nodes: vec![settled_node],
                    secure_screen_active: Some(false),
                }))
                .await;
        });

        let ok = wait_until_actionable(&dom, 7, Duration::from_millis(300))
            .await
            .expect("should become actionable once bounds stabilize");
        assert_eq!((ok.tap_x, ok.tap_y), (100, 240));

        // Disabled node fails after timeout.
        let mut disabled = moved;
        disabled.enabled = false;
        dom.handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq: 4,
            timestamp_ms: 200,
            active_package: "com.app".into(),
            active_window_id: 1,
            node_count: 1,
            reason: String::new(),
            nodes: vec![disabled],
            secure_screen_active: Some(false),
        }))
        .await;
        let err = wait_until_actionable(&dom, 7, Duration::from_millis(40))
            .await
            .expect_err("disabled node must fail actionability");
        assert!(err.blockers.contains(&ActionabilityBlocker::Disabled));
    }

    #[tokio::test]
    async fn wait_until_actionable_confirms_stability_on_quiet_stream_and_rejects_continuous_motion(
    ) {
        use crate::protocol::{WireMessage, WireSnapshotPayload};
        use std::sync::Arc;

        // Case 1: Node moves from snap 1 -> snap 2 and then stops (no snap 3 ever arrives).
        let dom = Arc::new(ShadowDomState::new(0.0, None));
        let mut a = node(9, "com.app", true);
        a.bounds = "[0,100][200,180]".into();
        let mut b = a.clone();
        b.bounds = "[0,240][200,320]".into();

        dom.handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq: 1,
            timestamp_ms: 100,
            active_package: "com.app".into(),
            active_window_id: 1,
            node_count: 1,
            reason: String::new(),
            nodes: vec![a],
            secure_screen_active: Some(false),
        }))
        .await;
        dom.handle_message(WireMessage::Snapshot(WireSnapshotPayload {
            seq: 2,
            timestamp_ms: 120,
            active_package: "com.app".into(),
            active_window_id: 1,
            node_count: 1,
            reason: String::new(),
            nodes: vec![b],
            secure_screen_active: Some(false),
        }))
        .await;

        let settled = wait_until_actionable(&dom, 9, Duration::from_millis(300))
            .await
            .expect("node that stopped moving should become actionable after quiet window");
        assert_eq!((settled.tap_x, settled.tap_y), (100, 280));

        // Case 2: Node keeps moving every 25ms -> must fail with UnstableBounds on timeout.
        let dom_anim = Arc::new(ShadowDomState::new(0.0, None));
        for seq in 1..=2u64 {
            let mut n = node(11, "com.app", true);
            n.bounds = format!("[0,{}][200,{}]", seq * 20, seq * 20 + 80);
            dom_anim
                .handle_message(WireMessage::Snapshot(WireSnapshotPayload {
                    seq,
                    timestamp_ms: seq as i64 * 20,
                    active_package: "com.app".into(),
                    active_window_id: 1,
                    node_count: 1,
                    reason: String::new(),
                    nodes: vec![n],
                    secure_screen_active: Some(false),
                }))
                .await;
        }
        let dom_bg = Arc::clone(&dom_anim);
        let animator = tokio::spawn(async move {
            for seq in 3..=10u64 {
                tokio::time::sleep(Duration::from_millis(25)).await;
                let mut n = node(11, "com.app", true);
                n.bounds = format!("[0,{}][200,{}]", seq * 20, seq * 20 + 80);
                dom_bg
                    .handle_message(WireMessage::Snapshot(WireSnapshotPayload {
                        seq,
                        timestamp_ms: seq as i64 * 25,
                        active_package: "com.app".into(),
                        active_window_id: 1,
                        node_count: 1,
                        reason: String::new(),
                        nodes: vec![n],
                        secure_screen_active: Some(false),
                    }))
                    .await;
            }
        });

        let err = wait_until_actionable(&dom_anim, 11, Duration::from_millis(140))
            .await
            .expect_err("continuously moving node must fail with UnstableBounds");
        assert!(err
            .blockers
            .iter()
            .any(|b| matches!(b, ActionabilityBlocker::UnstableBounds { .. })));
        let _ = animator.await;
    }
}
