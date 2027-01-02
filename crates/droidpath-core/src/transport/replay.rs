//! Deterministic record-and-replay NDJSON transport server for emulator-free CI.
//!
//! [`ReplayServer`] binds a loopback TCP listener speaking the exact DroidPath
//! daemon NDJSON protocol (`hello`, `snapshot`, `pong`, `input_result`, `error`),
//! allowing `DaemonTcpClient` and agent loops to replay scripted multi-step
//! [`ReplayTape`] sessions (including `FLAG_SECURE` and disconnect faults) with
//! zero phone or emulator dependency.

use std::net::SocketAddr;
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpListener;
use tokio::sync::oneshot;
use tokio::task::JoinHandle;

/// Faults that can be injected at any step of a [`ReplayTape`].
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum ReplayFault {
    #[default]
    None,
    FlagSecure,
    DisconnectAfter(usize),
    DelayMs(u64),
    ErrorFrame(String),
}

/// One scripted NDJSON frame inside a [`ReplayTape`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReplayStep {
    pub frame: Value,
    #[serde(default)]
    pub delay_ms: u64,
    #[serde(default)]
    pub fault: ReplayFault,
}

/// Serializable sequence of daemon frames for deterministic CI replay.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReplayTape {
    #[serde(default = "default_protocol_version")]
    pub protocol_version: u32,
    #[serde(default = "default_device_model")]
    pub device_model: String,
    pub steps: Vec<ReplayStep>,
}

fn default_protocol_version() -> u32 {
    1
}

fn default_device_model() -> String {
    "DroidPath-Replay".to_string()
}

impl ReplayTape {
    pub fn from_frames(frames: Vec<Value>) -> Self {
        Self {
            protocol_version: default_protocol_version(),
            device_model: default_device_model(),
            steps: frames
                .into_iter()
                .map(|frame| ReplayStep {
                    frame,
                    delay_ms: 0,
                    fault: ReplayFault::None,
                })
                .collect(),
        }
    }

    pub fn to_jsonl(&self) -> Result<String, String> {
        let mut lines = Vec::with_capacity(self.steps.len());
        for step in &self.steps {
            let line = serde_json::to_string(step)
                .map_err(|e| format!("failed to serialize replay step: {e}"))?;
            lines.push(line);
        }
        Ok(lines.join("\n"))
    }

    pub fn from_jsonl(content: &str) -> Result<Self, String> {
        let mut steps = Vec::new();
        for (idx, line) in content.lines().enumerate() {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let step: ReplayStep = serde_json::from_str(trimmed)
                .map_err(|e| format!("failed to parse replay step at line {}: {e}", idx + 1))?;
            steps.push(step);
        }
        Ok(Self {
            protocol_version: default_protocol_version(),
            device_model: default_device_model(),
            steps,
        })
    }

    pub fn to_file(&self, path: &Path) -> Result<(), String> {
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                std::fs::create_dir_all(parent)
                    .map_err(|e| format!("failed to create replay dir: {e}"))?;
            }
        }
        let body = self.to_jsonl()?;
        std::fs::write(path, body).map_err(|e| format!("failed to write replay tape: {e}"))
    }

    pub fn from_file(path: &Path) -> Result<Self, String> {
        let content = std::fs::read_to_string(path)
            .map_err(|e| format!("failed to read replay tape: {e}"))?;
        Self::from_jsonl(&content)
    }
}

/// Loopback TCP server speaking the DroidPath daemon NDJSON protocol from a [`ReplayTape`].
pub struct ReplayServer {
    addr: SocketAddr,
    recorded_actions: Arc<Mutex<Vec<Value>>>,
    shutdown_tx: Option<oneshot::Sender<()>>,
    task: Option<JoinHandle<()>>,
}

impl ReplayServer {
    pub async fn start(tape: ReplayTape, step_on_action: bool) -> std::io::Result<Self> {
        let listener = TcpListener::bind("127.0.0.1:0").await?;
        let addr = listener.local_addr()?;
        let recorded_actions = Arc::new(Mutex::new(Vec::new()));
        let recorded_clone = Arc::clone(&recorded_actions);
        let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();

        let task = tokio::spawn(async move {
            loop {
                tokio::select! {
                    _ = &mut shutdown_rx => break,
                    accept_res = listener.accept() => {
                        let Ok((stream, _)) = accept_res else {
                            break;
                        };
                        let tape = tape.clone();
                        let recorded = Arc::clone(&recorded_clone);
                        tokio::spawn(async move {
                            let _ = handle_client(stream, tape, recorded, step_on_action).await;
                        });
                    }
                }
            }
        });

        Ok(Self {
            addr,
            recorded_actions,
            shutdown_tx: Some(shutdown_tx),
            task: Some(task),
        })
    }

