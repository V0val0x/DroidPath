use std::collections::HashMap;
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use std::sync::Arc;

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use crate::adb::{parse_settings_shortcut, DroidPathAdbRunner, TypedText};
use crate::bridge::{ExploreOutcome, ShadowNavigationOutcome};
use crate::input::NaturalTiming;
use crate::manager::DroidPathManager;
use crate::protocol::{is_text_field_class, ShadowCompactNode, ShadowUINode};
use crate::router::steady::{wait_for_steady_target, Placed, Steady, STILL_MOVING};
use crate::router::{MacroActionExecutor, PathDeviationError};
use crate::shadow_dom::{check_node_actionability, BoundsRect, ShadowTreeIndex};
use crate::spatial_graph::{
    assess_compact_with_capability, AgenticFeedback, AgenticFeedbackBuilder, AttributedUIAction,
    CapabilityPolicy, HazardCategory, HazardousActionAssessment, HazardousActionClassifier,
    ScreenContext, ScreenLayoutHasher,
};

use super::screen_info::{parse_rotation, parse_wm_density, parse_wm_size, ScreenInfo};
use super::settle::{ScreenSignature, SettleConfig, SettleState, SettleTracker};
use super::som;
use super::stored_settings::StoredSetting;
use super::url_guard::validate_open_url;
use super::xml_fallback::DroidPathUITreeFallbackParser;

/// First line of a compact screen that is protected.
const SECURE_SCREEN_NOTE: &str = "secure_screen_active: a protected screen is open and its content is hidden. Ask the user to unlock or finish it on the phone.\n";

/// How long to wait for a window without an accessibility root to draw before
/// it is reported as a secure screen. Biometric prompts stop at once.
const SECURE_SCREEN_WAIT_GRACE: std::time::Duration = std::time::Duration::from_secs(3);

/// `am start -W` returns when the app has drawn. On a busy computer an emulator
/// was seen to need more than 10 s for it.
const LAUNCH_LIMIT_SECONDS: f64 = 25.0;

/// Words that name a field whose content must not be kept.
const PROTECTED_FIELD_MARKERS: [&str; 12] = [
    "password",
    "passwd",
    "passcode",
    "pin_input",
    "pininput",
    "pin code",
    "cvv",
    "cvc",
    "security_code",
    "security code",
    "парол",
    "пин-код",
];

/// DPAD_CENTER, SPACE, ENTER and NUMPAD_ENTER activate a button or submit a form.
const SUBMIT_KEYS: [&str; 4] = ["23", "62", "66", "160"];

