//! Deterministic Mobile Synthetic Monitoring / CI QA flow runner (`droidpath-mcp run-flow`).
//!
//! Supports both YAML (`.yaml` / `.yml`) and JSON (`.json`, including existing
//! `recipes/*.json` files) with `${param}` substitution, per-step assertions,
//! PII-safe JUnit XML export, and optional OpenTelemetry OTLP trace parenting.

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::sync::Arc;
use std::time::Instant;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::otel::{
    is_safety_gate_status, new_span_id, new_trace_id, now_unix_nanos, OtlpAttribute, OtlpExporter,
    OtlpSpan, SPAN_KIND_INTERNAL, STATUS_CODE_ERROR, STATUS_CODE_OK,
};
use super::protocol::DroidPathMcpServerCore;
use super::trace::result_status;
use super::trace_junit::escape_xml;

/// Parameter definition inside a flow file.
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct FlowParamDef {
    pub name: String,
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub required: bool,
    #[serde(default)]
    pub default: Option<Value>,
    #[serde(default)]
    pub example: Option<Value>,
}

/// Assertions evaluated against a step's tool output.
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
pub struct FlowExpect {
    #[serde(default)]
    pub contains: Option<String>,
    #[serde(default)]
    pub not_contains: Option<String>,
    #[serde(default)]
    pub status: Option<String>,
}

fn deserialize_null_default<'de, D, T>(deserializer: D) -> Result<T, D::Error>
where
    T: Default + Deserialize<'de>,
    D: serde::Deserializer<'de>,
{
    Ok(Option::<T>::deserialize(deserializer)?.unwrap_or_default())
}

/// Single step in a synthetic flow.
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct FlowStep {
    #[serde(default)]
    pub name: Option<String>,
    pub tool: String,
    #[serde(default, deserialize_with = "deserialize_null_default")]
    pub arguments: Map<String, Value>,
    #[serde(default)]
    pub note: Option<String>,
    #[serde(default)]
    pub expect: Option<FlowExpect>,
    #[serde(default)]
    pub continue_on_error: bool,
}

/// Parsed flow specification (from YAML or JSON).
#[derive(Clone, Debug)]
pub struct FlowSpec {
    pub name: String,
    pub description: Option<String>,
    pub parameters: Vec<FlowParamDef>,
    pub steps: Vec<FlowStep>,
}

/// Flow with all `${param}` placeholders resolved and ready to execute.
#[derive(Clone, Debug, Serialize)]
pub struct ResolvedFlow {
    pub name: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    pub steps: Vec<FlowStep>,
}

/// Outcome of a single executed step.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(tag = "outcome", rename_all = "snake_case")]
pub enum StepOutcome {
    Passed,
    Failed { reason: String },
    Skipped { reason: String },
}

/// Per-step execution report (PII-safe: no raw arguments or screen previews).
#[derive(Clone, Debug, Serialize)]
pub struct StepReport {
    pub seq: usize,
    pub name: String,
    pub tool: String,
    pub duration_ms: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub status: Option<String>,
    #[serde(flatten)]
    pub outcome: StepOutcome,
}

/// Aggregate execution report for a synthetic flow run.
#[derive(Clone, Debug, Serialize)]
pub struct FlowRunReport {
    pub flow: String,
    pub duration_ms: u64,
    pub total: usize,
    pub passed: usize,
    pub failed: usize,
    pub skipped: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub stopped_reason: Option<String>,
    pub steps: Vec<StepReport>,
}

impl FlowRunReport {
    /// Exit code following DroidPath recipe conventions:
    /// - `0`: all steps passed
    /// - `1`: one or more steps failed
    /// - `3`: stopped deliberately by a safety gate (`requires_confirmation` / `secure_screen_active`)
    pub fn exit_code(&self) -> u8 {
        if self.failed > 0 {
            1
        } else if self
            .stopped_reason
            .as_deref()
            .is_some_and(is_safety_gate_status)
        {
            3
        } else {
            0
        }
    }
}

/// Parses a flow from either JSON or YAML text.
pub fn parse_flow_str(input: &str) -> Result<FlowSpec, String> {
    let trimmed = input.trim_start_matches('\u{feff}').trim();
    if trimmed.is_empty() {
        return Err("Flow file is empty".to_string());
    }
    let root: Value = if trimmed.starts_with('{') {
        serde_json::from_str(trimmed).map_err(|e| format!("Invalid JSON flow: {e}"))?
    } else {
        parse_yaml_subset(trimmed)?
    };
    flow_from_value(root)
}

