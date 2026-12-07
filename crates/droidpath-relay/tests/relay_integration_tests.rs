use std::time::{Duration, Instant};

use droidpath_relay::{
    start, RelayConfig, CLOSE_DEVICE_BUSY, CLOSE_DEVICE_OFFLINE, CLOSE_UNAUTHORIZED,
};
use futures_util::{SinkExt, StreamExt};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio_tungstenite::tungstenite::protocol::frame::coding::CloseCode;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{connect_async, MaybeTlsStream, WebSocketStream};

const DEVICE_TOKEN: &str = "device-token-0123456789";
const CLIENT_TOKEN: &str = "client-token-0123456789";

async fn relay() -> (droidpath_relay::RelayHandle, String) {
    let handle = start(RelayConfig {
        bind: "127.0.0.1:0".into(),
        device_token: DEVICE_TOKEN.into(),
        client_token: CLIENT_TOKEN.into(),
    })
    .await
    .expect("relay starts");
    let url = format!("ws://{}/relay", handle.addr);
    (handle, url)
}

async fn connect(
    base: &str,
    role: &str,
    device_id: &str,
    token: &str,
) -> WebSocketStream<MaybeTlsStream<TcpStream>> {
    let url = format!("{base}?role={role}&device_id={device_id}&token={token}");
    let (ws, _) = connect_async(url).await.expect("websocket connects");
    ws
}

async fn expect_close(ws: &mut WebSocketStream<MaybeTlsStream<TcpStream>>, code: u16) {
    let frame = tokio::time::timeout(Duration::from_secs(3), ws.next())
        .await
        .expect("close arrives")
        .expect("frame exists")
        .expect("frame is valid");
    match frame {
        Message::Close(Some(frame)) => {
            assert_eq!(frame.code, CloseCode::Library(code));
        }
        other => panic!("expected close {code}, got {other:?}"),
    }
}

#[tokio::test]
async fn rejects_invalid_tokens_and_unknown_roles() {
    let (_relay, base) = relay().await;

    let mut bad_device = connect(&base, "device", "pixel", "wrong-token-0123456").await;
    expect_close(&mut bad_device, CLOSE_UNAUTHORIZED).await;

    let mut bad_client = connect(&base, "client", "pixel", DEVICE_TOKEN).await;
    expect_close(&mut bad_client, CLOSE_UNAUTHORIZED).await;

    let mut bad_role = connect(&base, "admin", "pixel", CLIENT_TOKEN).await;
    let frame = bad_role.next().await.unwrap().unwrap();
    assert!(matches!(frame, Message::Close(Some(_))));
}

#[tokio::test]
async fn client_is_rejected_when_device_is_offline() {
    let (_relay, base) = relay().await;
    let mut client = connect(&base, "client", "pixel", CLIENT_TOKEN).await;
    expect_close(&mut client, CLOSE_DEVICE_OFFLINE).await;
}

#[tokio::test]
async fn pairs_one_client_and_forwards_bytes_both_ways() {
    let (_relay, base) = relay().await;
    let mut device = connect(&base, "device", "pixel-8", DEVICE_TOKEN).await;
    let mut client = connect(&base, "client", "pixel-8", CLIENT_TOKEN).await;

    let start = tokio::time::timeout(Duration::from_secs(3), device.next())
        .await
        .expect("session_start arrives")
        .unwrap()
        .unwrap();
    let Message::Text(text) = start else {
        panic!("expected control text");
    };
    assert!(text.contains("session_start"));

    client
        .send(Message::Binary(b"hello".to_vec().into()))
        .await
        .unwrap();
    let frame = tokio::time::timeout(Duration::from_secs(3), device.next())
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(frame, Message::Binary(b"hello".to_vec().into()));

    device
        .send(Message::Binary(b"world".to_vec().into()))
        .await
        .unwrap();
    let frame = tokio::time::timeout(Duration::from_secs(3), client.next())
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(frame, Message::Binary(b"world".to_vec().into()));

    client.close(None).await.unwrap();
    let end = tokio::time::timeout(Duration::from_secs(3), device.next())
        .await
        .expect("session_end arrives")
        .unwrap()
        .unwrap();
    let Message::Text(text) = end else {
        panic!("expected session_end control text");
    };
    assert!(text.contains("session_end"));
}