/// HOME, BACK, VOLUME_UP, VOLUME_DOWN, POWER, APP_SWITCH, WAKEUP.
const SECURE_SCREEN_SAFE_KEYS: [&str; 7] = ["3", "4", "24", "25", "26", "187", "224"];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct McpJsonRpcRequest {
    pub jsonrpc: Option<String>,
    pub id: Option<Value>,
    pub method: String,
    pub params: Option<Map<String, Value>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct McpJsonRpcError {
    pub code: i32,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct McpJsonRpcResponse {
    pub jsonrpc: String,
    pub id: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<McpJsonRpcError>,
}

impl McpJsonRpcResponse {
    pub fn ok(id: Value, result: Value) -> Self {
        Self {
            jsonrpc: "2.0".to_string(),
            id,
            result: Some(result),
            error: None,
        }
    }

    pub fn err(id: Value, code: i32, message: impl Into<String>) -> Self {
        Self {
            jsonrpc: "2.0".to_string(),
            id,
            result: None,
            error: Some(McpJsonRpcError {
                code,
                message: message.into(),
            }),
        }
    }
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct McpToolAnnotations {
    pub title: &'static str,
    pub read_only_hint: bool,
    pub destructive_hint: bool,
    pub idempotent_hint: bool,
    pub open_world_hint: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct McpToolDefinition {
    pub name: &'static str,
    pub description: &'static str,
    #[serde(rename = "inputSchema")]
    pub input_schema: Value,
    pub annotations: McpToolAnnotations,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum McpContentBlock {
    Text { text: String },
    Image { data: String, mime_type: String },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct McpToolResult {
    pub text: String,
    pub is_error: bool,
    pub extra_content: Vec<McpContentBlock>,
}

impl McpToolResult {
    pub fn text(text: impl Into<String>, is_error: bool) -> Self {
        Self {
            text: text.into(),
            is_error,
            extra_content: Vec::new(),
        }
    }

    pub fn text_with_image(
        text: impl Into<String>,
        image_base64: impl Into<String>,
        mime_type: impl Into<String>,
        is_error: bool,
    ) -> Self {
        Self {
            text: text.into(),
            is_error,
            extra_content: vec![McpContentBlock::Image {
                data: image_base64.into(),
                mime_type: mime_type.into(),
            }],
        }
    }

    pub fn to_json_value(&self) -> Value {
        let mut blocks = Vec::with_capacity(1 + self.extra_content.len());
        blocks.push(json!({
            "type": "text",
            "text": self.text
        }));
        for block in &self.extra_content {
            match block {
                McpContentBlock::Text { text } => blocks.push(json!({
                    "type": "text",
                    "text": text
                })),
                McpContentBlock::Image { data, mime_type } => blocks.push(json!({
                    "type": "image",
                    "data": data,
                    "mimeType": mime_type
                })),
            }
        }
        json!({
            "content": blocks,
            "isError": self.is_error
        })
    }
}

/// Controls which MCP tool catalog is advertised by `tools/list` and schema export.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum ToolsetProfile {
    /// Full catalog (all tools with detailed descriptions).
    #[default]
    Full,
    /// Compact 7-tool core subset with concise descriptions to minimize prompt
    /// token overhead for local/small models.
    Minimal,
}

impl ToolsetProfile {
    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "full" | "default" | "all" => Some(Self::Full),
            "minimal" | "compact" | "small" => Some(Self::Minimal),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Full => "full",
            Self::Minimal => "minimal",
        }
    }
}

pub struct DroidPathMcpServerCore {
    pub manager: Arc<DroidPathManager>,
    pub adb_runner: DroidPathAdbRunner,
    /// Relay mode has no local ADB: the daemon stream arrives over the relay
    /// bridge and all serials resolve to the synthetic `relay` device id.
    pub relay_mode: bool,
    trace: Option<Arc<super::trace::TraceWriter>>,
    otlp: Option<Arc<super::otel::OtlpExporter>>,
    otlp_seq: AtomicU64,
    /// Consecutive "element not found" answers, for `auto_vision_fallback`.
    miss_streak: AtomicU32,
    /// When the daemon last failed to start for a direct input or wait call.
    stream_failed_at: tokio::sync::Mutex<Option<std::time::Instant>>,
    /// Last compact screen sent to the client per device serial, used by `screen_diff` delta mode.
    last_rendered_screen: tokio::sync::Mutex<HashMap<String, String>>,
    settle: SettleConfig,
    toolset: ToolsetProfile,
}

impl DroidPathMcpServerCore {
    pub const PROTOCOL_VERSION: &'static str = "2025-03-26";
    pub const SERVER_VERSION: &'static str = env!("CARGO_PKG_VERSION");

    pub fn new(manager: Arc<DroidPathManager>) -> Self {
        let adb_runner = manager.adb_runner().clone();
        Self {
            manager,
            adb_runner,
            relay_mode: false,
            trace: None,
            otlp: None,
            otlp_seq: AtomicU64::new(0),
            miss_streak: AtomicU32::new(0),
            stream_failed_at: tokio::sync::Mutex::new(None),
            last_rendered_screen: tokio::sync::Mutex::new(HashMap::new()),
            settle: SettleConfig::default(),
            toolset: ToolsetProfile::Full,
        }
    }

    /// Selects which tool catalog profile is advertised by `tools/list`.
    pub fn with_toolset(mut self, toolset: ToolsetProfile) -> Self {
        self.toolset = toolset;
        self
    }

    /// Returns the configured tool catalog profile.
    pub fn toolset(&self) -> ToolsetProfile {
        self.toolset
    }

    /// Changes how long action tools wait for the screen to react.
    pub fn with_settle(mut self, settle: SettleConfig) -> Self {
        self.settle = settle;
        self
    }

    /// Records every `execute_tool` call to a redacted JSONL trace.
    pub fn with_trace(mut self, writer: Arc<super::trace::TraceWriter>) -> Self {
        self.trace = Some(writer);
        self
    }

    /// Exports OpenTelemetry OTLP/HTTP trace spans for every `execute_tool` call.
    pub fn with_otlp(mut self, exporter: Arc<super::otel::OtlpExporter>) -> Self {
        self.otlp = Some(exporter);
        self
    }

    pub fn with_relay_mode(mut self) -> Self {
        self.relay_mode = true;
        self
    }

    async fn resolve_serial(&self, requested: Option<&str>) -> Result<String, String> {
        if self.relay_mode {
            return Ok(requested
                .map(str::trim)
                .filter(|value| !value.is_empty())
                .unwrap_or("relay")
                .to_string());
        }
        self.adb_runner
            .resolve_target_serial(requested)
            .await
            .map_err(|e| e.to_string())
    }

    pub async fn handle_raw_request_data(&self, data: &[u8]) -> Option<Vec<u8>> {
        let request: McpJsonRpcRequest = match serde_json::from_slice(data) {
            Ok(req) => req,
            Err(err) => {
                let resp =
                    McpJsonRpcResponse::err(Value::Null, -32700, format!("Parse error: {err}"));
                return serde_json::to_vec(&resp).ok();
            }
        };

        // JSON-RPC notifications have no `id`
        let req_id = request.id?;

        let response = match request.method.as_str() {
            "initialize" => {
                let requested = request
                    .params
                    .as_ref()
                    .and_then(|p| p.get("protocolVersion"))
                    .and_then(Value::as_str);
                let protocol_version = match requested {
                    Some(v @ ("2024-11-05" | "2025-03-26" | "2025-06-18")) => v,
                    _ => Self::PROTOCOL_VERSION,
                };
                McpJsonRpcResponse::ok(
                    req_id,
                    json!({
                        "protocolVersion": protocol_version,
                        "capabilities": {
                            "tools": { "listChanged": false }
                        },
                        "serverInfo": {
                            "name": "droidpath-mcp",
                            "version": Self::SERVER_VERSION
                        }
                    }),
                )
            }

            "ping" => McpJsonRpcResponse::ok(req_id, json!({})),

            "tools/list" => {
                let defs = Self::tool_definitions_for(self.toolset);
                McpJsonRpcResponse::ok(req_id, json!({ "tools": defs }))
            }

            "tools/call" => {
                let name = request
                    .params
                    .as_ref()
                    .and_then(|p| p.get("name"))
                    .and_then(Value::as_str)
                    .unwrap_or("");
                let arguments = request
                    .params
                    .as_ref()
                    .and_then(|p| p.get("arguments"))
                    .and_then(Value::as_object)
                    .cloned()
                    .unwrap_or_default();

                if name.is_empty() {
                    McpJsonRpcResponse::err(req_id, -32602, "Missing tool name in params.name")
                } else {
                    let result = self.execute_tool(name, &arguments).await;
                    McpJsonRpcResponse::ok(req_id, result.to_json_value())
                }
            }

            other => McpJsonRpcResponse::err(req_id, -32601, format!("Method not found: {other}")),
        };

        serde_json::to_vec(&response).ok()
    }

    pub fn tool_definitions_for(profile: ToolsetProfile) -> Vec<McpToolDefinition> {
        match profile {
            ToolsetProfile::Full => Self::tool_definitions(),
            ToolsetProfile::Minimal => Self::minimal_tool_definitions(),
        }
    }

    fn minimal_tool_definitions() -> Vec<McpToolDefinition> {
        let serial = json!({
            "type": "string",
            "description": "Optional ADB device serial."
        });
        let include_screen = json!({
            "type": "boolean",
            "default": false,
            "description": "Return the settled compact screen in `screen`."
        });
        let screen_diff = json!({
            "type": "boolean",
            "default": false,
            "description": "Return compact diff (+ added, - removed, ~ changed) vs previous screen when app is unchanged; falls back to full screen on page/app change."
        });
        let confirmed = json!({
            "type": "boolean",
            "default": false,
            "description": "Set true ONLY after explicit user confirmation for a requires_confirmation stop."
        });

        vec![
            McpToolDefinition {
                name: "android_navigate_to_node",
                description: "Route to an Android screen or element via the persisted A* graph (set auto_explore=true to fall back to live discovery). Stops on requires_confirmation or secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "target": { "type": "string", "description": "Target label, resource-id, package, or screen title." },
                        "auto_explore": { "type": "boolean", "default": false, "description": "Fall back to live scrolling discovery if no route exists." },
                        "confirmed": confirmed,
                        "include_screen": include_screen,
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Navigate to Android Screen or Node",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_explore_and_click",
                description: "Find and tap an element on the current screen (or 'Screen > Item' breadcrumb) with bounded scrolling. Stops on requires_confirmation or secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "target": { "type": "string", "description": "Target label, resource-id, content-desc, or 'Screen > Item'." },
                        "max_scrolls": { "type": "integer", "minimum": 0, "maximum": 10, "default": 8, "description": "Max bounded scrolls (0-10)." },
                        "confirmed": confirmed,
                        "include_screen": include_screen,
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": ["target"]
                }),
                annotations: McpToolAnnotations {
                    title: "Discover and Click Android Element",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_get_ui_tree",
                description: "Read the live Android accessibility UI tree (format='compact' for one line per element, 'diff' for delta vs previous read, or 'json'). Read-only.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "format": { "type": "string", "enum": ["json", "compact", "diff"], "default": "json", "description": "Output format: json, compact, or diff." },
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Read Live Android UI Tree",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_tap_element",
                description: "Tap an element by text, resource_id, content_desc, or pixel coordinates (x, y). Stops on requires_confirmation or secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "x": { "type": "integer", "minimum": 0 },
                        "y": { "type": "integer", "minimum": 0 },
                        "text": { "type": "string" },
                        "resource_id": { "type": "string" },
                        "content_desc": { "type": "string" },
                        "confirmed": confirmed,
                        "include_screen": include_screen,
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Tap Android Element or Coordinates",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_type_text",
                description: "Type text into the currently focused field (replaces text unless append=true; empty string clears). Stops on requires_confirmation or secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "text": { "type": "string" },
                        "press_enter": { "type": "boolean", "default": false },
                        "append": { "type": "boolean", "default": false },
                        "confirmed": confirmed,
                        "include_screen": include_screen,
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": ["text"]
                }),
                annotations: McpToolAnnotations {
                    title: "Type Text into Focused Android Field",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_swipe",
                description: "Swipe from (x1, y1) to (x2, y2) over duration_ms. Stops on requires_confirmation or secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "x1": { "type": "integer", "minimum": 0 },
                        "y1": { "type": "integer", "minimum": 0 },
                        "x2": { "type": "integer", "minimum": 0 },
                        "y2": { "type": "integer", "minimum": 0 },
                        "duration_ms": { "type": "integer", "minimum": 50, "maximum": 5000, "default": 300 },
                        "confirmed": confirmed,
                        "include_screen": include_screen,
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": ["x1", "y1", "x2", "y2"]
                }),
                annotations: McpToolAnnotations {
                    title: "Perform Android Touch Swipe",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_keyevent",
                description: "Send a system/hardware keyevent (HOME, BACK, ENTER, DELETE, VOLUME_UP, POWER, or KeyEvent code). Stops on requires_confirmation or secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "keycode": { "type": "string" },
                        "confirmed": confirmed,
                        "include_screen": include_screen,
                        "screen_diff": screen_diff,
                        "device_serial": serial
                    },
                    "required": ["keycode"]
                }),
                annotations: McpToolAnnotations {
                    title: "Send Android Hardware/System Keyevent",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
        ]
    }

    pub fn tool_definitions() -> Vec<McpToolDefinition> {
        let serial_prop = json!({
            "type": "string",
            "description": "Optional ADB device serial from android_list_devices. Defaults to the first connected Android device."
        });

        let screen_prop = json!({
            "type": "boolean",
            "default": false,
            "description": "When true, waits until the screen is quiet and returns it in `screen`, one line per element: x,y Class \"label\" #resource_id [flags]. Saves a separate android_get_ui_tree call. Default: false."
        });

        let screen_diff_prop = json!({
            "type": "boolean",
            "default": false,
            "description": "When true, implies include_screen and returns only a compact line diff (+ added, - removed, ~ changed) against the previous screen sent to the client when the foreground app is unchanged; falls back cleanly to the full compact screen on first read, app change, or full-page transition. Default: false."
        });

        vec![
            McpToolDefinition {
                name: "android_navigate_to_node",
                description: "Computes and executes a shortest multi-step tap/swipe route to an Android screen or UI element using the persisted navigation graph without intermediate LLM calls. Use for known multi-screen workflows on the first connected ADB device (or device_serial); set auto_explore to true to fall back to live discovery if no cached route exists, or use android_explore_and_click for single-screen searches and android_tap_element for an already-visible control. Blocks until arrival, pauses with requires_confirmation on hazardous steps unless confirmed=true, and returns JSON with status (arrived, already_at_target, no_route, target_not_found, secure_screen_active, or path_deviation error), screen hashes, and executed steps.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Target UI text, resource-id, Android package name, or screen title (e.g. 'Night Light', 'Display'). Provide at least one of target or target_hash."
                        },
                        "target_hash": {
                            "type": "string",
                            "description": "Exact target layout hash in '0x...' hexadecimal or unsigned integer format. Optional alternative when target text is omitted."
                        },
                        "max_steps": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 30,
                            "default": 12,
                            "description": "Maximum navigation hops allowed across the graph before aborting (clamped to 1-30). Default: 12."
                        },
                        "step_timeout_ms": {
                            "type": "integer",
                            "minimum": 250,
                            "maximum": 10000,
                            "default": 2000,
                            "description": "Blocking per-step UI settlement wait timeout in milliseconds while verifying screen transitions (clamped to 250-10000). Default: 2000."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a previously blocked hazardous action (payment, purchase, delete). Default: false."
                        },
                        "auto_explore": {
                            "type": "boolean",
                            "default": false,
                            "description": "When true, automatically falls back to live scrolling discovery and graph recording if no cached route reaches the target. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Navigate to Android Screen or Node",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_explore_and_click",
                description: "Finds and taps an Android UI element on the current screen (or via a 'Screen > Item' breadcrumb) using live accessibility scanning, bounded scrolling, and optional graph routing on the first connected ADB device or device_serial. Use when the target may require scrolling or is absent from the navigation graph; prefer android_navigate_to_node for learned multi-screen paths, android_tap_element for known coordinates or selectors, or android_get_ui_tree to inspect without acting. Blocks until completion, records new transitions to disk, gates hazardous actions behind requires_confirmation unless confirmed=true, and returns JSON with status (explored_and_clicked, arrived_via_graph, not_tapped when no tap was sent, or top-20 PII-redacted candidates under needs_selection when no match meets threshold).",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Non-empty target UI label, resource_id suffix, content_desc, or 'Screen > Item' breadcrumb path (e.g. 'Night Light', 'Display > Night Light')."
                        },
                        "max_scrolls": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 10,
                            "default": 8,
                            "description": "Maximum bounded list scrolls (down, then back up) during live search before returning candidates (clamped to 0-10). The search stops earlier at both ends of the list. Default: 8."
                        },
                        "step_timeout_ms": {
                            "type": "integer",
                            "minimum": 250,
                            "maximum": 10000,
                            "default": 2000,
                            "description": "Blocking per-step UI settlement wait in milliseconds after scrolls or route steps (clamped to 250-10000). Default: 2000."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous/irreversible element. Default: false."
                        },
                        "prefer_graph_route": {
                            "type": "boolean",
                            "default": true,
                            "description": "When true, tries known graph routes before performing live on-screen scrolling search. Default: true."
                        },
                        "auto_vision_fallback": {
                            "type": "boolean",
                            "default": false,
                            "description": "When true, the second consecutive miss also returns a compressed screenshot with numbered boxes around the clickable elements. Never captures FLAG_SECURE screens. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["target"]
                }),
                annotations: McpToolAnnotations {
                    title: "Discover and Click Android Element",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_get_ui_tree",
                description: "Reads visible Android UI nodes from the live accessibility stream (falling back to uiautomator XML dump if the stream is cold) on the first connected ADB device or device_serial. Use for read-only UI inspection without touching the screen or modifying the navigation graph; prefer android_graph_stats for learned graph telemetry, or android_explore_and_click to locate and tap in a single call. Supports opt-in hybrid UI Tree + Vision streaming via include_vision=true (off by default, strictly blocked on FLAG_SECURE/biometric screens) to attach a heavily compressed JPEG screenshot alongside the structured UI tree for multimodal agents. Returns a JSON array of nodes (or a hybrid object + MCP image block when include_vision=true).",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "format": {
                            "type": "string",
                            "enum": ["json", "compact", "diff"],
                            "default": "json",
                            "description": "'compact' waits until the screen is quiet and returns text, one line per readable or usable element: x,y Class \"label\" #resource_id [flags]. 'diff' returns only a compact line diff (+ added, - removed, ~ changed) vs the previous screen when the foreground app is unchanged, falling back cleanly to the full compact screen on first read or page/app change. Default: json."
                        },
                        "screen_diff": screen_diff_prop,
                        "include_vision": {
                            "type": "boolean",
                            "default": false,
                            "description": "Opt-in multimodal mode: when true, attaches a heavily compressed downscaled JPEG screenshot alongside the UI node tree as a second MCP image content block. Strictly disabled by default and automatically blocked on FLAG_SECURE / biometric screens."
                        },
                        "vision_max_width": {
                            "type": "integer",
                            "minimum": 160,
                            "maximum": 1080,
                            "default": 540,
                            "description": "Maximum pixel width for the downscaled JPEG screenshot when include_vision is true (clamped to 160-1080). Default: 540."
                        },
                        "vision_quality": {
                            "type": "integer",
                            "minimum": 10,
                            "maximum": 85,
                            "default": 50,
                            "description": "JPEG compression quality (10-85) when include_vision is true. Lower values minimize multimodal token and bandwidth overhead. Default: 50."
                        },
                        "auto_vision_fallback": {
                            "type": "boolean",
                            "default": false,
                            "description": "When true, attaches a compressed screenshot with numbered boxes around the clickable elements, but only if fewer than 5 nodes have labels or the last 2 element lookups missed; the result is then an object with nodes and vision.marks instead of an array. Ignored when include_vision is true. Never captures FLAG_SECURE screens. Default: false."
                        },
                        "device_serial": serial_prop
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Read Live Android UI Tree",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_graph_stats",
                description: "Returns a read-only telemetry snapshot of the persisted Android UI navigation graph without sending input to any device. Use before android_navigate_to_node to verify whether routes exist, inspect the active screen hash, or check accessibility daemon status; use android_get_ui_tree instead to inspect live UI elements on screen. Takes no arguments, executes locally without requiring an active device (reporting zero counts if no graph is learned yet), and returns JSON with vertex_count, seed_vertex_count, hydrated_vertex_count, edge_count, current_state_hash (0x hex or null), current_package, daemon_state, has_fresh_shadow_dom, and storage_path.",
                input_schema: json!({
                    "type": "object",
                    "properties": {},
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Get Spatial Graph Telemetry",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_list_devices",
                description: "Lists connected Android devices visible to ADB over USB or Wi-Fi without altering device state. Use in multi-device setups to obtain exact device_serial values for other Android tools; unnecessary when only one device is attached because action tools default to the first device. Runs quickly in read-only mode and returns a JSON array of objects with serial, model, and connection ('usb' or 'wifi'), or an error if ADB is unavailable.",
                input_schema: json!({
                    "type": "object",
                    "properties": {},
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "List Connected Android Devices",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_tap_element",
                description: "Taps the first connected Android device (or device_serial) at exact screen pixel coordinates (x, y from top-left (0, 0); takes precedence if paired with selectors) or by matching a visible element via text, resource_id, or content_desc. Use when coordinates or exact selectors on the current screen are already known; prefer android_explore_and_click for off-screen scrolling or fuzzy matching, and android_swipe for dragging/scrolling. Records the tap in the persisted navigation graph, blocks briefly during selector lookup and input injection, and returns confirmation text with tapped coordinates or an error if inputs are missing or no node matches. Stops with requires_confirmation when the target is hazardous (pay, send, delete), also for raw coordinates over a visible button, unless confirmed=true, and with secure_screen_active on FLAG_SECURE screens.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "x": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Horizontal tap position in screen pixels from the left edge (top-left origin 0, 0). Requires y; takes precedence over text/id/desc selectors."
                        },
                        "y": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Vertical tap position in screen pixels from the top edge (top-left origin 0, 0). Requires x; takes precedence over text/id/desc selectors."
                        },
                        "text": {
                            "type": "string",
                            "description": "Case-insensitive text match against visible UI nodes (combined with resource_id/content_desc when multiple selectors are provided)."
                        },
                        "resource_id": {
                            "type": "string",
                            "description": "Substring/suffix match against view resource-id (e.g. 'com.android.settings:id/search_bar')."
                        },
                        "content_desc": {
                            "type": "string",
                            "description": "Case-insensitive substring match against accessibility content-desc."
                        },
                        "natural_timing": {
                            "type": "boolean",
                            "default": false,
                            "description": "QA input variation, off by default: taps 4-10 px away from the centre but always inside the element's bounds, and holds the touch for 60-140 ms. Slower than a plain tap."
                        },
                        "timing_seed": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Seed for natural_timing. Pass the seed from an earlier result to repeat the same variation. Random when omitted."
                        },
                        "auto_vision_fallback": {
                            "type": "boolean",
                            "default": false,
                            "description": "When true, the second consecutive 'element not found' answer also returns a compressed screenshot with numbered boxes around the clickable elements. Never captures FLAG_SECURE screens. Default: false."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous element. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Tap Android Element or Coordinates",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_swipe",
                description: "Performs a blocking touch swipe from start (x1, y1) to end (x2, y2) in screen pixel coordinates (top-left origin (0, 0)) over duration_ms on the first connected ADB device or device_serial, and records the swipe edge in the navigation graph. Use for custom coordinate-based scrolling, dismissing panels, or dragging when start and end pixels are known; prefer android_explore_and_click to scroll and click a named list item automatically, android_tap_element for single taps, and android_navigate_to_node for learned paths. Blocks until the swipe finishes and returns confirmation text with coordinates and effective duration in ms, or an error if ADB fails. A sideways swipe that starts on a hazardous label (slide to pay) stops with requires_confirmation unless confirmed=true. Stops with secure_screen_active on FLAG_SECURE screens.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "x1": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Swipe start X coordinate in screen pixels from the left edge (>= 0)."
                        },
                        "y1": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Swipe start Y coordinate in screen pixels from the top edge (>= 0)."
                        },
                        "x2": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Swipe end X coordinate in screen pixels from the left edge (>= 0)."
                        },
                        "y2": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Swipe end Y coordinate in screen pixels from the top edge (>= 0)."
                        },
                        "duration_ms": {
                            "type": "integer",
                            "minimum": 50,
                            "maximum": 5000,
                            "default": 300,
                            "description": "Optional swipe duration in milliseconds (clamped to 50-5000). When omitted, uses zero-fling daemon timing or 300 ms on ADB shell fallback."
                        },
                        "natural_timing": {
                            "type": "boolean",
                            "default": false,
                            "description": "QA input variation, off by default: varies the duration by up to 15% and draws a slightly curved path between the same end points (a straight one when the daemon is older than 2.6.0 or input goes through adb)."
                        },
                        "timing_seed": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Seed for natural_timing. Pass the seed from an earlier result to repeat the same variation. Random when omitted."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous element. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["x1", "y1", "x2", "y2"]
                }),
                annotations: McpToolAnnotations {
                    title: "Perform Android Touch Swipe",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_type_text",
                description: "Types ASCII or Unicode text into the currently focused Android input field on the first connected ADB device (or device_serial), optionally sending ENTER afterward. The text replaces what the field holds; append=true keeps it and adds to its end, and an empty text clears the field. The result tells which happened: when the field refuses direct input, adb inserts at the cursor instead. Records the input action in the navigation graph. Works over a relay: the on-device daemon inserts the text with ACTION_SET_TEXT, with an adb fallback on a USB-connected host. Focus the field first with android_tap_element or android_explore_and_click if no cursor is active; use android_keyevent instead for navigation or hardware keys. Blocks until text entry completes and returns the typed character count, or an error if dispatch fails. With press_enter it stops with requires_confirmation, typing nothing, while a hazardous button (Send, Pay) is on screen, unless confirmed=true. Stops with secure_screen_active on FLAG_SECURE screens.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": "ASCII or Unicode string to type into the currently focused field. An empty string clears the field."
                        },
                        "press_enter": {
                            "type": "boolean",
                            "default": false,
                            "description": "When true, sends Android ENTER (keycode 66) immediately after typing. Default: false."
                        },
                        "append": {
                            "type": "boolean",
                            "default": false,
                            "description": "When true, keeps the text already in the field and adds to its end. Default: false, the new text replaces it."
                        },
                        "natural_timing": {
                            "type": "boolean",
                            "default": false,
                            "description": "QA input variation, off by default: inserts the text character by character with varied pauses, so that text watchers and live search run between keystrokes. Much slower than a plain insert."
                        },
                        "timing_seed": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Seed for natural_timing. Pass the seed from an earlier result to repeat the same variation. Random when omitted."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous element. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["text"]
                }),
                annotations: McpToolAnnotations {
                    title: "Type Text into Focused Android Field",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_keyevent",
                description: "Sends a system or hardware Android keyevent (such as HOME, BACK, ENTER, APP_SWITCH, POWER, VOLUME_UP, or an integer KeyEvent code) to the first connected ADB device (or device_serial) and records the action in the navigation graph. Use for system navigation, dismissing dialogs (BACK), toggling screen sleep (POWER), or hardware keys instead of coordinate/selector UI tools (android_tap_element, android_swipe, android_type_text); note POWER alters device lock state. Blocks until dispatched and returns the key name and numeric code, or an error on unrecognized key names or ADB failure. ENTER, SPACE and DPAD_CENTER stop with requires_confirmation while a hazardous button (Send, Pay) is on screen, unless confirmed=true. On FLAG_SECURE screens only HOME, BACK, APP_SWITCH, POWER, WAKEUP and volume keys are sent; other keys stop with secure_screen_active.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "keycode": {
                            "type": "string",
                            "description": "Case-insensitive Android key name (optional 'KEYCODE_' prefix: HOME, BACK, RECENTS, APP_SWITCH, ENTER, DELETE, VOLUME_UP, VOLUME_DOWN, POWER, WAKEUP, NOTIFICATION, PASTE) or unsigned integer Android KeyEvent code (e.g. '3', '4', '26')."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous element. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["keycode"]
                }),
                annotations: McpToolAnnotations {
                    title: "Send Android Hardware/System Keyevent",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_launch_app",
                description: "Opens an installed Android app by package name on the first connected ADB device (or device_serial) and waits for the foreground window to change. Use it instead of HOME plus launcher search when an agent has to start an app; it returns the foreground window after the launch. It goes through adb, so it needs USB/Wi-Fi adb, not relay or standalone Companion mode. Hazardous packages stop with requires_confirmation unless confirmed=true.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "package": {
                            "type": "string",
                            "description": "Android package name to launch, e.g. 'com.android.settings' or 'com.google.android.deskclock'."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Set true only after the user explicitly approved launching a hazardous package."
                        },
                        "first_page": {
                            "type": "boolean",
                            "default": false,
                            "description": "Open the app on its first page instead of the page it was left on. Closes its open pages, so unsaved input there is lost. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["package"]
                }),
                annotations: McpToolAnnotations {
                    title: "Launch Android App",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_wait_for",
                description: "Waits until a text or content-desc label appears or disappears in the live Android accessibility tree on the first connected ADB device (or device_serial). Use it right after an action to verify the screen really changed instead of assuming it did; it forces snapshots from the daemon while polling. Returns JSON with status (appeared, disappeared, timeout or secure_screen_active), the matched flag and elapsed time.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": "Case-insensitive substring to match against node text. Provide this or content_desc."
                        },
                        "content_desc": {
                            "type": "string",
                            "description": "Case-insensitive substring to match against accessibility content-desc."
                        },
                        "state": {
                            "type": "string",
                            "enum": ["appeared", "disappeared"],
                            "default": "appeared",
                            "description": "Wait for the label to appear (default) or to disappear."
                        },
                        "timeout_ms": {
                            "type": "integer",
                            "minimum": 100,
                            "maximum": 15000,
                            "default": 3000,
                            "description": "How long to poll before returning status 'timeout'."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Wait for Android UI State",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_set_slider",
                description: "Sets an Android slider (SeekBar, for example brightness or volume) to an exact fraction on the first connected ADB device (or device_serial). A plain swipe moves the slider but does not reliably land on a requested value, so this tool finds the element by text, resource_id or content_desc, computes the target x from its bounds and presses at that position. The fraction is a position on the element's track; the app may map it nonlinearly (Android maps the brightness slider through a perceptual curve), so read the resulting value back if you need an exact setting. Use android_swipe only when the exact value does not matter. Returns JSON with the target coordinates and the element bounds. Stops with requires_confirmation on hazardous sliders (slide to pay) unless confirmed=true, and with secure_screen_active on FLAG_SECURE screens.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "fraction": {
                            "type": "number",
                            "minimum": 0,
                            "maximum": 1,
                            "description": "Target position: 0.0 is the left/minimum end, 1.0 the right/maximum end."
                        },
                        "text": {
                            "type": "string",
                            "description": "Case-insensitive text match for the slider node."
                        },
                        "resource_id": {
                            "type": "string",
                            "description": "Substring/suffix match against the slider view resource-id."
                        },
                        "content_desc": {
                            "type": "string",
                            "description": "Case-insensitive substring match against accessibility content-desc."
                        },
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous element. Default: false."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["fraction"]
                }),
                annotations: McpToolAnnotations {
                    title: "Set Android Slider",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_long_press",
                description: "Long-presses a node found by label, or raw x/y, for duration_ms (default 600). Use for context menus and drag handles. Stops with requires_confirmation on hazardous targets unless confirmed=true, and with secure_screen_active on FLAG_SECURE screens.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "label": {
                            "type": "string",
                            "description": "Visible text or content description of the node to long-press (case-insensitive substring). Takes precedence over x/y."
                        },
                        "x": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Horizontal position in screen pixels from the left edge. Requires y; used when label is not given."
                        },
                        "y": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Vertical position in screen pixels from the top edge. Requires x; used when label is not given."
                        },
                        "duration_ms": {
                            "type": "integer",
                            "minimum": 300,
                            "maximum": 5000,
                            "default": 600,
                            "description": "Press duration in milliseconds (300 to 5000). Default: 600."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop,
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Must remain false unless re-invoking after explicit user confirmation in chat for a blocked hazardous element. Default: false."
                        }
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Long-Press Android Element or Coordinates",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_open_url",
                description: "Opens a URL, deep link (https, market://, geo:, tel:, mailto: or an app's custom scheme), or allowlisted Android Settings shortcut (`settings:<panel>` where panel is wifi, bluetooth, display, sound, battery, apps, app_details/<package>, location, accessibility, security, date, or network) on the first connected ADB device (or device_serial). file:, content:, javascript:, intent: and data: URLs are rejected, as are URLs with spaces or shell metacharacters ('&' is allowed only after '?'). Checkout-like or otherwise hazardous URLs stop with requires_confirmation unless confirmed=true. It goes through adb, so it needs USB/Wi-Fi adb, not relay mode.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "url": {
                            "type": "string",
                            "maxLength": 2048,
                            "description": "URL, deep link, or settings shortcut to open, e.g. 'https://example.com/a?b=1', 'market://details?id=org.fdroid.fdroid', 'settings:wifi', or 'settings:app_details/com.android.settings'."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop,
                        "confirmed": {
                            "type": "boolean",
                            "default": false,
                            "description": "Set true only after the user explicitly approved opening a hazardous URL. Default: false."
                        }
                    },
                    "required": ["url"]
                }),
                annotations: McpToolAnnotations {
                    title: "Open URL or Deep Link on Android",
                    read_only_hint: false,
                    destructive_hint: false,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_get_screen_info",
                description: "Returns the screen size in pixels (width, height), density_dpi, rotation (0-3) and orientation (portrait or landscape) of the first connected ADB device (or device_serial). Size honours 'wm size' overrides and is reported in the device's natural orientation, so swap width and height when rotation is 1 or 3. If the rotation cannot be read it is reported as 0 with rotation_unknown: true. Read-only; it goes through adb, so it needs a USB developer setup.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "device_serial": serial_prop
                    },
                    "required": []
                }),
                annotations: McpToolAnnotations {
                    title: "Get Android Screen Info",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_get_setting",
                description: "Reads one stored Android setting of the first connected ADB device (or device_serial): bluetooth_on, wifi_on, airplane_mode_on or screen_brightness. No other setting can be read and nothing is changed. Returns {key, value, on, device}: value is the stored text (null if never set), on is true or false for a switch and null when the value is not clearly on or off. Use it to confirm a Wi-Fi or Bluetooth change, because the switch on screen can read off for a while when Android restarts the service behind it. It goes through adb and does not need the on-device daemon; not available in relay mode.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "key": {
                            "type": "string",
                            "enum": super::stored_settings::ALLOWED.map(|s| s.key),
                            "description": "The setting to read, e.g. 'bluetooth_on'."
                        },
                        "device_serial": serial_prop
                    },
                    "required": ["key"]
                }),
                annotations: McpToolAnnotations {
                    title: "Read a Stored Android Setting",
                    read_only_hint: true,
                    destructive_hint: false,
                    idempotent_hint: true,
                    open_world_hint: false,
                },
            },
            McpToolDefinition {
                name: "android_batch_actions",
                description: "Executes an ordered sequence of 1 to 20 Android UI actions (tap, type_text, swipe, keyevent) in a single MCP round-trip for form-filling or multi-step UI input. Every step runs through the full safety pipeline: immediately hard-stops on requires_confirmation (hazardous targets) or secure_screen_active (FLAG_SECURE/biometric) without executing any remaining steps, and never accepts a batch-wide confirmed override (only per-step confirmed=true after explicit user approval). Returns JSON with status (completed, partial_error, requires_confirmation, or secure_screen_active), per-step outcomes, and optional settled screen or screen_diff at the end.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "steps": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 20,
                            "description": "Ordered list of 1 to 20 actions to execute sequentially. Safety gates (requires_confirmation, secure_screen_active) always halt immediately.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "action": {
                                        "type": "string",
                                        "enum": ["tap", "type_text", "swipe", "keyevent"],
                                        "description": "Action kind: 'tap', 'type_text', 'swipe', or 'keyevent'."
                                    },
                                    "x": { "type": "integer", "minimum": 0 },
                                    "y": { "type": "integer", "minimum": 0 },
                                    "text": { "type": "string" },
                                    "resource_id": { "type": "string" },
                                    "content_desc": { "type": "string" },
                                    "press_enter": { "type": "boolean", "default": false },
                                    "append": { "type": "boolean", "default": false },
                                    "x1": { "type": "integer", "minimum": 0 },
                                    "y1": { "type": "integer", "minimum": 0 },
                                    "x2": { "type": "integer", "minimum": 0 },
                                    "y2": { "type": "integer", "minimum": 0 },
                                    "duration_ms": { "type": "integer", "minimum": 50, "maximum": 5000 },
                                    "keycode": { "type": "string" },
                                    "delay_ms": {
                                        "type": "integer",
                                        "minimum": 0,
                                        "maximum": 3000,
                                        "default": 0,
                                        "description": "Optional pause in milliseconds after this step before the next step (0-3000)."
                                    },
                                    "expect_text": {
                                        "type": "string",
                                        "description": "Optional post-step text assertion: after this step executes, waits up to expect_timeout_ms for a visible UI node whose text or content_desc contains this substring (case-insensitive). If unmet, marks the step failed and halts remaining steps when stop_on_error is true."
                                    },
                                    "expect_timeout_ms": {
                                        "type": "integer",
                                        "minimum": 50,
                                        "maximum": 10000,
                                        "default": 1500,
                                        "description": "Timeout in milliseconds to wait for expect_text after this step (50-10000). Default: 1500."
                                    },
                                    "verify_actionable": {
                                        "type": "boolean",
                                        "default": true,
                                        "description": "When true (default), verifies that a tap target in the live Shadow DOM is visible and enabled before dispatching input; halts if the target is disabled or hidden."
                                    },
                                    "confirmed": {
                                        "type": "boolean",
                                        "default": false,
                                        "description": "Per-step confirmation flag. Must remain false unless re-invoking after explicit user approval for a blocked hazardous step."
                                    }
                                },
                                "required": ["action"]
                            }
                        },
                        "stop_on_error": {
                            "type": "boolean",
                            "default": true,
                            "description": "Stop on the first failing step (default: true). Safety stops (requires_confirmation, secure_screen_active) always halt immediately regardless of this flag."
                        },
                        "include_screen": screen_prop.clone(),
                        "screen_diff": screen_diff_prop.clone(),
                        "device_serial": serial_prop.clone()
                    },
                    "required": ["steps"]
                }),
                annotations: McpToolAnnotations {
                    title: "Execute Batch Android Actions",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
            McpToolDefinition {
                name: "android_run_skill",
                description: "Executes a named parameterized skill from the DroidPath SkillLibrary by substituting typed {{slot}} placeholders with params and running each compiled step sequentially through the full safety pipeline (CaMeL capability gate, hazard confirmation, and FLAG_SECURE pause). Use when android_get_ui_tree suggests a matching skill or when replaying a learned multi-step workflow with new parameters. Never accepts a skill-wide confirmed override: hazardous steps always halt immediately with requires_confirmation.",
                input_schema: json!({
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name of the parameterized skill registered in the SkillLibrary."
                        },
                        "params": {
                            "type": "object",
                            "additionalProperties": { "type": "string" },
                            "description": "Key-value map of slot substitutions for {{slot_name}} placeholders declared by the skill."
                        },
                        "stop_on_error": {
                            "type": "boolean",
                            "default": true,
                            "description": "Stop on the first failing step (default: true). Safety stops (requires_confirmation, secure_screen_active) always halt immediately regardless of this flag."
                        },
                        "include_screen": screen_prop,
                        "screen_diff": screen_diff_prop,
                        "device_serial": serial_prop
                    },
                    "required": ["name"]
                }),
                annotations: McpToolAnnotations {
                    title: "Run Parameterized Android Skill",
                    read_only_hint: false,
                    destructive_hint: true,
                    idempotent_hint: false,
                    open_world_hint: true,
                },
            },
        ]
    }

    pub async fn execute_tool(&self, name: &str, arguments: &Map<String, Value>) -> McpToolResult {
        self.execute_tool_with_parent(name, arguments, None).await
    }

    /// Executes an MCP tool call, optionally linking its OpenTelemetry span to a
    /// parent `(trace_id, span_id)` (used by `run-flow`).
    pub async fn execute_tool_with_parent(
        &self,
        name: &str,
        arguments: &Map<String, Value>,
        parent_ctx: Option<(&str, &str)>,
    ) -> McpToolResult {
        let trace = self.trace.clone();
        let otlp = self.otlp.clone();
        if trace.is_none() && otlp.is_none() {
            return self.execute_tool_traced_state(name, arguments).await;
        }
        let seq = match &trace {
            Some(t) => t.next_seq(),
            None => self.otlp_seq.fetch_add(1, Ordering::SeqCst) + 1,
        };
        let started = std::time::Instant::now();
        let start_unix_ns = super::otel::now_unix_nanos();
        let is_type_text = name == "android_type_text";
        let batch_has_type_text = name == "android_batch_actions"
            && arguments
                .get("steps")
                .and_then(Value::as_array)
                .is_some_and(|steps| {
                    steps
                        .iter()
                        .any(|s| s.get("action").and_then(Value::as_str) == Some("type_text"))
                });
        let typed_chars = arguments
            .get("text")
            .and_then(Value::as_str)
            .map(|t| t.chars().count())
            .unwrap_or(0);
        if is_type_text {
            if let (Some(t), Some(typed)) = (&trace, arguments.get("text").and_then(Value::as_str))
            {
                t.remember_typed(typed);
            }
        } else if batch_has_type_text {
            if let (Some(t), Some(steps)) =
                (&trace, arguments.get("steps").and_then(Value::as_array))
            {
                for step in steps {
                    if step.get("action").and_then(Value::as_str) == Some("type_text") {
                        if let Some(typed) = step.get("text").and_then(Value::as_str) {
                            t.remember_typed(typed);
                        }
                    }
                }
            }
        } else if name == "android_run_skill" {
            if let (Some(t), Some(params)) =
                (&trace, arguments.get("params").and_then(Value::as_object))
            {
                for val in params.values() {
                    if let Some(s) = val.as_str() {
                        t.remember_typed(s);
                    }
                }
            }
        }
        let state_before = self
            .state_signature()
            .await
            .map(|s| super::trace::hash_hex(s.1));
        let result = self.execute_tool_traced_state(name, arguments).await;
        let duration_ms = started.elapsed().as_millis() as u64;
        let end_unix_ns = super::otel::now_unix_nanos();
        let state_after = self
            .state_signature()
            .await
            .map(|s| super::trace::hash_hex(s.1));
        let status = super::trace::result_status(&result.text);

        if let Some(exporter) = otlp {
            exporter.record_tool_call(super::otel::ToolSpanRecord {
                tool: name.to_string(),
                seq,
                start_time_unix_nano: start_unix_ns,
                end_time_unix_nano: end_unix_ns,
                duration_ms,
                is_error: result.is_error,
                status: status.clone(),
                state_before: state_before.clone(),
                state_after: state_after.clone(),
                relay_mode: self.relay_mode,
                parent_trace_id: parent_ctx.map(|(t, _)| t.to_string()),
                parent_span_id: parent_ctx.map(|(_, s)| s.to_string()),
            });
        }

        if let Some(trace) = trace {
            // After typing, the focused field holds the typed text: record no
            // screen-derived text for that call at all.
            let top_labels: Vec<String> = if is_type_text || batch_has_type_text {
                Vec::new()
            } else {
                self.top_labels(5)
                    .await
                    .iter()
                    .map(|l| ScreenLayoutHasher::redact_pii(&trace.scrub(l)))
                    .collect()
            };
            let result_preview = if is_type_text {
                if result.is_error {
                    format!(
                        "error: {}",
                        super::trace::preview(&trace.scrub(&result.text))
                    )
                } else if is_stop_result(&result.text) {
                    // A blocked call typed nothing; keep its stop status visible.
                    super::trace::preview(&trace.scrub(&result.text))
                } else {
                    format!("ok: Typed {typed_chars} characters")
                }
            } else if batch_has_type_text {
                if result.is_error {
                    format!(
                        "error: {}",
                        super::trace::preview(&trace.scrub(&result.text))
                    )
                } else if is_stop_result(&result.text) {
                    super::trace::preview(&trace.scrub(&result.text))
                } else {
                    let executed = serde_json::from_str::<Value>(&result.text)
                        .ok()
                        .and_then(|v| v.get("executed_count").and_then(Value::as_u64))
                        .unwrap_or(0);
                    format!("ok: batch executed ({executed} steps)")
                }
            } else if name == "android_open_url" {
                let raw_url = arguments.get("url").and_then(Value::as_str);
                super::trace::preview(
                    &trace.scrub(&super::trace::redact_open_url_text(&result.text, raw_url)),
                )
            } else {
                super::trace::preview(&trace.scrub(&result.text))
            };
            trace
                .record(super::trace::TraceEvent {
                    seq,
                    ts: time::OffsetDateTime::now_utc(),
                    tool: name.to_string(),
                    arguments: trace.scrub_value(&super::trace::redact_arguments(name, arguments)),
                    is_error: result.is_error,
                    duration_ms,
                    result_preview,
                    state_before,
                    state_after,
                    top_labels,
                    status,
                })
                .await;
        }
        result
    }

    async fn execute_tool_traced_state(
        &self,
        name: &str,
        arguments: &Map<String, Value>,
    ) -> McpToolResult {
        // Prose-returning action tools get a short state summary appended, so
        // an agent can verify the screen instead of trusting its own action.
        let tracked = matches!(
            name,
            "android_tap_element"
                | "android_swipe"
                | "android_type_text"
                | "android_keyevent"
                | "android_long_press"
        );
        let include_screen = arguments
            .get("include_screen")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let screen_diff = arguments
            .get("screen_diff")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let serial_key = arguments
            .get("device_serial")
            .or_else(|| arguments.get("serial"))
            .and_then(Value::as_str);
        let wants_screen = (include_screen || screen_diff)
            && name != "android_get_ui_tree"
            && Self::takes_include_screen(name);
        let before = if tracked
            || (matches!(name, "android_batch_actions" | "android_run_skill") && wants_screen)
        {
            self.screen_signature().await
        } else {
            None
        };
        let result = match self.execute_tool_inner(name, arguments).await {
            Ok(res) => res,
            Err(err) => McpToolResult::text(format!("Tool '{name}' error: {err}"), true),
        };
        let started = std::time::Instant::now();
        let result = self.track_misses(name, arguments, result).await;
        let payload = serde_json::from_str::<Value>(&result.text)
            .ok()
            .filter(Value::is_object);
        // A blocked call sent nothing: keep its JSON intact, so that clients
        // can read `status` and stop.
        let stopped = payload.as_ref().is_some_and(|v| {
            matches!(
                v["status"].as_str(),
                Some("requires_confirmation" | "secure_screen_active")
            )
        });
        if payload
            .as_ref()
            .is_some_and(|v| v["status"].as_str() == Some("secure_screen_active"))
        {
            self.clear_screen_baseline(serial_key).await;
        }
        if stopped || (result.is_error && !wants_screen) || !(tracked || wants_screen) {
            return result;
        }
        let Some((mut state, index)) = self.settled_state(before, started, false).await else {
            return result;
        };
        let is_secure = state["secure_screen"].as_bool().unwrap_or(false);
        if is_secure {
            self.clear_screen_baseline(serial_key).await;
        }
        let rendered = if wants_screen && !is_secure {
            Some(
                self.render_screen_for_client(serial_key, &index, screen_diff)
                    .await,
            )
        } else {
            None
        };
        let text = match payload {
            Some(mut payload) => {
                if let Some((screen, is_diff)) = rendered {
                    payload["screen"] = json!(screen);
                    if is_diff {
                        payload["screen_diff"] = json!(true);
                    }
                } else if state["secure_screen"] == true {
                    // Say why there is no screen.
                    payload["secure_screen"] = json!(true);
                }
                // A reader must be able to tell an old or moving screen from a final one.
                for mark in ["stale", "still_changing"] {
                    if wants_screen && state[mark] == true {
                        payload[mark] = json!(true);
                    }
                }
                payload.to_string()
            }
            None => {
                let mut text = result.text;
                if let (Some(_), Some(fields)) = (&rendered, state.as_object_mut()) {
                    // The screen below already shows every label.
                    fields.remove("top_labels");
                }
                text.push_str("\nstate_after: ");
                text.push_str(&state.to_string());
                if let Some((screen, _)) = rendered {
                    text.push_str("\nscreen:\n");
                    text.push_str(&screen);
                }
                text
            }
        };
        McpToolResult {
            text,
            is_error: result.is_error,
            extra_content: result.extra_content,
        }
    }

    async fn baseline_key(&self, serial: Option<&str>) -> String {
        if let Some(s) = serial.map(str::trim).filter(|s| !s.is_empty()) {
            return s.to_string();
        }
        self.manager.active_serial().await.unwrap_or_default()
    }

    /// Renders a compact screen for the client and updates the per-device baseline.
    /// When `diff_mode` is true and the foreground app is unchanged, returns a
    /// compact diff `(delta, true)` when smaller; otherwise falls back cleanly to
    /// `(full_screen, false)`.
    async fn render_screen_for_client(
        &self,
        serial: Option<&str>,
        index: &ShadowTreeIndex,
        diff_mode: bool,
    ) -> (String, bool) {
        let key = self.baseline_key(serial).await;
        let full = super::screen_text::render(index);
        let mut baselines = self.last_rendered_screen.lock().await;
        let diff = if diff_mode {
            baselines
                .get(&key)
                .and_then(|prev| super::screen_text::render_diff(prev, &full))
        } else {
            None
        };
        baselines.insert(key, full.clone());
        match diff {
            Some(delta) => (delta, true),
            None => (full, false),
        }
    }

    async fn clear_screen_baseline(&self, serial: Option<&str>) {
        let key = self.baseline_key(serial).await;
        let mut baselines = self.last_rendered_screen.lock().await;
        if key.is_empty() {
            baselines.clear();
        } else {
            baselines.remove(&key);
        }
    }

    /// Tools whose schema has `include_screen`.
    fn takes_include_screen(name: &str) -> bool {
        matches!(
            name,
            "android_tap_element"
                | "android_swipe"
                | "android_type_text"
                | "android_keyevent"
                | "android_long_press"
                | "android_set_slider"
                | "android_launch_app"
                | "android_open_url"
                | "android_explore_and_click"
                | "android_navigate_to_node"
                | "android_wait_for"
                | "android_batch_actions"
                | "android_run_skill"
        )
    }

    /// Counts consecutive misses of the element-finding tools. With
    /// `auto_vision_fallback` the second miss in a row gets a marked screenshot.
    async fn track_misses(
        &self,
        name: &str,
        arguments: &Map<String, Value>,
        result: McpToolResult,
    ) -> McpToolResult {
        if !matches!(
            name,
            "android_tap_element"
                | "android_long_press"
                | "android_explore_and_click"
                | "android_navigate_to_node"
        ) {
            return result;
        }
        let payload = serde_json::from_str::<Value>(&result.text).ok();
        let missed = payload
            .as_ref()
            .and_then(|v| v.get("status"))
            .and_then(Value::as_str)
            .is_some_and(|status| {
                matches!(
                    status,
                    "element_not_found" | "needs_selection" | "target_not_found" | "no_route"
                )
            });
        if !missed {
            if !result.is_error {
                self.miss_streak.store(0, Ordering::Relaxed);
            }
            return result;
        }
        let misses = self.miss_streak.fetch_add(1, Ordering::Relaxed) + 1;
        let enabled = arguments
            .get("auto_vision_fallback")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let (Some(payload), true) = (payload, enabled && misses >= som::MISS_THRESHOLD) else {
            return result;
        };
        let nodes = match self.manager.bridge.dom_state.current_index().await {
            Some(index) => index.compact_nodes.clone(),
            None => Vec::new(),
        };
        let requested = arguments
            .get("device_serial")
            .or_else(|| arguments.get("serial"))
            .and_then(Value::as_str);
        let Ok(serial) = self.resolve_serial(requested).await else {
            return result;
        };
        self.attach_marked_frame(
            payload,
            &nodes,
            "consecutive_misses",
            &serial,
            (540, 50),
            result.is_error,
        )
        .await
    }

    /// Adds a screenshot with numbered boxes around the clickable nodes.
    /// `FLAG_SECURE` screens are never captured.
    async fn attach_marked_frame(
        &self,
        mut payload: Value,
        nodes: &[ShadowCompactNode],
        reason: &str,
        serial: &str,
        (max_width, quality): (i32, i32),
        is_error: bool,
    ) -> McpToolResult {
        let bridge = &self.manager.bridge;
        if bridge.dom_state.is_secure_screen_active().await {
            payload["vision"] = json!({
                "included": false,
                "fallback_reason": reason,
                "blocked_reason": "FLAG_SECURE",
            });
            return McpToolResult::text(payload.to_string(), is_error);
        }
        let _ = bridge
            .client
            .wait_for_hello(std::time::Duration::from_millis(150))
            .await;
        let frame = bridge
            .client
            .request_vision_frame(max_width, quality, std::time::Duration::from_secs(3))
            .await;
        let (frame, data) = match frame {
            Ok(mut f) if f.ok && f.data_base64.as_deref().is_some_and(|d| !d.is_empty()) => {
                let data = f.data_base64.take().unwrap_or_default();
                (f, data)
            }
            Ok(f) => {
                payload["vision"] = json!({
                    "included": false,
                    "fallback_reason": reason,
                    "blocked_reason": f.blocked_reason,
                    "error": f.error,
                });
                return McpToolResult::text(payload.to_string(), is_error);
            }
            Err(e) => {
                payload["vision"] = json!({
                    "included": false,
                    "fallback_reason": reason,
                    "error": e.to_string(),
                });
                return McpToolResult::text(payload.to_string(), is_error);
            }
        };
        let mut marks = som::clickable_marks(nodes);
        for m in &mut marks {
            m.label = ScreenLayoutHasher::redact_pii(&m.label);
        }
        let device_width = self
            .device_width(serial, nodes, frame.width > frame.height)
            .await;
        let enable_visual_grounding = reason == "sparse_tree" || marks.is_empty();
        // Decoding, visual grounding, and re-encoding a JPEG is CPU work: keep it off the async threads.
        let drawn = {
            let (data, marks) = (data.clone(), marks.clone());
            tokio::task::spawn_blocking(move || {
                som::annotate_jpeg_with_grounding(
                    &data,
                    &marks,
                    device_width,
                    quality,
                    enable_visual_grounding,
                )
            })
            .await
            .unwrap_or_else(|e| Err(e.to_string()))
        };
        payload["vision"] = json!({
            "included": true,
            "fallback_reason": reason,
            "mime_type": frame.mime_type,
            "width": frame.width,
            "height": frame.height,
        });
        let image = match drawn {
            Ok((image, combined_marks, visual_marks_added)) => {
                payload["vision"]["marks"] = json!(combined_marks);
                if visual_marks_added > 0 {
                    payload["vision"]["visual_grounding_marks"] = json!(visual_marks_added);
                }
                image
            }
            // An unmarked frame is still better than none.
            Err(e) => {
                payload["vision"]["marks_error"] = json!(e);
                data
            }
        };
        McpToolResult::text_with_image(payload.to_string(), image, frame.mime_type, is_error)
    }

    /// Screen width that node coordinates refer to, in the current rotation.
    async fn device_width(
        &self,
        serial: &str,
        nodes: &[ShadowCompactNode],
        landscape: bool,
    ) -> i32 {
        if !self.relay_mode {
            let size = self
                .manager
                .action_executor()
                .shell_query(serial, &["wm", "size"])
                .await;
            if let Some((w, h)) = size.ok().as_deref().and_then(parse_wm_size) {
                return if landscape { w.max(h) } else { w.min(h) };
            }
        }
        nodes
            .iter()
            .filter_map(|n| ShadowTreeIndex::parse_bounds_rect(&n.bounds))
            .map(|b| b.max_x)
            .max()
            .unwrap_or(1080)
    }

    /// Bounds of the smallest clickable node under `(x, y)`.
    fn clickable_bounds_at(nodes: &[ShadowCompactNode], x: i32, y: i32) -> Option<BoundsRect> {
        Self::clickable_node_at(nodes, x, y)
            .and_then(|n| ShadowTreeIndex::parse_bounds_rect(&n.bounds))
    }

    fn clickable_node_at(
        nodes: &[ShadowCompactNode],
        x: i32,
        y: i32,
    ) -> Option<&ShadowCompactNode> {
        nodes
            .iter()
            .filter(|n| n.clickable)
            .filter_map(|n| Some((n, ShadowTreeIndex::parse_bounds_rect(&n.bounds)?)))
            .filter(|(_, b)| (b.min_x..b.max_x).contains(&x) && (b.min_y..b.max_y).contains(&y))
            .min_by_key(|(_, b)| i64::from(b.max_x - b.min_x) * i64::from(b.max_y - b.min_y))
            .map(|(n, _)| n)
    }

    /// Makes sure a tree has arrived, launching the daemon when needed. A failed
    /// launch is not repeated for a while: input over plain adb must stay quick.
    async fn connect_stream(&self, serial: &str) {
        const RETRY_AFTER: std::time::Duration = std::time::Duration::from_secs(30);
        let bridge = &self.manager.bridge;
        if bridge.ensure_shadow_stream_ready(0.3, 15.0).await
            || bridge.dom_state.current_index().await.is_some()
        {
            return;
        }
        let port = bridge.client.configuration().port;
        let mut failed_at = self.stream_failed_at.lock().await;
        if port == 0 || failed_at.is_some_and(|at| at.elapsed() < RETRY_AFTER) {
            return;
        }
        let connected = self
            .manager
            .recover_daemon_and_await_stream(serial, port)
            .await;
        *failed_at = (!connected).then(std::time::Instant::now);
    }

    /// Direct input stops on a secure screen, like navigation and explore do.
    /// Connects first, so the first call of a session is checked as well.
    async fn secure_screen_stop(&self, tool: &str, serial: &str) -> Option<McpToolResult> {
        self.connect_stream(serial).await;
        let bridge = &self.manager.bridge;
        let (is_secure, reason, active_package) = bridge.dom_state.secure_screen_info().await;
        is_secure.then(|| {
            McpToolResult::text(
                json!({
                    "status": "secure_screen_active",
                    "code": "SECURE_SCREEN_ACTIVE",
                    "reason": reason,
                    "active_package": active_package,
                    "message": format!("{tool} sent nothing: a protected screen is open. Ask the user to unlock or finish it on the phone, then retry.")
                })
                .to_string(),
                true,
            )
        })
    }

    /// `requires_confirmation` when the label or resource id is hazardous.
    fn hazard_stop(
        action: &str,
        label: &str,
        resource_id: &str,
        confirmed: bool,
    ) -> Option<McpToolResult> {
        let hazard = HazardousActionClassifier::assess(None, "", Some(label), Some(resource_id));
        Self::confirmation_stop(&hazard, &format!("{action} {label}"), confirmed)
    }

    /// The one shape of a blocked direct call, with what the caller must do.
    fn confirmation_stop(
        hazard: &HazardousActionAssessment,
        blocked_action: &str,
        confirmed: bool,
    ) -> Option<McpToolResult> {
        (hazard.is_hazardous && !confirmed).then(|| {
            McpToolResult::text(
                json!({
                    "status": "requires_confirmation",
                    "is_hazardous": true,
                    "hazard_category": hazard
                        .category
                        .unwrap_or(HazardCategory::Destructive)
                        .as_str(),
                    "hazard_reason": hazard.reason(),
                    "blocked_action": blocked_action,
                    "message": "Irreversible action blocked pending human approval. Ask the user in chat to confirm, then repeat the call with confirmed: true."
                })
                .to_string(),
                false,
            )
        })
    }

    /// The labels under `(x, y)` that no clickable element accounts for: the
    /// smallest text there, and the list row around the point. Android does not
    /// mark the rows of a popup menu as clickable, yet a tap on one works.
    fn unmarked_nodes_at<'a>(
        index: &'a ShadowTreeIndex,
        hit: Option<&ShadowCompactNode>,
        x: i32,
        y: i32,
    ) -> Vec<&'a ShadowCompactNode> {
        let is_list = |n: &ShadowUINode| {
            n.scrollable
                || ["ListView", "GridView", "RecyclerView"]
                    .iter()
                    .any(|class| n.class_name.ends_with(class))
        };
        let parent = |n: &ShadowUINode| n.parent_id.and_then(|id| index.nodes_by_id.get(&id));
        let hit_window = hit
            .and_then(|hit| index.compact_nodes.iter().position(|n| n == hit))
            .and_then(|i| index.ordered_nodes.get(i))
            .map(|n| n.window_id);
        // A clickable element takes the tap unless a list lies between it and
        // the label, or it is in a window behind the active one.
        let accounted_for = |node: &ShadowUINode| {
            let mut cursor = parent(node);
            for _ in 0..64 {
                match cursor {
                    Some(n) if is_list(n) => return false,
                    Some(n) if n.clickable => return true,
                    Some(n) => cursor = parent(n),
                    None => break,
                }
            }
            hit_window.is_some_and(|window| {
                window == node.window_id || node.window_id != index.active_window_id
            })
        };
        let under: Vec<(usize, i64)> = index
            .ordered_nodes
            .iter()
            .enumerate()
            .filter(|(_, n)| n.visible && !n.clickable && !n.editable)
            .filter_map(|(i, n)| {
                let b = ShadowTreeIndex::parse_bounds_rect(&n.bounds)?;
                ((b.min_x..b.max_x).contains(&x) && (b.min_y..b.max_y).contains(&y))
                    .then(|| (i, b.area()))
            })
            .filter(|(i, _)| !accounted_for(&index.ordered_nodes[*i]))
            .collect();
        let smallest = |wanted: &dyn Fn(&ShadowUINode) -> bool| {
            under
                .iter()
                .filter(|(i, _)| wanted(&index.ordered_nodes[*i]))
                .min_by_key(|(_, area)| *area)
                .map(|(i, _)| &index.compact_nodes[*i])
        };
        let text = smallest(&|n| !n.text.trim().is_empty() || !n.content_desc.trim().is_empty());
        let row = smallest(&|n| !is_list(n) && parent(n).is_some_and(is_list));
        text.into_iter().chain(row).collect()
    }

    /// Checks what raw coordinates would hit: the smallest clickable element
    /// under the point, with the label found inside it, and any label there
    /// that belongs to no clickable element.
    async fn hazard_stop_at(
        &self,
        action: &str,
        x: i32,
        y: i32,
        confirmed: bool,
    ) -> Option<McpToolResult> {
        let index = self.manager.bridge.dom_state.current_index().await?;
        let nodes = &index.compact_nodes;
        let hit = Self::clickable_node_at(nodes, x, y);
        hit.into_iter()
            .chain(Self::unmarked_nodes_at(&index, hit, x, y))
            .find_map(|node| {
                let screen = ScreenContext::around(&index, node);
                Self::hazard_stop_node(
                    action,
                    node,
                    nodes,
                    &index.active_package,
                    &screen,
                    confirmed,
                )
            })
    }

    /// Checks the label a person would read on `node`, and its description too:
    /// an icon font shows a symbol as text and says "Delete" in the description.
    /// `screen` is the window around it: "OK" may confirm an uninstall.
    /// Also runs the CaMeL structural capability and prompt-injection taint gate.
    fn hazard_stop_node(
        action: &str,
        node: &ShadowCompactNode,
        nodes: &[ShadowCompactNode],
        active_package: &str,
        screen: &ScreenContext,
        confirmed: bool,
    ) -> Option<McpToolResult> {
        let label = som::label_of(node, nodes);
        Self::hazard_stop(action, &label, &node.resource_id, confirmed)
            .or_else(|| Self::hazard_stop(action, &node.content_desc, "", confirmed))
            .or_else(|| {
                let hazard = HazardousActionClassifier::assess_on_screen(
                    &[&label, &node.text, &node.content_desc],
                    &node.resource_id,
                    screen,
                );
                Self::confirmation_stop(&hazard, &format!("{action} {label}"), confirmed)
            })
            .or_else(|| {
                let hazard = assess_compact_with_capability(
                    node,
                    active_package,
                    nodes,
                    &CapabilityPolicy::default(),
                    confirmed,
                );
                Self::confirmation_stop(&hazard, &format!("{action} {label}"), confirmed)
            })
    }

    /// Whether the focused field takes a password, a PIN or a card code. The
    /// daemon masks entered text as `***`; an empty field still shows its hint.
    async fn protected_field_has_focus(&self) -> bool {
        let Some(index) = self.manager.bridge.dom_state.current_index().await else {
            return false;
        };
        index
            .ordered_nodes
            .iter()
            .filter(|n| n.focused && n.editable)
            .any(|n| {
                let named = [&n.resource_id, &n.text, &n.content_desc].map(|s| s.to_lowercase());
                n.text == "***"
                    || PROTECTED_FIELD_MARKERS
                        .iter()
                        .any(|marker| named.iter().any(|name| name.contains(marker)))
            })
    }

    /// ENTER and its kin can press the default button of a form or a chat, so
    /// they stop while a hazardous button (Send, Pay, the OK of an uninstall
    /// dialog) is on screen.
    async fn submit_key_stop(&self, action: &str, confirmed: bool) -> Option<McpToolResult> {
        let index = self.manager.bridge.dom_state.current_index().await?;
        let nodes = &index.compact_nodes;
        nodes.iter().filter(|n| n.clickable).find_map(|n| {
            let label = som::label_of(n, nodes);
            Self::hazard_stop(action, &label, &n.resource_id, confirmed).or_else(|| {
                let hazard = HazardousActionClassifier::assess_on_screen(
                    &[&label],
                    &n.resource_id,
                    &ScreenContext::around(&index, n),
                );
                Self::confirmation_stop(&hazard, &format!("{action} {label}"), confirmed)
            })
        })
    }

    /// A sideways swipe that starts on a hazardous label is a "slide to pay".
    /// Vertical swipes only scroll past such labels.
    async fn slide_stop(
        &self,
        from: (i32, i32),
        to: (i32, i32),
        confirmed: bool,
    ) -> Option<McpToolResult> {
        if (to.0 - from.0).abs() <= (to.1 - from.1).abs() {
            return None;
        }
        if let Some(stop) = self
            .hazard_stop_at("swipe", from.0, from.1, confirmed)
            .await
        {
            return Some(stop);
        }
        let index = self.manager.bridge.dom_state.current_index().await?;
        let hit = index
            .compact_nodes
            .iter()
            .filter(|n| {
                ShadowTreeIndex::parse_bounds_rect(&n.bounds).is_some_and(|b| {
                    (b.min_x..b.max_x).contains(&from.0) && (b.min_y..b.max_y).contains(&from.1)
                })
            })
            .flat_map(|n| [&n.text, &n.content_desc])
            .filter(|label| !label.is_empty())
            .find_map(|label| Self::hazard_stop("swipe", label, "", confirmed));
        hit
    }

    /// Plain tap, or a varied one when `natural` is set. Returns the point hit.
    async fn tap_at(
        &self,
        serial: &str,
        x: i32,
        y: i32,
        bounds: Option<BoundsRect>,
        natural: Option<&mut NaturalTiming>,
    ) -> Result<(i32, i32), String> {
        let executor = self.manager.action_executor();
        let Some(timing) = natural else {
            executor
                .dispatch_tap(serial, x, y)
                .await
                .map_err(|e| e.to_string())?;
            return Ok((x, y));
        };
        let (tx, ty) = timing.tap_point(x, y, bounds);
        // A zero-length swipe is a touch held for the given time.
        executor
            .dispatch_long_press(serial, tx, ty, timing.tap_duration_ms())
            .await
            .map_err(|e| e.to_string())?;
        Ok((tx, ty))
    }

    /// What `find` finds once it is at rest. `Err` is the answer for a target that
    /// keeps moving; nothing may be tapped then.
    async fn steady_node<T, F, Fut>(
        &self,
        serial: &str,
        find: F,
    ) -> Result<Option<T>, McpToolResult>
    where
        T: Placed,
        F: Fn() -> Fut,
        Fut: std::future::Future<Output = Option<T>>,
    {
        let executor = self.manager.action_executor();
        let dom = &self.manager.bridge.dom_state;
        match wait_for_steady_target(dom, executor.as_ref(), serial, |_| find()).await {
            Steady::Found(node) => Ok(Some(node)),
            Steady::Gone => Ok(None),
            Steady::Unverified => Ok(find().await),
            Steady::Moving => Err(McpToolResult::text(
                json!({ "status": "target_moving", "message": STILL_MOVING }).to_string(),
                true,
            )),
        }
    }

    /// Sequence number plus semantic layout hash of the current tree.
    async fn state_signature(&self) -> Option<(u64, u64)> {
        let index = self.manager.bridge.dom_state.current_index().await?;
        let hash = self.manager.bridge.hasher.fingerprint(&index).layout_hash;
        Some((index.seq, hash))
    }

    fn labels_of(index: &ShadowTreeIndex, max: usize) -> Vec<String> {
        let mut labels: Vec<String> = Vec::new();
        for node in &index.compact_nodes {
            for label in [&node.text, &node.content_desc] {
                if !label.is_empty() && !labels.contains(label) {
                    labels.push(label.clone());
                }
            }
            if labels.len() >= max {
                break;
            }
        }
        labels
    }

    /// Up to `max` visible labels of the current tree; empty when none.
    /// Does not request a fresh snapshot.
    async fn top_labels(&self, max: usize) -> Vec<String> {
        match self.manager.bridge.dom_state.current_index().await {
            Some(index) => Self::labels_of(&index, max),
            None => Vec::new(),
        }
    }

    async fn screen_signature(&self) -> Option<ScreenSignature> {
        let index = self.manager.bridge.dom_state.current_index().await?;
        Some(ScreenSignature::of(&index))
    }

    /// Packages with a launcher icon, so that a wrong guess can be corrected.
    async fn launchable_packages(&self, serial: &str) -> Vec<String> {
        let out = self
            .adb_runner
            .execute(
                &[
                    "-s",
                    serial,
                    "shell",
                    "cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.LAUNCHER",
                ],
                5.0,
            )
            .await
            .unwrap_or_default();
        parse_launchable_packages(&out)
    }

    /// Whether a protected screen is really open. A window without a root counts
    /// only after [`SECURE_SCREEN_WAIT_GRACE`]; every other reason counts at once.
    async fn secure_screen_persists(&self) -> bool {
        let dom = &self.manager.bridge.dom_state;
        let deadline = std::time::Instant::now() + SECURE_SCREEN_WAIT_GRACE;
        loop {
            let (is_secure, reason, _) = dom.secure_screen_info().await;
            if !is_secure {
                return false;
            }
            let no_root = matches!(
                reason.as_deref(),
                Some("flag_secure_null_root" | "empty_accessibility_tree")
            );
            if !no_root || std::time::Instant::now() >= deadline {
                return true;
            }
            let seq = dom.snapshot_seq().await.unwrap_or(0);
            if self.manager.bridge.client.request_snapshot().await.is_err() {
                return true;
            }
            let _ = dom.wait_for_snapshot_after(seq, 0.25).await;
            tokio::time::sleep(std::time::Duration::from_millis(50)).await;
        }
    }

    /// Waits until the screen has reacted to an action started at `started` and
    /// is quiet again, then describes it: foreground package, whether it changed,
    /// and up to five visible labels. `None` when no tree is available.
    async fn settled_state(
        &self,
        before: Option<ScreenSignature>,
        started: std::time::Instant,
        allow_prior_quiet: bool,
    ) -> Option<(Value, Arc<ShadowTreeIndex>)> {
        let dom = &self.manager.bridge.dom_state;
        let client = &self.manager.bridge.client;
        let prior_quiet = if allow_prior_quiet && before.is_none() {
            dom.unchanged_for().await
        } else {
            std::time::Duration::ZERO
        };
        let mut tracker = SettleTracker::new(self.settle, before)
            .with_prior_quiet(prior_quiet)
            .with_adaptive_quiesce(true);
        let mut index = dom.current_index().await?;
        let (settled, live) = loop {
            if dom.is_secure_screen_active().await {
                // Between two windows there is no root for a moment, which looks
                // the same. Waiting sends no input, so see whether it passes.
                if self.secure_screen_persists().await {
                    break (true, true);
                }
                index = dom.current_index().await?;
            }
            let sig_before_confirm = ScreenSignature::of(&index);
            let state = tracker.observe(sig_before_confirm, started.elapsed());
            if state != SettleState::Waiting {
                // The pushed trees can miss the last change: confirm with a fresh one.
                let seq = index.seq;
                let fresh = match client.request_snapshot().await {
                    Ok(()) => dom.wait_for_snapshot_after(seq, 1.5).await,
                    Err(_) => None,
                };
                let Some(fresh) = fresh else {
                    break (state == SettleState::Settled, false);
                };
                index = fresh;
                let fresh_sig = ScreenSignature::of(&index);
                if fresh_sig.shape != sig_before_confirm.shape {
                    tracker.note_post_confirm_change();
                }
                let again = tracker.observe(fresh_sig, started.elapsed());
                if state == SettleState::StillMoving || again != SettleState::Waiting {
                    break (again == SettleState::Settled, true);
                }
            }
            if let Some(next) = dom.wait_for_snapshot_after(index.seq, 0.05).await {
                index = next;
            }
        };
        let mut labels: Vec<&str> = Vec::new();
        for node in &index.ordered_nodes {
            // The status bar would fill all five places with the clock and the battery.
            if node.package_name == "com.android.systemui"
                && index.active_package != node.package_name
            {
                continue;
            }
            for label in [node.text.as_str(), node.content_desc.as_str()] {
                if !label.is_empty() && !labels.contains(&label) && labels.len() < 5 {
                    labels.push(label);
                }
            }
        }
        let mut state = json!({
            "foreground_package": index.active_package,
            "tree_hash_changed": if live { tracker.changed() } else { None },
            "top_labels": labels,
        });
        if !settled {
            state["still_changing"] = json!(true);
        }
        if !live {
            state["stale"] = json!(true);
        }
        if dom.is_secure_screen_active().await {
            state["secure_screen"] = json!(true);
        }
        Some((state, index))
    }

    async fn execute_tool_inner(
        &self,
        name: &str,
        arguments: &Map<String, Value>,
    ) -> Result<McpToolResult, String> {
        let get_str = |k: &str| arguments.get(k).and_then(Value::as_str);
        let get_serial = || get_str("device_serial").or_else(|| get_str("serial"));
        let get_i32 = |k: &str| {
            arguments
                .get(k)
                .and_then(|v| v.as_i64().or_else(|| v.as_f64().map(|f| f as i64)))
                .map(|n| n as i32)
        };
        let get_bool = |k: &str| arguments.get(k).and_then(Value::as_bool);
        let mut natural = get_bool("natural_timing")
            .unwrap_or(false)
            .then(|| NaturalTiming::new(arguments.get("timing_seed").and_then(Value::as_u64)));
        // Reported with the result, so that a failing QA run can be repeated.
        let timing_note = natural
            .as_ref()
            .map(|t| format!(" natural_timing seed={}.", t.seed()))
            .unwrap_or_default();

        match name {
            "android_graph_stats" => {
                let stats = self.manager.graph_stats().await;
                let val = json!({
                    "vertex_count": stats.vertex_count,
                    "seed_vertex_count": stats.seed_vertex_count,
                    "hydrated_vertex_count": stats.hydrated_vertex_count,
                    "edge_count": stats.edge_count,
                    "current_state_hash": stats.current_state_hash.map(Self::hex),
                    "current_package": stats.current_package,
                    "daemon_state": stats.connection_state.describe(),
                    "has_fresh_shadow_dom": stats.has_fresh_shadow_dom,
                    "storage_path": stats.storage_path
                });
                Ok(McpToolResult::text(val.to_string(), false))
            }

            "android_list_devices" => {
                if self.relay_mode {
                    let rows = json!([{
                        "serial": "relay",
                        "model": "DroidPath Relay Device",
                        "connection": "relay"
                    }]);
                    return Ok(McpToolResult::text(rows.to_string(), false));
                }
                let devices = self
                    .adb_runner
                    .list_devices()
                    .await
                    .map_err(|e| e.to_string())?;
                let rows: Vec<Value> = devices
                    .into_iter()
                    .map(|d| {
                        json!({
                            "serial": d.serial,
                            "model": d.model,
                            "connection": if d.is_wireless { "wifi" } else { "usb" }
                        })
                    })
                    .collect();
                Ok(McpToolResult::text(Value::Array(rows).to_string(), false))
            }

            "android_get_ui_tree" => {
                let include_vision = get_bool("include_vision").unwrap_or(false);
                let vision_max_width = get_i32("vision_max_width").unwrap_or(540).clamp(160, 1080);
                let vision_quality = get_i32("vision_quality").unwrap_or(50).clamp(10, 85);

                let serial = self.resolve_serial(get_serial()).await?;
                self.manager.ensure_started(Some(&serial), false).await;

                // The cached tree may belong to the previous screen: a snapshot
                // that arrived within the 15 s window is not necessarily the
                // current one. Ask the daemon for a snapshot and wait for a
                // sequence number newer than the one we already have. A secure
                // screen is left alone: the daemon blocks its content anyway.
                let secure = self
                    .manager
                    .bridge
                    .dom_state
                    .is_secure_screen_active()
                    .await
                    && self.secure_screen_persists().await;
                let seq_before = self.manager.bridge.dom_state.snapshot_seq().await;
                let requested =
                    !secure && self.manager.bridge.client.request_snapshot().await.is_ok();
                let got_new = if requested {
                    self.manager
                        .bridge
                        .dom_state
                        .wait_for_snapshot_after(seq_before.unwrap_or(0), 0.8)
                        .await
                        .is_some()
                } else {
                    false
                };

                let mut nodes_opt = self.manager.fast_compact_tree_if_fresh(0.8, 15.0).await;
                if nodes_opt.is_none() {
                    let port = self.manager.bridge.client.configuration().port;
                    if port > 0
                        && self
                            .manager
                            .recover_daemon_and_await_stream(&serial, port)
                            .await
                    {
                        nodes_opt = self.manager.fast_compact_tree_if_fresh(0.8, 15.0).await;
                    }
                }
                let from_cache = nodes_opt.is_some();
                let nodes = match nodes_opt {
                    Some(cached) => crate::shadow_dom::prune_decorative_nodes(cached),
                    None => {
                        let xml = self.fetch_fallback_ui_xml(&serial).await?;
                        crate::shadow_dom::prune_decorative_nodes(
                            DroidPathUITreeFallbackParser::parse(&xml),
                        )
                    }
                };

                let skill_hints = if !secure {
                    if let Some(ref index) = self.manager.bridge.dom_state.current_index().await {
                        self.compute_skill_hints(index).await
                    } else {
                        None
                    }
                } else {
                    None
                };

                let format_arg = get_str("format");
                let wants_diff =
                    get_bool("screen_diff").unwrap_or(false) || format_arg == Some("diff");
                let wants_compact = matches!(format_arg, Some("compact" | "diff")) || wants_diff;
                let serial_key = Some(serial.as_str());
                let compact = if wants_compact && from_cache && secure {
                    self.clear_screen_baseline(serial_key).await;
                    let index = self.manager.bridge.dom_state.current_index().await;
                    index.map(|index| (json!({ "secure_screen": true }), index))
                } else if wants_compact && from_cache {
                    self.settled_state(None, std::time::Instant::now(), true)
                        .await
                } else {
                    None
                };
                if let (Some((state, index)), false) = (&compact, include_vision) {
                    let mut text = if state["secure_screen"] == true {
                        self.clear_screen_baseline(serial_key).await;
                        super::screen_text::render(index)
                    } else {
                        self.render_screen_for_client(serial_key, index, wants_diff)
                            .await
                            .0
                    };
                    if state["stale"] == true {
                        text.insert_str(0, "stale: the device did not send a newer screen\n");
                    }
                    if state["secure_screen"] == true {
                        text.insert_str(0, SECURE_SCREEN_NOTE);
                    }
                    if let Some((_, _, ref compact_hint)) = skill_hints {
                        if !text.ends_with('\n') && !text.is_empty() {
                            text.push('\n');
                        }
                        text.push_str(compact_hint);
                    }
                    return Ok(McpToolResult::text(text, false));
                }
                // With a screenshot the compact text takes the place of the nodes.
                let nodes_value = match &compact {
                    Some((state, index)) => {
                        let rendered = if state["secure_screen"] == true {
                            self.clear_screen_baseline(serial_key).await;
                            super::screen_text::render(index)
                        } else {
                            self.render_screen_for_client(serial_key, index, wants_diff)
                                .await
                                .0
                        };
                        json!(rendered)
                    }
                    None => json!(nodes),
                };

                if !include_vision && get_bool("auto_vision_fallback").unwrap_or(false) {
                    let misses = self.miss_streak.load(Ordering::Relaxed);
                    if let Some(reason) = som::fallback_reason(&nodes, misses) {
                        return Ok(self
                            .attach_marked_frame(
                                json!({ "nodes": &nodes }),
                                &nodes,
                                reason,
                                &serial,
                                (vision_max_width, vision_quality),
                                false,
                            )
                            .await);
                    }
                }

                if !include_vision {
                    // Only the cached path can be stale; the XML fallback is
                    // read from the live screen. Keep the array shape for fresh
                    // trees unless a skill/route hint matches the current screen.
                    let s = if from_cache && !got_new && !secure {
                        let age_ms = self
                            .manager
                            .bridge
                            .dom_state
                            .get_snapshot_metadata()
                            .await
                            .map(|meta| meta.age_ms)
                            .unwrap_or(0);
                        let mut obj = json!({"stale": true, "age_ms": age_ms, "nodes": nodes});
                        if let Some((suggested_skill, suggested_route, _)) = skill_hints {
                            obj["suggested_skill"] = suggested_skill;
                            obj["suggested_route"] = suggested_route;
                        }
                        obj.to_string()
                    } else if let Some((suggested_skill, suggested_route, _)) = skill_hints {
                        json!({
                            "nodes": nodes,
                            "suggested_skill": suggested_skill,
                            "suggested_route": suggested_route,
                        })
                        .to_string()
                    } else {
                        serde_json::to_string(&nodes).map_err(|e| e.to_string())?
                    };
                    return Ok(McpToolResult::text(s, false));
                }

                // Opt-in hybrid mode: strictly block vision capture when FLAG_SECURE is active.
                if self
                    .manager
                    .bridge
                    .dom_state
                    .is_secure_screen_active()
                    .await
                {
                    let payload = json!({
                        "nodes": nodes_value,
                        "vision": {
                            "included": false,
                            "blocked_reason": "FLAG_SECURE",
                            "message": "Vision frame strictly blocked because FLAG_SECURE / biometric screen is active."
                        }
                    });
                    return Ok(McpToolResult::text(payload.to_string(), false));
                }

                let _ = self
                    .manager
                    .bridge
                    .client
                    .wait_for_hello(std::time::Duration::from_millis(150))
                    .await;

                match self
                    .manager
                    .bridge
                    .client
                    .request_vision_frame(
                        vision_max_width,
                        vision_quality,
                        std::time::Duration::from_secs(3),
                    )
                    .await
                {
                    Ok(frame)
                        if frame.ok
                            && frame.data_base64.as_deref().is_some_and(|s| !s.is_empty()) =>
                    {
                        let device_width = self
                            .device_width(&serial, &nodes, frame.width > frame.height)
                            .await;
                        let scale = f64::from(device_width) / f64::from(frame.width.max(1));
                        let b64 = frame.data_base64.unwrap_or_default();
                        let payload = json!({
                            "nodes": nodes_value,
                            "vision": {
                                "included": true,
                                "mime_type": frame.mime_type,
                                "width": frame.width,
                                "height": frame.height,
                                // Multiply image coordinates by this to get tap coordinates.
                                "tap_scale": (scale * 1000.0).round() / 1000.0,
                                "quality": frame.quality,
                                "byte_length": frame.byte_length,
                                "elapsed_ms": frame.elapsed_ms
                            }
                        });
                        Ok(McpToolResult::text_with_image(
                            payload.to_string(),
                            b64,
                            frame.mime_type,
                            false,
                        ))
                    }
                    Ok(frame) => {
                        let payload = json!({
                            "nodes": nodes_value,
                            "vision": {
                                "included": false,
                                "blocked_reason": frame.blocked_reason,
                                "error": frame.error
                            }
                        });
                        Ok(McpToolResult::text(payload.to_string(), false))
                    }
                    Err(err) => {
                        let payload = json!({
                            "nodes": nodes_value,
                            "vision": {
                                "included": false,
                                "error": err.to_string()
                            }
                        });
                        Ok(McpToolResult::text(payload.to_string(), false))
                    }
                }
            }

            "android_navigate_to_node" => {
                let target = get_str("target")
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(ToString::to_string);
                let target_hash = Self::parse_hash(arguments.get("target_hash"));

                if target.is_none() && target_hash.is_none() {
                    return Ok(McpToolResult::text(
                        "Provide either 'target' or 'target_hash'.",
                        true,
                    ));
                }

                let serial = self.resolve_serial(get_serial()).await?;
                let max_steps = get_i32("max_steps").unwrap_or(12).clamp(1, 30) as usize;
                let step_timeout_ms = get_i32("step_timeout_ms")
                    .unwrap_or(2000)
                    .clamp(250, 10_000) as u64;
                let confirmed = get_bool("confirmed").unwrap_or(false);
                let auto_explore = get_bool("auto_explore").unwrap_or(false);

                let pre_index = self.manager.bridge.dom_state.current_index().await;
                let target_for_fb = target.clone();
                match self
                    .manager
                    .navigate_to_node(
                        &serial,
                        target,
                        target_hash,
                        max_steps,
                        step_timeout_ms,
                        confirmed,
                        auto_explore,
                        60.0,
                        None,
                    )
                    .await
                {
                    Ok(outcome) => {
                        let mut res = Self::format_navigation_outcome(&outcome);
                        let fb_code = match &outcome {
                            ShadowNavigationOutcome::NoRoute { .. } => Some("no_route"),
                            ShadowNavigationOutcome::TargetNotFound { .. } => {
                                Some("target_not_found")
                            }
                            ShadowNavigationOutcome::Explored(ExploreOutcome::NeedsSelection {
                                ..
                            }) => Some("element_not_found"),
                            _ => None,
                        };
                        if let Some(code) = fb_code {
                            let fb = self
                                .build_live_feedback(
                                    code,
                                    target_for_fb.as_deref(),
                                    pre_index.as_deref(),
                                )
                                .await;
                            res = Self::attach_feedback_to_result(res, &fb);
                        }
                        Ok(res)
                    }
                    Err(deviation) => {
                        let res = Self::format_path_deviation_result(&deviation);
                        let fb = self
                            .build_live_feedback(
                                "route_deviation",
                                target_for_fb.as_deref(),
                                pre_index.as_deref(),
                            )
                            .await;
                        Ok(Self::attach_feedback_to_result(res, &fb))
                    }
                }
            }

            "android_explore_and_click" => {
                let Some(target) = get_str("target").map(str::trim).filter(|s| !s.is_empty())
                else {
                    return Ok(McpToolResult::text(
                        "Missing required 'target' parameter.",
                        true,
                    ));
                };
                let serial = self.resolve_serial(get_serial()).await?;
                let max_scrolls = get_i32("max_scrolls").unwrap_or(8).clamp(0, 10) as usize;
                let step_timeout_ms = get_i32("step_timeout_ms")
                    .unwrap_or(2000)
                    .clamp(250, 10_000) as u64;
                let confirmed = get_bool("confirmed").unwrap_or(false);
                let prefer_graph_route = get_bool("prefer_graph_route").unwrap_or(true);
                let pre_index = self.manager.bridge.dom_state.current_index().await;

                match self
                    .manager
                    .explore_and_click(
                        &serial,
                        target,
                        max_scrolls,
                        step_timeout_ms,
                        confirmed,
                        prefer_graph_route,
                        60.0,
                        None,
                    )
                    .await
                {
                    Ok(outcome) => {
                        let mut res = Self::format_explore_outcome(&outcome);
                        if matches!(outcome, ExploreOutcome::NeedsSelection { .. }) {
                            let fb = self
                                .build_live_feedback(
                                    "element_not_found",
                                    Some(target),
                                    pre_index.as_deref(),
                                )
                                .await;
                            res = Self::attach_feedback_to_result(res, &fb);
                        }
                        Ok(res)
                    }
                    Err(deviation) => {
                        let res = Self::format_path_deviation_result(&deviation);
                        let fb = self
                            .build_live_feedback(
                                "route_deviation",
                                Some(target),
                                pre_index.as_deref(),
                            )
                            .await;
                        Ok(Self::attach_feedback_to_result(res, &fb))
                    }
                }
            }

            "android_tap_element" => {
                let serial = self.resolve_serial(get_serial()).await?;
                if let (Some(x), Some(y)) = (get_i32("x"), get_i32("y")) {
                    self.manager.ensure_started(Some(&serial), false).await;
                    let _ = self
                        .manager
                        .bridge
                        .client
                        .wait_for_hello(std::time::Duration::from_millis(150))
                        .await;
                    let _ = self
                        .manager
                        .bridge
                        .ensure_shadow_stream_ready(0.5, 15.0)
                        .await;
                    if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                        return Ok(stop);
                    }
                    if let Some(stop) = self
                        .hazard_stop_at("tap", x, y, get_bool("confirmed").unwrap_or(false))
                        .await
                    {
                        return Ok(stop);
                    }
                    let attributed = if self.manager.bridge.dom_state.is_fresh(15.0).await {
                        if let Some(idx) = self.manager.bridge.dom_state.current_index().await {
                            idx.attributed_tap_action(x, y, time::OffsetDateTime::now_utc())
                        } else {
                            AttributedUIAction::tap(format!("({x},{y})"), Some(x), Some(y))
                        }
                    } else {
                        AttributedUIAction::tap(format!("({x},{y})"), Some(x), Some(y))
                    };
                    self.manager.record_action(attributed).await;
                    let bounds = match (
                        &natural,
                        self.manager.bridge.dom_state.current_index().await,
                    ) {
                        (Some(_), Some(idx)) => Self::clickable_bounds_at(&idx.compact_nodes, x, y),
                        _ => None,
                    };
                    let (x, y) = self.tap_at(&serial, x, y, bounds, natural.as_mut()).await?;
                    return Ok(McpToolResult::text(
                        format!("Tapped at ({x}, {y}).{timing_note}"),
                        false,
                    ));
                }

                let text_q = get_str("text");
                let id_q = get_str("resource_id");
                let desc_q = get_str("content_desc");
                if text_q.is_none() && id_q.is_none() && desc_q.is_none() {
                    return Ok(McpToolResult::text(
                        "Provide either (x, y) or one of text, resource_id, content_desc.",
                        true,
                    ));
                }

                self.manager.ensure_started(Some(&serial), false).await;
                let pre_index = self.manager.bridge.dom_state.current_index().await;
                let mut shadow_ready = self
                    .manager
                    .bridge
                    .ensure_shadow_stream_ready(0.8, 15.0)
                    .await;
                if !shadow_ready {
                    let port = self.manager.bridge.client.configuration().port;
                    if port > 0
                        && self
                            .manager
                            .recover_daemon_and_await_stream(&serial, port)
                            .await
                    {
                        shadow_ready = self.manager.bridge.dom_state.is_fresh(15.0).await;
                    }
                }
                if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                    return Ok(stop);
                }
                let find = || async move {
                    match (text_q, id_q, desc_q) {
                        (Some(t), None, None) => self
                            .manager
                            .find_node_by_text(t, true)
                            .await
                            .map(|n| n.to_compact_node()),
                        (None, Some(rid), None) => self
                            .manager
                            .find_node_by_resource_id(rid)
                            .await
                            .map(|n| n.to_compact_node()),
                        (None, None, Some(desc)) => self
                            .manager
                            .find_node_by_content_desc(desc)
                            .await
                            .map(|n| n.to_compact_node()),
                        _ => {
                            let nodes = self.manager.fast_compact_tree_if_fresh(0.25, 15.0).await?;
                            Self::find_matching_compact(&nodes, text_q, id_q, desc_q)
                        }
                    }
                };
                let mut resolved = match self.steady_node(&serial, find).await {
                    Ok(found) => found,
                    Err(moving) => return Ok(moving),
                };
                let mut fallback_nodes: Option<Vec<ShadowCompactNode>> = None;

                // Only fall back to `uiautomator dump` when the Shadow DOM stream is cold/unavailable;
                // invoking `uiautomator` while the daemon holds UiAutomation fails with exit 137 on Android
                // and would abort before structured `element_not_found` feedback is emitted.
                if resolved.is_none() && !shadow_ready {
                    let xml = self.fetch_fallback_ui_xml(&serial).await?;
                    let nodes = DroidPathUITreeFallbackParser::parse(&xml);
                    resolved = Self::find_matching_compact(&nodes, text_q, id_q, desc_q);
                    fallback_nodes = Some(nodes);
                }

                let Some(m) = resolved else {
                    let query = text_q.or(desc_q).or(id_q);
                    let fb = self
                        .build_live_feedback("element_not_found", query, pre_index.as_deref())
                        .await;
                    let payload = json!({
                        "status": "element_not_found",
                        "message": "No matching UI element found.",
                        "feedback": fb
                    });
                    return Ok(McpToolResult::text(payload.to_string(), true));
                };

                // A match by id or a bare row has no label of its own.
                // Judge it by the tree it was found in.
                let index = self.manager.bridge.dom_state.current_index().await;
                let (nodes, active_package, screen) = match (&fallback_nodes, &index) {
                    (Some(nodes), _) => (&nodes[..], "", ScreenContext::from_compact(nodes)),
                    (None, Some(i)) => (
                        &i.compact_nodes[..],
                        i.active_package.as_str(),
                        ScreenContext::around(i, &m),
                    ),
                    (None, None) => (&[][..], "", ScreenContext::from_compact(&[])),
                };
                let confirmed = get_bool("confirmed").unwrap_or(false);
                if let Some(stop) =
                    Self::hazard_stop_node("tap", &m, nodes, active_package, &screen, confirmed)
                {
                    return Ok(stop);
                }

                let act = AttributedUIAction::tap_element(
                    &m.text,
                    &m.content_desc,
                    &m.resource_id,
                    m.center_x,
                    m.center_y,
                );
                // What a text field shows may have been typed.
                let is_text_field = is_text_field_class(&m.class_name)
                    || index.as_ref().is_some_and(|i| {
                        i.ordered_nodes.iter().any(|n| {
                            n.is_text_field() && n.index == m.index && n.bounds == m.bounds
                        })
                    });
                let act = if is_text_field {
                    act.without_field_text()
                } else {
                    act
                };
                self.manager.record_action(act).await;

                let (x, y) = self
                    .tap_at(
                        &serial,
                        m.center_x,
                        m.center_y,
                        ShadowTreeIndex::parse_bounds_rect(&m.bounds),
                        natural.as_mut(),
                    )
                    .await?;
                let display_name = if !m.text.is_empty() {
                    &m.text
                } else {
                    &m.resource_id
                };
                Ok(McpToolResult::text(
                    format!("Tapped '{display_name}' at ({x}, {y}).{timing_note}"),
                    false,
                ))
            }

            "android_long_press" => {
                let label = get_str("label").map(str::trim).filter(|s| !s.is_empty());
                let (x_arg, y_arg) = (get_i32("x"), get_i32("y"));
                if label.is_none() && (x_arg.is_none() || y_arg.is_none()) {
                    return Ok(McpToolResult::text(
                        "Provide 'label' or both 'x' and 'y'.",
                        true,
                    ));
                }
                if label.is_none() && (x_arg.unwrap_or(0) < 0 || y_arg.unwrap_or(0) < 0) {
                    return Ok(McpToolResult::text("Coordinates must be >= 0.", true));
                }
                let duration_ms = match arguments.get("duration_ms") {
                    None | Some(Value::Null) => 600,
                    Some(v) => match v.as_i64() {
                        Some(n) if (300..=5000).contains(&n) => n as u32,
                        _ => {
                            return Ok(McpToolResult::text(
                                "duration_ms must be between 300 and 5000.",
                                true,
                            ))
                        }
                    },
                };
                let serial = self.resolve_serial(get_serial()).await?;

                self.manager.ensure_started(Some(&serial), false).await;
                if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                    return Ok(stop);
                }

                let (x, y) = if let Some(label) = label {
                    let _ = self
                        .manager
                        .bridge
                        .ensure_shadow_stream_ready(0.8, 15.0)
                        .await;
                    let find = || async move {
                        match self.manager.find_node_by_text(label, true).await {
                            Some(n) => Some(n),
                            None => self.manager.find_node_by_content_desc(label).await,
                        }
                    };
                    let node = match self.steady_node(&serial, find).await {
                        Ok(node) => node,
                        Err(moving) => return Ok(moving),
                    };
                    let Some(node) = node else {
                        let fb = self
                            .build_live_feedback("element_not_found", Some(label), None)
                            .await;
                        return Ok(McpToolResult::text(
                            json!({
                                "status": "element_not_found",
                                "message": "No matching UI element found.",
                                "feedback": fb
                            })
                            .to_string(),
                            true,
                        ));
                    };
                    let confirmed = get_bool("confirmed").unwrap_or(false);
                    let mut hazard = HazardousActionClassifier::assess_node(&node);
                    if !hazard.is_hazardous {
                        if let Some(index) = self.manager.bridge.dom_state.current_index().await {
                            hazard = HazardousActionClassifier::assess_on_screen(
                                &[&node.text, &node.content_desc],
                                &node.resource_id,
                                &ScreenContext::from_index(&index, Some(node.window_id)),
                            );
                            if !hazard.is_hazardous {
                                let compact = node.to_compact_node();
                                hazard = assess_compact_with_capability(
                                    &compact,
                                    &index.active_package,
                                    &index.compact_nodes,
                                    &CapabilityPolicy::default(),
                                    confirmed,
                                );
                            }
                        }
                    }
                    if let Some(stop) =
                        Self::confirmation_stop(&hazard, &format!("long_press {label}"), confirmed)
                    {
                        return Ok(stop);
                    }
                    (node.center_x, node.center_y)
                } else {
                    let (x, y) = (x_arg.unwrap_or(0), y_arg.unwrap_or(0));
                    if let Some(stop) = self
                        .hazard_stop_at("long_press", x, y, get_bool("confirmed").unwrap_or(false))
                        .await
                    {
                        return Ok(stop);
                    }
                    (x, y)
                };

                self.manager
                    .action_executor()
                    .dispatch_long_press(&serial, x, y, duration_ms)
                    .await
                    .map_err(|e| e.to_string())?;
                Ok(McpToolResult::text(
                    json!({
                        "status": "pressed",
                        "x": x,
                        "y": y,
                        "duration_ms": duration_ms
                    })
                    .to_string(),
                    false,
                ))
            }

            "android_open_url" => {
                if self.relay_mode {
                    return Ok(McpToolResult::text(
                        "android_open_url needs a local adb connection".to_string(),
                        true,
                    ));
                }
                let raw_url = get_str("url").unwrap_or("");
                if let Some(shortcut_res) = parse_settings_shortcut(raw_url) {
                    let shortcut = match shortcut_res {
                        Ok(s) => s,
                        Err(reason) => return Ok(McpToolResult::text(reason, true)),
                    };
                    let serial = self.resolve_serial(get_serial()).await?;
                    let am_output = self
                        .manager
                        .action_executor()
                        .open_settings_panel(&serial, shortcut.panel, shortcut.package.as_deref())
                        .await
                        .map_err(|e| e.to_string())?;
                    let failed = am_output.contains("Error:");
                    return Ok(McpToolResult::text(
                        json!({
                            "status": if failed { "error" } else { "started" },
                            "settings_panel": shortcut.panel.canonical_name(),
                            "intent_action": shortcut.panel.intent_action(),
                            "package": shortcut.package,
                            "am_output": am_output.trim(),
                        })
                        .to_string(),
                        failed,
                    ));
                }
                let url = match validate_open_url(raw_url) {
                    Ok(u) => u,
                    Err(reason) => return Ok(McpToolResult::text(reason, true)),
                };
                let hazard = HazardousActionClassifier::assess_url(&url);
                if let Some(stop) = Self::confirmation_stop(
                    &hazard,
                    &format!("open {url}"),
                    get_bool("confirmed").unwrap_or(false),
                ) {
                    return Ok(stop);
                }
                let serial = self.resolve_serial(get_serial()).await?;
                let am_output = self
                    .manager
                    .action_executor()
                    .start_view_intent(&serial, &url)
                    .await
                    .map_err(|e| e.to_string())?;
                let failed = am_output.contains("Error:");
                Ok(McpToolResult::text(
                    json!({
                        "status": if failed { "error" } else { "started" },
                        "url": url,
                        "am_output": am_output.trim(),
                    })
                    .to_string(),
                    failed,
                ))
            }

            "android_get_screen_info" => {
                if self.relay_mode {
                    return Ok(McpToolResult::text(
                        "android_get_screen_info needs a local adb connection".to_string(),
                        true,
                    ));
                }
                let serial = self.resolve_serial(get_serial()).await?;
                let exec = self.manager.action_executor();
                let size_out = exec
                    .shell_query(&serial, &["wm", "size"])
                    .await
                    .map_err(|e| e.to_string())?;
                let (width, height) = parse_wm_size(&size_out)
                    .ok_or_else(|| "could not parse 'wm size' output".to_string())?;
                let density_out = exec
                    .shell_query(&serial, &["wm", "density"])
                    .await
                    .map_err(|e| e.to_string())?;
                let density = parse_wm_density(&density_out)
                    .ok_or_else(|| "could not parse 'wm density' output".to_string())?;
                let rotation = match exec.shell_query(&serial, &["dumpsys", "input"]).await {
                    Ok(out) => parse_rotation(&out),
                    Err(_) => None,
                };
                let info = ScreenInfo::new(width, height, density, rotation.unwrap_or(0));
                let mut payload = serde_json::to_value(&info).map_err(|e| e.to_string())?;
                if rotation.is_none() {
                    payload["rotation_unknown"] = json!(true);
                }
                Ok(McpToolResult::text(payload.to_string(), false))
            }

            "android_get_setting" => {
                if self.relay_mode {
                    return Ok(McpToolResult::text(
                        "android_get_setting needs a local adb connection".to_string(),
                        true,
                    ));
                }
                let setting = match StoredSetting::find(get_str("key").unwrap_or("")) {
                    Ok(setting) => setting,
                    Err(reason) => return Ok(McpToolResult::text(reason, true)),
                };
                let serial = self.resolve_serial(get_serial()).await?;
                let output = self
                    .manager
                    .action_executor()
                    .shell_query(
                        &serial,
                        &["settings", "get", setting.namespace, setting.key],
                    )
                    .await
                    .map_err(|e| e.to_string())?;
                let value = setting.parse(&output)?;
                let on = value.as_deref().and_then(|v| setting.is_on(v));
                Ok(McpToolResult::text(
                    json!({"key": setting.key, "value": value, "on": on, "device": serial})
                        .to_string(),
                    false,
                ))
            }

            "android_swipe" => {
                let (Some(x1), Some(y1), Some(x2), Some(y2)) =
                    (get_i32("x1"), get_i32("y1"), get_i32("x2"), get_i32("y2"))
                else {
                    return Ok(McpToolResult::text(
                        "Missing required swipe coordinates (x1, y1, x2, y2).",
                        true,
                    ));
                };
                let duration_opt = get_i32("duration_ms").map(|d| d.clamp(50, 5000));
                let serial = self.resolve_serial(get_serial()).await?;
                self.manager.ensure_started(Some(&serial), false).await;
                let _ = self
                    .manager
                    .bridge
                    .client
                    .wait_for_hello(std::time::Duration::from_millis(150))
                    .await;
                if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                    return Ok(stop);
                }
                if let Some(stop) = self
                    .slide_stop((x1, y1), (x2, y2), get_bool("confirmed").unwrap_or(false))
                    .await
                {
                    return Ok(stop);
                }
                let executor = self.manager.action_executor();
                let effective_dur =
                    duration_opt.unwrap_or(if executor.supports_zero_fling_swipes(&serial).await {
                        crate::adb::DroidPathActionExecutor::DEFAULT_DAEMON_SWIPE_DURATION_MS
                    } else {
                        300
                    });
                self.manager
                    .record_action(AttributedUIAction::swipe(
                        format!("swipe ({x1},{y1})->({x2},{y2})"),
                        x1,
                        y1,
                        x2,
                        y2,
                        Some(effective_dur),
                    ))
                    .await;
                if let Some(timing) = natural.as_mut() {
                    let plan = timing.swipe((x1, y1), (x2, y2), effective_dur);
                    let curved = executor
                        .dispatch_natural_swipe(
                            &serial,
                            (x1, y1),
                            (x2, y2),
                            plan,
                            crate::adb::DroidPathActionExecutor::DEFAULT_ZERO_FLING_HOLD_MS,
                        )
                        .await
                        .map_err(|e| e.to_string())?;
                    let path = if curved { "curved" } else { "straight" };
                    return Ok(McpToolResult::text(
                        format!(
                            "Swiped ({x1},{y1}) -> ({x2},{y2}) in {}ms ({path}).{timing_note}",
                            plan.duration_ms
                        ),
                        false,
                    ));
                }
                executor
                    .dispatch_swipe(
                        &serial,
                        x1,
                        y1,
                        x2,
                        y2,
                        Some(effective_dur),
                        crate::adb::DroidPathActionExecutor::DEFAULT_ZERO_FLING_HOLD_MS,
                    )
                    .await
                    .map_err(|e| e.to_string())?;
                Ok(McpToolResult::text(
                    format!("Swiped ({x1},{y1}) -> ({x2},{y2}) in {effective_dur}ms."),
                    false,
                ))
            }

            "android_type_text" => {
                let Some(text) = get_str("text") else {
                    return Ok(McpToolResult::text("Missing 'text' parameter.", true));
                };
                let append = get_bool("append").unwrap_or(false);
                if text.is_empty() && append {
                    return Ok(McpToolResult::text(
                        "Empty text clears the field, so it cannot be combined with append.",
                        true,
                    ));
                }
                let press_enter = get_bool("press_enter").unwrap_or(false);
                let serial = self.resolve_serial(get_serial()).await?;
                self.manager.ensure_started(Some(&serial), false).await;
                let _ = self
                    .manager
                    .bridge
                    .client
                    .wait_for_hello(std::time::Duration::from_millis(150))
                    .await;
                if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                    return Ok(stop);
                }
                if press_enter {
                    if let Some(stop) = self
                        .submit_key_stop("press ENTER near", get_bool("confirmed").unwrap_or(false))
                        .await
                    {
                        return Ok(stop);
                    }
                }
                if self.protected_field_has_focus().await {
                    // The graph saves no typed text. For a password it does not
                    // even keep that something was typed.
                    self.manager
                        .bridge
                        .graph_engine
                        .discard_pending_action()
                        .await;
                } else {
                    self.manager
                        .record_action(AttributedUIAction::type_text(text, press_enter))
                        .await;
                }
                let executor = self.manager.action_executor();
                let typed = match natural.as_mut().filter(|_| !text.is_empty()) {
                    Some(timing) => {
                        let plan = timing.typing_plan(text);
                        executor
                            .dispatch_natural_type_text(&serial, &plan, press_enter, append)
                            .await
                    }
                    None => {
                        executor
                            .dispatch_type_text(&serial, text, press_enter, append)
                            .await
                    }
                }
                .map_err(|e| e.to_string())?;
                if text.is_empty() {
                    return Ok(McpToolResult::text(
                        format!(
                            "Cleared the field's text{}.",
                            if press_enter { " and sent ENTER" } else { "" }
                        ),
                        false,
                    ));
                }
                Ok(McpToolResult::text(
                    format!(
                        "Typed {} characters{}{}.{timing_note}",
                        text.chars().count(),
                        if press_enter { " + ENTER" } else { "" },
                        match typed {
                            TypedText::Replaced => ", replacing the field's text",
                            TypedText::Appended => ", added to the end of the field's text",
                            TypedText::AtCursor =>
                                " at the cursor; text already in the field was kept",
                        }
                    ),
                    false,
                ))
            }

            "android_keyevent" => {
                let Some(raw) = get_str("keycode")
                    .or_else(|| get_str("key"))
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                else {
                    return Ok(McpToolResult::text("Missing 'keycode' parameter.", true));
                };
                let Some(key_code) = DroidPathAdbRunner::resolve_key_code(raw) else {
                    return Ok(McpToolResult::text(
                        format!("Unsupported or invalid keyevent '{raw}'. Use a name such as BACK, HOME, ENTER, DELETE, TAB or DPAD_DOWN, or a KeyEvent number."),
                        true,
                    ));
                };
                let serial = self.resolve_serial(get_serial()).await?;
                self.manager.ensure_started(Some(&serial), false).await;
                let _ = self
                    .manager
                    .bridge
                    .client
                    .wait_for_hello(std::time::Duration::from_millis(150))
                    .await;
                // Keys that leave the screen, wake it or change the volume cannot
                // confirm anything, so they stay available on a secure screen.
                if !SECURE_SCREEN_SAFE_KEYS.contains(&key_code.as_str()) {
                    if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                        return Ok(stop);
                    }
                }
                if SUBMIT_KEYS.contains(&key_code.as_str()) {
                    if let Some(stop) = self
                        .submit_key_stop(
                            "press a submit key near",
                            get_bool("confirmed").unwrap_or(false),
                        )
                        .await
                    {
                        return Ok(stop);
                    }
                }
                self.manager
                    .record_action(AttributedUIAction::keyevent(raw.to_uppercase()))
                    .await;
                self.manager
                    .action_executor()
                    .dispatch_keyevent_code(&serial, &key_code)
                    .await
                    .map_err(|e| e.to_string())?;
                Ok(McpToolResult::text(
                    format!("Sent keyevent {} ({key_code}).", raw.to_uppercase()),
                    false,
                ))
            }

            "android_launch_app" => {
                if self.relay_mode {
                    return Ok(McpToolResult::text(
                        "android_launch_app needs a local adb connection".to_string(),
                        true,
                    ));
                }
                let Some(package) = get_str("package").map(str::trim).filter(|s| !s.is_empty())
                else {
                    return Ok(McpToolResult::text("Missing 'package' parameter.", true));
                };
                if !is_valid_android_package(package) {
                    return Ok(McpToolResult::text(
                        format!("Invalid Android package name '{package}'."),
                        true,
                    ));
                }
                let hazard = HazardousActionClassifier::assess(
                    None,
                    &format!("launch {package}"),
                    Some(package),
                    None,
                );
                if let Some(stop) = Self::confirmation_stop(
                    &hazard,
                    &format!("launch {package}"),
                    get_bool("confirmed").unwrap_or(false),
                ) {
                    return Ok(stop);
                }
                let serial = self.resolve_serial(get_serial()).await?;
                let resolved = self
                    .adb_runner
                    .execute(
                        &[
                            "-s",
                            &serial,
                            "shell",
                            "cmd",
                            "package",
                            "resolve-activity",
                            "--brief",
                            package,
                        ],
                        5.0,
                    )
                    .await
                    .map_err(|e| e.to_string())?;
                let component = resolved
                    .lines()
                    .map(str::trim)
                    .rfind(|line| line.contains('/'))
                    .unwrap_or("")
                    .to_string();
                if component.is_empty() {
                    return Ok(McpToolResult::text(
                        json!({
                            "status": "not_found",
                            "package": package,
                            "detail": resolved.trim(),
                            "launchable_packages": self.launchable_packages(&serial).await,
                        })
                        .to_string(),
                        true,
                    ));
                }
                // Inner classes such as `Shell$HomeActivity` reach the device shell.
                let quoted = DroidPathAdbRunner::shell_quote(&component);
                let mut start = vec!["-s", &serial, "shell", "am", "start", "-W"];
                if get_bool("first_page").unwrap_or(false) {
                    start.push("--activity-clear-task");
                }
                start.extend(["-n", &quoted]);
                let output = self
                    .adb_runner
                    .execute(&start, LAUNCH_LIMIT_SECONDS)
                    .await
                    .map_err(|e| e.to_string())?;
                if output.contains("Error") && !output.contains("Warning") {
                    return Ok(McpToolResult::text(
                        json!({
                            "status": "not_found",
                            "package": package,
                            "detail": output.trim(),
                        })
                        .to_string(),
                        true,
                    ));
                }
                // Wait for the window to change instead of returning blindly.
                let mut foreground = String::new();
                let mut shade_closed = false;
                for _ in 0..10 {
                    tokio::time::sleep(std::time::Duration::from_millis(200)).await;
                    let dump = self
                        .adb_runner
                        .execute(&["-s", &serial, "shell", "dumpsys", "window"], 5.0)
                        .await
                        .unwrap_or_default();
                    if let Some(line) = dump.lines().find(|l| l.contains("mCurrentFocus")) {
                        foreground = line.trim().to_string();
                        if foreground.contains(package) {
                            break;
                        }
                        // `am start` leaves an open notification shade on top of the app.
                        if !shade_closed && foreground.contains("NotificationShade") {
                            shade_closed = true;
                            let _ = self
                                .adb_runner
                                .execute(
                                    &["-s", &serial, "shell", "cmd", "statusbar", "collapse"],
                                    5.0,
                                )
                                .await;
                        }
                    }
                }
                Ok(McpToolResult::text(
                    json!({
                        "status": "launched",
                        "package": package,
                        // False when a permission dialog, a lock screen or a
                        // splash from another package is still in front.
                        "foreground_confirmed": foreground.contains(package),
                        "state_after": { "foreground": foreground },
                    })
                    .to_string(),
                    false,
                ))
            }

            "android_wait_for" => {
                let text_q = get_str("text").map(str::trim).filter(|s| !s.is_empty());
                let desc_q = get_str("content_desc")
                    .map(str::trim)
                    .filter(|s| !s.is_empty());
                if text_q.is_none() && desc_q.is_none() {
                    return Ok(McpToolResult::text(
                        "Provide 'text' or 'content_desc'.",
                        true,
                    ));
                }
                let want_gone = get_str("state") == Some("disappeared");
                let timeout_ms = get_i32("timeout_ms").unwrap_or(3000).clamp(100, 15_000) as u64;
                let serial = self.resolve_serial(get_serial()).await?;
                self.manager.ensure_started(Some(&serial), false).await;
                self.connect_stream(&serial).await;
                let dom = &self.manager.bridge.dom_state;
                let started = std::time::Instant::now();
                let deadline = started + std::time::Duration::from_millis(timeout_ms);
                // An app drawing its first frame has no accessibility root, which
                // looks like FLAG_SECURE. Waiting sends no input, so give it a moment.
                let secure_deadline = deadline.min(started + SECURE_SCREEN_WAIT_GRACE);
                let mut seq = dom.snapshot_seq().await.unwrap_or(0);
                loop {
                    let (is_secure, reason, _) = dom.secure_screen_info().await;
                    if is_secure {
                        let biometric = reason.as_deref() == Some("biometric_prompt");
                        if !biometric && std::time::Instant::now() < secure_deadline {
                            let _ = self.manager.bridge.client.request_snapshot().await;
                            let _ = dom.wait_for_snapshot_after(seq, 0.25).await;
                            seq = dom.snapshot_seq().await.unwrap_or(seq);
                            continue;
                        }
                        return Ok(McpToolResult::text(
                            json!({
                                "status": "secure_screen_active",
                                "code": "SECURE_SCREEN_ACTIVE",
                                "elapsed_ms": started.elapsed().as_millis() as u64,
                            })
                            .to_string(),
                            false,
                        ));
                    }
                    let index = dom.current_index().await;
                    // Without a tree nothing is known: "not matched" must not
                    // be reported as "disappeared".
                    let has_tree = index.is_some();
                    let matched = index
                        .map(|index| {
                            index.compact_nodes.iter().any(|node| {
                                let hit = |query: Option<&str>, value: &str| {
                                    query
                                        .map(|q| value.to_lowercase().contains(&q.to_lowercase()))
                                        .unwrap_or(false)
                                };
                                hit(text_q, &node.text) || hit(desc_q, &node.content_desc)
                            })
                        })
                        .unwrap_or(false);
                    if has_tree && matched != want_gone {
                        return Ok(McpToolResult::text(
                            json!({
                                "status": if want_gone { "disappeared" } else { "appeared" },
                                "matched": matched,
                                "elapsed_ms": started.elapsed().as_millis() as u64,
                            })
                            .to_string(),
                            false,
                        ));
                    }
                    if std::time::Instant::now() >= deadline {
                        return Ok(McpToolResult::text(
                            json!({
                                "status": "timeout",
                                "matched": matched,
                                "has_ui_tree": has_tree,
                                "timeout_ms": timeout_ms,
                            })
                            .to_string(),
                            false,
                        ));
                    }
                    let _ = self.manager.bridge.client.request_snapshot().await;
                    let _ = dom.wait_for_snapshot_after(seq, 0.25).await;
                    seq = dom.snapshot_seq().await.unwrap_or(seq);
                }
            }

            "android_set_slider" => {
                let Some(fraction) = arguments
                    .get("fraction")
                    .and_then(Value::as_f64)
                    .filter(|f| (0.0..=1.0).contains(f))
                else {
                    return Ok(McpToolResult::text(
                        "Provide 'fraction' between 0.0 and 1.0.",
                        true,
                    ));
                };
                let text_q = get_str("text");
                let id_q = get_str("resource_id");
                let desc_q = get_str("content_desc");
                if text_q.is_none() && id_q.is_none() && desc_q.is_none() {
                    return Ok(McpToolResult::text(
                        "Provide one of text, resource_id or content_desc for the slider.",
                        true,
                    ));
                }
                let serial = self.resolve_serial(get_serial()).await?;
                self.manager.ensure_started(Some(&serial), false).await;
                let ready = self
                    .manager
                    .bridge
                    .ensure_shadow_stream_ready(0.8, 15.0)
                    .await;
                if !ready {
                    let port = self.manager.bridge.client.configuration().port;
                    if port > 0 {
                        let _ = self
                            .manager
                            .recover_daemon_and_await_stream(&serial, port)
                            .await;
                    }
                }
                if let Some(stop) = self.secure_screen_stop(name, &serial).await {
                    return Ok(stop);
                }
                let find = || async move {
                    if let Some(text) = text_q {
                        self.manager.find_node_by_text(text, true).await
                    } else if let Some(rid) = id_q {
                        self.manager.find_node_by_resource_id(rid).await
                    } else {
                        // Screen output shows one label per element without saying whether it
                        // is the text or the description, so fall back to the text.
                        let desc = desc_q.unwrap_or_default();
                        match self.manager.find_node_by_content_desc(desc).await {
                            Some(node) => Some(node),
                            None => self.manager.find_node_by_text(desc, true).await,
                        }
                    }
                };
                let node = match self.steady_node(&serial, find).await {
                    Ok(node) => node,
                    Err(moving) => return Ok(moving),
                };
                let Some(node) = node else {
                    let query = text_q.or(id_q).or(desc_q);
                    let fb = self
                        .build_live_feedback("element_not_found", query, None)
                        .await;
                    return Ok(McpToolResult::text(
                        json!({
                            "status": "element_not_found",
                            "message": "Slider element not found on the current screen.",
                            "feedback": fb
                        })
                        .to_string(),
                        true,
                    ));
                };
                let label = if node.text.is_empty() {
                    &node.content_desc
                } else {
                    &node.text
                };
                if let Some(stop) = Self::hazard_stop(
                    "set_slider",
                    label,
                    &node.resource_id,
                    get_bool("confirmed").unwrap_or(false),
                ) {
                    return Ok(stop);
                }
                let Some((press_x, x)) = slider_gesture_x(&node.bounds, fraction) else {
                    return Ok(McpToolResult::text(
                        format!(
                            "Cannot compute a slider position from bounds '{}'.",
                            node.bounds
                        ),
                        true,
                    ));
                };
                let y = node.center_y;
                self.manager
                    .action_executor()
                    .dispatch_swipe(
                        &serial,
                        press_x,
                        y,
                        x + 1,
                        y,
                        Some(120),
                        crate::adb::DroidPathActionExecutor::DEFAULT_ZERO_FLING_HOLD_MS,
                    )
                    .await
                    .map_err(|e| e.to_string())?;
                Ok(McpToolResult::text(
                    json!({
                        "status": "slider_set",
                        "fraction": fraction,
                        "x": x,
                        "y": y,
                        "bounds": node.bounds,
                    })
                    .to_string(),
                    false,
                ))
            }

            "android_batch_actions" => Box::pin(self.execute_batch_actions(arguments)).await,

            "android_run_skill" => Box::pin(self.execute_run_skill(arguments)).await,

            other => Ok(McpToolResult::text(
                format!("Unknown tool '{other}'."),
                true,
            )),
        }
    }

    async fn execute_batch_actions(
        &self,
        arguments: &Map<String, Value>,
    ) -> Result<McpToolResult, String> {
        const MAX_BATCH_STEPS: usize = 20;
        let steps = arguments
            .get("steps")
            .and_then(Value::as_array)
            .ok_or_else(|| {
                "android_batch_actions requires a non-empty 'steps' array".to_string()
            })?;
        if steps.is_empty() {
            return Err("android_batch_actions 'steps' must contain at least 1 step".to_string());
        }
        if steps.len() > MAX_BATCH_STEPS {
            return Err(format!(
                "android_batch_actions supports at most {MAX_BATCH_STEPS} steps (got {})",
                steps.len()
            ));
        }

        // Validate every step upfront before sending any input to the device.
        let mut parsed_steps: Vec<(&str, &str, &Map<String, Value>)> =
            Vec::with_capacity(steps.len());
        for (idx, step) in steps.iter().enumerate() {
            let obj = step
                .as_object()
                .ok_or_else(|| format!("step[{idx}] must be a JSON object"))?;
            let action = obj
                .get("action")
                .and_then(Value::as_str)
                .ok_or_else(|| format!("step[{idx}] is missing string field 'action'"))?;
            let tool_name = match action {
                "tap" => {
                    let has_coords = obj.get("x").and_then(Value::as_i64).is_some()
                        && obj.get("y").and_then(Value::as_i64).is_some();
                    let has_selector = ["text", "resource_id", "content_desc"].iter().any(|k| {
                        obj.get(*k)
                            .and_then(Value::as_str)
                            .is_some_and(|s| !s.trim().is_empty())
                    });
                    if !has_coords && !has_selector {
                        return Err(format!(
                            "step[{idx}] ('tap') requires integer 'x'+'y' or a non-empty 'text'/'resource_id'/'content_desc' selector"
                        ));
                    }
                    "android_tap_element"
                }
                "type_text" => {
                    if obj.get("text").and_then(Value::as_str).is_none() {
                        return Err(format!(
                            "step[{idx}] ('type_text') is missing required string field 'text'"
                        ));
                    }
                    "android_type_text"
                }
                "swipe" => {
                    for coord in ["x1", "y1", "x2", "y2"] {
                        if obj.get(coord).and_then(Value::as_i64).is_none() {
                            return Err(format!(
                                "step[{idx}] ('swipe') is missing required integer field '{coord}'"
                            ));
                        }
                    }
                    "android_swipe"
                }
                "keyevent" => {
                    if !obj
                        .get("keycode")
                        .and_then(Value::as_str)
                        .is_some_and(|s| !s.trim().is_empty())
                    {
                        return Err(format!(
                            "step[{idx}] ('keyevent') is missing required string field 'keycode'"
                        ));
                    }
                    "android_keyevent"
                }
                other => {
                    return Err(format!(
                        "step[{idx}] has unsupported action '{other}' (expected: tap, type_text, swipe, keyevent)"
                    ));
                }
            };
            parsed_steps.push((action, tool_name, obj));
        }

        let stop_on_error = arguments
            .get("stop_on_error")
            .and_then(Value::as_bool)
            .unwrap_or(true);
        let shared_serial = arguments
            .get("device_serial")
            .or_else(|| arguments.get("serial"))
            .and_then(Value::as_str);

        let mut completed: Vec<Value> = Vec::with_capacity(parsed_steps.len());
        let mut consecutive_unchanged_swipes: usize = 0;
        let total = parsed_steps.len();

        for (idx, (action, tool_name, step_obj)) in parsed_steps.into_iter().enumerate() {
            // Never propagate a batch-wide `confirmed` flag: each step must carry its own
            // explicit confirmation so approving one step can never pre-approve a later one.
            let mut step_args = Map::new();
            for (k, v) in step_obj {
                if matches!(
                    k.as_str(),
                    "action"
                        | "delay_ms"
                        | "include_screen"
                        | "screen_diff"
                        | "expect_text"
                        | "expect_timeout_ms"
                        | "verify_actionable"
                ) {
                    continue;
                }
                step_args.insert(k.clone(), v.clone());
            }
            if !step_args.contains_key("device_serial") && !step_args.contains_key("serial") {
                if let Some(serial) = shared_serial {
                    step_args.insert("device_serial".to_string(), json!(serial));
                }
            }

            let verify_actionable = step_obj
                .get("verify_actionable")
                .and_then(Value::as_bool)
                .unwrap_or(true);
            if action == "tap" && verify_actionable {
                if let Err(reason) = self.verify_tap_actionability(step_obj).await {
                    completed.push(json!({
                        "index": idx,
                        "action": action,
                        "ok": false,
                        "actionable": false,
                        "error": reason,
                    }));
                    if stop_on_error {
                        return Ok(McpToolResult::text(
                            json!({
                                "status": "not_actionable",
                                "failed_step_index": idx,
                                "reason": reason,
                                "executed_count": completed.len(),
                                "total_steps": total,
                                "steps": completed,
                            })
                            .to_string(),
                            true,
                        ));
                    }
                    continue;
                }
            }

            let before_shape = if action == "swipe" {
                self.manager
                    .bridge
                    .dom_state
                    .current_index()
                    .await
                    .map(|i| ScreenSignature::of(&i).shape)
            } else {
                None
            };

            let step_res = match self.execute_tool_inner(tool_name, &step_args).await {
                Ok(res) => res,
                Err(err) => {
                    McpToolResult::text(format!("Step {idx} ({action}) error: {err}"), true)
                }
            };

            // Mandatory hard-stop on requires_confirmation or secure_screen_active
            // regardless of `stop_on_error`.
            if let Ok(payload) = serde_json::from_str::<Value>(&step_res.text) {
                match payload.get("status").and_then(Value::as_str) {
                    Some("requires_confirmation") => {
                        let mut out = json!({
                            "status": "requires_confirmation",
                            "is_hazardous": true,
                            "blocked_step_index": idx,
                            "blocked_step_action": action,
                            "completed_steps": completed,
                            "executed_count": completed.len(),
                            "remaining_steps": total - idx,
                        });
                        for key in [
                            "blocked_action",
                            "hazard_reason",
                            "hazard_category",
                            "message",
                        ] {
                            if let Some(val) = payload.get(key) {
                                out[key] = val.clone();
                            }
                        }
                        return Ok(McpToolResult::text(out.to_string(), false));
                    }
                    Some("secure_screen_active") => {
                        let step_serial = step_args
                            .get("device_serial")
                            .or_else(|| step_args.get("serial"))
                            .and_then(Value::as_str)
                            .or(shared_serial);
                        self.clear_screen_baseline(step_serial).await;
                        let mut out = json!({
                            "status": "secure_screen_active",
                            "code": "SECURE_SCREEN_ACTIVE",
                            "blocked_step_index": idx,
                            "blocked_step_action": action,
                            "completed_steps": completed,
                            "executed_count": completed.len(),
                            "remaining_steps": total - idx,
                        });
                        if let Some(msg) = payload.get("message") {
                            out["message"] = msg.clone();
                        }
                        return Ok(McpToolResult::text(out.to_string(), false));
                    }
                    _ => {}
                }
            }

            let mut step_ok = !step_res.is_error;
            let step_result_val = serde_json::from_str::<Value>(&step_res.text)
                .unwrap_or_else(|_| Value::String(step_res.text.clone()));
            let mut step_entry = json!({
                "index": idx,
                "action": action,
                "ok": step_ok,
                "result": step_result_val,
            });

            let mut expect_failed: Option<String> = None;
            if step_ok {
                if let Some(expected_text) = step_obj
                    .get("expect_text")
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                {
                    let timeout_ms = step_obj
                        .get("expect_timeout_ms")
                        .and_then(|v| v.as_u64().or_else(|| v.as_i64().map(|n| n.max(0) as u64)))
                        .unwrap_or(1500)
                        .clamp(50, 10_000);
                    let matched = self.wait_for_expected_text(expected_text, timeout_ms).await;
                    step_entry["expect_text"] = json!(expected_text);
                    step_entry["expect_text_matched"] = json!(matched);
                    if !matched {
                        step_ok = false;
                        step_entry["ok"] = json!(false);
                        expect_failed = Some(expected_text.to_string());
                    }
                }
            }

            let mut stop_no_effect = false;
            if action == "swipe" {
                let after_shape = self
                    .manager
                    .bridge
                    .dom_state
                    .current_index()
                    .await
                    .map(|i| ScreenSignature::of(&i).shape);
                if let (Some(b), Some(a)) = (before_shape, after_shape) {
                    if b == a {
                        consecutive_unchanged_swipes += 1;
                        step_entry["tree_hash_changed"] = json!(false);
                        if consecutive_unchanged_swipes >= 2 {
                            stop_no_effect = true;
                        }
                    } else {
                        consecutive_unchanged_swipes = 0;
                    }
                } else {
                    consecutive_unchanged_swipes = 0;
                }
            } else {
                consecutive_unchanged_swipes = 0;
            }
            completed.push(step_entry);

            if stop_no_effect {
                return Ok(McpToolResult::text(
                    json!({
                        "status": "no_effect",
                        "message": "Stopped batch early: consecutive swipes did not change the screen (swipe coordinates may be on a non-scrollable area).",
                        "executed_count": completed.len(),
                        "total_steps": total,
                        "steps": completed,
                    })
                    .to_string(),
                    false,
                ));
            }

            if !step_ok && stop_on_error {
                if let Some(expected) = expect_failed {
                    return Ok(McpToolResult::text(
                        json!({
                            "status": "expectation_failed",
                            "failed_step_index": idx,
                            "expected_text": expected,
                            "executed_count": completed.len(),
                            "total_steps": total,
                            "steps": completed,
                        })
                        .to_string(),
                        true,
                    ));
                }
                return Ok(McpToolResult::text(
                    json!({
                        "status": "partial_error",
                        "failed_step_index": idx,
                        "executed_count": completed.len(),
                        "total_steps": total,
                        "steps": completed,
                    })
                    .to_string(),
                    true,
                ));
            }

            if idx + 1 < total {
                let delay_ms = step_obj
                    .get("delay_ms")
                    .and_then(|v| v.as_u64().or_else(|| v.as_i64().map(|n| n.max(0) as u64)))
                    .unwrap_or(0)
                    .min(3000);
                if delay_ms > 0 {
                    tokio::time::sleep(std::time::Duration::from_millis(delay_ms)).await;
                }
            }
        }

        let any_error = completed
            .iter()
            .any(|s| s.get("ok").and_then(Value::as_bool) == Some(false));
        Ok(McpToolResult::text(
            json!({
                "status": if any_error { "completed_with_errors" } else { "completed" },
                "executed_count": completed.len(),
                "total_steps": total,
                "steps": completed,
            })
            .to_string(),
            any_error,
        ))
    }

    async fn compute_skill_hints(&self, index: &ShadowTreeIndex) -> Option<(Value, Value, String)> {
        let layout_hash = ScreenLayoutHasher::default().fingerprint(index).layout_hash;
        let hash_hex = format!("0x{layout_hash:016x}");
        let active_pkg = if index.active_package.is_empty() {
            None
        } else {
            Some(index.active_package.as_str())
        };
        let skills = self
            .manager
            .suggested_skills_for_state(&hash_hex, active_pkg)
            .await;
        let top = skills.first()?;
        let slot_names: Vec<&str> = top.slots.iter().map(|s| s.name.as_str()).collect();
        let suggested_skill = json!({
            "name": top.name,
            "description": top.description,
            "slots": top.slots,
            "success_count": top.success_count,
            "preconditions": top.preconditions,
            "postconditions": top.postconditions,
        });
        let route_steps: Vec<Value> = top
            .steps
            .iter()
            .map(|step| {
                json!({
                    "tool": step.tool,
                    "arguments_template": step.arguments_template,
                })
            })
            .collect();
        let suggested_route = json!({
            "skill": top.name,
            "from_layout_hash": hash_hex,
            "to_layout_hash": top.postconditions,
            "step_count": top.steps.len(),
            "steps": route_steps,
        });
        let compact_hint = format!(
            "# suggested_skill: {} slots=[{}] steps={}\n",
            top.name,
            slot_names.join(", "),
            top.steps.len()
        );
        Some((suggested_skill, suggested_route, compact_hint))
    }

    async fn verify_tap_actionability(&self, step_obj: &Map<String, Value>) -> Result<(), String> {
        if self
            .manager
            .bridge
            .dom_state
            .is_secure_screen_active()
            .await
        {
            // Defer to execute_tool_inner so the mandatory FLAG_SECURE privacy pause triggers first.
            return Ok(());
        }
        let Some(index) = self.manager.bridge.dom_state.current_index().await else {
            return Ok(());
        };
        let text_sel = step_obj
            .get("text")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty());
        let rid_sel = step_obj
            .get("resource_id")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty());
        let desc_sel = step_obj
            .get("content_desc")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty());

        if text_sel.is_some() || rid_sel.is_some() || desc_sel.is_some() {
            let matched: Vec<&ShadowUINode> = index
                .ordered_nodes
                .iter()
                .filter(|node| {
                    let text_ok = text_sel.is_none_or(|t| {
                        node.text.eq_ignore_ascii_case(t)
                            || node.text.to_lowercase().contains(&t.to_lowercase())
                    });
                    let rid_ok = rid_sel.is_none_or(|r| {
                        node.resource_id == r
                            || node.resource_id.ends_with(&format!(":id/{r}"))
                            || node.resource_id.ends_with(&format!("/{r}"))
                    });
                    let desc_ok = desc_sel.is_none_or(|d| {
                        node.content_desc.eq_ignore_ascii_case(d)
                            || node.content_desc.to_lowercase().contains(&d.to_lowercase())
                    });
                    text_ok && rid_ok && desc_ok
                })
                .collect();
            if !matched.is_empty() {
                let mut reports = Vec::with_capacity(matched.len());
                for node in &matched {
                    let report = check_node_actionability(&index, None, node.node_id);
                    if report.is_actionable() {
                        return Ok(());
                    }
                    reports.push((node, report));
                }
                let (first, report) = &reports[0];
                let label = if !first.text.is_empty() {
                    &first.text
                } else if !first.content_desc.is_empty() {
                    &first.content_desc
                } else {
                    &first.resource_id
                };
                return Err(format!(
                    "target element '{}' is not actionable: [{}]",
                    label,
                    report.blocker_descriptions().join(", ")
                ));
            }
            return Ok(());
        }

        if let (Some(x), Some(y)) = (
            step_obj.get("x").and_then(Value::as_i64),
            step_obj.get("y").and_then(Value::as_i64),
        ) {
            let (xi, yi) = (x as i32, y as i32);
            let containing: Vec<(&ShadowUINode, i64)> = index
                .ordered_nodes
                .iter()
                .filter_map(|node| {
                    let rect = ShadowTreeIndex::parse_bounds_rect(&node.bounds)?;
                    if rect.area() > 0 && rect.contains(xi, yi) {
                        Some((node, rect.area()))
                    } else {
                        None
                    }
                })
                .collect();
            let innermost = containing
                .iter()
                .filter(|(node, _)| node.visible)
                .min_by_key(|(_, area)| *area)
                .or_else(|| containing.iter().min_by_key(|(_, area)| *area))
                .map(|(node, _)| *node);

            if let Some(node) = innermost {
                let report = check_node_actionability(&index, None, node.node_id);
                if !report.is_actionable() {
                    return Err(format!(
                        "element at ({xi},{yi}) is not actionable: [{}]",
                        report.blocker_descriptions().join(", ")
                    ));
                }
            }
        }
        Ok(())
    }

    async fn wait_for_expected_text(&self, expected: &str, timeout_ms: u64) -> bool {
        let needle = expected.to_lowercase();
        let index_contains = |index: &ShadowTreeIndex| -> bool {
            index.ordered_nodes.iter().any(|n| {
                n.visible
                    && (n.text.to_lowercase().contains(&needle)
                        || n.content_desc.to_lowercase().contains(&needle))
            })
        };

        if let Some(index) = self.manager.bridge.dom_state.current_index().await {
            if index_contains(&index) {
                return true;
            }
        }

        let deadline = tokio::time::Instant::now() + std::time::Duration::from_millis(timeout_ms);
        loop {
            let now = tokio::time::Instant::now();
            if now >= deadline {
                return false;
            }
            let remaining = (deadline - now).as_secs_f64();
            let seq = self
                .manager
                .bridge
                .dom_state
                .snapshot_seq()
                .await
                .unwrap_or(0);
            match self
                .manager
                .bridge
                .dom_state
                .wait_for_snapshot_after(seq, remaining.min(0.25))
                .await
            {
                Some(index) => {
                    if index_contains(&index) {
                        return true;
                    }
                }
                None => {
                    if let Some(index) = self.manager.bridge.dom_state.current_index().await {
                        if index_contains(&index) {
                            return true;
                        }
                    }
                }
            }
        }
    }

    async fn execute_run_skill(
        &self,
        arguments: &Map<String, Value>,
    ) -> Result<McpToolResult, String> {
        let name = arguments
            .get("name")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| "android_run_skill requires a non-empty string 'name'".to_string())?;

        let Some(skill) = self.manager.find_skill(name).await else {
            let available: Vec<String> = self
                .manager
                .list_skills()
                .await
                .into_iter()
                .map(|s| s.name)
                .collect();
            return Err(format!(
                "unknown skill '{name}' (available: [{}])",
                available.join(", ")
            ));
        };

        let mut params: HashMap<String, String> = HashMap::new();
        if let Some(raw_params) = arguments.get("params") {
            let obj = raw_params
                .as_object()
                .ok_or_else(|| "android_run_skill 'params' must be a JSON object".to_string())?;
            for (k, v) in obj {
                let val_str = match v {
                    Value::String(s) => s.clone(),
                    Value::Number(n) => n.to_string(),
                    Value::Bool(b) => b.to_string(),
                    _ => {
                        return Err(format!(
                            "android_run_skill param '{k}' must be a string, number, or boolean"
                        ));
                    }
                };
                params.insert(k.clone(), val_str);
            }
        }

        let instantiated_steps = skill.instantiate(&params)?;
        let stop_on_error = arguments
            .get("stop_on_error")
            .and_then(Value::as_bool)
            .unwrap_or(true);
        let shared_serial = arguments
            .get("device_serial")
            .or_else(|| arguments.get("serial"))
            .and_then(Value::as_str);

        let total = instantiated_steps.len();
        let mut completed: Vec<Value> = Vec::with_capacity(total);

        for (idx, step) in instantiated_steps.into_iter().enumerate() {
            if step.tool == "android_run_skill" {
                return Err(format!(
                    "skill '{name}' step[{idx}] cannot recursively invoke android_run_skill"
                ));
            }
            let mut step_args = step
                .arguments_template
                .as_object()
                .cloned()
                .unwrap_or_default();
            step_args.remove("include_screen");
            step_args.remove("screen_diff");
            // Never allow persisted skill templates to auto-confirm hazardous steps.
            step_args.remove("confirmed");
            if step.tool == "android_batch_actions" {
                if let Some(nested_steps) = step_args.get_mut("steps").and_then(Value::as_array_mut)
                {
                    for nested in nested_steps {
                        if let Some(obj) = nested.as_object_mut() {
                            obj.remove("confirmed");
                        }
                    }
                }
            }
            if !step_args.contains_key("device_serial") && !step_args.contains_key("serial") {
                if let Some(serial) = shared_serial {
                    step_args.insert("device_serial".to_string(), json!(serial));
                }
            }

            let step_res = match Box::pin(self.execute_tool_inner(&step.tool, &step_args)).await {
                Ok(res) => res,
                Err(err) => {
                    McpToolResult::text(format!("Step {idx} ({}) error: {err}", step.tool), true)
                }
            };

            if let Ok(payload) = serde_json::from_str::<Value>(&step_res.text) {
                match payload.get("status").and_then(Value::as_str) {
                    Some("requires_confirmation") => {
                        let mut out = json!({
                            "status": "requires_confirmation",
                            "is_hazardous": true,
                            "skill": name,
                            "blocked_step_index": idx,
                            "blocked_step_tool": step.tool,
                            "completed_steps": completed,
                            "executed_count": completed.len(),
                            "remaining_steps": total - idx,
                        });
                        for key in [
                            "blocked_action",
                            "hazard_reason",
                            "hazard_category",
                            "message",
                        ] {
                            if let Some(val) = payload.get(key) {
                                out[key] = val.clone();
                            }
                        }
                        return Ok(McpToolResult::text(out.to_string(), false));
                    }
                    Some("secure_screen_active") => {
                        self.clear_screen_baseline(shared_serial).await;
                        let mut out = json!({
                            "status": "secure_screen_active",
                            "code": "SECURE_SCREEN_ACTIVE",
                            "skill": name,
                            "blocked_step_index": idx,
                            "blocked_step_tool": step.tool,
                            "completed_steps": completed,
                            "executed_count": completed.len(),
                            "remaining_steps": total - idx,
                        });
                        if let Some(msg) = payload.get("message") {
                            out["message"] = msg.clone();
                        }
                        return Ok(McpToolResult::text(out.to_string(), false));
                    }
                    _ => {}
                }
            }

            let step_ok = !step_res.is_error;
            let step_result_val = serde_json::from_str::<Value>(&step_res.text)
                .unwrap_or_else(|_| Value::String(step_res.text.clone()));
            completed.push(json!({
                "index": idx,
                "tool": step.tool,
                "ok": step_ok,
                "result": step_result_val,
            }));

            if !step_ok && stop_on_error {
                return Ok(McpToolResult::text(
                    json!({
                        "status": "partial_error",
                        "skill": name,
                        "failed_step_index": idx,
                        "executed_count": completed.len(),
                        "total_steps": total,
                        "steps": completed,
                    })
                    .to_string(),
                    true,
                ));
            }
        }

        let any_error = completed
            .iter()
            .any(|s| s.get("ok").and_then(Value::as_bool) == Some(false));
        if !any_error {
            self.manager.record_skill_success(name).await;
        }
        Ok(McpToolResult::text(
            json!({
                "status": if any_error { "completed_with_errors" } else { "completed" },
                "skill": name,
                "executed_count": completed.len(),
                "total_steps": total,
                "steps": completed,
            })
            .to_string(),
            any_error,
        ))
    }

    async fn build_live_feedback(
        &self,
        failure_code: &str,
        requested_target: Option<&str>,
        previous_index: Option<&crate::shadow_dom::ShadowTreeIndex>,
    ) -> AgenticFeedback {
        let current_index = self.manager.bridge.dom_state.current_index().await;
        let is_secure = self
            .manager
            .bridge
            .dom_state
            .is_secure_screen_active()
            .await;
        AgenticFeedbackBuilder::build(
            failure_code,
            requested_target,
            previous_index,
            current_index.as_deref(),
            is_secure,
        )
    }

    fn attach_feedback_to_result(
        mut result: McpToolResult,
        feedback: &AgenticFeedback,
    ) -> McpToolResult {
        if let Ok(mut val) = serde_json::from_str::<Value>(&result.text) {
            if let Some(obj) = val.as_object_mut() {
                if let Ok(fb_val) = serde_json::to_value(feedback) {
                    obj.insert("feedback".to_string(), fb_val);
                    result.text = val.to_string();
                }
            }
        }
        result
    }

    pub(crate) fn label_matches(node_text: &str, node_desc: &str, query: &str) -> bool {
        let q_low = query.trim().to_lowercase();
        if q_low.is_empty() {
            return true;
        }
        let t_low = node_text.to_lowercase();
        let d_low = node_desc.to_lowercase();
        if t_low.contains(&q_low) || d_low.contains(&q_low) {
            return true;
        }
        let joined = format!("{t_low} | {d_low}");
        if joined.contains(&q_low) {
            return true;
        }
        if query.contains(" | ") {
            let parts: Vec<String> = query
                .split(" | ")
                .map(|p| p.trim().to_lowercase())
                .filter(|p| !p.is_empty())
                .collect();
            if !parts.is_empty() {
                if parts.iter().all(|p| t_low.contains(p) || d_low.contains(p)) {
                    return true;
                }
                let first = &parts[0];
                if t_low.contains(first) || d_low.contains(first) {
                    return true;
                }
            }
        }
        false
    }

    pub(crate) fn find_matching_compact(
        nodes: &[ShadowCompactNode],
        text_q: Option<&str>,
        id_q: Option<&str>,
        desc_q: Option<&str>,
    ) -> Option<ShadowCompactNode> {
        let id_low = id_q.map(str::to_lowercase);
        let d_low = desc_q.map(str::to_lowercase);
        nodes
            .iter()
            .find(|node| {
                if let Some(t) = text_q {
                    if !Self::label_matches(&node.text, &node.content_desc, t) {
                        return false;
                    }
                }
                if let Some(ref rid) = id_low {
                    if !node.resource_id.to_lowercase().contains(rid) {
                        return false;
                    }
                }
                if let Some(ref d) = d_low {
                    if !node.content_desc.to_lowercase().contains(d) {
                        return false;
                    }
                }
                true
            })
            .cloned()
    }

    async fn fetch_fallback_ui_xml(&self, serial: &str) -> Result<String, String> {
        if self.relay_mode {
            return Err(
                "Shadow DOM stream unavailable over relay; refusing local adb uiautomator fallback"
                    .to_string(),
            );
        }
        let mut xml = self
            .adb_runner
            .execute(
                &["-s", serial, "exec-out", "uiautomator", "dump", "/dev/tty"],
                8.0,
            )
            .await
            .unwrap_or_default();
        if !xml.contains("<hierarchy") {
            let remote_dump = "/sdcard/droidpath_dump.xml";
            self.adb_runner
                .execute(
                    &["-s", serial, "shell", "uiautomator", "dump", remote_dump],
                    8.0,
                )
                .await
                .map_err(|e| e.to_string())?;
            xml = self
                .adb_runner
                .execute(&["-s", serial, "shell", "cat", remote_dump], 6.0)
                .await
                .map_err(|e| e.to_string())?;
            let _ = self
                .adb_runner
                .execute(&["-s", serial, "shell", "rm", "-f", remote_dump], 3.0)
                .await;
        }
        Ok(xml)
    }

    pub fn hex(hash: u64) -> String {
        format!("0x{hash:016x}")
    }

    pub fn parse_hash(val: Option<&Value>) -> Option<u64> {
        let v = val?;
        if let Some(u) = v.as_u64() {
            return Some(u);
        }
        if let Some(i) = v.as_i64() {
            return (i >= 0).then_some(i as u64);
        }
        let s = v.as_str()?.trim();
        if s.is_empty() {
            return None;
        }
        if let Some(hex_str) = s.strip_prefix("0x").or_else(|| s.strip_prefix("0X")) {
            return u64::from_str_radix(hex_str, 16).ok();
        }
        s.parse::<u64>()
            .ok()
            .or_else(|| u64::from_str_radix(s, 16).ok())
    }

    pub fn format_navigation_outcome(outcome: &ShadowNavigationOutcome) -> McpToolResult {
        match outcome {
            ShadowNavigationOutcome::Arrived(report) => {
                let summary: Vec<Value> = report
                    .steps
                    .iter()
                    .map(|step| {
                        json!({
                            "step": step.step_index,
                            "step_index": step.step_index,
                            "action": step.action_signature,
                            "target_hash": Self::hex(step.target_hash),
                            "elapsed_ms": step.elapsed_ms,
                            "matched_by_exact_hash": step.matched_by_exact_hash,
                            "skipped": step.was_skipped
                        })
                    })
                    .collect();
                let mut payload = json!({
                    "status": "arrived",
                    "start_hash": Self::hex(report.start_hash),
                    "target_hash": Self::hex(report.final_hash),
                    "steps_executed": report.steps.len(),
                    "total_elapsed_ms": report.total_elapsed_ms,
                    "path_summary": summary
                });
                if !report.recovered_steps.is_empty() {
                    if let Some(obj) = payload.as_object_mut() {
                        obj.insert(
                            "recovered_steps".to_string(),
                            json!(report.recovered_steps),
                        );
                    }
                }
                McpToolResult::text(payload.to_string(), false)
            }

            ShadowNavigationOutcome::AlreadyAtTarget {
                state_hash,
                active_package,
            } => McpToolResult::text(
                json!({
                    "status": "already_at_target",
                    "current_hash": Self::hex(*state_hash),
                    "active_package": active_package,
                    "steps_executed": 0,
                    "total_elapsed_ms": 0
                })
                .to_string(),
                false,
            ),

            ShadowNavigationOutcome::Explored(explore_outcome) => {
                Self::format_explore_outcome(explore_outcome)
            }

            ShadowNavigationOutcome::RequiresConfirmation(req) => McpToolResult::text(
                json!({
                    "status": "requires_confirmation",
                    "is_hazardous": true,
                    "hazard_category": req.hazard_category.as_str(),
                    "hazard_reason": req.hazard_reason,
                    "blocked_step_index": req.step_index,
                    "total_steps": req.total_steps,
                    "steps_completed": req.steps_completed,
                    "blocked_action": req.action_signature,
                    "target_description": req.target_description,
                    "current_hash": Self::hex(req.current_hash),
                    "target_hash": Self::hex(req.target_hash),
                    "message": "Irreversible action blocked pending human approval. Ask the user in chat to confirm, then re-run android_navigate_to_node with confirmed: true."
                })
                .to_string(),
                false,
            ),

            ShadowNavigationOutcome::SecureScreenTimeout {
                reason,
                active_package,
                timeout_seconds,
            } => McpToolResult::text(
                json!({
                    "status": "secure_screen_active",
                    "code": "SECURE_SCREEN_ACTIVE",
                    "reason": reason,
                    "active_package": active_package,
                    "timeout_seconds": timeout_seconds,
                    "message": format!("Protected biometric/PIN screen remained locked past {timeout_seconds}s. Ask the user to unlock on the phone and retry.")
                })
                .to_string(),
                true,
            ),

            ShadowNavigationOutcome::NoRoute {
                start_hash,
                active_package,
                candidate_target_hashes,
                reachable_vertex_count,
                known_vertex_count,
            } => McpToolResult::text(
                json!({
                    "status": "no_route",
                    "current_hash": Self::hex(*start_hash),
                    "active_package": active_package,
                    "candidate_target_hashes": candidate_target_hashes.iter().copied().map(Self::hex).collect::<Vec<_>>(),
                    "reachable_vertex_count": reachable_vertex_count,
                    "known_vertex_count": known_vertex_count
                })
                .to_string(),
                true,
            ),

            ShadowNavigationOutcome::TargetNotFound {
                query,
                known_vertex_count,
            } => McpToolResult::text(
                json!({
                    "status": "target_not_found",
                    "query": query,
                    "known_vertex_count": known_vertex_count
                })
                .to_string(),
                true,
            ),

            ShadowNavigationOutcome::StreamUnavailable => McpToolResult::text(
                json!({
                    "status": "stream_unavailable",
                    "message": "Shadow DOM stream is unavailable; ensure android-daemon is running and connected."
                })
                .to_string(),
                true,
            ),
        }
    }

    pub fn format_explore_outcome(outcome: &ExploreOutcome) -> McpToolResult {
        match outcome {
            ExploreOutcome::ArrivedViaGraph {
                report,
                already_at_target,
                active_package,
            } => {
                let summary: Vec<Value> = report
                    .steps
                    .iter()
                    .map(|step| {
                        json!({
                            "step_index": step.step_index,
                            "action": step.action_signature,
                            "target_hash": Self::hex(step.target_hash),
                            "elapsed_ms": step.elapsed_ms,
                            "matched_by_exact_hash": step.matched_by_exact_hash,
                            "skipped": step.was_skipped
                        })
                    })
                    .collect();
                let mut payload = json!({
                    "status": "arrived_via_graph",
                    "already_at_target": already_at_target,
                    "active_package": active_package,
                    "start_hash": Self::hex(report.start_hash),
                    "target_hash": Self::hex(report.final_hash),
                    "steps_executed": report.steps.len(),
                    "total_elapsed_ms": report.total_elapsed_ms,
                    "path_summary": summary
                });
                if !report.recovered_steps.is_empty() {
                    if let Some(obj) = payload.as_object_mut() {
                        obj.insert(
                            "recovered_steps".to_string(),
                            json!(report.recovered_steps),
                        );
                    }
                }
                McpToolResult::text(payload.to_string(), false)
            }

            ExploreOutcome::ExploredAndClicked {
                matched_candidate,
                scrolls_performed,
                start_hash,
                final_hash,
                active_package,
                screen_changed,
                edge_recorded,
                total_elapsed_ms,
            } => McpToolResult::text(
                json!({
                    "status": "explored_and_clicked",
                    "matched_candidate": matched_candidate,
                    "scrolls_performed": scrolls_performed,
                    "start_hash": Self::hex(*start_hash),
                    "final_hash": Self::hex(*final_hash),
                    "active_package": active_package,
                    "screen_changed": screen_changed,
                    "edge_recorded": edge_recorded,
                    "total_elapsed_ms": total_elapsed_ms
                })
                .to_string(),
                false,
            ),

            ExploreOutcome::RequiresConfirmation(req) => McpToolResult::text(
                json!({
                    "status": "requires_confirmation",
                    "is_hazardous": true,
                    "hazard_category": req.hazard_category.as_str(),
                    "hazard_reason": req.hazard_reason,
                    "blocked_step_index": req.step_index,
                    "total_steps": req.total_steps,
                    "steps_completed": req.steps_completed,
                    "blocked_action": req.action_signature,
                    "target_description": req.target_description,
                    "current_hash": Self::hex(req.current_hash),
                    "target_hash": Self::hex(req.target_hash),
                    "message": "Irreversible action blocked pending human approval. Ask the user in chat to confirm, then re-run android_explore_and_click with confirmed: true."
                })
                .to_string(),
                false,
            ),

            ExploreOutcome::SecureScreenTimeout {
                reason,
                active_package,
                timeout_seconds,
            } => McpToolResult::text(
                json!({
                    "status": "secure_screen_active",
                    "code": "SECURE_SCREEN_ACTIVE",
                    "reason": reason,
                    "active_package": active_package,
                    "timeout_seconds": timeout_seconds,
                    "message": format!("Protected biometric/PIN screen remained locked past {timeout_seconds}s. Ask the user to unlock on the phone and retry.")
                })
                .to_string(),
                true,
            ),

            ExploreOutcome::NeedsSelection {
                query,
                current_hash,
                active_package,
                scrolls_performed,
                candidates,
            } => McpToolResult::text(
                json!({
                    "status": "needs_selection",
                    "query": query,
                    "current_hash": Self::hex(*current_hash),
                    "active_package": active_package,
                    "scrolls_performed": scrolls_performed,
                    "candidate_count": candidates.len(),
                    "candidates": candidates,
                    "message": "No confident live match (>=500) found. Select a candidate from 'candidates' or refine 'target'."
                })
                .to_string(),
                false,
            ),

            ExploreOutcome::NotTapped {
                query,
                current_hash,
                active_package,
                candidates,
            } => {
                let (reason, message) = if candidates.is_empty() {
                    (
                        "already_on_screen",
                        "Nothing was tapped: this screen already matches the target and has no element with that label. Read the screen before going on.",
                    )
                } else {
                    (
                        "not_clickable",
                        "Nothing was tapped: Android does not mark the element with this label as clickable. If it is a menu row, tap it with android_tap_element at the candidate's centerX and centerY; risky labels still ask for confirmation.",
                    )
                };
                McpToolResult::text(
                    json!({
                        "status": "not_tapped",
                        "reason": reason,
                        "query": query,
                        "current_hash": Self::hex(*current_hash),
                        "active_package": active_package,
                        "candidates": candidates,
                        "message": message
                    })
                    .to_string(),
                    false,
                )
            }
        }
    }

    pub fn format_path_deviation_result(error: &PathDeviationError) -> McpToolResult {
        let mut obj = Map::new();
        obj.insert("status".to_string(), json!("path_deviation"));
        obj.insert("message".to_string(), json!(error.to_string()));
        match error {
            PathDeviationError::ExecutionAlreadyInProgress => {
                obj.insert(
                    "error_type".to_string(),
                    json!("execution_already_in_progress"),
                );
            }
            PathDeviationError::ShadowStreamUnavailable => {
                obj.insert("error_type".to_string(), json!("shadow_stream_unavailable"));
            }
            PathDeviationError::MissingActionPayload {
                step_index,
                edge_id,
            } => {
                obj.insert("error_type".to_string(), json!("missing_action_payload"));
                obj.insert("step_index".to_string(), json!(step_index));
                obj.insert(
                    "edge_id".to_string(),
                    json!(edge_id.to_string().to_uppercase()),
                );
            }
            PathDeviationError::UnexpectedStartState {
                expected_hash,
                actual_hash,
                actual_package,
            } => {
                obj.insert("error_type".to_string(), json!("unexpected_start_state"));
                obj.insert(
                    "expected_hash".to_string(),
                    json!(Self::hex(*expected_hash)),
                );
                obj.insert(
                    "last_observed_hash".to_string(),
                    actual_hash
                        .map(Self::hex)
                        .map(Value::String)
                        .unwrap_or(Value::Null),
                );
                obj.insert("last_observed_package".to_string(), json!(actual_package));
            }
            PathDeviationError::ActionDispatchFailed {
                step_index,
                action_signature,
                underlying_message,
            } => {
                obj.insert("error_type".to_string(), json!("action_dispatch_failed"));
                obj.insert("step_index".to_string(), json!(step_index));
                obj.insert("action".to_string(), json!(action_signature));
                obj.insert("underlying_error".to_string(), json!(underlying_message));
            }
            PathDeviationError::StepTimeout {
                step_index,
                expected_target_hash,
                last_observed_hash,
                last_observed_package,
                timeout_ms,
            } => {
                obj.insert("error_type".to_string(), json!("step_timeout"));
                obj.insert("step_index".to_string(), json!(step_index));
                obj.insert(
                    "expected_target_hash".to_string(),
                    json!(Self::hex(*expected_target_hash)),
                );
                obj.insert(
                    "last_observed_hash".to_string(),
                    last_observed_hash
                        .map(Self::hex)
                        .map(Value::String)
                        .unwrap_or(Value::Null),
                );
                obj.insert(
                    "last_observed_package".to_string(),
                    json!(last_observed_package),
                );
                obj.insert("timeout_ms".to_string(), json!(timeout_ms));
            }
            PathDeviationError::RequiresConfirmation(req) => {
                obj.insert("status".to_string(), json!("requires_confirmation"));
                obj.insert("error_type".to_string(), json!("requires_confirmation"));
                obj.insert(
                    "hazard_category".to_string(),
                    json!(req.hazard_category.as_str()),
                );
                obj.insert("hazard_reason".to_string(), json!(req.hazard_reason));
                obj.insert("blocked_action".to_string(), json!(req.action_signature));
                obj.insert("blocked_step_index".to_string(), json!(req.step_index));
            }
            PathDeviationError::TextRequired {
                step_index,
                total_steps,
                press_enter,
            } => {
                obj.insert("status".to_string(), json!("needs_text"));
                obj.insert("error_type".to_string(), json!("text_required"));
                obj.insert("step_index".to_string(), json!(step_index));
                obj.insert("total_steps".to_string(), json!(total_steps));
                obj.insert("press_enter".to_string(), json!(press_enter));
            }
            PathDeviationError::SecureScreenTimeout {
                reason,
                active_package,
                timeout_seconds,
            } => {
                obj.insert("status".to_string(), json!("secure_screen_active"));
                obj.insert("error_type".to_string(), json!("secure_screen_timeout"));
                obj.insert("reason".to_string(), json!(reason));
                obj.insert("active_package".to_string(), json!(active_package));
                obj.insert("timeout_seconds".to_string(), json!(timeout_seconds));
            }
            PathDeviationError::ActionNotActionable {
                step_index,
                action_signature,
                blockers,
            } => {
                obj.insert("error_type".to_string(), json!("action_not_actionable"));
                obj.insert("step_index".to_string(), json!(step_index));
                obj.insert("action_signature".to_string(), json!(action_signature));
                obj.insert("blockers".to_string(), json!(blockers));
            }
        }
        McpToolResult::text(Value::Object(obj).to_string(), true)
    }
}

