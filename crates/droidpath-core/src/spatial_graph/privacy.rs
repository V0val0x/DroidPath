//! Removes typed text from graphs saved by older versions.
//!
//! Until 2.6 `shadow_graph.json` kept what `android_type_text` typed and what
//! text fields showed. New recordings leave both out (see
//! [`AttributedUIAction::redacted_for_storage`] and
//! [`ScreenLayoutHasher::TEXT_FIELD_TOKEN`]); this pass cleans the old ones.

use std::collections::{BTreeSet, HashMap};

use super::hasher::ScreenLayoutHasher;
use super::models::{AttributedUIAction, SpatialGraphSnapshot, UIActionKind, TYPED_TEXT};

const SAMPLE_LABEL_CHARS: usize = 40;

/// A text field of a saved screen: its resource id and what it showed.
struct SavedField {
    resource_id: String,
    label: String,
}

impl SavedField {
    fn parse(token: &str, active_package: &str) -> Option<Self> {
        if !ScreenLayoutHasher::token_holds_typed_text(token, active_package) {
            return None;
        }
        let mut parts = token.splitn(3, '|').skip(1);
        Some(Self {
            resource_id: parts.next()?.to_string(),
            label: parts.next()?.to_string(),
        })
    }

    fn showed(&self, text: &str) -> bool {
        let normalized = ScreenLayoutHasher::normalize_label(text);
        !normalized.is_empty()
            && (self.label == normalized
                // Sample labels are cut at 40 characters, tokens at 48.
                || (text.chars().count() >= SAMPLE_LABEL_CHARS
                    && (self.label.starts_with(&normalized)
                        || normalized.starts_with(&self.label))
                    && !self.label.is_empty()))
    }

    fn was_tapped_by(&self, action: &AttributedUIAction) -> bool {
        match action.selector_resource_id.as_deref() {
            Some(id) if !id.is_empty() => id == self.resource_id,
            _ => {
                self.resource_id.is_empty()
                    && (self.showed(&action.target_description)
                        || action
                            .selector_text
                            .as_deref()
                            .is_some_and(|text| self.showed(text)))
            }
        }
    }
}

/// Drops typed text from `snapshot`. Returns whether there was any.
pub fn scrub_typed_text(snapshot: &mut SpatialGraphSnapshot) -> bool {
    let mut changed = false;
    let mut fields_by_screen: HashMap<u64, Vec<SavedField>> = HashMap::new();

    for vertex in &mut snapshot.vertices {
        let fields: Vec<SavedField> = vertex
            .semantic_tokens
            .iter()
            .filter_map(|token| SavedField::parse(token, &vertex.active_package))
            .collect();
        if fields.is_empty() {
            continue;
        }
        changed = true;
        let tokens: BTreeSet<String> = vertex
            .semantic_tokens
            .iter()
            .map(|t| ScreenLayoutHasher::canonicalize_token(t, &vertex.active_package))
            .collect();
        vertex.semantic_tokens = tokens;
        vertex
            .sample_interactive_labels
            .retain(|label| !fields.iter().any(|field| field.showed(label)));
        fields_by_screen
            .entry(vertex.layout_hash)
            .or_default()
            .extend(fields);
    }

    for edge in &mut snapshot.edges {
        let clean = match edge.action.as_ref() {
            Some(action) if action.kind == UIActionKind::TypeText => {
                Some(action.redacted_for_storage())
            }
            Some(action) if action.kind == UIActionKind::Tap => fields_by_screen
                .get(&edge.from_hash)
                .is_some_and(|fields| fields.iter().any(|f| f.was_tapped_by(action)))
                .then(|| action.without_field_text()),
            Some(_) => None,
            None => {
                let typed = format!("{}:{TYPED_TEXT}", UIActionKind::TypeText.as_str());
                if edge.action_signature.starts_with("typeText:") && edge.action_signature != typed
                {
                    edge.action_signature = typed;
                    edge.hazard_reason = None;
                    changed = true;
                }
                None
            }
        };
        let Some(clean) = clean else { continue };
        let signature = clean.signature();
        if edge.action.as_ref() == Some(&clean) && edge.action_signature == signature {
            continue;
        }
        changed = true;
        edge.action = Some(clean);
        edge.action_signature = signature;
        // The reason quotes the label that matched.
        edge.hazard_reason = edge
            .is_hazardous
            .then(|| "Blocked hazardous action".to_string());
    }
    changed
}