fn flow_from_value(root: Value) -> Result<FlowSpec, String> {
    let obj = root
        .as_object()
        .ok_or_else(|| "Flow root must be a mapping/object".to_string())?;
    let name = obj
        .get("name")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .unwrap_or("droidpath-flow")
        .to_string();
    let description = obj
        .get("description")
        .and_then(Value::as_str)
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty());

    let mut parameters = Vec::new();
    if let Some(params_val) = obj.get("parameters") {
        match params_val {
            Value::Array(arr) => {
                for item in arr {
                    let def: FlowParamDef = serde_json::from_value(item.clone())
                        .map_err(|e| format!("Invalid parameter definition: {e}"))?;
                    parameters.push(def);
                }
            }
            Value::Object(map) => {
                for (k, v) in map {
                    parameters.push(FlowParamDef {
                        name: k.clone(),
                        description: None,
                        required: v.is_null(),
                        default: if v.is_null() { None } else { Some(v.clone()) },
                        example: None,
                    });
                }
            }
            Value::Null => {}
            _ => {
                return Err("'parameters' must be a mapping or a list of parameter objects".into());
            }
        }
    }

    let steps_val = obj
        .get("steps")
        .ok_or_else(|| "Flow is missing required 'steps' list".to_string())?;
    let steps: Vec<FlowStep> = serde_json::from_value(steps_val.clone())
        .map_err(|e| format!("Invalid 'steps' definition: {e}"))?;
    if steps.is_empty() {
        return Err("Flow 'steps' list must contain at least one step".to_string());
    }
    for (idx, step) in steps.iter().enumerate() {
        if step.tool.trim().is_empty() {
            return Err(format!(
                "Step {} is missing a non-empty 'tool' name",
                idx + 1
            ));
        }
    }

    Ok(FlowSpec {
        name,
        description,
        parameters,
        steps,
    })
}

/// Resolves all `${param}` placeholders using CLI overrides, `DROIDPATH_PARAM_<NAME>`
/// environment variables, and flow defaults.
pub fn resolve_flow(
    spec: &FlowSpec,
    cli_params: &BTreeMap<String, String>,
    env_lookup: impl Fn(&str) -> Option<String>,
) -> Result<ResolvedFlow, String> {
    let mut values: BTreeMap<String, String> = BTreeMap::new();

    for def in &spec.parameters {
        let env_key = format!("DROIDPATH_PARAM_{}", def.name.to_ascii_uppercase());
        if let Some(v) = cli_params.get(&def.name) {
            values.insert(def.name.clone(), v.clone());
        } else if let Some(v) = env_lookup(&env_key).filter(|s| !s.is_empty()) {
            values.insert(def.name.clone(), v);
        } else if let Some(default_val) = &def.default {
            values.insert(def.name.clone(), value_to_param_string(default_val));
        } else if def.required {
            return Err(format!(
                "Missing required flow parameter '{}' (pass --param {}=<value> or set {env_key})",
                def.name, def.name
            ));
        }
    }

    // Also include any extra CLI parameters not declared in `parameters`.
    for (k, v) in cli_params {
        values.entry(k.clone()).or_insert_with(|| v.clone());
    }

    let mut resolved_steps = Vec::with_capacity(spec.steps.len());
    for step in &spec.steps {
        let args = substitute_map(&step.arguments, &values)?;
        let expect = match &step.expect {
            Some(exp) => Some(FlowExpect {
                contains: exp
                    .contains
                    .as_deref()
                    .map(|s| substitute_str(s, &values))
                    .transpose()?,
                not_contains: exp
                    .not_contains
                    .as_deref()
                    .map(|s| substitute_str(s, &values))
                    .transpose()?,
                status: exp
                    .status
                    .as_deref()
                    .map(|s| substitute_str(s, &values))
                    .transpose()?,
            }),
            None => None,
        };
        resolved_steps.push(FlowStep {
            name: step.name.clone(),
            tool: step.tool.clone(),
            arguments: args,
            note: step.note.clone(),
            expect,
            continue_on_error: step.continue_on_error,
        });
    }

    Ok(ResolvedFlow {
        name: spec.name.clone(),
        description: spec.description.clone(),
        steps: resolved_steps,
    })
}

fn value_to_param_string(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        other => other.to_string(),
    }
}