/// Android package names are dot-separated Java identifiers; reject anything
/// that could be read as an adb shell argument or an option.
/// `package/activity` lines of `cmd package query-activities --brief`.
/// True for a stop result (`requires_confirmation`, `secure_screen_active`)
/// that was returned without `is_error`.
fn is_stop_result(text: &str) -> bool {
    serde_json::from_str::<Value>(text)
        .ok()
        .and_then(|v| v.get("status").and_then(Value::as_str).map(str::to_string))
        .is_some_and(|s| s == "requires_confirmation" || s == "secure_screen_active")
}

fn parse_launchable_packages(out: &str) -> Vec<String> {
    let mut packages: Vec<String> = out
        .lines()
        .filter_map(|line| line.trim().split_once('/'))
        .map(|(package, _)| package.to_string())
        .filter(|package| is_valid_android_package(package))
        .collect();
    packages.sort();
    packages.dedup();
    packages
}

fn is_valid_android_package(package: &str) -> bool {
    package.len() <= 255
        && package.contains('.')
        && !package.starts_with('.')
        && !package.ends_with('.')
        && !package.contains("..")
        && package
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '_')
}

/// Parses "[x1,y1][x2,y2]" and returns the x coordinate for `fraction`.
fn slider_gesture_x(bounds: &str, fraction: f64) -> Option<(i32, i32)> {
    let numbers: Vec<i32> = bounds
        .split(|c: char| !c.is_ascii_digit() && c != '-')
        .filter(|part| !part.is_empty())
        .filter_map(|part| part.parse().ok())
        .collect();
    if numbers.len() < 4 {
        return None;
    }
    let (x1, x2) = (numbers[0], numbers[2]);
    if x2 <= x1 {
        return None;
    }
    let fraction = fraction.clamp(0.0, 1.0);
    let target = x1 + ((x2 - x1) as f64 * fraction).round() as i32;
    // The finger has to land on the slider itself: a press one pixel left of the
    // bounds goes to whatever lies underneath and the value never changes.
    Some(((target - 1).clamp(x1, x2 - 1), target))
}

