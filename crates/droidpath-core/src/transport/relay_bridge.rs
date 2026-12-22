//! Local loopback bridge that tunnels a DroidPath daemon stream through the
//! WebSocket relay. The MCP server keeps speaking NDJSON to `127.0.0.1:<port>`;
//! every accepted TCP connection becomes one relay consumer session.

use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::oneshot;
use tokio_tungstenite::connect_async;
use tokio_tungstenite::tungstenite::Message;

#[derive(Debug, Clone)]
pub struct RelayBridgeConfig {
    /// Relay base URL, for example `wss://relay.example.com` or `ws://127.0.0.1:8787`.
    pub relay_url: String,
    pub device_id: String,
    pub token: String,
}

impl RelayBridgeConfig {
    pub fn validate(&self) -> Result<(), String> {
        let url = self.relay_url.trim();
        if !(url.starts_with("ws://") || url.starts_with("wss://")) {
            return Err("relay URL must start with ws:// or wss://".to_string());
        }
        if self.device_id.trim().is_empty() {
            return Err("relay device id must not be empty".to_string());
        }
        if self.token.is_empty() {
            return Err("relay token must not be empty".to_string());
        }
        Ok(())
    }
}

pub struct RelayBridgeHandle {
    pub addr: SocketAddr,
    shutdown: Option<oneshot::Sender<()>>,
    join: tokio::task::JoinHandle<()>,
}

impl RelayBridgeHandle {
    pub async fn stop(mut self) {
        if let Some(tx) = self.shutdown.take() {
            let _ = tx.send(());
        }
        let _ = tokio::time::timeout(Duration::from_secs(2), &mut self.join).await;
    }
}

pub async fn start(config: RelayBridgeConfig) -> Result<RelayBridgeHandle, String> {
    config.validate()?;
    let listener = TcpListener::bind(("127.0.0.1", 0))
        .await
        .map_err(|e| format!("failed to bind relay bridge: {e}"))?;
    let addr = listener
        .local_addr()
        .map_err(|e| format!("failed to read relay bridge address: {e}"))?;
    let config = Arc::new(config);
    let (shutdown_tx, mut shutdown_rx) = oneshot::channel::<()>();
    let join = tokio::spawn(async move {
        loop {
            tokio::select! {
                _ = &mut shutdown_rx => break,
                accepted = listener.accept() => {
                    let Ok((stream, _)) = accepted else { break };
                    let config = Arc::clone(&config);
                    tokio::spawn(async move {
                        if let Err(err) = handle_local_connection(stream, config).await {
                            crate::manager::DroidPathManager::log_stderr(&format!(
                                "relay bridge connection ended: {err}"
                            ));
                        }
                    });
                }
            }
        }
    });
    Ok(RelayBridgeHandle {
        addr,
        shutdown: Some(shutdown_tx),
        join,
    })
}

async fn handle_local_connection(
    stream: TcpStream,
    config: Arc<RelayBridgeConfig>,
) -> Result<(), String> {
    let url = consumer_url(&config.relay_url, &config.device_id, &config.token);
    let (ws, _) = connect_async(&url)
        .await
        .map_err(|e| format!("relay connect failed: {e}"))?;
    let (mut ws_sink, mut ws_stream) = ws.split();
    let (mut tcp_read, mut tcp_write) = stream.into_split();

    let uplink = tokio::spawn(async move {
        let mut buffer = vec![0u8; 16 * 1024];
        loop {
            match tcp_read.read(&mut buffer).await {
                Ok(0) => {
                    let _ = ws_sink.send(Message::Close(None)).await;
                    break;
                }
                Ok(n) => {
                    if ws_sink
                        .send(Message::Binary(buffer[..n].to_vec().into()))
                        .await
                        .is_err()
                    {
                        break;
                    }
                }
                Err(_) => break,
            }
        }
    });

    while let Some(frame) = ws_stream.next().await {
        match frame {
            Ok(Message::Binary(data)) => {
                if tcp_write.write_all(&data).await.is_err() {
                    break;
                }
            }
            Ok(Message::Text(text)) => {
                if tcp_write.write_all(text.as_str().as_bytes()).await.is_err() {
                    break;
                }
            }
            Ok(Message::Close(_)) | Err(_) => break,
            _ => {}
        }
    }
    uplink.abort();
    let _ = tcp_write.shutdown().await;
    Ok(())
}

/// Build the consumer WebSocket URL, preserving an optional `/relay` suffix.
pub fn consumer_url(base: &str, device_id: &str, token: &str) -> String {
    let trimmed = base.trim().trim_end_matches('/');
    let endpoint = if trimmed.ends_with("/relay") {
        trimmed.to_string()
    } else {
        format!("{trimmed}/relay")
    };
    format!(
        "{endpoint}?role=client&device_id={}&token={}",
        percent_encode(device_id),
        percent_encode(token)
    )
}

fn percent_encode(value: &str) -> String {
    let mut out = String::with_capacity(value.len());
    for byte in value.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => {
                out.push(byte as char)
            }
            _ => out.push_str(&format!("%{byte:02X}")),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn consumer_url_appends_relay_and_encodes() {
        assert_eq!(
            consumer_url("wss://relay.example.com", "pixel 8", "a+b"),
            "wss://relay.example.com/relay?role=client&device_id=pixel%208&token=a%2Bb"
        );
        assert_eq!(
            consumer_url("ws://127.0.0.1:8787/relay/", "pixel", "token"),
            "ws://127.0.0.1:8787/relay?role=client&device_id=pixel&token=token"
        );
    }

    #[test]
    fn config_validation_rejects_http_urls() {
        let config = RelayBridgeConfig {
            relay_url: "https://relay.example.com".into(),
            device_id: "pixel".into(),
            token: "token".into(),
        };
        assert!(config.validate().is_err());
    }
}