fn substitute_map(
    map: &Map<String, Value>,
    params: &BTreeMap<String, String>,
) -> Result<Map<String, Value>, String> {
    let mut out = Map::with_capacity(map.len());
    for (k, v) in map {
        out.insert(k.clone(), substitute_value(v, params)?);
    }
    Ok(out)
}

fn substitute_value(val: &Value, params: &BTreeMap<String, String>) -> Result<Value, String> {
    match val {
        Value::String(s) => Ok(Value::String(substitute_str(s, params)?)),
        Value::Array(arr) => {
            let mut out = Vec::with_capacity(arr.len());
            for item in arr {
                out.push(substitute_value(item, params)?);
            }
            Ok(Value::Array(out))
        }
        Value::Object(map) => Ok(Value::Object(substitute_map(map, params)?)),
        other => Ok(other.clone()),
    }
}

fn substitute_str(input: &str, params: &BTreeMap<String, String>) -> Result<String, String> {
    let mut out = String::with_capacity(input.len());
    let mut rest = input;
    while let Some(start) = rest.find("${") {
        out.push_str(&rest[..start]);
        let after = &rest[start + 2..];
        let Some(end) = after.find('}') else {
            return Err(format!("Unclosed parameter placeholder in '{input}'"));
        };
        let key = after[..end].trim();
        let val = params.get(key).ok_or_else(|| {
            format!(
                "Unresolved parameter '${{{key}}}' (pass --param {key}=<value> or define it in 'parameters')"
            )
        })?;
        out.push_str(val);
        rest = &after[end + 1..];
    }
    out.push_str(rest);
    Ok(out)
}

/// Executes a resolved flow sequentially against `DroidPathMcpServerCore`.
pub async fn run_flow(
    core: &DroidPathMcpServerCore,
    flow: &ResolvedFlow,
    serial: Option<&str>,
    otlp: Option<Arc<OtlpExporter>>,
) -> FlowRunReport {
    let flow_started = Instant::now();
    let flow_start_ns = now_unix_nanos();
    let flow_trace_id = otlp.as_ref().map(|_| new_trace_id());
    let flow_span_id = otlp.as_ref().map(|_| new_span_id());
    let parent_ctx = flow_trace_id.as_deref().zip(flow_span_id.as_deref());

    let mut step_reports = Vec::with_capacity(flow.steps.len());
    let mut passed = 0usize;
    let mut failed = 0usize;
    let mut skipped = 0usize;
    let mut stopped_reason: Option<String> = None;

    for (idx, step) in flow.steps.iter().enumerate() {
        let seq = idx + 1;
        let label = step
            .name
            .as_deref()
            .filter(|s| !s.trim().is_empty())
            .unwrap_or(&step.tool)
            .to_string();

        let mut args = step.arguments.clone();
        if let Some(s) = serial.filter(|s| !s.is_empty()) {
            args.entry("serial".to_string())
                .or_insert_with(|| Value::String(s.to_string()));
        }

        let step_started = Instant::now();
        let result = core
            .execute_tool_with_parent(&step.tool, &args, parent_ctx)
            .await;
        let duration_ms = step_started.elapsed().as_millis() as u64;
        let status = result_status(&result.text);

        if let Some(st) = status.as_deref().filter(|s| is_safety_gate_status(s)) {
            skipped += 1;
            stopped_reason = Some(st.to_string());
            step_reports.push(StepReport {
                seq,
                name: label,
                tool: step.tool.clone(),
                duration_ms,
                status: Some(st.to_string()),
                outcome: StepOutcome::Skipped {
                    reason: st.to_string(),
                },
            });
            break;
        }

        let outcome = if result.is_error {
            StepOutcome::Failed {
                reason: "tool call returned an error".to_string(),
            }
        } else if let Some(err) =
            evaluate_expect(step.expect.as_ref(), &result.text, status.as_deref())
        {
            StepOutcome::Failed { reason: err }
        } else {
            StepOutcome::Passed
        };

        let is_fail = matches!(outcome, StepOutcome::Failed { .. });
        if is_fail {
            failed += 1;
        } else {
            passed += 1;
        }

        step_reports.push(StepReport {
            seq,
            name: label,
            tool: step.tool.clone(),
            duration_ms,
            status,
            outcome,
        });

        if is_fail && !step.continue_on_error {
            stopped_reason = Some("step_failed".to_string());
            break;
        }
    }

    let duration_ms = flow_started.elapsed().as_millis() as u64;
    let report = FlowRunReport {
        flow: flow.name.clone(),
        duration_ms,
        total: step_reports.len(),
        passed,
        failed,
        skipped,
        stopped_reason,
        steps: step_reports,
    };

    if let (Some(exporter), Some(trace_id), Some(span_id)) = (otlp, flow_trace_id, flow_span_id) {
        let status_word = match report.exit_code() {
            0 => "passed",
            3 => report.stopped_reason.as_deref().unwrap_or("safety_stop"),
            _ => "failed",
        };
        exporter.emit(OtlpSpan {
            trace_id,
            span_id,
            parent_span_id: None,
            name: "droidpath.synthetic_flow".to_string(),
            kind: SPAN_KIND_INTERNAL,
            start_time_unix_nano: flow_start_ns,
            end_time_unix_nano: now_unix_nanos(),
            attributes: vec![
                OtlpAttribute::str("droidpath.flow.name", report.flow.clone()),
                OtlpAttribute::int("droidpath.flow.steps_total", report.total as i64),
                OtlpAttribute::int("droidpath.flow.steps_passed", report.passed as i64),
                OtlpAttribute::int("droidpath.flow.steps_failed", report.failed as i64),
                OtlpAttribute::int("droidpath.flow.steps_skipped", report.skipped as i64),
                OtlpAttribute::str("droidpath.flow.status", status_word),
            ],
            status_code: if report.failed > 0 {
                STATUS_CODE_ERROR
            } else {
                STATUS_CODE_OK
            },
            status_message: (report.failed > 0).then(|| "synthetic flow failed".to_string()),
        });
    }

    report
}