#[cfg(test)]
mod slider_tests {
    use super::slider_gesture_x;

    #[test]
    fn launchable_packages_are_read_from_brief_output() {
        let out = "2 activities found:\n  Activity #0:\n    priority=0 preferredOrder=0\n    net.osmand/.MainActivity\n  Activity #1:\n    com.app.b/com.app.b.Main\n    com.app.b/.Other\n";
        assert_eq!(
            super::parse_launchable_packages(out),
            ["com.app.b", "net.osmand"]
        );
    }

    #[test]
    fn computes_the_target_x_from_bounds() {
        let bounds = "[42,149][1038,275]";
        assert_eq!(slider_gesture_x(bounds, 0.5), Some((539, 540)));
        assert_eq!(slider_gesture_x(bounds, 1.0), Some((1037, 1038)));
        assert_eq!(slider_gesture_x(bounds, 2.0), Some((1037, 1038)));
        assert_eq!(slider_gesture_x("[10,0][10,10]", 0.5), None);
        assert_eq!(slider_gesture_x("nonsense", 0.5), None);
    }

    #[test]
    fn presses_inside_the_slider_at_the_minimum() {
        // Was 41: outside the bounds, so fraction 0.0 reported success and did nothing.
        assert_eq!(slider_gesture_x("[42,149][1038,275]", 0.0), Some((42, 42)));
    }

