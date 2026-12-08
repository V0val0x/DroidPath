# Companion

The Android app that runs DroidPath without a computer: an accessibility
service hosts the daemon protocol on `127.0.0.1:27289`, recipes are recorded
and scheduled on the phone, and the on-device A* router navigates between
screens it has already seen.

## Documents

- [Roadmap](roadmap.md): phases and status.
- [Distribution](distribution.md): GitHub Releases, Obtainium, F-Droid, signing.
- [Phase 4 report](phase4-report.md): device measurements for the native router.
- [Native build](native.md): how the Rust core is built for the app.

## Architecture

- [ADR-001: Companion architecture](../adr/ADR-001-droidpath-companion-architecture.md)
- [ADR-002: Companion and developer tool split](../adr/ADR-002-companion-developer-split.md)
- [ADR-003: Play Store distribution](../adr/ADR-003-companion-play-store-distribution.md)

## Privacy

The Companion keeps all data on device and has no telemetry. See
[Privacy policy](../PRIVACY.md).

## Install

The signed APK is attached to each GitHub Release as
`droidpath-companion.apk`; Obtainium can track the repository with
`obtainium.json`. The APK is arm64-only. F-Droid is not listed yet. Installs
from different channels cannot be upgraded in place because they use different
signing keys.
