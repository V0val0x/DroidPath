# ADR-001: DroidPath Companion architecture (Shizuku first)

- Status: Accepted
- Date: 2026-12-07
- Related: [ADR-002](ADR-002-companion-developer-split.md),
  [Companion roadmap](../companion/roadmap.md)

## 1. Context

DroidPath today is a developer utility. The daemon is launched over adb as
`app_process / com.shadowgraph.daemon.DaemonMain` and serves NDJSON on
`127.0.0.1:27189`; `droidpath-mcp`, the Python SDK, the computer-use adapter,
and the desktop HUD all assume a computer on one side and a USB cable on the
other. Ordinary Android users cannot install or use any of it.

We want to add a consumer Android app, **DroidPath Companion**
(`com.droidpath.companion`), without changing the daemon protocol, the nine MCP
tools, or the developer experience. Two viable execution models exist:

- **Path A:** the APK bundles the existing android-daemon DEX and starts it
  through Shizuku (an `app_process` child with shell privileges). This is the
  same privilege level the daemon already runs at today under adb.
- **Path B:** an AccessibilityService inside the APK replaces the privileged
  daemon entry point. No Shizuku and no adb, but a substantial rewrite of the
  daemon's input and tree-capture layers.

## 2. Decision

Ship **Path A first** as Companion 1.x. Treat **Path B as the 2.0 milestone**.
When Path B ships, the app runs hybrid: prefer the AccessibilityService, fall
back to Shizuku when it is available and the service is not.

| | Path A (Shizuku MVP) | Path B (AccessibilityService) |
| --- | --- | --- |
| Time to first usable release | Weeks; daemon code runs unmodified | Months; daemon entry and input layers rewritten |
| Privilege source | Shizuku grants shell (same as adb today) | Accessibility + gesture dispatch APIs |
| One-time user setup | Pair Shizuku once | Toggle an accessibility service in Settings |
| Store policy exposure | Low; Shizuku-based apps are established | Higher; accessibility declarations face per-review scrutiny |
| Protocol changes | None | None, but new code paths need re-verification |
| Coverage | Everything the adb daemon does today | Same, plus devices where Shizuku pairing is impractical |

The deciding factor is risk: Path A reuses a daemon that is already exercised
by the existing test suite, the relay, and the SDK, while Path B requires new
privileged code before it can deliver anything a user can touch.

## 3. Product split

One core, two storefronts, three surfaces sharing one brand:

| Surface | Audience | Entry point |
| --- | --- | --- |
| DroidPath CLI / MCP server | Developers (adb, terminal, agents) | Install script, `droidpath-mcp`, PyPI SDK |
| DroidPath Companion APK | Consumers, no terminal | APK install, one-time Shizuku pairing |
| DroidPath HUD | Desktop users watching the graph | Tauri bundles from releases |

All three are views over the same engine: `droidpath-core` for routing and
`android-daemon` for on-device capture and input. The split is in packaging and
first-run experience only, never in protocol or core logic.

## 4. Compatibility guarantees

These are binding constraints on every phase that follows:

1. **CLI/MCP/SDK never require the Companion.** The adb deploy path, all nine
   tools, `droidpath-mcp doctor`, and the relay keep working unchanged,
   including on devices where the app is not installed.
2. **The Companion never forks the protocol.** It speaks the same NDJSON
   framing on the same loopback port. For off-device consumers it uses the
   existing relay over Wi-Fi with the existing device/client tokens, never a
   private protocol variant.
3. **One shared core.** All routing lives in `droidpath-core`; all on-device
   capture and input live in `android-daemon`. The app contains UI, not engine.
4. **Interop tests gate CI.** A matrix of SDK, MCP server, daemon, and
   Companion versions runs on every protocol-touching change. A change that
   breaks the matrix without a deliberate version bump fails the build.
5. **Semver plus explicit protocol version bumps.** A breaking protocol change
   requires a major version bump of the shared release, an explicit daemon
   protocol version bump in the same PR, and one minor-release deprecation
   window before the old behavior is removed.
6. **Developer-mode bridge.** The app contains a Developer-mode screen that
   shows the relay URL, a device token, and a QR code, so a developer with one
   phone and a laptop can connect `droidpath-mcp --relay` without ever
   plugging in a cable.

## 5. Repository layout

A new `android-app/` Gradle module contains the Companion APK. It **consumes
`android-daemon/` sources through a composite build**; it does not copy them.

```
android-daemon/   canonical daemon sources, unchanged build pipeline
android-app/      new Companion Gradle module, includes daemon sources via composite build
```

`android-daemon/` stays canonical and untouched. This is deliberate:

- The existing DEX build and `adb` deploy pipeline keep working exactly as
  documented; nothing about it moves or forks.
- The parity requirement that `android-daemon/src` stay mirrored in
  `/Users/kirillzaitsev/Downloads/AndOnMac/android-daemon` is preserved. A
  second copy of the sources inside `android-app/` would silently diverge from
  both the pipeline and the mirror; a composite build cannot, because there is
  only one source tree.

## 6. Rollout phases

Phases 0 through 6 are specified with deliverables, entry and exit criteria,
and a two-week starting backlog in
[docs/companion/roadmap.md](../companion/roadmap.md). Condensed:

| Phase | Focus | Exit criteria (summary) |
| --- | --- | --- |
| 0 | Split and toolchain | ADRs accepted; `android-app/` builds `assembleDebug` in CI |
| 1 | Shizuku runtime | App starts the daemon via Shizuku; loopback NDJSON round-trip passes on a real device |
| 2 | Consumer shell MVP | Tree view, navigate, tap, and one end-to-end recipe from a button; Wi-Fi relay bridge from Developer mode |
| 3 | On-device A* (JNI) | `droidpath-core` compiles for Android and computes routes on-device |
| 4 | Daily-use retention | Recipes, schedules, and integrations usable without a computer |
| 5 | Path B accessibility | AccessibilityService mode ships; hybrid fallback verified |
| 6 | Distribution | F-Droid/Obtainium release published; Play Store policy evaluation documented |

## 7. Risks

| Risk | Mitigation |
| --- | --- |
| Play Store accessibility policy for Path B | Distribute through F-Droid and Obtainium first; Path A declares no accessibility service; evaluate Play policy before phase 5 |
| OEM background-process kills | Foreground service with visible status; documented per-OEM guidance; relaunch path from the app |
| Rust-on-Android complexity | Defer the A* JNI work to phase 3; phases 0-2 use only the existing Kotlin daemon |
| Scope creep | Every phase has written exit criteria; new features require a roadmap change, not a pull request |
| Developer-tool regression | Interop matrix is a CI gate; `android-daemon/` is untouched; the AndOnMac mirror is checked in review |

## 8. Consequences

- Consumers get an installable app without any change to the daemon protocol
  or the developer toolchain.
- One-time Shizuku setup is a real adoption cost for Path A users; the
  onboarding flow must treat it as a first-class step, not a footnote.
- Phase 3 introduces a Rust-on-Android build surface; until then the app is
  Kotlin plus the existing daemon.
- Path B work in phase 5 must pass the same interop matrix before the
  AccessibilityService becomes the default execution mode.
