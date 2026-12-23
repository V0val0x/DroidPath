use serde::{Deserialize, Serialize};

/// Compact, token-efficient representation of a meaningful Android UI node.
/// JSON-compatible with `AndroidMCPKit`, `AndOnMac`, and `DroidPath` MCP tools.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShadowCompactNode {
    pub index: i32,
    pub text: String,
    pub resource_id: String,
    pub content_desc: String,
    #[serde(rename = "class")]
    pub class_name: String,
    pub clickable: bool,
    pub scrollable: bool,
    pub bounds: String,
    pub center_x: i32,
    pub center_y: i32,
    /// Omitted when false to keep the tree small; present on toggles.
    #[serde(default, skip_serializing_if = "is_false")]
    pub checked: bool,
    /// Omitted when true (the common case); `"enabled": false` marks disabled controls.
    #[serde(default = "default_true", skip_serializing_if = "is_true")]
    pub enabled: bool,
}

fn is_false(value: &bool) -> bool {
    !*value
}

fn is_true(value: &bool) -> bool {
    *value
}

fn default_true() -> bool {
    true
}

impl From<&ShadowUINode> for ShadowCompactNode {
    fn from(node: &ShadowUINode) -> Self {
        Self {
            index: node.index,
            text: node.text.clone(),
            resource_id: node.resource_id.clone(),
            content_desc: node.content_desc.clone(),
            class_name: node.class_name.clone(),
            clickable: node.clickable,
            scrollable: node.scrollable,
            bounds: node.bounds.clone(),
            center_x: node.center_x,
            center_y: node.center_y,
            checked: node.checked,
            enabled: node.enabled,
        }
    }
}

/// Full Shadow DOM node decoded from `android-daemon` (`ndjson/1`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShadowUINode {
    pub index: i32,
    pub text: String,
    pub resource_id: String,
    pub content_desc: String,
    #[serde(rename = "class")]
    pub class_name: String,
    pub clickable: bool,
    pub scrollable: bool,
    pub bounds: String,
    pub center_x: i32,
    pub center_y: i32,

    pub node_id: i64,
    #[serde(default)]
    pub parent_id: Option<i64>,
    pub window_id: i32,
    pub child_index: i32,
    pub depth: i32,
    pub package_name: String,
    pub editable: bool,
    pub focused: bool,
    pub checked: bool,
    pub enabled: bool,
    pub visible: bool,
}

impl ShadowUINode {
    #[inline]
    pub fn to_compact_node(&self) -> ShadowCompactNode {
        ShadowCompactNode::from(self)
    }

    /// Whether the text of this node is something a person or an agent can type.
    pub fn is_text_field(&self) -> bool {
        self.editable || is_text_field_class(&self.class_name)
    }

    /// The visible text, or `""` for a text field: its text may have been typed
    /// and must not reach a saved graph.
    pub fn storable_text(&self) -> &str {
        if self.is_text_field() {
            ""
        } else {
            &self.text
        }
    }

    /// The content description, unless it repeats what a text field holds.
    pub fn storable_content_desc(&self) -> &str {
        let text = self.text.trim();
        if self.is_text_field() && !text.is_empty() && self.content_desc.contains(text) {
            ""
        } else {
            &self.content_desc
        }
    }
}

/// Text field classes, for nodes and saved tokens that carry no `editable` flag.
pub fn is_text_field_class(class_name: &str) -> bool {
    let short = class_name.rsplit('.').next().unwrap_or(class_name);
    ["EditText", "AutoComplete", "TextField"]
        .iter()
        .any(|marker| short.contains(marker))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShadowTreeMatchMode {
    Exact,
    ContainsCaseInsensitive,
    SuffixOrExactResourceId,
}
