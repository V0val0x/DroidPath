//! Decides when the screen has finished reacting to an action.
//!
//! Android starts a transition some time after the touch: 0.7 to 2.1 s on an
//! emulator. The first tree after a tap therefore usually still shows the old
//! screen. The tracker waits for a change and then for a quiet period.

use std::hash::{Hash, Hasher};
use std::time::Duration;

use crate::shadow_dom::ShadowTreeIndex;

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
}
