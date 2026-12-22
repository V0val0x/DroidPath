#![allow(clippy::result_large_err)]

//! Self-hostable WebSocket relay for DroidPath.
//!
//! Devices connect outbound with `role=device`, consumers connect with
//! `role=client`, and the relay forwards raw NDJSON bytes between the paired
//! sockets. One consumer is paired with one device at a time. The device keeps
//! its relay connection open across consumer sessions so it works behind NAT;
//! the relay sends a `session_start` control frame whenever a consumer arrives
//! and `session_end` when it leaves, and the device opens a fresh local daemon
//! connection per session.

use std::collections::HashMap;
use std::net::SocketAddr;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use serde_json::json;
use tokio::io::AsyncWriteExt;
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::{mpsc, oneshot, RwLock};
use tokio_tungstenite::tungstenite::handshake::server::{Request, Response};
use tokio_tungstenite::tungstenite::protocol::frame::coding::CloseCode;
use tokio_tungstenite::tungstenite::protocol::CloseFrame;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{accept_hdr_async, WebSocketStream};

pub const CLOSE_UNAUTHORIZED: u16 = 4401;
pub const CLOSE_DEVICE_OFFLINE: u16 = 4404;
pub const CLOSE_DEVICE_BUSY: u16 = 4409;
pub const CLOSE_BAD_REQUEST: u16 = 4400;

#[derive(Debug, Clone)]
pub struct RelayConfig {
    /// Address to bind, for example `0.0.0.0:8787` or `127.0.0.1:0`.
    pub bind: String,
    /// Shared secret that Android daemons present as `role=device`.
    pub device_token: String,
    /// Shared secret that MCP consumers present as `role=client`.
    pub client_token: String,
}

impl RelayConfig {
    pub fn validate(&self) -> Result<(), String> {
        if let Some(public_key_hex) = self.device_token.strip_prefix("ed25519:") {
            let public_key = hex_decode(public_key_hex)
                .ok_or_else(|| "ed25519 public key must be hexadecimal".to_string())?;
            if public_key.len() != 32 {
                return Err("ed25519 public key must contain 32 bytes".to_string());
            }
        } else if self.device_token.len() < 16 {
            return Err("device token must be at least 16 characters".to_string());
        }
        if self.client_token.len() < 16 {
            return Err("client token must be at least 16 characters".to_string());
        }
        if self.device_token == self.client_token {
            return Err("device and client tokens must differ".to_string());
        }
        Ok(())
    }
}

struct DeviceSlot {
    generation: u64,
    to_device: mpsc::Sender<Message>,
    to_client: Option<mpsc::Sender<Message>>,
}

#[derive(Clone)]
struct RelayState {
    config: Arc<RelayConfig>,
    devices: Arc<RwLock<HashMap<String, DeviceSlot>>>,
    generation: Arc<AtomicU64>,
}

pub struct RelayHandle {
    pub addr: SocketAddr,
    shutdown: Option<oneshot::Sender<()>>,
    join: tokio::task::JoinHandle<()>,
}

impl RelayHandle {
    pub async fn stop(mut self) {
        if let Some(tx) = self.shutdown.take() {
            let _ = tx.send(());
        }
        let _ = tokio::time::timeout(Duration::from_secs(2), &mut self.join).await;
    }
}

pub async fn start(config: RelayConfig) -> Result<RelayHandle, String> {
    config.validate()?;
    let listener = TcpListener::bind(&config.bind)
        .await
        .map_err(|e| format!("failed to bind relay on {}: {e}", config.bind))?;
    let addr = listener
        .local_addr()
        .map_err(|e| format!("failed to read relay address: {e}"))?;
    let state = RelayState {
        config: Arc::new(config),
        devices: Arc::new(RwLock::new(HashMap::new())),
        generation: Arc::new(AtomicU64::new(1)),
    };
    let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();
    let join = tokio::spawn(async move {
        loop {
            tokio::select! {
                _ = &mut shutdown_rx => break,
                accepted = listener.accept() => {
                    let Ok((stream, peer)) = accepted else { break };
                    let state = state.clone();
                    tokio::spawn(async move {
                        if let Err(err) = handle_connection(stream, peer, state).await {
                            eprintln!("relay connection {peer} ended: {err}");
                        }
                    });
                }
            }
        }
    });
    Ok(RelayHandle {
        addr,
        shutdown: Some(shutdown_tx),
        join,
    })
}

