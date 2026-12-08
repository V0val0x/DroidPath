# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `2.5.x` | ✅ Active |
| `2.4.x` | ⚠️ Upgrade to `2.5.x` |
| `< 2.4.0` | ❌ Unsupported |

## Built-In Security & Privacy Guarantees

DroidPath is engineered for local-first, privacy-preserving Android automation:

- **Zero-PII On-Device & On-Disk:**
  - `android-daemon` masks `isPassword` / sensitive editable fields to `***` on-device before transmitting any frame over TCP `:27189`.
  - `ScreenLayoutHasher` and `SpatialGraphEngine` scrub Luhn-validated payment card PANs (`<CARD>`) and contextual 2FA/OTP codes (`<OTP>`) before hashing or persisting `~/.droidpath/shadow_graph.json`.
  - The pre-populated Android Settings Seed Graph (`SeedGraphCatalog`) contains zero device identifiers, zero coordinates, and zero user data.
- **Strict Loopback Network Surface (`127.0.0.1`) & Auth-Gated Container Binds:**
  - By default, `android-daemon` (`127.0.0.1:27189` or dynamic `--daemon-port 0` via `adb forward`) and `droidpath-mcp --http` (`127.0.0.1:8766`) bind exclusively to loopback. Any non-loopback `--bind-host` / `DROIDPATH_BIND_HOST` (for headless Docker fleets) is strictly refused at startup unless a non-empty `Authorization: Bearer <token>` is configured via `DROIDPATH_AUTH_TOKEN` or `--auth-token`.
  - The HTTP/SSE MCP server validates RFC 6454 loopback `Origin` and `Host` headers (mitigating DNS rebinding and browser-based CSRF) and enforces strict `Content-Length` bounds.
- **Mandatory Human-in-the-Loop (HITL) & Biometric Safety Gates:**
  - Hazardous or irreversible actions (payments, purchases, transfers, deletions, factory resets) halt with `status: "requires_confirmation"` until explicitly approved with `confirmed: true`.
  - Screens marked `FLAG_SECURE` or showing biometric prompts immediately trigger `SECURE_SCREEN_ACTIVE`, pause automation until unlocked, strictly block opt-in Hybrid Vision (`include_vision: true`) screenshot capture, and suppress UI candidate/delta payloads in failure feedback.
- **Companion Accessibility Service (Android):**
  - Standalone mode runs only after the user enables DroidPath Companion in system accessibility settings, and it can be turned off at any time. It serves the daemon protocol on loopback `127.0.0.1:27289` only.
  - Screen data is processed on the device. The Companion has no telemetry; network access is used only for the optional relay the user configures in Developer mode, and the pairing QR contains the consumer token only (never the device token).
  - Destructive or payment-looking labels are blocked before a tap until the user confirms, and every executed step is appended to a local JSONL audit log that the user can clear.
- **Fail-Closed Supply-Chain Verification (SHA-256):**
  - Every GitHub Release publishes a `checksums.txt` SHA-256 manifest covering all binaries, installers, and `android-daemon.jar`.
  - `scripts/install.sh`, `scripts/install.ps1`, and `packages/droidpath-cli` pin the GitHub release tag across 2-hop CDN redirects, verify SHA-256 digests fail-closed, and install atomically.

## Reporting a Vulnerability

Please **do not** report security vulnerabilities in public GitHub issues.

1. Use **GitHub Private Vulnerability Reporting** via the repository's **Security → Advisories → Report a vulnerability** page:
   https://github.com/V0val0x/DroidPath/security/advisories/new
2. Include reproduction steps, affected version/platform, and potential impact.
3. We aim to acknowledge reports within **72 hours** and coordinate disclosure once a fix and verified release are ready.
