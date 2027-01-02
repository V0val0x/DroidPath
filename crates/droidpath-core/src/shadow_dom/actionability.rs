//! Playwright-style actionability checks evaluated before dispatching a tap:
//! attached, visible, non-zero bounds, enabled, unobstructed by higher-layer
//! overlays, and stable bounds across consecutive snapshots.

use serde::{Deserialize, Serialize};

use crate::protocol::ShadowUINode;
use crate::shadow_dom::ShadowTreeIndex;

/// Specific reason a target node is not currently actionable.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ActionabilityBlocker {
    Detached,
    NotVisible,
    ZeroBounds,
    Disabled,
    Obstructed {
        occluder_node_id: i64,
        occluder_window_id: i32,
        occluder_package: String,
        occluder_label: String,
    },
    UnstableBounds {
        previous_bounds: String,
        current_bounds: String,
    },
}

impl ActionabilityBlocker {
    pub fn describe(&self) -> String {
        match self {
            Self::Detached => "detached".to_string(),
            Self::NotVisible => "not_visible".to_string(),
            Self::ZeroBounds => "zero_bounds".to_string(),
            Self::Disabled => "disabled".to_string(),
            Self::Obstructed {
                occluder_window_id,
                occluder_package,
                occluder_label,
                ..
            } => {
                if occluder_label.is_empty() {
                    format!("obstructed(window={occluder_window_id}, pkg={occluder_package})")
                } else {
                    format!(
                        "obstructed(window={occluder_window_id}, pkg={occluder_package}, label={occluder_label})"
                    )
                }
            }
            Self::UnstableBounds {
                previous_bounds,
                current_bounds,
            } => format!("unstable_bounds({previous_bounds} -> {current_bounds})"),
        }
    }
}

/// Result of evaluating Playwright-style actionability for a target UI node.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ActionabilityReport {
    pub node_id: i64,
    pub tap_x: i32,
    pub tap_y: i32,
    pub blockers: Vec<ActionabilityBlocker>,
}

impl ActionabilityReport {
    pub fn is_actionable(&self) -> bool {
        self.blockers.is_empty()
    }

    pub fn blocker_descriptions(&self) -> Vec<String> {
        self.blockers
            .iter()
            .map(ActionabilityBlocker::describe)
            .collect()
    }
}

/// Evaluates Playwright-style tap actionability on `node_id` in `current`,
/// comparing against `previous` (when available) to verify bounds stability.
pub fn check_node_actionability(
    current: &ShadowTreeIndex,
    previous: Option<&ShadowTreeIndex>,
    node_id: i64,
) -> ActionabilityReport {
    let Some(node) = current.nodes_by_id.get(&node_id) else {
        return ActionabilityReport {
            node_id,
            tap_x: 0,
            tap_y: 0,
            blockers: vec![ActionabilityBlocker::Detached],
        };
    };

    let mut blockers = Vec::new();
    if !node.visible {
        blockers.push(ActionabilityBlocker::NotVisible);
    }

    let parsed_rect = ShadowTreeIndex::parse_bounds_rect(&node.bounds);
    if parsed_rect.is_none() {
        blockers.push(ActionabilityBlocker::ZeroBounds);
    }

    if !node.enabled {
        blockers.push(ActionabilityBlocker::Disabled);
    }

    let (tap_x, tap_y) = match parsed_rect {
        Some(r) => ((r.min_x + r.max_x) / 2, (r.min_y + r.max_y) / 2),
        None => (node.center_x, node.center_y),
    };

    if parsed_rect.is_some() && node.visible {
        if let Some(occluder) = find_occluder(current, node, tap_x, tap_y) {
            let label = if !occluder.text.is_empty() {
                occluder.text.clone()
            } else {
                occluder.content_desc.clone()
            };
            blockers.push(ActionabilityBlocker::Obstructed {
                occluder_node_id: occluder.node_id,
                occluder_window_id: occluder.window_id,
                occluder_package: occluder.package_name.clone(),
                occluder_label: label,
            });
        }
    }

    if let Some(prev) = previous {
        if let Some(prev_node) = prev.nodes_by_id.get(&node_id) {
            if prev_node.bounds != node.bounds {
                blockers.push(ActionabilityBlocker::UnstableBounds {
                    previous_bounds: prev_node.bounds.clone(),
                    current_bounds: node.bounds.clone(),
                });
            }
        }
    }

    ActionabilityReport {
        node_id,
        tap_x,
        tap_y,
        blockers,
    }
}