    #[tokio::test]
    async fn screen_diff_baselines_are_isolated_per_device_serial() {
        use super::{DroidPathAdbRunner, DroidPathManager, DroidPathMcpServerCore};
        use crate::protocol::ShadowUINode;
        use crate::shadow_dom::ShadowTreeIndex;

        let graph =
            std::env::temp_dir().join(format!("droidpath_diff_iso_{}.json", uuid::Uuid::new_v4()));
        let adb = DroidPathAdbRunner::default();
        adb.set_disabled(true);
        let manager = DroidPathManager::new(0, graph, None, adb, None, None);
        let core = DroidPathMcpServerCore::new(manager);

        let node = ShadowUINode {
            index: 0,
            text: "Wi-Fi".into(),
            resource_id: String::new(),
            content_desc: String::new(),
            class_name: "TextView".into(),
            clickable: true,
            scrollable: false,
            bounds: "[0,200][1000,300]".into(),
            center_x: 500,
            center_y: 250,
            node_id: 1,
            parent_id: None,
            window_id: 1,
            child_index: 0,
            depth: 1,
            package_name: "com.android.settings".into(),
            editable: false,
            focused: false,
            checked: false,
            enabled: true,
            visible: true,
        };
        let index = ShadowTreeIndex::new(1, 0, "com.android.settings", 1, vec![node]);

        let (a1, a1_diff) = core
            .render_screen_for_client(Some("dev-A"), &index, true)
            .await;
        assert!(!a1_diff, "first read on dev-A must be full: {a1}");

        let (b1, b1_diff) = core
            .render_screen_for_client(Some("dev-B"), &index, true)
            .await;
        assert!(
            !b1_diff,
            "first read on dev-B must not diff against dev-A: {b1}"
        );

        let (a2, a2_diff) = core
            .render_screen_for_client(Some("dev-A"), &index, true)
            .await;
        assert!(a2_diff, "second read on dev-A should diff: {a2}");

        core.clear_screen_baseline(Some("dev-A")).await;
        let (_, a3_diff) = core
            .render_screen_for_client(Some("dev-A"), &index, true)
            .await;
        assert!(!a3_diff, "cleared dev-A baseline must return full screen");
        let (_, b2_diff) = core
            .render_screen_for_client(Some("dev-B"), &index, true)
            .await;
        assert!(b2_diff, "clearing dev-A must not disturb dev-B's baseline");
    }