async fn handle_connection(
    mut stream: TcpStream,
    _peer: SocketAddr,
    state: RelayState,
) -> Result<(), String> {
    // Answer plain HTTP health checks before attempting a WebSocket handshake.
    let mut peek = [0u8; 18];
    if let Ok(n) = stream.peek(&mut peek).await {
        if n >= 11 && peek[..n].starts_with(b"GET /healthz") {
            stream
                .write_all(b"HTTP/1.1 200 OK\r\ncontent-type: text/plain\r\ncontent-length: 2\r\nconnection: close\r\n\r\nok")
                .await
                .map_err(|e| e.to_string())?;
            return Ok(());
        }
    }

    let uri_slot = Arc::new(std::sync::Mutex::new(String::new()));
    let capture = Arc::clone(&uri_slot);
    let ws = accept_hdr_async(stream, move |req: &Request, resp: Response| {
        if let Ok(mut slot) = capture.lock() {
            *slot = req.uri().to_string();
        }
        Ok(resp)
    })
    .await
    .map_err(|e| format!("websocket handshake failed: {e}"))?;
    let uri = uri_slot.lock().map(|s| s.clone()).unwrap_or_default();

    let Some((path, query)) = uri.split_once('?') else {
        return reject(ws, CLOSE_BAD_REQUEST, "missing query string").await;
    };
    if path != "/relay" {
        return reject(ws, CLOSE_BAD_REQUEST, "unknown path").await;
    }
    let params = parse_query(query);
    let role = params.get("role").map(String::as_str).unwrap_or("");
    let device_id = params
        .get("device_id")
        .map(String::as_str)
        .unwrap_or("")
        .trim();
    let token = params.get("token").map(String::as_str).unwrap_or("");
    if device_id.is_empty() {
        return reject(ws, CLOSE_BAD_REQUEST, "missing device_id").await;
    }
    if let Err(reason) = check_token(role, token, device_id, &state.config) {
        return reject(ws, reason.code, reason.message).await;
    }

    match role {
        "device" => handle_device(ws, device_id.to_string(), state).await,
        "client" => handle_client(ws, device_id.to_string(), state).await,
        _ => unreachable!(),
    }
}

async fn handle_device(
    ws: WebSocketStream<TcpStream>,
    device_id: String,
    state: RelayState,
) -> Result<(), String> {
    let (tx, mut rx) = mpsc::channel::<Message>(64);
    let generation = state.generation.fetch_add(1, Ordering::Relaxed);
    {
        let mut devices = state.devices.write().await;
        if let Some(previous) = devices.insert(
            device_id.clone(),
            DeviceSlot {
                generation,
                to_device: tx.clone(),
                to_client: None,
            },
        ) {
            let _ = previous
                .to_device
                .send(Message::Close(Some(close_frame(
                    4000,
                    "device reconnected",
                ))))
                .await;
        }
    }

    let (mut sink, mut stream) = ws.split();
    let writer = tokio::spawn(async move {
        while let Some(message) = rx.recv().await {
            let closing = matches!(message, Message::Close(_));
            if sink.send(message).await.is_err() {
                break;
            }
            if closing {
                let _ = sink.close().await;
                break;
            }
        }
    });

    while let Some(frame) = stream.next().await {
        match frame {
            Ok(Message::Binary(data)) => {
                let target = {
                    state
                        .devices
                        .read()
                        .await
                        .get(&device_id)
                        .and_then(|slot| slot.to_client.clone())
                };
                if let Some(target) = target {
                    let _ = target.send(Message::Binary(data)).await;
                }
            }
            Ok(Message::Text(text)) => {
                // Text frames from a device are diagnostics; forward them to the
                // consumer only when a session is active.
                let target = {
                    state
                        .devices
                        .read()
                        .await
                        .get(&device_id)
                        .and_then(|slot| slot.to_client.clone())
                };
                if let Some(target) = target {
                    let _ = target.send(Message::Text(text)).await;
                }
            }
            Ok(Message::Ping(payload)) => {
                let _ = tx.send(Message::Pong(payload)).await;
            }
            Ok(Message::Close(_)) | Err(_) => break,
            _ => {}
        }
    }
    writer.abort();
    let mut devices = state.devices.write().await;
    if devices.get(&device_id).map(|slot| slot.generation) == Some(generation) {
        devices.remove(&device_id);
    }
    Ok(())
}

