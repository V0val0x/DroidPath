//! One line per useful element: the screen as a model needs it.
//!
//! The JSON tree spends about 210 characters on a node and lists containers,
//! the status bar and every key of the keyboard. Here a pressable row carries
//! the text inside it, and everything else that cannot be read or used is left out.

use std::collections::{HashMap, HashSet};

use crate::protocol::ShadowUINode;
use crate::shadow_dom::{BoundsRect, ShadowTreeIndex};

const SYSTEM_UI: &str = "com.android.systemui";
const MAX_LABEL: usize = 300;

/// Lines of the form `x,y Class "label" #resource_id [flags]`.
pub fn render(index: &ShadowTreeIndex) -> String {
    let nodes = &index.ordered_nodes;
    // With a dialog open the tree ends at its lower edge, but the status bar
    // spans the width: whichever side gives the larger strip is right.
    let edge = |side: fn(BoundsRect) -> i32| nodes.iter().filter_map(rect).map(side).max();
    let height = edge(|r| r.max_y).unwrap_or(0);
    let width = edge(|r| r.max_x).unwrap_or(0);
    let strip = (height / 14).max(height.min(width) / 8);
    let mut lines = vec![format!("app: {}", index.active_package)];
    let mut keyboard = false;

    let mut used: Vec<&ShadowUINode> = Vec::new();
    for node in nodes {
        // A keyboard's own settings page is a page like any other.
        if node.package_name.contains("inputmethod") && node.package_name != index.active_package {
            keyboard = true;
        } else if !is_status_bar(node, &index.active_package, strip) {
            used.push(node);
        }
    }

    // Plain text inside a pressable row belongs to the row, not to a line of its own.
    let mut inner: HashMap<i64, Vec<&str>> = HashMap::new();
    let mut folded: HashSet<i64> = HashSet::new();
    for node in used.iter().filter(|n| !is_control(n)) {
        if let Some(owner) = pressable_ancestor(index, node) {
            folded.insert(node.node_id);
            let texts = inner.entry(owner).or_default();
            for text in [node.text.as_str(), node.content_desc.as_str()] {
                if !text.is_empty() && !texts.contains(&text) {
                    texts.push(text);
                }
            }
        }
    }

    for node in used {
        if folded.contains(&node.node_id) {
            continue;
        }
        let mut parts: Vec<&str> = Vec::new();
        for text in [node.text.as_str(), node.content_desc.as_str()] {
            if !text.is_empty() && !parts.contains(&text) {
                parts.push(text);
            }
        }
        for text in inner.get(&node.node_id).into_iter().flatten() {
            if !parts.contains(text) {
                parts.push(text);
            }
        }
        if parts.is_empty() && !is_control(node) {
            continue;
        }
        lines.push(line(node, &parts.join(" | ")));
    }
    if keyboard {
        lines.push("keyboard: open".to_string());
    }
    lines.join("\n")
}