    pub fn addr(&self) -> SocketAddr {
        self.addr
    }

    pub fn port(&self) -> u16 {
        self.addr.port()
    }

    pub fn recorded_actions(&self) -> Vec<Value> {
        self.recorded_actions
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .clone()
    }

    pub async fn shutdown(mut self) {
        if let Some(tx) = self.shutdown_tx.take() {
            let _ = tx.send(());
        }
        if let Some(task) = self.task.take() {
            let _ = task.await;
        }
    }
}

async fn write_json_line(
    writer: &mut tokio::net::tcp::OwnedWriteHalf,
    value: &Value,
) -> std::io::Result<()> {
    let mut line = serde_json::to_string(value)
        .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
    line.push('\n');
    writer.write_all(line.as_bytes()).await?;
    writer.flush().await
}

async fn emit_step(
    writer: &mut tokio::net::tcp::OwnedWriteHalf,
    step: &ReplayStep,
    emitted_count: usize,
    bump_seq: bool,
) -> std::io::Result<bool> {
    if step.delay_ms > 0 {
        tokio::time::sleep(Duration::from_millis(step.delay_ms)).await;
    }
    let prepare_frame = |base: &Value| -> Value {
        let mut v = base.clone();
        if bump_seq {
            if let Some(obj) = v.as_object_mut() {
                if let Some(cur_seq) = obj.get("seq").and_then(Value::as_u64) {
                    let next_seq = cur_seq.max(emitted_count as u64 + 1);
                    obj.insert("seq".to_string(), Value::from(next_seq));
                }
            }
        }
        v
    };
    match &step.fault {
        ReplayFault::None => {
            write_json_line(writer, &prepare_frame(&step.frame)).await?;
            Ok(true)
        }
        ReplayFault::DelayMs(extra) => {
            tokio::time::sleep(Duration::from_millis(*extra)).await;
            write_json_line(writer, &prepare_frame(&step.frame)).await?;
            Ok(true)
        }
        ReplayFault::FlagSecure => {
            let mut value = prepare_frame(&step.frame);
            if let Some(obj) = value.as_object_mut() {
                obj.insert("secure_screen".to_string(), Value::Bool(true));
                obj.insert("is_secure_screen_active".to_string(), Value::Bool(true));
                obj.insert("nodes".to_string(), Value::Array(Vec::new()));
                if obj.contains_key("node_count") {
                    obj.insert("node_count".to_string(), Value::from(0));
                }
            }
            write_json_line(writer, &value).await?;
            Ok(true)
        }
        ReplayFault::ErrorFrame(msg) => {
            let err = json!({
                "type": "error",
                "code": "REPLAY_FAULT",
                "message": msg,
                "ts_ms": 1_700_000_000_000i64 + emitted_count as i64,
            });
            write_json_line(writer, &err).await?;
            Ok(true)
        }
        ReplayFault::DisconnectAfter(limit) => {
            if emitted_count >= *limit {
                return Ok(false);
            }
            write_json_line(writer, &prepare_frame(&step.frame)).await?;
            Ok(true)
        }
    }
}

