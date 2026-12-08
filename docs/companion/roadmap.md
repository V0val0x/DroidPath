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

Status: done. ADR-001 and ADR-002 are merged, `android-app/` builds against
`android-daemon/` via composite build, and CI publishes a debug APK artifact.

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

Status: done. `crates/droidpath-android` exposes the core `AStarPathfinder` and `ScreenLayoutHasher` through JNI (`nativeShortestPath`, `nativeScreenHash`), the arm64 library is built by `scripts/build-android-native.sh`, and the Companion persists `shadow_graph.json` in the core `SpatialGraphSnapshot` shape. Verified on a Pixel 10a: a two-hop route was computed on the device (`hops=2`, 1 ms) and replayed with per-hop hash verification in 477/460 ms; see [phase4-report.md](phase4-report.md) for the timings against the adb baseline.

Deliverables: `droidpath-core` compiled for Android (JNI); on-device route
computation for multi-step flows; graph persistence on local storage.

Entry: phase 3 exit.

Exit: `android_navigate_to_node` with `auto_explore: true` resolves a two-hop
route computed on the device, with timings recorded against the adb baseline.

## Phase 5 — Daily-use retention

Status: in progress. The app now has tap recording into saved recipes, daily
schedules with exact-alarm and boot re-arming, result notifications, an
opt-in token-gated `RUN_RECIPE` broadcast for Tasker/Home Assistant, and
battery-optimisation settings entry points. Remaining: the week-long dogfood
cohort (the phase exit), OEM-specific recovery tuning, and docs for the
external automation contract.

Deliverables: user-authored recipes; schedules; integrations with common
apps; relaunch and re-pairing recovery after OEM process kills.

Entry: phase 3 exit.

Exit: a week-long dogfood cohort runs at least one scheduled recipe per day
without manual repair.

## Phase 6 — Distribution

Status: in progress. Signed release builds are wired into the release workflow
(when the keystore secrets exist), `obtainium.json` and
[distribution.md](distribution.md) cover GitHub Releases, Obtainium and
F-Droid, the privacy policy is in [PRIVACY.md](../PRIVACY.md), and ADR-003
records the Play decision. The compatibility matrix is updated with the Pixel
10a results. Remaining: create the release keystore and repository secrets,
file the F-Droid inclusion request, and test Obtainium with the repository
file.

Deliverables: F-Droid metadata and Obtainium configuration; signed release
builds; compatibility matrix published with each release; Play Store
submission decision recorded.

Entry: phase 5 exit.

Exit: a consumer can install from F-Droid or Obtainium and reach the phase 4
feature set without a computer.

## Current focus

The work queue lives in [Next steps](../next-steps.md). Phase 4 is done; the
next milestones are Phase 5 (daily-use retention) and Phase 6 (distribution).