fn find_occluder<'a>(
    index: &'a ShadowTreeIndex,
    target: &ShadowUINode,
    tap_x: i32,
    tap_y: i32,
) -> Option<&'a ShadowUINode> {
    for other in &index.ordered_nodes {
        if other.node_id == target.node_id || !other.visible {
            continue;
        }
        let Some(other_rect) = ShadowTreeIndex::parse_bounds_rect(&other.bounds) else {
            continue;
        };
        if !other_rect.contains(tap_x, tap_y) {
            continue;
        }
        if is_ancestor_or_descendant(index, target, other) {
            continue;
        }

        let interactive_or_overlay = other.clickable
            || other.editable
            || other.scrollable
            || is_overlay_class(&other.class_name);
        let passive_system_bar =
            other.package_name == "com.android.systemui" && !interactive_or_overlay;
        let cross_window_overlay = other.window_id != target.window_id
            && other.window_id != index.active_window_id
            && !passive_system_bar;
        let same_window_overlay = other.window_id == target.window_id
            && other.index > target.index
            && interactive_or_overlay;

        if cross_window_overlay || same_window_overlay {
            return Some(other);
        }
    }
    None
}

fn is_ancestor_or_descendant(index: &ShadowTreeIndex, a: &ShadowUINode, b: &ShadowUINode) -> bool {
    has_ancestor(index, a, b.node_id) || has_ancestor(index, b, a.node_id)
}

fn has_ancestor(index: &ShadowTreeIndex, start: &ShadowUINode, candidate_id: i64) -> bool {
    let mut cur = start.parent_id;
    let mut hops = 0usize;
    while let Some(pid) = cur {
        if hops >= 64 {
            break;
        }
        if pid == candidate_id {
            return true;
        }
        cur = index.nodes_by_id.get(&pid).and_then(|n| n.parent_id);
        hops += 1;
    }
    false
}