async fn handle_client(
    ws: WebSocketStream<TcpStream>,
    device_id: String,
    state: RelayState,
) -> Result<(), String> {
    let (to_client_tx, mut to_client_rx) = mpsc::channel::<Message>(64);
    let to_device = {
        let mut devices = state.devices.write().await;
        let Some(slot) = devices.get_mut(&device_id) else {
            drop(devices);
            return reject(ws, CLOSE_DEVICE_OFFLINE, "device is not connected").await;
        };
        if slot.to_client.is_some() {
            drop(devices);
            return reject(ws, CLOSE_DEVICE_BUSY, "device already has an active client").await;
        }
        slot.to_client = Some(to_client_tx.clone());
        slot.to_device.clone()
    };

    if to_device
        .send(control_message("session_start"))
        .await
        .is_err()
    {
        return reject(ws, CLOSE_DEVICE_OFFLINE, "device channel closed").await;
    }

    let (mut sink, mut stream) = ws.split();
    let writer = tokio::spawn(async move {
        while let Some(message) = to_client_rx.recv().await {
            let closing = matches!(message, Message::Close(_));
            if sink.send(message).await.is_err() {
                break;
            }
            if closing {
                let _ = sink.close().await;
                break;
            }
        }
    });

    while let Some(frame) = stream.next().await {
        match frame {
            Ok(Message::Binary(data)) => {
                if to_device.send(Message::Binary(data)).await.is_err() {
                    break;
                }
            }
            Ok(Message::Text(text)) => {
                if to_device.send(Message::Text(text)).await.is_err() {
                    break;
                }
            }
            Ok(Message::Ping(payload)) => {
                let _ = to_client_tx.send(Message::Pong(payload)).await;
            }
            Ok(Message::Close(_)) | Err(_) => break,
            _ => {}
        }
    }
    writer.abort();

    let mut devices = state.devices.write().await;
    if let Some(slot) = devices.get_mut(&device_id) {
        let same = slot
            .to_client
            .as_ref()
            .map(|tx| tx.same_channel(&to_client_tx))
            .unwrap_or(false);
        if same {
            slot.to_client = None;
            let _ = slot.to_device.send(control_message("session_end")).await;
        }
    }
    Ok(())
}

async fn reject(
    mut ws: WebSocketStream<TcpStream>,
    code: u16,
    reason: &'static str,
) -> Result<(), String> {
    let _ = ws
        .send(Message::Close(Some(close_frame(code, reason))))
        .await;
    let _ = ws.close(None).await;
    Err(format!("{code}: {reason}"))
}

fn close_frame(code: u16, reason: &str) -> CloseFrame {
    CloseFrame {
        code: CloseCode::Library(code),
        reason: reason.to_string().into(),
    }
}

fn control_message(action: &str) -> Message {
    Message::Text(
        json!({ "type": "relay_control", "action": action })
            .to_string()
            .into(),
    )
}

/// Compares two byte strings without stopping at the first differing byte.
/// The length difference is folded into the result instead of returning early;
/// only the length of the longer input influences the running time.
fn constant_time_eq(left: &[u8], right: &[u8]) -> bool {
    let mut diff = (left.len() ^ right.len()) as u64;
    let longest = left.len().max(right.len());
    for index in 0..longest {
        let a = left.get(index).copied().unwrap_or(0);
        let b = right.get(index).copied().unwrap_or(0);
        diff |= u64::from(a ^ b);
    }
    diff == 0
}