/// Computes a compact line-level delta (`+ added`, `- removed`, `~ changed`)
/// between two `render()` outputs for the same foreground app.
///
/// Returns `None` when the foreground package changed or when the diff is not
/// meaningfully smaller than sending the full screen (e.g. a full page/activity
/// transition within the same app), signaling the caller to fall back cleanly
/// to the full rendered screen.
pub fn render_diff(previous: &str, current: &str) -> Option<String> {
    let mut prev_lines = previous.lines();
    let mut curr_lines = current.lines();
    let prev_header = prev_lines.next()?;
    let curr_header = curr_lines.next()?;
    let prev_app = prev_header.strip_prefix("app: ")?;
    let curr_app = curr_header.strip_prefix("app: ")?;
    if prev_app != curr_app {
        return None;
    }
    if previous == current {
        return Some(format!("app: {curr_app} (diff)\n(no changes)"));
    }

    let prev_body: Vec<&str> = prev_lines.collect();
    let curr_body: Vec<&str> = curr_lines.collect();

    // Count occurrences so duplicate lines (e.g. two identical dividers or icons)
    // are matched 1-to-1 rather than collapsing all duplicates at once.
    let mut prev_counts: HashMap<&str, usize> = HashMap::new();
    for &line in &prev_body {
        *prev_counts.entry(line).or_insert(0) += 1;
    }
    let mut curr_counts: HashMap<&str, usize> = HashMap::new();
    for &line in &curr_body {
        *curr_counts.entry(line).or_insert(0) += 1;
    }

    let mut unchanged = 0usize;
    let mut removed: Vec<&str> = Vec::new();
    let mut matched_in_curr: HashMap<&str, usize> = HashMap::new();
    for &line in &prev_body {
        let avail = curr_counts.get(line).copied().unwrap_or(0);
        let used = matched_in_curr.entry(line).or_insert(0);
        if *used < avail {
            *used += 1;
            unchanged += 1;
        } else {
            removed.push(line);
        }
    }

    let mut matched_in_prev: HashMap<&str, usize> = HashMap::new();
    let mut added: Vec<&str> = Vec::new();
    for &line in &curr_body {
        let avail = prev_counts.get(line).copied().unwrap_or(0);
        let used = matched_in_prev.entry(line).or_insert(0);
        if *used < avail {
            *used += 1;
        } else {
            added.push(line);
        }
    }

    // Pair removed/added lines that represent the same UI element whose state,
    // label, or position changed, emitting `~ <new_line>` instead of `-` + `+`.
    let mut removed_paired = vec![false; removed.len()];
    let mut added_paired = vec![false; added.len()];
    let mut changed: Vec<&str> = Vec::new();

    for key_kind in [
        MatchKey::ResourceId,
        MatchKey::CoordsClass,
        MatchKey::ClassLabel,
    ] {
        let mut removed_by_key: HashMap<String, Vec<usize>> = HashMap::new();
        for (ri, &line) in removed.iter().enumerate() {
            if removed_paired[ri] {
                continue;
            }
            if let Some(key) = line_match_key(line, key_kind) {
                removed_by_key.entry(key).or_default().push(ri);
            }
        }
        for (ai, &line) in added.iter().enumerate() {
            if added_paired[ai] {
                continue;
            }
            let Some(key) = line_match_key(line, key_kind) else {
                continue;
            };
            if let Some(indices) = removed_by_key.get_mut(&key) {
                if let Some(ri) = indices.first().copied() {
                    indices.remove(0);
                    removed_paired[ri] = true;
                    added_paired[ai] = true;
                    changed.push(line);
                }
            }
        }
    }

    let mut out = vec![format!("app: {curr_app} (diff)")];
    for (ri, &line) in removed.iter().enumerate() {
        if !removed_paired[ri] {
            out.push(format!("- {line}"));
        }
    }
    for &line in &changed {
        out.push(format!("~ {line}"));
    }
    for (ai, &line) in added.iter().enumerate() {
        if !added_paired[ai] {
            out.push(format!("+ {line}"));
        }
    }

    let rendered = out.join("\n");
    // Never return a diff that is as large as or larger than the full screen.
    if rendered.len() >= current.len() {
        return None;
    }
    // If almost nothing remained unchanged and the diff isn't meaningfully smaller
    // than the full screen, fall back to the full screen for clarity.
    let total = prev_body.len().max(curr_body.len());
    if total > 0 && unchanged == 0 && changed.is_empty() {
        return None;
    }
    if rendered.len() * 100 >= current.len() * 85 && unchanged < total / 2 {
        return None;
    }
    Some(rendered)
}

#[derive(Clone, Copy)]
enum MatchKey {
    ResourceId,
    CoordsClass,
    ClassLabel,
}

fn line_match_key(line: &str, kind: MatchKey) -> Option<String> {
    if line == "keyboard: open" {
        return None;
    }
    let mut parts = line.splitn(3, ' ');
    let coords = parts.next()?;
    let class = parts.next()?;
    let rest = parts.next().unwrap_or("");
    match kind {
        MatchKey::ResourceId => {
            // Find `#id` token outside quoted label.
            let after_label = if let Some(stripped) = rest.strip_prefix('"') {
                stripped.split_once('"').map(|(_, tail)| tail).unwrap_or("")
            } else {
                rest
            };
            after_label
                .split_whitespace()
                .find(|tok| tok.starts_with('#') && tok.len() > 1)
                .map(|id| format!("{class}|{id}"))
        }
        MatchKey::CoordsClass => Some(format!("{coords}|{class}")),
        MatchKey::ClassLabel => {
            let stripped = rest.strip_prefix('"')?;
            let (label, _) = stripped.split_once('"')?;
            if label.is_empty() {
                None
            } else {
                Some(format!("{class}|{label}"))
            }
        }
    }
}