    #[test]
    fn find_matching_compact_handles_desc_and_joined_pipe_labels() {
        use super::{DroidPathMcpServerCore, ShadowCompactNode};

        let mk = |text: &str, rid: &str, desc: &str| ShadowCompactNode {
            index: 0,
            text: text.into(),
            resource_id: rid.into(),
            content_desc: desc.into(),
            class_name: "View".into(),
            clickable: true,
            scrollable: false,
            bounds: "[0,0][100,100]".into(),
            center_x: 100,
            center_y: 200,
            checked: false,
            enabled: true,
        };
        let nodes = vec![
            mk("", "com.google.android.deskclock:id/fab", "Add alarm"),
            mk("9", "", "9 o'clock"),
            mk("21_archive_20250711.zip", "", ""),
        ];

        assert!(DroidPathMcpServerCore::find_matching_compact(
            &nodes,
            Some("Add alarm"),
            Some("com.google.android.deskclock:id/fab"),
            None
        )
        .is_some());
        assert_eq!(
            DroidPathMcpServerCore::find_matching_compact(
                &nodes,
                Some("9 | 9 o'clock"),
                None,
                None
            )
            .unwrap()
            .text,
            "9"
        );
        assert_eq!(
            DroidPathMcpServerCore::find_matching_compact(
                &nodes,
                Some("21_archive_20250711.zip | Jul 11, 1.37 kB, ZIP archive"),
                None,
                None
            )
            .unwrap()
            .text,
            "21_archive_20250711.zip"
        );
    }