async fn handle_client(
    stream: tokio::net::TcpStream,
    tape: ReplayTape,
    recorded: Arc<Mutex<Vec<Value>>>,
    step_on_action: bool,
) -> std::io::Result<()> {
    let (read_half, mut write_half) = stream.into_split();
    let hello = json!({
        "type": "hello",
        "protocol_version": tape.protocol_version,
        "format": "ndjson/1",
        "sdk_int": 35,
        "device_model": tape.device_model,
        "pid": 1,
        "capabilities": ["input", "append_text", "curved_swipe"],
        "daemon_version": "replay",
    });
    write_json_line(&mut write_half, &hello).await?;

    let mut cursor = 0usize;
    let mut emitted = 0usize;
    if !tape.steps.is_empty() {
        let keep_open = emit_step(&mut write_half, &tape.steps[cursor], emitted, false).await?;
        if !keep_open {
            return Ok(());
        }
        emitted += 1;
    }

    let mut lines = BufReader::new(read_half).lines();
    while let Some(line) = lines.next_line().await? {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let Ok(cmd) = serde_json::from_str::<Value>(trimmed) else {
            continue;
        };
        let cmd_type = cmd
            .get("type")
            .or_else(|| cmd.get("cmd"))
            .and_then(Value::as_str);
        let id = cmd.get("id").cloned().unwrap_or(Value::Null);

        match cmd_type {
            Some("ping") => {
                write_json_line(
                    &mut write_half,
                    &json!({
                        "type": "pong",
                        "id": id,
                        "ts_ms": 1_700_000_000_000i64 + emitted as i64,
                        "seq": emitted as u64,
                    }),
                )
                .await?;
            }
            Some("snapshot") => {
                if !tape.steps.is_empty() {
                    let keep_open =
                        emit_step(&mut write_half, &tape.steps[cursor], emitted, true).await?;
                    if !keep_open {
                        return Ok(());
                    }
                    emitted += 1;
                }
            }
            Some(action @ ("tap" | "swipe" | "keyevent" | "type_text" | "clear_text")) => {
                recorded
                    .lock()
                    .unwrap_or_else(|e| e.into_inner())
                    .push(cmd.clone());
                let numeric_id = id.as_u64().unwrap_or(0);
                write_json_line(
                    &mut write_half,
                    &json!({
                        "type": "input_result",
                        "id": numeric_id,
                        "cmd": action,
                        "ok": true,
                        "action": action,
                        "elapsed_ms": 1,
                        "ts_ms": 1_700_000_000_000i64 + emitted as i64,
                    }),
                )
                .await?;
                if step_on_action && !tape.steps.is_empty() {
                    cursor = (cursor + 1).min(tape.steps.len().saturating_sub(1));
                    let keep_open =
                        emit_step(&mut write_half, &tape.steps[cursor], emitted, true).await?;
                    if !keep_open {
                        return Ok(());
                    }
                    emitted += 1;
                }
            }
            _ => {}
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};

    fn sample_snapshot(seq: u64, pkg: &str, label: &str, secure: bool) -> Value {
        json!({
            "type": "snapshot",
            "seq": seq,
            "active_package": pkg,
            "is_secure_screen_active": secure,
            "nodes": if secure {
                json!([])
            } else {
                json!([{
                    "node_id": 1,
                    "window_id": 1,
                    "class_name": "android.widget.Button",
                    "package_name": pkg,
                    "text": label,
                    "bounds": "[10,10][200,80]",
                    "clickable": true,
                    "enabled": true,
                    "visible": true
                }])
            }
        })
    }

    #[test]
    fn replay_tape_round_trips_jsonl() {
        let tape = ReplayTape::from_frames(vec![
            sample_snapshot(1, "com.example.app", "Home", false),
            sample_snapshot(2, "com.example.app", "Settings", false),
        ]);
        let jsonl = tape.to_jsonl().unwrap();
        let parsed = ReplayTape::from_jsonl(&jsonl).unwrap();
        assert_eq!(parsed.steps.len(), 2);
        assert_eq!(parsed.steps[0].frame["seq"], 1);
        assert_eq!(parsed.steps[1].frame["seq"], 2);
    }

    #[tokio::test]
    async fn replay_server_streams_snapshots_records_actions_and_injects_flag_secure() {
        let tape = ReplayTape {
            protocol_version: 1,
            device_model: "Pixel-Replay".to_string(),
            steps: vec![
                ReplayStep {
                    frame: sample_snapshot(1, "com.example.app", "Open Vault", false),
                    delay_ms: 0,
                    fault: ReplayFault::None,
                },
                ReplayStep {
                    frame: sample_snapshot(2, "com.example.bank", "", false),
                    delay_ms: 0,
                    fault: ReplayFault::FlagSecure,
                },
            ],
        };

        let server = ReplayServer::start(tape, true).await.unwrap();
        let stream = tokio::net::TcpStream::connect(server.addr()).await.unwrap();
        let (r, mut w) = stream.into_split();
        let mut lines = BufReader::new(r).lines();

        let hello: Value =
            serde_json::from_str(&lines.next_line().await.unwrap().unwrap()).unwrap();
        assert_eq!(hello["type"], "hello");
        assert_eq!(hello["device_model"], "Pixel-Replay");

        let snap1: Value =
            serde_json::from_str(&lines.next_line().await.unwrap().unwrap()).unwrap();
        assert_eq!(snap1["type"], "snapshot");
        assert_eq!(snap1["seq"], 1);
        assert_eq!(snap1["is_secure_screen_active"], false);

        w.write_all(b"{\"type\":\"tap\",\"id\":\"t1\",\"x\":100,\"y\":45}\n")
            .await
            .unwrap();
        w.flush().await.unwrap();

        let res: Value = serde_json::from_str(&lines.next_line().await.unwrap().unwrap()).unwrap();
        assert_eq!(res["type"], "input_result");
        assert_eq!(res["ok"], true);

        let snap2: Value =
            serde_json::from_str(&lines.next_line().await.unwrap().unwrap()).unwrap();
        assert_eq!(snap2["type"], "snapshot");
        assert_eq!(snap2["is_secure_screen_active"], true);
        assert_eq!(snap2["nodes"], json!([]));

        let actions = server.recorded_actions();
        assert_eq!(actions.len(), 1);
        assert_eq!(actions[0]["type"], "tap");
        assert_eq!(actions[0]["x"], 100);

        server.shutdown().await;
    }
}
