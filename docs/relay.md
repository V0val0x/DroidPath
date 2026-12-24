# DroidPath Cloud Relay (WP 1.3)

`droidpath-relay` is a self-hostable WebSocket relay. An Android daemon behind
NAT connects **outbound**; MCP consumers reach it through the relay. No inbound
port on the phone, no `adb forward`, no public IP on the device.

```
Android daemon ──ws/wss outbound──▶ droidpath-relay ◀──ws/wss── MCP client(s)
                                       one active consumer per device
```

The relay forwards raw NDJSON bytes. It does not inspect screen content, and it
requires separate, long random **device** and **client** tokens. Connections with
a missing/invalid token, an unknown `device_id`, an offline device, or an already
paired consumer are rejected (`4401`, `4404`, `4409`, `4400` close codes).

## 1. Self-host with docker-compose

```bash
cd deploy/relay
cp .env.example .env
# edit .env: put real random tokens in
openssl rand -hex 32   # run twice; tokens must differ

cd ..
cd ..
docker compose --env-file deploy/relay/.env -f deploy/relay/docker-compose.yml up --build
```

Check `http://127.0.0.1:8787/healthz`, which answers `ok`.

Relay speaks **plain WebSocket**. `ws://` on a private LAN is fine; on the public
internet put a TLS terminator in front and use `wss://`. Minimal Caddyfile:

```caddy
relay.example.com {
    reverse_proxy relay:8787
}
```

(Add `caddy` to compose sharing `relay`'s network; do not expose port 8787
publicly as plain `ws://`.) Tokens are secrets: never commit `.env`, and don't
reuse one token for devices and consumers.

## 2. Android daemon `--relay`

On the phone (USB adb once to launch, or any launcher), run the daemon with relay
flags. `--port` remains the **local loopback** port; relay flags only add an
outbound bridge. The daemon no longer needs `adb forward`.

```bash
app_process / com.shadowgraph.daemon.DaemonMain \
  --port 27189 \
  --relay wss://relay.example.com \
  --device-id pixel-8 \
  --relay-token "$DROIDPATH_RELAY_DEVICE_TOKEN" \
  --verbose
```

Environment variables are equivalent:

```bash
DROIDPATH_RELAY_URL=wss://relay.example.com \
DROIDPATH_RELAY_DEVICE_ID=pixel-8 \
DROIDPATH_RELAY_DEVICE_TOKEN=... \
app_process / com.shadowgraph.daemon.DaemonMain
```

Flags:

| Flag | Meaning |
| --- | --- |
| `--relay <url>` | Relay base URL, `ws://` or `wss://` |
| `--device-id <id>` | Stable device id consumers address (`device_id`) |
| `--relay-token <token>` | Device token (relay `DROIDPATH_RELAY_DEVICE_TOKEN`) |

Aliases `--relay-device-id`, `DROIDPATH_RELAY_*`. Keep `--no-stdin-watchdog` if
your launcher closes stdin.

## 3. Connect an MCP client through the relay

```python
from droidpath import DroidPathClient

with DroidPathClient(
    relay_url="wss://relay.example.com",
    relay_token="<client token>",
    relay_device_id="pixel-8",
) as client:
    print(client.get_ui_tree().nodes)
```

CLI (stdio MCP, no local ADB):

```bash
droidpath-mcp --stdio \
  --relay wss://relay.example.com \
  --relay-token "$DROIDPATH_RELAY_CLIENT_TOKEN" \
  --device-id pixel-8
```

Environment: `DROIDPATH_RELAY_URL`, `DROIDPATH_RELAY_CLIENT_TOKEN`,
`DROIDPATH_RELAY_DEVICE_ID`. The flag `--relay-url` is accepted as an alias for
`--relay`. In relay mode serials resolve to `relay` and local `adb forward` is
skipped. `--relay-token` is the **consumer** token, not the device token.
`android_get_screen_info`, `android_get_setting`, `android_open_url` and
`android_launch_app` need a local `adb`; in relay mode they return a clear error instead of calling adb.

## Optional Ed25519 device tokens

Shared-secret `DROIDPATH_RELAY_DEVICE_TOKEN` values need at least 16 random
characters. As a stronger per-device alternative, configure the relay with

```text
DROIDPATH_RELAY_DEVICE_TOKEN=ed25519:<32-byte-public-key-hex>
```

and give that device

```text
DROIDPATH_RELAY_DEVICE_TOKEN=ed25519:<64-byte-signature-hex>
```

The device token is an Ed25519 signature over the UTF-8 `device_id`, produced by
a master private key held outside the relay; the relay holds only the master
public key. It accepts the signed token only for the matching `device_id`. The
consumer token remains a separate long random shared secret. Signatures in this
mode do not expire; rotate the master key and re-issue device tokens to revoke.
Use `wss://`, keep private keys out of logs and `.env` commits, and don't mix the
`ed25519:` prefix with a raw hex key/signature.

## Feature scope in relay mode

`android_type_text` works over relay: the on-device daemon inserts text into the
focused field with `ACTION_SET_TEXT` (no shell, no local `adb`). The daemon
protocol gained the `type_text` command for this; older daemons reject it with
`unknown_cmd:type_text`, and the tool then falls back to local `adb` on a
USB-connected host or returns an error. The text itself is never echoed into
the relay logs or the audit log.

Works over relay: `android_get_ui_tree`, `android_navigate_to_node`,
`android_explore_and_click`, `android_tap_element`, `android_swipe`,
`android_keyevent`, `android_type_text`, `android_graph_stats`,
`android_list_devices`, hybrid vision (subject to `FLAG_SECURE`), and
`requires_confirmation` gating.

`BrowserSession` still requires a **local ADB companion**. Screen content flows
through the relay to authenticated consumers; protect `wss://` + long random
tokens accordingly.

## Protocol (for bridge implementations)

WebSocket endpoint `GET /relay`, query params `role`, `device_id`, `token`.

- `role=device`: register device. On consumer arrival receive
  `{"type":"relay_control","action":"session_start"}`; stream inbound/outbound
  **binary** frames as NDJSON bytes. On `{"type":"relay_control","action":"session_end"}`
  close the local daemon connection. Keep the relay socket open.
- `role=client`: require an online `device_id`; send/receive binary NDJSON.
  One active consumer per device; relay sends `session_start`, then bytes.

The included Rust bridge (`droidpath-mcp --relay`) opens one local loopback TCP
connection per consumer session; the included Kotlin `RelayBridge` does the same
on-device.

## Rejected token

A wrong token closes the WebSocket with code `4401` (unchanged). The close
reason names the token kind and never the expected value:

```
4401 invalid device token: check DROIDPATH_RELAY_DEVICE_TOKEN (--relay-token on the device)
4401 invalid client token: check DROIDPATH_RELAY_CLIENT_TOKEN (--relay-token on the client)
```

Fix: use the device token for `role=device` (the bridge on the phone side) and
the client token for `role=client` (SDK/CLI); the two are not interchangeable.
For an Ed25519 relay, the device token must be a signature over that exact
`device_id`. Do not retry in a loop: `4401` is permanent until the token is
corrected. The relay compares tokens in constant time (no early exit on the
first differing byte).

## Security notes

- Shared-secret tokens need at least 16 characters; use `openssl rand -hex 32`.
  Optional `ed25519:<public-key-hex>` + per-device `ed25519:<signature-hex>` auth is supported.
- Device and client tokens must differ.
- Run the relay behind `wss://`; don't log token query strings at edge proxies.
- DroidPath `requires_confirmation` / `secure_screen_active` semantics are
  unchanged over relay; nothing grants `confirmed=true` automatically.