fn evaluate_expect(
    expect: Option<&FlowExpect>,
    result_text: &str,
    status: Option<&str>,
) -> Option<String> {
    let expect = expect?;
    if let Some(needle) = expect.contains.as_deref().filter(|s| !s.is_empty()) {
        if !result_text
            .to_ascii_lowercase()
            .contains(&needle.to_ascii_lowercase())
        {
            return Some("expect.contains assertion did not match".to_string());
        }
    }
    if let Some(forbidden) = expect.not_contains.as_deref().filter(|s| !s.is_empty()) {
        if result_text
            .to_ascii_lowercase()
            .contains(&forbidden.to_ascii_lowercase())
        {
            return Some("expect.not_contains assertion matched unexpectedly".to_string());
        }
    }
    if let Some(expected_status) = expect.status.as_deref().filter(|s| !s.is_empty()) {
        let actual = status.unwrap_or("ok");
        if actual != expected_status {
            return Some(format!(
                "expect.status mismatch (expected '{expected_status}', got '{actual}')"
            ));
        }
    }
    None
}

/// Renders a synthetic flow report as PII-safe JUnit XML.
/// Never includes tool arguments, typed text, or raw screen labels.
pub fn render_flow_junit(report: &FlowRunReport) -> String {
    let secs = |ms: u64| format!("{:.3}", ms as f64 / 1000.0);
    let suite_name = if report.flow.is_empty() {
        "droidpath-flow"
    } else {
        &report.flow
    };

    let mut x = String::with_capacity(256 + report.steps.len() * 200);
    x.push_str("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<testsuites>\n");
    let _ = writeln!(
        x,
        "  <testsuite name=\"{}\" tests=\"{}\" failures=\"{}\" errors=\"0\" skipped=\"{}\" time=\"{}\">",
        escape_xml(suite_name),
        report.total,
        report.failed,
        report.skipped,
        secs(report.duration_ms)
    );
    for step in &report.steps {
        let case_name = if step.name == step.tool {
            format!("{} {}", step.seq, step.tool)
        } else {
            format!("{} {} ({})", step.seq, step.name, step.tool)
        };
        let _ = write!(
            x,
            "    <testcase classname=\"droidpath.flow\" name=\"{}\" time=\"{}\"",
            escape_xml(&case_name),
            secs(step.duration_ms)
        );
        match &step.outcome {
            StepOutcome::Passed => x.push_str("/>\n"),
            StepOutcome::Skipped { reason } => {
                let _ = writeln!(
                    x,
                    "><skipped message=\"{}\"/></testcase>",
                    escape_xml(reason)
                );
            }
            StepOutcome::Failed { reason } => {
                let _ = writeln!(
                    x,
                    "><failure message=\"{}\" type=\"assertion\"/></testcase>",
                    escape_xml(reason)
                );
            }
        }
    }
    x.push_str("  </testsuite>\n</testsuites>\n");
    x
}

