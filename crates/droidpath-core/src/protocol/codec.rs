use serde::Deserialize;
use thiserror::Error;

use super::wire::{
    DaemonCommand, WireDiffPayload, WireErrorPayload, WireFindNodeResultPayload,
    WireHeartbeatPayload, WireHelloPayload, WireInputResultPayload, WireMessage, WirePongPayload,
    WireSecureScreenPayload, WireSnapshotPayload, WireVisionFramePayload,
};

#[derive(Debug, Error)]
pub enum WireCodecError {
    #[error("Empty wire frame")]
    EmptyFrame,
    #[error("Unknown message type '{0}'")]
    UnknownMessageType(String),
    #[error("Invalid debounce ms: {0} (expected 0..=5000)")]
    InvalidDebounceMs(i32),
    #[error("Invalid input parameter: {0}")]
    InvalidInputParameter(String),
    #[error("JSON decode error: {0}")]
    Json(#[from] serde_json::Error),
}

pub trait WireCodec: Send + Sync {
    fn format_name(&self) -> &'static str;
    fn decode_frame(&self, frame_data: &[u8]) -> Result<WireMessage, WireCodecError>;
    fn encode_command(&self, command: DaemonCommand) -> Result<Vec<u8>, WireCodecError>;
}

#[derive(Debug, Default, Clone, Copy)]
pub struct NdjsonWireCodec;

/// Matches `CommandParser.MAX_TEXT_LENGTH` in the Android daemon.
const MAX_TYPE_TEXT_CHARS: usize = 1_000;
/// Matches `NodeFinder.MAX_QUERY_LENGTH` in the Android daemon.
const MAX_FIND_NODE_QUERY_CHARS: usize = 256;

#[derive(Deserialize)]
struct TypeHeader<'a> {
    #[serde(rename = "type")]
    msg_type: &'a str,
}

impl NdjsonWireCodec {
    const CMD_SNAPSHOT: &'static [u8] = b"{\"cmd\":\"snapshot\"}\n";
    const CMD_PING: &'static [u8] = b"{\"cmd\":\"ping\"}\n";
    const CMD_SHUTDOWN: &'static [u8] = b"{\"cmd\":\"shutdown\"}\n";

    const PREFIX_DIFF: &'static [u8] = br#"{"type":"diff""#;
    const PREFIX_SNAPSHOT: &'static [u8] = br#"{"type":"snapshot""#;
    const PREFIX_HEARTBEAT: &'static [u8] = br#"{"type":"heartbeat""#;
    const PREFIX_PONG: &'static [u8] = br#"{"type":"pong""#;
    const PREFIX_HELLO: &'static [u8] = br#"{"type":"hello""#;
    const PREFIX_ERROR: &'static [u8] = br#"{"type":"error""#;
    const PREFIX_SECURE_SCREEN: &'static [u8] = br#"{"type":"secure_screen""#;
    const PREFIX_INPUT_RESULT: &'static [u8] = br#"{"type":"input_result""#;
    const PREFIX_VISION_FRAME: &'static [u8] = br#"{"type":"vision_frame""#;
    const PREFIX_FIND_NODE_RESULT: &'static [u8] = br#"{"type":"find_node_result""#;

    pub fn new() -> Self {
        Self
    }

    fn matches_prefix(data: &[u8], prefix: &[u8]) -> bool {
        if data.len() < prefix.len() || &data[..prefix.len()] != prefix {
            return false;
        }
        if data.len() > prefix.len() {
            let next = data[prefix.len()];
            return matches!(next, b',' | b'}' | b' ' | b'\t');
        }
        true
    }