    #[tokio::test]
    async fn shadow_dom_find_node_by_text_matches_desc_and_joined_pipe_label() {
        use super::ShadowUINode;
        use crate::protocol::{WireMessage, WireSnapshotPayload};

        let state = crate::shadow_dom::ShadowDomState::new(0.0, None);
        let nodes = vec![
            ShadowUINode {
                index: 0,
                text: String::new(),
                resource_id: "com.google.android.deskclock:id/fab".into(),
                content_desc: "Add alarm".into(),
                class_name: "ImageButton".into(),
                clickable: true,
                scrollable: false,
                bounds: "[800,1800][950,1950]".into(),
                center_x: 875,
                center_y: 1875,
                node_id: 1,
                parent_id: None,
                window_id: 1,
                child_index: 0,
                depth: 1,
                package_name: "com.google.android.deskclock".into(),
                editable: false,
                focused: false,
                checked: false,
                enabled: true,
                visible: true,
            },
            ShadowUINode {
                index: 1,
                text: "21_archive_20250711.zip".into(),
                resource_id: String::new(),
                content_desc: String::new(),
                class_name: "TextView".into(),
                clickable: true,
                scrollable: false,
                bounds: "[0,400][1000,500]".into(),
                center_x: 500,
                center_y: 450,
                node_id: 2,
                parent_id: None,
                window_id: 1,
                child_index: 1,
                depth: 1,
                package_name: "com.google.android.documentsui".into(),
                editable: false,
                focused: false,
                checked: false,
                enabled: true,
                visible: true,
            },
        ];
        state
            .handle_message(WireMessage::Snapshot(WireSnapshotPayload {
                seq: 1,
                timestamp_ms: 1000,
                reason: "initial".into(),
                active_package: "com.google.android.deskclock".into(),
                active_window_id: 1,
                node_count: nodes.len(),
                nodes,
                secure_screen_active: None,
            }))
            .await;

        let fab = state
            .find_node_by_text(
                "Add alarm",
                crate::ShadowTreeMatchMode::ContainsCaseInsensitive,
                true,
            )
            .await;
        assert!(fab.is_some());
        assert_eq!(
            fab.unwrap().resource_id,
            "com.google.android.deskclock:id/fab"
        );

        let zip = state
            .find_node_by_text(
                "21_archive_20250711.zip | Jul 11, 1.37 kB, ZIP archive",
                crate::ShadowTreeMatchMode::ContainsCaseInsensitive,
                true,
            )
            .await;
        assert!(zip.is_some());
        assert_eq!(zip.unwrap().text, "21_archive_20250711.zip");
    }
}