/// Why a connection was refused. `message` names the token kind only, never
/// the expected value.
#[derive(Debug, PartialEq, Eq)]
struct Rejection {
    code: u16,
    message: &'static str,
}

fn check_token(
    role: &str,
    presented: &str,
    device_id: &str,
    config: &RelayConfig,
) -> Result<(), Rejection> {
    match role {
        "device" => {
            if authorize_device_token(presented, device_id, &config.device_token) {
                Ok(())
            } else {
                Err(Rejection {
                    code: CLOSE_UNAUTHORIZED,
                    message: "invalid device token: check DROIDPATH_RELAY_DEVICE_TOKEN (--relay-token on the device)",
                })
            }
        }
        "client" => {
            if !config.client_token.is_empty()
                && constant_time_eq(presented.as_bytes(), config.client_token.as_bytes())
            {
                Ok(())
            } else {
                Err(Rejection {
                    code: CLOSE_UNAUTHORIZED,
                    message: "invalid client token: check DROIDPATH_RELAY_CLIENT_TOKEN (--relay-token on the client)",
                })
            }
        }
        _ => Err(Rejection {
            code: CLOSE_BAD_REQUEST,
            message: "role must be device or client",
        }),
    }
}

fn authorize_device_token(presented: &str, device_id: &str, expected: &str) -> bool {
    if let Some(public_key_hex) = expected.strip_prefix("ed25519:") {
        return verify_ed25519_device_token(presented, device_id, public_key_hex);
    }
    constant_time_eq(presented.as_bytes(), expected.as_bytes())
}

fn verify_ed25519_device_token(presented: &str, device_id: &str, public_key_hex: &str) -> bool {
    let Some(signature_hex) = presented.strip_prefix("ed25519:") else {
        return false;
    };
    let Some(public_key) = hex_decode(public_key_hex) else {
        return false;
    };
    let Some(signature) = hex_decode(signature_hex) else {
        return false;
    };
    if public_key.len() != 32 || signature.len() != 64 {
        return false;
    }
    ring::signature::UnparsedPublicKey::new(&ring::signature::ED25519, public_key)
        .verify(device_id.as_bytes(), &signature)
        .is_ok()
}

fn hex_decode(value: &str) -> Option<Vec<u8>> {
    if !value.len().is_multiple_of(2) {
        return None;
    }
    let mut bytes = Vec::with_capacity(value.len() / 2);
    let raw = value.as_bytes();
    let mut index = 0;
    while index < raw.len() {
        let hi = hex_value(raw[index])?;
        let lo = hex_value(raw[index + 1])?;
        bytes.push((hi << 4) | lo);
        index += 2;
    }
    Some(bytes)
}

#[cfg(test)]
fn hex_encode(value: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(value.len() * 2);
    for byte in value {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0F) as usize] as char);
    }
    out
}

fn parse_query(query: &str) -> HashMap<String, String> {
    let mut params = HashMap::new();
    for pair in query.split('&') {
        if pair.is_empty() {
            continue;
        }
        let (key, value) = pair.split_once('=').unwrap_or((pair, ""));
        params.insert(percent_decode(key), percent_decode(value));
    }
    params
}