    fn fast_detect_message_type(data: &[u8]) -> Option<&'static str> {
        if data.len() < 15 {
            return None;
        }
        if Self::matches_prefix(data, Self::PREFIX_DIFF) {
            return Some("diff");
        }
        if Self::matches_prefix(data, Self::PREFIX_SNAPSHOT) {
            return Some("snapshot");
        }
        if Self::matches_prefix(data, Self::PREFIX_HEARTBEAT) {
            return Some("heartbeat");
        }
        if Self::matches_prefix(data, Self::PREFIX_PONG) {
            return Some("pong");
        }
        if Self::matches_prefix(data, Self::PREFIX_HELLO) {
            return Some("hello");
        }
        if Self::matches_prefix(data, Self::PREFIX_ERROR) {
            return Some("error");
        }
        if Self::matches_prefix(data, Self::PREFIX_SECURE_SCREEN) {
            return Some("secure_screen");
        }
        if Self::matches_prefix(data, Self::PREFIX_INPUT_RESULT) {
            return Some("input_result");
        }
        if Self::matches_prefix(data, Self::PREFIX_VISION_FRAME) {
            return Some("vision_frame");
        }
        if Self::matches_prefix(data, Self::PREFIX_FIND_NODE_RESULT) {
            return Some("find_node_result");
        }
        None
    }

    fn decode_payload(msg_type: &str, data: &[u8]) -> Result<WireMessage, WireCodecError> {
        match msg_type {
            "diff" => Ok(WireMessage::Diff(
                serde_json::from_slice::<WireDiffPayload>(data)?,
            )),
            "snapshot" => Ok(WireMessage::Snapshot(serde_json::from_slice::<
                WireSnapshotPayload,
            >(data)?)),
            "heartbeat" => Ok(WireMessage::Heartbeat(serde_json::from_slice::<
                WireHeartbeatPayload,
            >(data)?)),
            "pong" => Ok(WireMessage::Pong(
                serde_json::from_slice::<WirePongPayload>(data)?,
            )),
            "hello" => Ok(WireMessage::Hello(serde_json::from_slice::<
                WireHelloPayload,
            >(data)?)),
            "error" => Ok(WireMessage::Error(serde_json::from_slice::<
                WireErrorPayload,
            >(data)?)),
            "secure_screen" => Ok(WireMessage::SecureScreen(serde_json::from_slice::<
                WireSecureScreenPayload,
            >(data)?)),
            "input_result" => Ok(WireMessage::InputResult(serde_json::from_slice::<
                WireInputResultPayload,
            >(data)?)),
            "vision_frame" => Ok(WireMessage::VisionFrame(serde_json::from_slice::<
                WireVisionFramePayload,
            >(data)?)),
            "find_node_result" => Ok(WireMessage::FindNodeResult(serde_json::from_slice::<
                WireFindNodeResultPayload,
            >(data)?)),
            other => Err(WireCodecError::UnknownMessageType(other.to_string())),
        }
    }
}

