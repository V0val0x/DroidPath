//! Parameterized executable skill library (Voyager-inspired) compiled from
//! successful [`TraceEvent`] sequences.
//!
//! Instead of storing rigid screen-to-screen paths tied to one concrete entity
//! (e.g. a single contact name or invoice number), skills capture typed slots
//! (`{{slot_name}}`), preconditions, and postconditions that can be instantiated
//! for any future input.

use std::collections::HashMap;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::mcp::trace::TraceEvent;

const READ_ONLY_TOOLS: &[&str] = &[
    "android_get_ui_tree",
    "android_get_screen_info",
    "android_get_setting",
    "android_screenshot",
    "android_list_devices",
];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SkillSlot {
    pub name: String,
    pub description: String,
    pub example: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SkillStep {
    pub tool: String,
    pub arguments_template: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ParameterizedSkill {
    pub name: String,
    pub description: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub package: Option<String>,
    pub slots: Vec<SkillSlot>,
    pub steps: Vec<SkillStep>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub preconditions: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub postconditions: Option<String>,
    #[serde(default = "default_success_count")]
    pub success_count: u64,
}

fn default_success_count() -> u64 {
    1
}

impl ParameterizedSkill {
    /// Substitutes every `{{slot_name}}` placeholder in every step's JSON
    /// arguments using `params`. Fails if any declared slot is missing.
    pub fn instantiate(&self, params: &HashMap<String, String>) -> Result<Vec<SkillStep>, String> {
        for slot in &self.slots {
            if !params.contains_key(&slot.name) {
                return Err(format!(
                    "skill '{}' missing required slot '{}'",
                    self.name, slot.name
                ));
            }
        }

        let steps = self
            .steps
            .iter()
            .map(|step| SkillStep {
                tool: step.tool.clone(),
                arguments_template: substitute_value(&step.arguments_template, params),
            })
            .collect();
        Ok(steps)
    }
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SkillLibrary {
    pub skills: Vec<ParameterizedSkill>,
}

impl SkillLibrary {
    pub fn new() -> Self {
        Self { skills: Vec::new() }
    }

    pub fn upsert(&mut self, skill: ParameterizedSkill) {
        if let Some(existing) = self.skills.iter_mut().find(|s| s.name == skill.name) {
            let total = existing.success_count.saturating_add(skill.success_count);
            *existing = skill;
            existing.success_count = total;
        } else {
            self.skills.push(skill);
        }
    }

    pub fn find_by_name(&self, name: &str) -> Option<&ParameterizedSkill> {
        self.skills.iter().find(|s| s.name == name)
    }

    pub fn record_success(&mut self, name: &str) -> bool {
        if let Some(skill) = self.skills.iter_mut().find(|s| s.name == name) {
            skill.success_count = skill.success_count.saturating_add(1);
            true
        } else {
            false
        }
    }

    /// Returns skills whose `preconditions` match the given screen `layout_hash`
    /// (and optional `active_package`), ranked by `success_count` descending.
    pub fn skills_for_start_state(
        &self,
        layout_hash: &str,
        active_package: Option<&str>,
    ) -> Vec<&ParameterizedSkill> {
        let mut matched: Vec<&ParameterizedSkill> = self
            .skills
            .iter()
            .filter(|skill| {
                let Some(pre) = skill.preconditions.as_deref() else {
                    return false;
                };
                if !hashes_match(pre, layout_hash) {
                    return false;
                }
                if let (Some(skill_pkg), Some(active_pkg)) =
                    (skill.package.as_deref(), active_package)
                {
                    if !skill_pkg.is_empty() && !active_pkg.is_empty() && skill_pkg != active_pkg {
                        return false;
                    }
                }
                true
            })
            .collect();
        matched.sort_by(|a, b| {
            b.success_count
                .cmp(&a.success_count)
                .then_with(|| a.name.cmp(&b.name))
        });
        matched
    }

    pub fn default_storage_path() -> PathBuf {
        dirs::home_dir()
            .unwrap_or_else(|| PathBuf::from("."))
            .join(".droidpath")
            .join("skills.json")
    }

    pub fn load_or_default(path: &Path) -> Self {
        if !path.exists() {
            return Self::new();
        }
        Self::load(path).unwrap_or_default()
    }

    pub fn save(&self, path: &Path) -> Result<(), String> {
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                std::fs::create_dir_all(parent)
                    .map_err(|e| format!("failed to create skill library dir: {e}"))?;
            }
        }
        let json = serde_json::to_string_pretty(self)
            .map_err(|e| format!("failed to serialize skill library: {e}"))?;
        std::fs::write(path, json).map_err(|e| format!("failed to write skill library: {e}"))
    }

    pub fn load(path: &Path) -> Result<Self, String> {
        let raw = std::fs::read_to_string(path)
            .map_err(|e| format!("failed to read skill library: {e}"))?;
        serde_json::from_str(&raw).map_err(|e| format!("failed to parse skill library: {e}"))
    }
}

fn parse_hex_u64(raw: &str) -> Option<u64> {
    let trimmed = raw.trim();
    let hex = trimmed
        .strip_prefix("0x")
        .or_else(|| trimmed.strip_prefix("0X"))?;
    u64::from_str_radix(hex, 16).ok()
}

fn hashes_match(a: &str, b: &str) -> bool {
    let a = a.trim();
    let b = b.trim();
    if a.is_empty() || b.is_empty() {
        return false;
    }
    if let (Some(ha), Some(hb)) = (parse_hex_u64(a), parse_hex_u64(b)) {
        return ha == hb;
    }
    a.eq_ignore_ascii_case(b)
}

fn replace_values_with_slots(value: &Value, slot_values: &[(&str, &str)]) -> Value {
    match value {
        Value::String(s) => {
            let mut out = s.clone();
            for &(slot_name, concrete) in slot_values {
                if !concrete.is_empty() && out.contains(concrete) {
                    out = out.replace(concrete, &format!("{{{{{slot_name}}}}}"));
                }
            }
            Value::String(out)
        }
        Value::Array(items) => Value::Array(
            items
                .iter()
                .map(|v| replace_values_with_slots(v, slot_values))
                .collect(),
        ),
        Value::Object(map) => {
            let mut out = serde_json::Map::with_capacity(map.len());
            for (k, v) in map {
                out.insert(k.clone(), replace_values_with_slots(v, slot_values));
            }
            Value::Object(out)
        }
        other => other.clone(),
    }
}

fn substitute_value(value: &Value, params: &HashMap<String, String>) -> Value {
    match value {
        Value::String(s) => {
            let mut out = s.clone();
            for (name, val) in params {
                out = out.replace(&format!("{{{{{name}}}}}"), val);
            }
            Value::String(out)
        }
        Value::Array(items) => {
            Value::Array(items.iter().map(|v| substitute_value(v, params)).collect())
        }
        Value::Object(map) => {
            let mut out = serde_json::Map::with_capacity(map.len());
            for (k, v) in map {
                out.insert(k.clone(), substitute_value(v, params));
            }
            Value::Object(out)
        }
        other => other.clone(),
    }
}

/// Compiles successful non-read-only action events from a recorded trace into a
/// reusable [`ParameterizedSkill`], replacing concrete `slot_values` with
/// `{{slot_name}}` placeholders.
pub fn compile_trace_to_skill(
    name: impl Into<String>,
    description: impl Into<String>,
    package: Option<String>,
    events: &[TraceEvent],
    slot_values: &[(&str, &str)],
) -> Result<ParameterizedSkill, String> {
    let action_events: Vec<&TraceEvent> = events
        .iter()
        .filter(|e| !e.is_error && !READ_ONLY_TOOLS.contains(&e.tool.as_str()))
        .collect();
    if action_events.is_empty() {
        return Err("trace contains no successful action events to compile".to_string());
    }

    let steps: Vec<SkillStep> = action_events
        .iter()
        .map(|event| SkillStep {
            tool: event.tool.clone(),
            arguments_template: replace_values_with_slots(&event.arguments, slot_values),
        })
        .collect();

    let slots = slot_values
        .iter()
        .map(|&(slot_name, example)| SkillSlot {
            name: slot_name.to_string(),
            description: format!("Value substituted for {{{{{slot_name}}}}}"),
            example: example.to_string(),
        })
        .collect();

    let preconditions = action_events.first().and_then(|e| e.state_before.clone());
    let postconditions = action_events.last().and_then(|e| e.state_after.clone());

    Ok(ParameterizedSkill {
        name: name.into(),
        description: description.into(),
        package,
        slots,
        steps,
        preconditions,
        postconditions,
        success_count: 1,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use time::OffsetDateTime;

    fn trace_event(
        seq: u64,
        tool: &str,
        arguments: Value,
        is_error: bool,
        state_before: Option<&str>,
        state_after: Option<&str>,
    ) -> TraceEvent {
        TraceEvent {
            seq,
            ts: OffsetDateTime::now_utc(),
            tool: tool.to_string(),
            arguments,
            is_error,
            duration_ms: 42,
            result_preview: String::new(),
            state_before: state_before.map(str::to_string),
            state_after: state_after.map(str::to_string),
            top_labels: Vec::new(),
            status: Some("ok".to_string()),
        }
    }

    #[test]
    fn compiles_trace_and_instantiates_for_new_slot_values() {
        let events = vec![
            trace_event(
                1,
                "android_get_ui_tree",
                json!({}),
                false,
                Some("home"),
                Some("home"),
            ),
            trace_event(
                2,
                "android_explore_and_click",
                json!({"target": "Invoice #4082"}),
                false,
                Some("ledger"),
                Some("detail"),
            ),
            trace_event(
                3,
                "android_tap",
                json!({"x": 100, "y": 200}),
                true,
                Some("detail"),
                Some("detail"),
            ),
            trace_event(
                4,
                "android_navigate_to_node",
                json!({"target": "Open Invoice #4082 summary"}),
                false,
                Some("detail"),
                Some("summary"),
            ),
        ];

        let skill = compile_trace_to_skill(
            "open_invoice_summary",
            "Open an invoice and navigate to its summary",
            Some("com.example.vault".to_string()),
            &events,
            &[("invoice_id", "#4082")],
        )
        .unwrap();

        assert_eq!(skill.steps.len(), 2);
        assert_eq!(skill.preconditions.as_deref(), Some("ledger"));
        assert_eq!(skill.postconditions.as_deref(), Some("summary"));
        assert_eq!(
            skill.steps[0].arguments_template,
            json!({"target": "Invoice {{invoice_id}}"})
        );

        let mut params = HashMap::new();
        params.insert("invoice_id".to_string(), "#9901".to_string());
        let instantiated = skill.instantiate(&params).unwrap();
        assert_eq!(
            instantiated[0].arguments_template,
            json!({"target": "Invoice #9901"})
        );
        assert_eq!(
            instantiated[1].arguments_template,
            json!({"target": "Open Invoice #9901 summary"})
        );

        let missing = skill.instantiate(&HashMap::new());
        assert!(missing.is_err());
    }

    #[test]
    fn skill_library_round_trips_json_and_increments_success_count() {
        let dir = std::env::temp_dir().join(format!(
            "droidpath-skills-test-{}-{}",
            std::process::id(),
            OffsetDateTime::now_utc().unix_timestamp_nanos()
        ));
        let path = dir.join("skills.json");

        let events = vec![trace_event(
            1,
            "android_explore_and_click",
            json!({"target": "Alice"}),
            false,
            Some("chats"),
            Some("chat_open"),
        )];
        let s1 = compile_trace_to_skill(
            "open_chat",
            "Open chat",
            None,
            &events,
            &[("name", "Alice")],
        )
        .unwrap();
        let s2 = compile_trace_to_skill(
            "open_chat",
            "Open chat",
            None,
            &events,
            &[("name", "Alice")],
        )
        .unwrap();

        let mut lib = SkillLibrary::new();
        lib.upsert(s1);
        lib.upsert(s2);
        assert_eq!(lib.find_by_name("open_chat").unwrap().success_count, 2);

        lib.save(&path).unwrap();
        let loaded = SkillLibrary::load(&path).unwrap();
        assert_eq!(loaded, lib);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