// ---------------------------------------------------------------------------
// Minimal, zero-dependency YAML subset parser -> serde_json::Value
// Supports mappings, sequences, nested blocks, `- key: value` sequence items,
// inline `{...}` / `[...]`, quoted/unquoted scalars, and `#` comments.
// ---------------------------------------------------------------------------

#[derive(Debug)]
struct YamlLine {
    line_no: usize,
    indent: usize,
    text: String,
}

fn parse_yaml_subset(input: &str) -> Result<Value, String> {
    let mut lines = Vec::new();
    for (idx, raw) in input.lines().enumerate() {
        let stripped = strip_yaml_comment(raw);
        let trimmed = stripped.trim();
        if trimmed.is_empty() || trimmed == "---" || trimmed == "..." {
            continue;
        }
        let indent = stripped.bytes().take_while(|&b| b == b' ').count();
        if stripped.as_bytes().get(indent) == Some(&b'\t') {
            return Err(format!(
                "YAML parse error on line {}: tabs are not supported for indentation",
                idx + 1
            ));
        }
        lines.push(YamlLine {
            line_no: idx + 1,
            indent,
            text: trimmed.to_string(),
        });
    }
    if lines.is_empty() {
        return Err("YAML document is empty".to_string());
    }
    let mut pos = 0;
    let base_indent = lines[0].indent;
    parse_yaml_block(&lines, &mut pos, base_indent)
}

fn parse_yaml_block(
    lines: &[YamlLine],
    pos: &mut usize,
    min_indent: usize,
) -> Result<Value, String> {
    if *pos >= lines.len() {
        return Ok(Value::Null);
    }
    let line = &lines[*pos];
    if line.text == "-" || line.text.starts_with("- ") {
        parse_yaml_seq(lines, pos, line.indent)
    } else if split_yaml_key_val(&line.text).is_some() {
        parse_yaml_map(lines, pos, min_indent.max(line.indent))
    } else {
        let val = parse_yaml_scalar(&line.text, line.line_no)?;
        *pos += 1;
        Ok(val)
    }
}

fn parse_yaml_seq(lines: &[YamlLine], pos: &mut usize, seq_indent: usize) -> Result<Value, String> {
    let mut items = Vec::new();
    while *pos < lines.len() {
        let line = &lines[*pos];
        if line.indent < seq_indent {
            break;
        }
        if line.indent > seq_indent {
            return Err(format!(
                "YAML parse error on line {}: unexpected indentation in sequence",
                line.line_no
            ));
        }
        let rest = if line.text == "-" {
            ""
        } else if let Some(r) = line.text.strip_prefix("- ") {
            r.trim()
        } else {
            break;
        };
        let line_no = line.line_no;
        *pos += 1;

        if rest.is_empty() {
            if *pos < lines.len() && lines[*pos].indent > seq_indent {
                let child_indent = lines[*pos].indent;
                items.push(parse_yaml_block(lines, pos, child_indent)?);
            } else {
                items.push(Value::Null);
            }
        } else if let Some((k, v)) = split_yaml_key_val(rest) {
            // Sequence item starts an inline mapping: `- key: value`
            let mut map = Map::new();
            let item_indent = seq_indent + 2;
            let first_val = if v.is_empty() {
                if *pos < lines.len() && lines[*pos].indent > item_indent {
                    let child_indent = lines[*pos].indent;
                    parse_yaml_block(lines, pos, child_indent)?
                } else {
                    Value::Null
                }
            } else {
                parse_yaml_scalar(v, line_no)?
            };
            map.insert(unquote_yaml_key(k)?, first_val);

            // Absorb continuation keys indented at `>= item_indent` (specifically matching the first continuation key's indent).
            if *pos < lines.len() && lines[*pos].indent > seq_indent {
                let cont_indent = lines[*pos].indent;
                if let Value::Object(extra) = parse_yaml_map(lines, pos, cont_indent)? {
                    for (ek, ev) in extra {
                        map.insert(ek, ev);
                    }
                }
            }
            items.push(Value::Object(map));
        } else {
            items.push(parse_yaml_scalar(rest, line_no)?);
        }
    }
    Ok(Value::Array(items))
}