fn line(node: &ShadowUINode, label: &str) -> String {
    let mut out = format!("{},{} {}", node.center_x, node.center_y, node.class_name);
    if !label.is_empty() {
        let mut label = label.replace('\n', " ").replace('"', "'");
        if let Some((cut, _)) = label.char_indices().nth(MAX_LABEL) {
            label.truncate(cut);
            label.push('…');
        }
        out.push_str(&format!(" \"{label}\""));
    }
    // The id identifies an unnamed control and tells similar fields apart.
    if is_control(node) {
        let id = node.resource_id.rsplit('/').next().unwrap_or("");
        if !id.is_empty() {
            out.push_str(&format!(" #{id}"));
        }
    }
    let mut flags: Vec<&str> = Vec::new();
    if node.clickable {
        flags.push("tap");
    }
    if node.editable {
        flags.push("edit");
    }
    if node.focused && node.editable {
        flags.push("focused");
    }
    if node.scrollable {
        flags.push("scroll");
    }
    if is_toggle(node) {
        flags.push(if node.checked { "on" } else { "off" });
    } else if node.checked {
        flags.push("checked");
    }
    if !node.enabled {
        flags.push("disabled");
    }
    if !flags.is_empty() {
        out.push_str(&format!(" [{}]", flags.join(",")));
    }
    if node.scrollable || node.class_name == "SeekBar" {
        out.push_str(&format!(" {}", node.bounds));
    }
    out
}

fn rect(node: &ShadowUINode) -> Option<BoundsRect> {
    ShadowTreeIndex::parse_bounds_rect(&node.bounds)
}

fn is_toggle(node: &ShadowUINode) -> bool {
    [
        "Switch",
        "CheckBox",
        "RadioButton",
        "ToggleButton",
        "CheckedTextView",
    ]
    .iter()
    .any(|class| node.class_name.contains(class))
}

/// Something that can be used, not only read.
fn is_control(node: &ShadowUINode) -> bool {
    node.clickable
        || node.editable
        || node.scrollable
        || is_toggle(node)
        || node.class_name == "SeekBar"
}

/// The thin strip at the top of the screen. An open notification shade or a
/// system dialog is larger and stays visible.
fn is_status_bar(node: &ShadowUINode, active: &str, strip: i32) -> bool {
    node.package_name == SYSTEM_UI
        && (active != SYSTEM_UI || !node.clickable)
        && rect(node).is_some_and(|r| r.max_y <= strip)
}