#[tokio::test]
async fn second_client_is_rejected_while_device_is_busy() {
    let (_relay, base) = relay().await;
    let mut device = connect(&base, "device", "pixel-8", DEVICE_TOKEN).await;
    let _client = connect(&base, "client", "pixel-8", CLIENT_TOKEN).await;
    let _ = tokio::time::timeout(Duration::from_secs(3), device.next()).await;

    let mut second = connect(&base, "client", "pixel-8", CLIENT_TOKEN).await;
    expect_close(&mut second, CLOSE_DEVICE_BUSY).await;
}

#[tokio::test]
async fn relay_answers_websocket_ping_on_both_roles() {
    let (_relay, base) = relay().await;
    let mut device = connect(&base, "device", "pixel-8", DEVICE_TOKEN).await;
    let mut client = connect(&base, "client", "pixel-8", CLIENT_TOKEN).await;

    let _ = tokio::time::timeout(Duration::from_secs(3), device.next()).await;

    client
        .send(Message::Ping(b"c".to_vec().into()))
        .await
        .unwrap();
    let client_pong = tokio::time::timeout(Duration::from_secs(3), client.next())
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(client_pong, Message::Pong(b"c".to_vec().into()));

    device
        .send(Message::Ping(b"d".to_vec().into()))
        .await
        .unwrap();
    let mut saw_pong = false;
    for _ in 0..3 {
        let frame = tokio::time::timeout(Duration::from_secs(3), device.next())
            .await
            .unwrap()
            .unwrap()
            .unwrap();
        if frame == Message::Pong(b"d".to_vec().into()) {
            saw_pong = true;
            break;
        }
    }
    assert!(saw_pong);
}

#[tokio::test]
async fn health_endpoint_answers_plain_http() {
    let (relay, _base) = relay().await;
    let mut stream = TcpStream::connect(relay.addr).await.unwrap();
    stream
        .write_all(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\n\r\n")
        .await
        .unwrap();
    let mut response = vec![0u8; 128];
    let n = stream.read(&mut response).await.unwrap();
    let text = String::from_utf8_lossy(&response[..n]);
    assert!(text.starts_with("HTTP/1.1 200 OK"));
    assert!(text.contains("ok"));
}

#[tokio::test]
async fn loopback_round_trip_latency_stays_under_50ms() {
    let (_relay, base) = relay().await;
    let mut device = connect(&base, "device", "pixel-8", DEVICE_TOKEN).await;
    let mut client = connect(&base, "client", "pixel-8", CLIENT_TOKEN).await;
    let _ = tokio::time::timeout(Duration::from_secs(3), device.next()).await;

    let echo = tokio::spawn(async move {
        while let Some(Ok(frame)) = device.next().await {
            if let Message::Binary(data) = frame {
                if device.send(Message::Binary(data)).await.is_err() {
                    break;
                }
            }
        }
    });

    let mut total = Duration::ZERO;
    let rounds = 20;
    for index in 0..rounds {
        let payload = format!("ping-{index}").into_bytes();
        let started = Instant::now();
        client
            .send(Message::Binary(payload.clone().into()))
            .await
            .unwrap();
        let frame = tokio::time::timeout(Duration::from_secs(3), client.next())
            .await
            .unwrap()
            .unwrap()
            .unwrap();
        total += started.elapsed();
        assert_eq!(frame, Message::Binary(payload.into()));
    }
    let average = total / rounds;
    assert!(
        average < Duration::from_millis(50),
        "average relay round trip {average:?} exceeded 50ms"
    );

    client.close(None).await.unwrap();
    echo.abort();
}