fn parse_yaml_map(lines: &[YamlLine], pos: &mut usize, map_indent: usize) -> Result<Value, String> {
    let mut map = Map::new();
    while *pos < lines.len() {
        let line = &lines[*pos];
        if line.indent < map_indent {
            break;
        }
        if line.indent > map_indent {
            return Err(format!(
                "YAML parse error on line {}: unexpected indentation in mapping",
                line.line_no
            ));
        }
        if line.text == "-" || line.text.starts_with("- ") {
            break;
        }
        let Some((k, v)) = split_yaml_key_val(&line.text) else {
            return Err(format!(
                "YAML parse error on line {}: expected 'key: value'",
                line.line_no
            ));
        };
        let key = unquote_yaml_key(k)?;
        let line_no = line.line_no;
        *pos += 1;

        let val = if v.is_empty() {
            if *pos < lines.len() && lines[*pos].indent > map_indent {
                let child_indent = lines[*pos].indent;
                parse_yaml_block(lines, pos, child_indent)?
            } else {
                Value::Null
            }
        } else {
            parse_yaml_scalar(v, line_no)?
        };
        map.insert(key, val);
    }
    Ok(Value::Object(map))
}

fn split_yaml_key_val(text: &str) -> Option<(&str, &str)> {
    let mut in_single = false;
    let mut in_double = false;
    let mut escaped = false;
    let bytes = text.as_bytes();
    for (i, &b) in bytes.iter().enumerate() {
        if escaped {
            escaped = false;
            continue;
        }
        match b {
            b'\\' if in_double => escaped = true,
            b'\'' if !in_double => in_single = !in_single,
            b'"' if !in_single => in_double = !in_double,
            b':' if !in_single && !in_double => {
                let next = bytes.get(i + 1).copied();
                if next.is_none() || next == Some(b' ') || next == Some(b'\t') {
                    let key = text[..i].trim();
                    let val = text[i + 1..].trim();
                    if !key.is_empty() {
                        return Some((key, val));
                    }
                }
            }
            _ => {}
        }
    }
    None
}

fn unquote_yaml_key(k: &str) -> Result<String, String> {
    if (k.starts_with('"') && k.ends_with('"') && k.len() >= 2)
        || (k.starts_with('\'') && k.ends_with('\'') && k.len() >= 2)
    {
        match parse_yaml_scalar(k, 0)? {
            Value::String(s) => Ok(s),
            _ => Ok(k.to_string()),
        }
    } else {
        Ok(k.to_string())
    }
}

fn parse_yaml_scalar(raw: &str, line_no: usize) -> Result<Value, String> {
    let s = raw.trim();
    if s.is_empty() || s == "null" || s == "~" {
        return Ok(Value::Null);
    }
    if s == "true" {
        return Ok(Value::Bool(true));
    }
    if s == "false" {
        return Ok(Value::Bool(false));
    }
    if s.starts_with('{') || s.starts_with('[') {
        return serde_json::from_str(s).map_err(|e| {
            format!("YAML parse error on line {line_no}: invalid inline collection: {e}")
        });
    }
    if s.starts_with('"') && s.ends_with('"') && s.len() >= 2 {
        return serde_json::from_str(s).map_err(|e| {
            format!("YAML parse error on line {line_no}: invalid double-quoted string: {e}")
        });
    }
    if s.starts_with('\'') && s.ends_with('\'') && s.len() >= 2 {
        let inner = &s[1..s.len() - 1];
        return Ok(Value::String(inner.replace("''", "'")));
    }
    if let Ok(i) = s.parse::<i64>() {
        return Ok(Value::Number(i.into()));
    }
    if let Ok(f) = s.parse::<f64>() {
        if let Some(n) = serde_json::Number::from_f64(f) {
            return Ok(Value::Number(n));
        }
    }
    Ok(Value::String(s.to_string()))
}