fn is_overlay_class(class_name: &str) -> bool {
    let lower = class_name.to_ascii_lowercase();
    lower.contains("dialog") || lower.contains("popup") || lower.contains("scrim")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mk_node(
        id: i64,
        parent_id: Option<i64>,
        window_id: i32,
        index: i32,
        bounds: &str,
        clickable: bool,
    ) -> ShadowUINode {
        let (cx, cy) = ShadowTreeIndex::parse_bounds_rect(bounds)
            .map(|r| ((r.min_x + r.max_x) / 2, (r.min_y + r.max_y) / 2))
            .unwrap_or((0, 0));
        ShadowUINode {
            index,
            text: format!("n{id}"),
            resource_id: String::new(),
            content_desc: String::new(),
            class_name: "Button".to_string(),
            clickable,
            scrollable: false,
            bounds: bounds.to_string(),
            center_x: cx,
            center_y: cy,
            node_id: id,
            parent_id,
            window_id,
            child_index: 0,
            depth: if parent_id.is_some() { 1 } else { 0 },
            package_name: "com.example.app".to_string(),
            editable: false,
            focused: false,
            checked: false,
            enabled: true,
            visible: true,
        }
    }

    #[test]
    fn passes_for_attached_visible_enabled_stable_unobstructed_node() {
        let btn = mk_node(1, None, 10, 1, "[100,200][300,280]", true);
        let child = mk_node(2, Some(1), 10, 2, "[120,210][280,270]", false);
        let prev = ShadowTreeIndex::new(
            1,
            100,
            "com.example.app",
            10,
            vec![btn.clone(), child.clone()],
        );
        let curr = ShadowTreeIndex::new(2, 200, "com.example.app", 10, vec![btn, child]);

        let report = check_node_actionability(&curr, Some(&prev), 1);
        assert!(report.is_actionable(), "blockers: {:?}", report.blockers);
        assert_eq!((report.tap_x, report.tap_y), (200, 240));
    }

    #[test]
    fn catches_detached_invisible_zero_bounds_disabled_and_unstable() {
        let empty = ShadowTreeIndex::new(1, 100, "com.example.app", 10, vec![]);
        assert_eq!(
            check_node_actionability(&empty, None, 42).blockers,
            vec![ActionabilityBlocker::Detached]
        );

        let prev_btn = mk_node(1, None, 10, 1, "[100,200][300,280]", true);
        let mut bad_btn = mk_node(1, None, 10, 1, "[100,200][100,200]", true);
        bad_btn.enabled = false;
        bad_btn.visible = false;
        let prev = ShadowTreeIndex::new(1, 100, "com.example.app", 10, vec![prev_btn]);
        let curr = ShadowTreeIndex::new(2, 200, "com.example.app", 10, vec![bad_btn]);

        let report = check_node_actionability(&curr, Some(&prev), 1);
        assert!(!report.is_actionable());
        assert!(report.blockers.contains(&ActionabilityBlocker::NotVisible));
        assert!(report.blockers.contains(&ActionabilityBlocker::ZeroBounds));
        assert!(report.blockers.contains(&ActionabilityBlocker::Disabled));
        assert!(report
            .blockers
            .iter()
            .any(|b| matches!(b, ActionabilityBlocker::UnstableBounds { .. })));
    }

    #[test]
    fn detects_cross_window_notification_and_same_window_modal_obstruction() {
        let target = mk_node(1, None, 10, 1, "[100,100][400,200]", true);
        let mut banner = mk_node(2, None, 99, 2, "[0,0][1080,250]", true);
        banner.package_name = "com.android.systemui".to_string();
        banner.text = "Incoming message".to_string();

        let idx_banner =
            ShadowTreeIndex::new(1, 100, "com.example.app", 10, vec![target.clone(), banner]);
        let rep = check_node_actionability(&idx_banner, None, 1);
        assert!(!rep.is_actionable());
        assert!(matches!(
            rep.blockers.as_slice(),
            [ActionabilityBlocker::Obstructed {
                occluder_node_id: 2,
                occluder_window_id: 99,
                ..
            }]
        ));

        let mut modal = mk_node(3, None, 10, 5, "[0,0][1080,1920]", false);
        modal.class_name = "AlertDialog".to_string();
        let idx_modal = ShadowTreeIndex::new(2, 200, "com.example.app", 10, vec![target, modal]);
        let rep2 = check_node_actionability(&idx_modal, None, 1);
        assert!(!rep2.is_actionable());
        assert!(matches!(
            rep2.blockers.as_slice(),
            [ActionabilityBlocker::Obstructed {
                occluder_node_id: 3,
                ..
            }]
        ));
    }

    #[test]
    fn passive_system_bar_does_not_false_block_edge_to_edge_button() {
        let target = mk_node(1, None, 10, 1, "[100,20][400,120]", true);
        let mut status_bar = mk_node(2, None, 99, 0, "[0,0][1080,96]", false);
        status_bar.package_name = "com.android.systemui".to_string();
        status_bar.class_name = "FrameLayout".to_string();

        let idx = ShadowTreeIndex::new(1, 100, "com.example.app", 10, vec![status_bar, target]);
        let rep = check_node_actionability(&idx, None, 1);
        assert!(
            rep.is_actionable(),
            "passive status bar must not block edge-to-edge button: {:?}",
            rep.blockers
        );
    }
}