impl WireCodec for NdjsonWireCodec {
    fn format_name(&self) -> &'static str {
        "ndjson/1"
    }

    fn decode_frame(&self, frame_data: &[u8]) -> Result<WireMessage, WireCodecError> {
        if frame_data.is_empty() {
            return Err(WireCodecError::EmptyFrame);
        }
        if let Some(fast_type) = Self::fast_detect_message_type(frame_data) {
            return Self::decode_payload(fast_type, frame_data);
        }
        let header: TypeHeader<'_> = serde_json::from_slice(frame_data)?;
        Self::decode_payload(header.msg_type, frame_data)
    }

    fn encode_command(&self, command: DaemonCommand) -> Result<Vec<u8>, WireCodecError> {
        match command {
            DaemonCommand::Snapshot => Ok(Self::CMD_SNAPSHOT.to_vec()),
            DaemonCommand::Ping => Ok(Self::CMD_PING.to_vec()),
            DaemonCommand::Shutdown => Ok(Self::CMD_SHUTDOWN.to_vec()),
            DaemonCommand::SetDebounce { ms } => {
                if !(0..=5000).contains(&ms) {
                    return Err(WireCodecError::InvalidDebounceMs(ms));
                }
                Ok(format!("{{\"cmd\":\"set_debounce\",\"ms\":{ms}}}\n").into_bytes())
            }
            DaemonCommand::Tap { id, x, y } => {
                if !(0..=16_384).contains(&x) || !(0..=16_384).contains(&y) {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "tap coords ({x},{y}) out of range 0..=16384"
                    )));
                }
                Ok(format!("{{\"cmd\":\"tap\",\"id\":{id},\"x\":{x},\"y\":{y}}}\n").into_bytes())
            }
            DaemonCommand::Swipe {
                id,
                x1,
                y1,
                x2,
                y2,
                duration_ms,
                hold_ms,
            } => {
                if [x1, y1, x2, y2].iter().any(|c| !(0..=16_384).contains(c)) {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "swipe coords ({x1},{y1})->({x2},{y2}) out of range 0..=16384"
                    )));
                }
                if !(10..=10_000).contains(&duration_ms) {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "swipe duration_ms {duration_ms} out of range 10..=10000"
                    )));
                }
                if !(0..=1_000).contains(&hold_ms) {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "swipe hold_ms {hold_ms} out of range 0..=1000"
                    )));
                }
                Ok(format!(
                    "{{\"cmd\":\"swipe\",\"id\":{id},\"x1\":{x1},\"y1\":{y1},\"x2\":{x2},\"y2\":{y2},\"duration_ms\":{duration_ms},\"hold_ms\":{hold_ms}}}\n"
                )
                .into_bytes())
            }
            DaemonCommand::SwipeCurved {
                id,
                x1,
                y1,
                x2,
                y2,
                duration_ms,
                hold_ms,
                curve_px,
            } => {
                if !(-200..=200).contains(&curve_px) {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "swipe curve_px {curve_px} out of range -200..=200"
                    )));
                }
                let mut line = self.encode_command(DaemonCommand::Swipe {
                    id,
                    x1,
                    y1,
                    x2,
                    y2,
                    duration_ms,
                    hold_ms,
                })?;
                line.truncate(line.len() - 2); // drop "}\n"
                line.extend_from_slice(format!(",\"curve_px\":{curve_px}}}\n").as_bytes());
                Ok(line)
            }
            DaemonCommand::Keyevent { id, keycode } => {
                if !(1..=1024).contains(&keycode) {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "keycode {keycode} out of range 1..=1024"
                    )));
                }
                Ok(
                    format!("{{\"cmd\":\"keyevent\",\"id\":{id},\"keycode\":{keycode}}}\n")
                        .into_bytes(),
                )
            }
            DaemonCommand::TypeText {
                id,
                text,
                press_enter,
                append,
            } => {
                if text.is_empty() && append {
                    return Err(WireCodecError::InvalidInputParameter(
                        "type_text has no text to append".to_string(),
                    ));
                }
                if text.chars().count() > MAX_TYPE_TEXT_CHARS {
                    return Err(WireCodecError::InvalidInputParameter(format!(
                        "type_text text longer than {MAX_TYPE_TEXT_CHARS} chars"
                    )));
                }
                let quoted = serde_json::to_string(&text)
                    .map_err(|e| WireCodecError::InvalidInputParameter(e.to_string()))?;
                let append = if append { ",\"append\":true" } else { "" };
                Ok(format!(
                    "{{\"cmd\":\"type_text\",\"id\":{id},\"text\":{quoted},\"press_enter\":{press_enter}{append}}}\n"
                )
                .into_bytes())
            }
            DaemonCommand::CaptureVision {
                id,
                max_width,
                quality,
            } => {
                let w = max_width.clamp(160, 1080);
                let q = quality.clamp(10, 85);
                Ok(format!(
                    "{{\"cmd\":\"capture_vision\",\"id\":{id},\"max_width\":{w},\"quality\":{q}}}\n"
                )
                .into_bytes())
            }
            DaemonCommand::FindNode {
                id,
                text,
                view_id,
                max_results,
            } => {
                let norm_text = text.as_deref().map(str::trim).filter(|s| !s.is_empty());
                let norm_view_id = view_id.as_deref().map(str::trim).filter(|s| !s.is_empty());
                if norm_text.is_none() && norm_view_id.is_none() {
                    return Err(WireCodecError::InvalidInputParameter(
                        "find_node requires non-empty text or view_id".to_string(),
                    ));
                }
                if let Some(t) = norm_text {
                    if t.chars().count() > MAX_FIND_NODE_QUERY_CHARS {
                        return Err(WireCodecError::InvalidInputParameter(format!(
                            "find_node text longer than {MAX_FIND_NODE_QUERY_CHARS} chars"
                        )));
                    }
                }
                if let Some(v) = norm_view_id {
                    if v.chars().count() > MAX_FIND_NODE_QUERY_CHARS {
                        return Err(WireCodecError::InvalidInputParameter(format!(
                            "find_node view_id longer than {MAX_FIND_NODE_QUERY_CHARS} chars"
                        )));
                    }
                }
                let mut out = format!("{{\"cmd\":\"find_node\",\"id\":{id}");
                if let Some(t) = norm_text {
                    let quoted = serde_json::to_string(t)
                        .map_err(|e| WireCodecError::InvalidInputParameter(e.to_string()))?;
                    out.push_str(",\"text\":");
                    out.push_str(&quoted);
                }
                if let Some(v) = norm_view_id {
                    let quoted = serde_json::to_string(v)
                        .map_err(|e| WireCodecError::InvalidInputParameter(e.to_string()))?;
                    out.push_str(",\"view_id\":");
                    out.push_str(&quoted);
                }
                if let Some(limit) = max_results {
                    let clamped = limit.clamp(1, 100);
                    out.push_str(&format!(",\"max_results\":{clamped}"));
                }
                out.push_str("}\n");
                Ok(out.into_bytes())
            }
        }
    }
}