fn percent_decode(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        match bytes[i] {
            b'+' => {
                out.push(b' ');
                i += 1;
            }
            b'%' if i + 2 < bytes.len() => {
                let hi = hex_value(bytes[i + 1]);
                let lo = hex_value(bytes[i + 2]);
                if let (Some(hi), Some(lo)) = (hi, lo) {
                    out.push((hi << 4) | lo);
                    i += 3;
                } else {
                    out.push(bytes[i]);
                    i += 1;
                }
            }
            byte => {
                out.push(byte);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn hex_value(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        b'A'..=b'F' => Some(byte - b'A' + 10),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn query_decoding_handles_escapes() {
        let params = parse_query("role=client&device_id=pixel%208&token=a%2Bb");
        assert_eq!(params.get("role").map(String::as_str), Some("client"));
        assert_eq!(params.get("device_id").map(String::as_str), Some("pixel 8"));
        assert_eq!(params.get("token").map(String::as_str), Some("a+b"));
    }

    #[test]
    fn constant_time_compare() {
        assert!(constant_time_eq(b"secret", b"secret"));
        assert!(!constant_time_eq(b"secret", b"secreT"));
        assert!(!constant_time_eq(b"secret", b"secret "));
    }

    #[test]
    fn constant_time_compare_handles_length_differences() {
        assert!(constant_time_eq(b"", b""));
        assert!(!constant_time_eq(b"", b"a"));
        assert!(!constant_time_eq(b"abc", b"abcd"));
        assert!(!constant_time_eq(b"abcd", b"abc"));
        assert!(!constant_time_eq(b"abc\0", b"abc"));
    }

    fn test_config() -> RelayConfig {
        RelayConfig {
            bind: "127.0.0.1:0".into(),
            device_token: "device-token-0123456789".into(),
            client_token: "client-token-9876543210".into(),
        }
    }

    #[test]
    fn wrong_device_token_names_device_kind_not_expected_value() {
        let config = test_config();
        assert!(check_token("device", "device-token-0123456789", "pixel", &config).is_ok());
        let err = check_token("device", "wrong-device-token", "pixel", &config).unwrap_err();
        assert_eq!(err.code, CLOSE_UNAUTHORIZED);
        assert!(err.message.contains("device token"));
        assert!(!err.message.contains(&config.device_token));
        assert!(!err.message.contains(&config.client_token));
        // The client token must not open a device connection.
        assert!(check_token("device", &config.client_token, "pixel", &config).is_err());
    }

    #[test]
    fn wrong_client_token_names_client_kind_not_expected_value() {
        let config = test_config();
        assert!(check_token("client", "client-token-9876543210", "pixel", &config).is_ok());
        let err = check_token("client", "wrong-client-token", "pixel", &config).unwrap_err();
        assert_eq!(err.code, CLOSE_UNAUTHORIZED);
        assert!(err.message.contains("client token"));
        assert!(!err.message.contains(&config.client_token));
        assert!(!err.message.contains(&config.device_token));
        assert!(check_token("client", &config.device_token, "pixel", &config).is_err());
    }

    #[test]
    fn empty_configured_client_token_never_matches() {
        let mut config = test_config();
        config.client_token = String::new();
        assert!(check_token("client", "", "pixel", &config).is_err());
    }

    #[test]
    fn unknown_role_is_a_bad_request() {
        let err = check_token("admin", "x", "pixel", &test_config()).unwrap_err();
        assert_eq!(err.code, CLOSE_BAD_REQUEST);
    }

    #[test]
    fn ed25519_signed_device_tokens_verify_for_one_device_id() {
        use ring::signature::KeyPair;

        let rng = ring::rand::SystemRandom::new();
        let pkcs8 = ring::signature::Ed25519KeyPair::generate_pkcs8(&rng).unwrap();
        let key_pair = ring::signature::Ed25519KeyPair::from_pkcs8(pkcs8.as_ref()).unwrap();
        let public_key = hex_encode(key_pair.public_key().as_ref());
        let device_id = "pixel-8";
        let signature = hex_encode(key_pair.sign(device_id.as_bytes()).as_ref());
        let expected = format!("ed25519:{public_key}");
        let presented = format!("ed25519:{signature}");

        assert!(authorize_device_token(&presented, device_id, &expected));
        assert!(!authorize_device_token(
            &presented,
            "other-device",
            &expected
        ));
        assert!(!authorize_device_token("ed25519:00", device_id, &expected));
        assert!(!authorize_device_token(device_id, device_id, &expected));
    }

    #[test]
    fn config_requires_distinct_long_tokens() {
        let mut config = RelayConfig {
            bind: "127.0.0.1:0".into(),
            device_token: "0123456789abcdef".into(),
            client_token: "fedcba9876543210".into(),
        };
        assert!(config.validate().is_ok());
        config.client_token = config.device_token.clone();
        assert!(config.validate().is_err());
        config.client_token = "short".into();
        assert!(config.validate().is_err());
    }
}