fn pressable_ancestor(index: &ShadowTreeIndex, node: &ShadowUINode) -> Option<i64> {
    let mut parent = node.parent_id;
    for _ in 0..40 {
        let current = index.nodes_by_id.get(&parent?)?;
        // Text in a list belongs to its row, never to the list itself.
        if current.scrollable || current.editable {
            return None;
        }
        if current.clickable {
            return Some(current.node_id);
        }
        parent = current.parent_id;
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn node(id: i64, parent: Option<i64>, class: &str, text: &str, bounds: &str) -> ShadowUINode {
        let r = ShadowTreeIndex::parse_bounds_rect(bounds).unwrap();
        ShadowUINode {
            index: id as i32,
            text: text.into(),
            resource_id: String::new(),
            content_desc: String::new(),
            class_name: class.into(),
            clickable: false,
            scrollable: false,
            bounds: bounds.into(),
            center_x: (r.min_x + r.max_x) / 2,
            center_y: (r.min_y + r.max_y) / 2,
            node_id: id,
            parent_id: parent,
            window_id: 1,
            child_index: 0,
            depth: 1,
            package_name: "com.app".into(),
            editable: false,
            focused: false,
            checked: false,
            enabled: true,
            visible: true,
        }
    }

    fn text(nodes: Vec<ShadowUINode>) -> String {
        render(&ShadowTreeIndex::new(1, 0, "com.app", 1, nodes))
    }

    #[test]
    fn a_row_carries_its_text_and_containers_disappear() {
        let mut list = node(1, None, "RecyclerView", "", "[0,200][1000,2000]");
        list.scrollable = true;
        let mut row = node(2, Some(1), "LinearLayout", "", "[0,200][1000,400]");
        row.clickable = true;
        let holder = node(3, Some(2), "RelativeLayout", "", "[0,200][1000,400]");
        let title = node(4, Some(3), "TextView", "Battery", "[100,200][900,300]");
        let summary = node(5, Some(3), "TextView", "100%", "[100,300][900,400]");
        let header = node(6, Some(1), "TextView", "Device", "[0,400][1000,500]");
        assert_eq!(
            text(vec![list, row, holder, title, summary, header]),
            "app: com.app\n\
             500,1100 RecyclerView [scroll] [0,200][1000,2000]\n\
             500,300 LinearLayout \"Battery | 100%\" [tap]\n\
             500,450 TextView \"Device\""
        );
    }

    #[test]
    fn a_switch_inside_a_row_keeps_its_own_line_and_state() {
        let mut row = node(1, None, "LinearLayout", "", "[0,200][1000,400]");
        row.clickable = true;
        let title = node(2, Some(1), "TextView", "Wi-Fi", "[0,200][500,400]");
        let mut switch = node(3, Some(1), "Switch", "", "[800,200][1000,400]");
        switch.resource_id = "android:id/switch_widget".into();
        assert_eq!(
            text(vec![row, title, switch]),
            "app: com.app\n\
             500,300 LinearLayout \"Wi-Fi\" [tap]\n\
             900,300 Switch #switch_widget [off]"
        );
    }

    #[test]
    fn fields_show_focus_and_the_keyboard_is_one_line() {
        let mut field = node(1, None, "EditText", "Name", "[0,200][1000,400]");
        field.editable = true;
        field.focused = true;
        field.clickable = true;
        field.enabled = false;
        let mut key = node(2, None, "Key", "q", "[0,1800][100,2000]");
        key.package_name = "com.google.android.inputmethod.latin".into();
        key.clickable = true;
        assert_eq!(
            text(vec![field, key]),
            "app: com.app\n\
             500,300 EditText \"Name\" [tap,edit,focused,disabled]\n\
             keyboard: open"
        );
    }

    #[test]
    fn a_keyboard_settings_page_is_shown() {
        let ime = "com.google.android.inputmethod.latin";
        let mut row = node(1, None, "TextView", "Theme", "[0,200][1000,400]");
        row.package_name = ime.into();
        row.clickable = true;
        assert_eq!(
            render(&ShadowTreeIndex::new(1, 0, ime, 1, vec![row])),
            format!("app: {ime}\n500,300 TextView \"Theme\" [tap]")
        );
    }

    #[test]
    fn the_status_bar_is_left_out_behind_a_dialog_too() {
        // 1080 x 2400 device, the dialog ends at 1500.
        let mut clock = node(1, None, "TextView", "15:34", "[0,0][1080,128]");
        clock.package_name = SYSTEM_UI.into();
        let mut ok = node(2, None, "Button", "OK", "[600,1300][900,1500]");
        ok.clickable = true;
        assert_eq!(
            text(vec![clock, ok]),
            "app: com.app\n750,1400 Button \"OK\" [tap]"
        );
    }

    #[test]
    fn the_status_bar_is_left_out_but_the_shade_is_not() {
        let mut clock = node(1, None, "TextView", "15:34", "[0,0][200,100]");
        clock.package_name = SYSTEM_UI.into();
        let mut notice = node(2, None, "TextView", "Download done", "[0,600][1000,700]");
        notice.package_name = SYSTEM_UI.into();
        let body = node(3, None, "TextView", "Hello", "[0,1900][1000,2000]");
        assert_eq!(
            text(vec![clock, notice, body]),
            "app: com.app\n\
             500,650 TextView \"Download done\"\n\
             500,1950 TextView \"Hello\""
        );
    }

    #[test]
    fn diff_reports_no_changes_for_identical_screen() {
        let screen = "app: com.android.settings\n\
                      500,300 LinearLayout \"Wi-Fi\" [tap]\n\
                      900,300 Switch #switch_widget [off]";
        assert_eq!(
            render_diff(screen, screen),
            Some("app: com.android.settings (diff)\n(no changes)".to_string())
        );
    }

    #[test]
    fn diff_falls_back_to_none_on_package_change() {
        let prev = "app: com.android.settings\n500,300 TextView \"Wi-Fi\"";
        let curr = "app: com.android.chrome\n500,300 TextView \"Wi-Fi\"";
        assert_eq!(render_diff(prev, curr), None);
    }

    #[test]
    fn diff_falls_back_to_none_on_complete_page_transition_in_same_app() {
        let prev = "app: com.android.settings\n\
                    500,200 TextView \"Network & internet\" [tap]\n\
                    500,400 TextView \"Connected devices\" [tap]\n\
                    500,600 TextView \"Apps\" [tap]\n\
                    500,800 TextView \"Battery\" [tap]";
        let curr = "app: com.android.settings\n\
                    500,250 Button \"Charge optimization\" [tap]\n\
                    500,450 SeekBar #brightness [0,400][1000,500]\n\
                    500,650 Switch #adaptive [on]\n\
                    500,850 TextView \"Last full charge 3 hr ago\"";
        assert_eq!(render_diff(prev, curr), None);
    }

    #[test]
    fn diff_falls_back_when_diff_would_be_larger_than_full_screen() {
        // 2 unchanged out of 4 lines (unchanged == total / 2), plus 2 unpaired
        // removals and 2 unpaired additions -> diff has 4 delta lines and is
        // strictly longer than `curr`, so it must fall back to `None`.
        let prev = "app: com.android.settings\n\
                    500,100 TextView \"Settings\"\n\
                    500,200 TextView \"Display\"\n\
                    500,300 Button \"Old action one\" [tap]\n\
                    500,400 Button \"Old action two\" [tap]";
        let curr = "app: com.android.settings\n\
                    500,100 TextView \"Settings\"\n\
                    500,200 TextView \"Display\"\n\
                    500,600 Switch \"New toggle one\" [tap,off]\n\
                    500,700 Switch \"New toggle two\" [tap,on]";
        assert_eq!(render_diff(prev, curr), None);
    }

    #[test]
    fn diff_emits_changed_added_and_removed_lines_compactly() {
        let prev = "app: com.android.settings\n\
                    500,100 TextView \"Settings\"\n\
                    500,200 TextView \"Display\"\n\
                    500,300 LinearLayout \"Wi-Fi\" [tap]\n\
                    500,400 LinearLayout \"Bluetooth\" [tap]\n\
                    500,450 LinearLayout \"Battery\" [tap]\n\
                    900,300 Switch #wifi_switch [off]\n\
                    500,500 EditText \"Search\" #search_box [tap,edit]\n\
                    500,700 TextView \"Old hint\"";
        let curr = "app: com.android.settings\n\
                    500,100 TextView \"Settings\"\n\
                    500,200 TextView \"Display\"\n\
                    500,300 LinearLayout \"Wi-Fi\" [tap]\n\
                    500,400 LinearLayout \"Bluetooth\" [tap]\n\
                    500,450 LinearLayout \"Battery\" [tap]\n\
                    900,300 Switch #wifi_switch [on]\n\
                    500,500 EditText \"Night\" #search_box [tap,edit,focused]\n\
                    500,900 Button \"Clear\" [tap]\n\
                    keyboard: open";
        let diff = render_diff(prev, curr).expect("should produce diff");
        assert_eq!(
            diff,
            "app: com.android.settings (diff)\n\
             - 500,700 TextView \"Old hint\"\n\
             ~ 900,300 Switch #wifi_switch [on]\n\
             ~ 500,500 EditText \"Night\" #search_box [tap,edit,focused]\n\
             + 500,900 Button \"Clear\" [tap]\n\
             + keyboard: open"
        );
    }
}
