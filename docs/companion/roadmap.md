# DroidPath Companion roadmap

Phased plan for the consumer Android app. The architecture decision and the
developer split are recorded in
[ADR-001](../adr/ADR-001-droidpath-companion-architecture.md) and
[ADR-002](../adr/ADR-002-companion-developer-split.md); this file tracks what
ships, when it is done, and what starts the next phase. Each phase enters only
when the previous exit criteria are met. The current work queue is in
[Next steps](../next-steps.md).

Status key: done / in progress / not started.

## Phase 0 — Split and toolchain

Status: in progress.

Deliverables: ADR-001 and ADR-002 accepted; `android-app/` Gradle skeleton
consuming `android-daemon/` via composite build; CI job running
`assembleDebug`.

Entry: none; this is the start.

Exit: ADRs merged; CI produces a debug APK artifact; `android-daemon/` build
pipeline unchanged and green.

## Phase 1 — Shizuku runtime

Status: done. Verified on a Pixel 10a: the daemon runs from the DEX bundled in
the APK, started and stopped by the app through a Shizuku UserService, with an
on-device NDJSON round trip and no adb forward.

Deliverables: bundled daemon DEX; Shizuku permission flow; the app starts
`app_process / com.shadowgraph.daemon.DaemonMain` with shell privileges and
serves NDJSON on `127.0.0.1:27189`; foreground service with visible status.

Entry: phase 0 exit.

Exit: on a real device, the app starts the daemon via Shizuku and a local
`android_get_ui_tree` round-trip passes without adb attached.

## Phase 2 — Consumer shell MVP

Status: done. Verified on a Pixel 10a: Shizuku-paired daemon, Developer-mode relay settings, `droidpath-mcp --relay` from the host returning the live UI tree, and the Night Light recipe completed from the app button with the audit log showing every step.

Testing note: the relay leg was verified twice. On the client-isolated office
Wi-Fi it used `adb reverse`; on the phone's own Wi-Fi hotspot the Mac joined the
hotspot and the daemon reached the relay directly, with no reverse tunnel and no
USB tethering. The pairing QR is generated from the consumer-side URI only and
never contains the device token.

Deliverables: consumer UI over the daemon (tree view, navigate, tap, recipes);
Developer-mode screen with relay URL, device token, and QR code; one
end-to-end recipe (Night Light) launched from a button.

Entry: phase 1 exit.

Exit: a non-developer tester pairs Shizuku, enables Wi-Fi relay from Developer
mode, connects `droidpath-mcp --relay` from a laptop, and completes the Night
Light recipe from the app without a terminal.

## Phase 3 — Standalone mode (no Shizuku) and first-run onboarding

Status: done. The AccessibilityService hosts the daemon protocol on 27289, the app starts and stops the Shizuku-backed daemon, Developer mode applies relay settings, first-run onboarding ships, and the Night Light recipe completes from the app. Verified on a Pixel 10a (Android 17), including a relay run over the phone's Wi-Fi hotspot.

Rationale: Shizuku is the main adoption blocker for ordinary users. An
AccessibilityService inside the APK removes it; the same service can host the
daemon protocol so the developer stack keeps working unchanged.

Deliverables: AccessibilityService execution mode speaking the existing NDJSON
daemon protocol (hello/snapshot/ping/tap/swipe/keyevent) on a second loopback
port; app UI to enable the service and show its status; first-run onboarding
(welcome, service enable, demo task); hybrid selection (prefer accessibility,
fall back to Shizuku).

Entry: phase 2 exit.

Exit: on a device with no Shizuku installed, `android_get_ui_tree` and a tap
succeed through the accessibility service, and the Night Light recipe completes
from the app.

## Phase 4 — On-device A* via JNI

Status: in progress. `crates/droidpath-android` exposes the core `AStarPathfinder` through JNI (`nativeShortestPath`), the arm64 library is built by `scripts/build-android-native.sh`, and the Companion loads it with a graceful fallback. Verified on a Pixel 10a: the native version is shown and a one-hop A* over a fixture graph returns `found=true, hops=1`. Remaining: route the live persisted graph through it and compare timings with the adb baseline.

Deliverables: `droidpath-core` compiled for Android (JNI); on-device route
computation for multi-step flows; graph persistence on local storage.

Entry: phase 3 exit.

Exit: `android_navigate_to_node` with `auto_explore: true` resolves a two-hop
route computed on the device, with timings recorded against the adb baseline.

## Phase 5 — Daily-use retention

Status: not started.

Deliverables: user-authored recipes; schedules; integrations with common
apps; relaunch and re-pairing recovery after OEM process kills.

Entry: phase 3 exit.

Exit: a week-long dogfood cohort runs at least one scheduled recipe per day
without manual repair.

## Phase 6 — Distribution

Status: not started.

Deliverables: F-Droid metadata and Obtainium configuration; signed release
builds; compatibility matrix published with each release; Play Store
submission decision recorded.

Entry: phase 5 exit.

Exit: a consumer can install from F-Droid or Obtainium and reach the phase 4
feature set without a computer.

## First two weeks

1. Merge ADR-001 and ADR-002 (this roadmap is part of that change).
2. Create the `android-app/` Gradle skeleton consuming `android-daemon/`
   sources via composite build; add CI running `assembleDebug` and publishing
   the APK artifact.
3. Shizuku smoke test on a real device: app starts the daemon, a local
   `android_get_ui_tree` round-trip over `127.0.0.1:27189` succeeds with adb
   detached.
4. `droidpath-mcp --relay` connects to the phone over Wi-Fi using a relay URL
   and token generated on-device.
5. One end-to-end Night Light recipe runs from an app button
   (`android_navigate_to_node` with `auto_explore: true`).
6. Real-device report: device model, Android version, Shizuku version, daemon
   start time, tree round-trip timing, and any failures, committed under
   `docs/companion/`.

Out of scope for these two weeks: on-device A* (phase 3), any Accessibility
Service code (phase 5), and store packaging (phase 6).