fn strip_yaml_comment(line: &str) -> &str {
    let mut in_single = false;
    let mut in_double = false;
    let mut escaped = false;
    let bytes = line.as_bytes();
    for (i, &b) in bytes.iter().enumerate() {
        if escaped {
            escaped = false;
            continue;
        }
        match b {
            b'\\' if in_double => escaped = true,
            b'\'' if !in_double => in_single = !in_single,
            b'"' if !in_single => in_double = !in_double,
            b'#' if !in_single
                && !in_double
                && (i == 0 || bytes[i - 1] == b' ' || bytes[i - 1] == b'\t') =>
            {
                return &line[..i];
            }
            _ => {}
        }
    }
    line
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adb::DroidPathAdbRunner;
    use crate::manager::DroidPathManager;

    const SAMPLE_YAML: &str = r#"
# Mobile synthetic smoke check
name: settings-smoke
description: Verify Settings page opens
parameters:
  settings_page: Battery
  package: com.android.settings
steps:
  - name: Launch Settings
    tool: android_launch_app
    arguments:
      package: "${package}"
  - name: Navigate to page
    tool: android_navigate_to_node
    arguments:
      target: "${settings_page}"
      auto_explore: true
  - name: Read tree
    tool: android_get_ui_tree
    arguments: {}
    expect:
      contains: "${settings_page}"
"#;

    #[test]
    fn parses_yaml_flow_and_resolves_params() {
        let spec = parse_flow_str(SAMPLE_YAML).unwrap();
        assert_eq!(spec.name, "settings-smoke");
        assert_eq!(spec.steps.len(), 3);
        assert_eq!(spec.steps[1].arguments["auto_explore"], Value::Bool(true));

        let mut cli = BTreeMap::new();
        cli.insert("settings_page".into(), "Display".into());
        let resolved = resolve_flow(&spec, &cli, |_| None).unwrap();
        assert_eq!(resolved.steps[1].arguments["target"], "Display");
        assert_eq!(
            resolved.steps[2]
                .expect
                .as_ref()
                .unwrap()
                .contains
                .as_deref(),
            Some("Display")
        );
    }

    #[test]
    fn parses_existing_recipe_json_format() {
        let recipe = r#"{
          "schema_version": 1,
          "id": "recipe-settings-toggle-check",
          "name": "Settings toggle check",
          "parameters": [
            { "name": "settings_page", "required": true, "default": null, "example": "Battery" }
          ],
          "steps": [
            { "tool": "android_navigate_to_node", "arguments": { "target": "${settings_page}", "auto_explore": true } }
          ]
        }"#;
        let spec = parse_flow_str(recipe).unwrap();
        // Missing required param must fail cleanly.
        assert!(resolve_flow(&spec, &BTreeMap::new(), |_| None).is_err());

        // Env var DROIDPATH_PARAM_SETTINGS_PAGE fills it.
        let resolved = resolve_flow(&spec, &BTreeMap::new(), |k| {
            (k == "DROIDPATH_PARAM_SETTINGS_PAGE").then(|| "Network".into())
        })
        .unwrap();
        assert_eq!(resolved.steps[0].arguments["target"], "Network");
    }

    #[test]
    fn rejects_unresolved_placeholder() {
        let yaml = "name: bad\nsteps:\n  - tool: android_tap\n    arguments:\n      target: \"${missing}\"\n";
        let spec = parse_flow_str(yaml).unwrap();
        let err = resolve_flow(&spec, &BTreeMap::new(), |_| None).unwrap_err();
        assert!(err.contains("missing"));
    }

    #[test]
    fn parses_empty_arguments_and_unquoted_urls_in_yaml() {
        let yaml = r#"
name: edge-cases
parameters:
  url: https://example.com:8443/path?a=1#frag
steps:
  - name: Empty args key
    tool: android_get_ui_tree
    arguments:
  - name: Omitted args key
    tool: android_graph_stats
  - name: Open unquoted URL
    tool: android_open_url
    arguments:
      url: ${url}
"#;
        let spec = parse_flow_str(yaml).unwrap();
        assert_eq!(spec.steps.len(), 3);
        assert!(spec.steps[0].arguments.is_empty());
        assert!(spec.steps[1].arguments.is_empty());
        let resolved = resolve_flow(&spec, &BTreeMap::new(), |_| None).unwrap();
        assert_eq!(
            resolved.steps[2].arguments["url"],
            "https://example.com:8443/path?a=1#frag"
        );
    }

    #[test]
    fn renders_pii_safe_junit_xml() {
        let report = FlowRunReport {
            flow: "smoke<>&".into(),
            duration_ms: 1250,
            total: 3,
            passed: 1,
            failed: 1,
            skipped: 1,
            stopped_reason: Some("requires_confirmation".into()),
            steps: vec![
                StepReport {
                    seq: 1,
                    name: "Stats".into(),
                    tool: "android_graph_stats".into(),
                    duration_ms: 50,
                    status: Some("ok".into()),
                    outcome: StepOutcome::Passed,
                },
                StepReport {
                    seq: 2,
                    name: "Verify label".into(),
                    tool: "android_get_ui_tree".into(),
                    duration_ms: 200,
                    status: None,
                    outcome: StepOutcome::Failed {
                        reason: "expect.contains assertion did not match".into(),
                    },
                },
                StepReport {
                    seq: 3,
                    name: "Pay".into(),
                    tool: "android_explore_and_click".into(),
                    duration_ms: 1000,
                    status: Some("requires_confirmation".into()),
                    outcome: StepOutcome::Skipped {
                        reason: "requires_confirmation".into(),
                    },
                },
            ],
        };
        let xml = render_flow_junit(&report);
        assert!(xml.contains("name=\"smoke&lt;&gt;&amp;\""));
        assert!(
            xml.contains("tests=\"3\" failures=\"1\" errors=\"0\" skipped=\"1\" time=\"1.250\"")
        );
        assert!(xml.contains("name=\"1 Stats (android_graph_stats)\""));
        assert!(xml.contains("<failure message=\"expect.contains assertion did not match\""));
        assert!(xml.contains("<skipped message=\"requires_confirmation\"/>"));
    }

    #[tokio::test]
    async fn runs_offline_flow_and_emits_otlp_parent_and_child_spans() {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        use tokio::net::TcpListener;

        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let server = tokio::spawn(async move {
            let (mut sock, _) = listener.accept().await.unwrap();
            let mut buf = Vec::new();
            let mut tmp = [0u8; 4096];
            loop {
                let n = sock.read(&mut tmp).await.unwrap();
                if n == 0 {
                    break;
                }
                buf.extend_from_slice(&tmp[..n]);
                if let Some(pos) = buf.windows(4).position(|w| w == b"\r\n\r\n") {
                    let head = String::from_utf8_lossy(&buf[..pos]);
                    let len = head
                        .lines()
                        .find_map(|l| {
                            let (k, v) = l.split_once(':')?;
                            k.eq_ignore_ascii_case("content-length")
                                .then(|| v.trim().parse::<usize>().ok())
                                .flatten()
                        })
                        .unwrap_or(0);
                    if buf.len() >= pos + 4 + len {
                        break;
                    }
                }
            }
            let _ = sock
                .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
                .await;
            String::from_utf8(buf).unwrap()
        });

        let otlp_cfg = super::super::otel::OtlpConfig::new(
            &format!("http://{addr}"),
            Some("droidpath-synthetic-test"),
            vec![],
            true,
        )
        .unwrap();
        let exporter = Arc::new(OtlpExporter::start(otlp_cfg).unwrap());

        let adb = DroidPathAdbRunner::default();
        adb.set_disabled(true);
        let graph_path = std::env::temp_dir().join(format!(
            "dp_flow_test_{}.json",
            uuid::Uuid::new_v4().simple()
        ));
        let manager = DroidPathManager::new_with_seed(0, graph_path, None, adb, None, None, true);
        let core = DroidPathMcpServerCore::new(manager).with_otlp(Arc::clone(&exporter));

        let yaml = r#"
name: graph-stats-smoke
steps:
  - name: Check Spatial Graph
    tool: android_graph_stats
    arguments: {}
    expect:
      contains: "vertex"
"#;
        let spec = parse_flow_str(yaml).unwrap();
        let resolved = resolve_flow(&spec, &BTreeMap::new(), |_| None).unwrap();
        let report = run_flow(&core, &resolved, None, Some(Arc::clone(&exporter))).await;

        assert_eq!(report.exit_code(), 0);
        assert_eq!(report.passed, 1);
        assert_eq!(report.failed, 0);

        exporter.flush().await.unwrap();
        let raw_http = server.await.unwrap();
        let (_, body) = raw_http.split_once("\r\n\r\n").unwrap();
        let json: Value = serde_json::from_str(body).unwrap();
        let spans = json["resourceSpans"][0]["scopeSpans"][0]["spans"]
            .as_array()
            .unwrap();
        assert_eq!(spans.len(), 2);
        let child = spans
            .iter()
            .find(|s| s["name"] == "droidpath.telemetry")
            .unwrap();
        let root = spans
            .iter()
            .find(|s| s["name"] == "droidpath.synthetic_flow")
            .unwrap();
        assert_eq!(child["traceId"], root["traceId"]);
        assert_eq!(child["parentSpanId"], root["spanId"]);
    }
}
