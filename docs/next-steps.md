# Next steps

Execution plan written after the 2.5.0 release. It lists what is still open, in
what order it gets done, and how each item is verified. The phase definitions
and exit criteria live in the [Companion roadmap](companion/roadmap.md); this
file is the work queue for closing them.

Status key: not started / in progress / done.

## Where things stand

| Area | Status |
| --- | --- |
| Python SDK, computer-use adapter, relay, PyPI `droidpath` 2.5.0 | done |
| Companion Phase 0–3 (skeleton, Shizuku runtime, consumer shell, standalone mode, onboarding) | done |
| Companion Phase 4 (on-device A* through JNI) | done |
| Companion Phase 5 (daily-use retention) | in progress: recording and schedules work, the dogfood week is open |
| Companion Phase 6 (distribution) | in progress: signing config, Obtainium file, F-Droid draft, localisation, privacy policy and ADR-003 are in; the keystore and the F-Droid request are open |

## Step 1 — Close Phase 4: on-device A*

Status: done (2026-12-08). Timings in [phase4-report.md](companion/phase4-report.md):
two-hop A* on the device in 1 ms, replay 477/460 ms.

The device keeps no persisted graph today. Neither the daemon nor the
Companion records edges, and recipes replay steps by label and coordinates.
`nativeShortestPath` therefore only runs on the bundled fixture. The phase
needs a graph before it needs a router.

### 1.1 Store a graph on the device

- Record an edge after every tap or swipe that changes the screen: source
  screen, target screen, action, target label.
- Compute screen hashes in Rust through a new JNI function. Porting the hasher
  to Kotlin would let device and host hashes drift apart.
- Save the graph as `shadow_graph.json` in the `SpatialGraphSnapshot` format,
  so `nativeShortestPath` reads it without conversion.

### 1.2 Navigate through A*

- The Navigate action looks up a route in the stored graph and executes each
  edge by target label, the way `RecipeRunner` already does.
- When no route exists, fall back to the live search and record the edges it
  discovers.
- Keep JNI calls off the main thread.

### 1.3 Measure and close

- Add a two-hop test to `crates/droidpath-android/src/lib.rs`; the current
  tests cover one hop only.
- Run the same two-hop route (Settings → Display → Night Light) over adb and
  on the device and record both timings.
- Publish the timings under `docs/companion/` and set Phase 4 to done.

## Step 2 — `android_type_text` in relay and standalone mode

Status: done. The daemon protocol has `type_text` with `ACTION_SET_TEXT`, and
`android_type_text` works in relay and standalone mode.

- Daemon: add a `type_text` command to the NDJSON protocol, executed through
  `InputInjector` under the same safety rules as
  `DroidPathAdbRunner::build_safe_type_text_command`. Mirror every
  `android-daemon/src` change byte-for-byte to AndOnMac.
- Standalone: implement text entry with `ACTION_SET_TEXT` on the focused
  editable node, which needs no shell privileges.
- MCP: in relay mode, `android_type_text` sends the command to the device
  instead of returning an error.
- Privacy: typed text never reaches the audit log or the relay logs.
- Verify on the Pixel 10a in both modes.

## Step 3 — Documentation and repository hygiene

Status: done except Dependabot triage, which is partially done: four green
pull requests merged, #9 rebased, and five still fail CI because the major
bumps need code migration.

- [Companion roadmap](companion/roadmap.md): mark Phase 0 as done and replace
  the "First two weeks" section, whose phase numbers are out of date, with a
  pointer to this plan.
- `docs/companion/README.md`: installation, standalone and Shizuku modes,
  relay setup, recipes, troubleshooting.
- `CHANGELOG.md`: extend "Current limitations" to match the state after
  Steps 1 and 2.
- Triage the ten open Dependabot pull requests (#6–#15).
- Publish the computer-use adapter as part of the SDK: `droidpath[computer-use]`
  instead of a separate `droidpath-computer-use` package, which would need its
  own PyPI publisher. The adapter module moves into the `droidpath` package.
  Its tests may use Python 3.10 syntax while the SDK supports 3.9, so the move
  must either keep the module 3.9-compatible or fail with a clear import
  error on 3.9.

## Step 4 — Phase 5: daily use

Status: in progress. Recording, schedules, notifications, the external
`RUN_RECIPE` endpoint and boot re-arming are implemented. The dogfood week is
the exit criterion and is still open.

| Item | Work |
| --- | --- |
| User recipes | Record mode: each tap or swipe in the Live tree becomes a step; the recipe is saved with a name and can be edited |
| Schedules | Exact alarm wakes the service, runs the recipe, and posts the result as a notification |
| Recovery after process kills | `BOOT_COMPLETED` receiver, service re-attach, battery optimisation exemption prompt |
| Integrations | A `RUN_RECIPE` intent endpoint for Tasker and Home Assistant |
| Dogfood | A one-week checklist and daily log template under `docs/companion/` |

The exit criterion is a week-long dogfood cohort, which is time rather than
code. The week can start as soon as recording and schedules work.

## Step 5 — Phase 6: distribution

Status: in progress. Items 2 (file), 4, 5 and 6 are done, item 1 has the
signing configuration but no keystore yet, and item 3 has the metadata draft
but no filed request. See [companion/distribution.md](companion/distribution.md).

1. Signing: a release keystore kept outside the repository, a Gradle signing
   configuration that reads it from environment variables, and a signed APK
   built on `v*` tags. Those tags already trigger the release workflow, which
   builds no APK today (the CI workflow builds a debug one), so the step adds
   the signed build there without a new tag scheme.
2. Obtainium: an `obtainium.json` at the repository root and the signed APK
   attached to each GitHub Release.
3. F-Droid: metadata and an inclusion request.
4. Localisation: move user-facing strings into `strings.xml` and add Russian.
5. Privacy policy page under `docs/`.
6. Play Store: evaluate the policy that applies to an AccessibilityService and
   record the decision in an ADR.

Each channel signs with its own key: GitHub Releases and Obtainium use the
release keystore, F-Droid uses its own keys, and Play uses Play App Signing.
An install cannot be upgraded in place from one channel to another; the
compatibility matrix published with each release must say so.

## Step 6 — Needs the maintainer

- Publish `server.json` 2.5.0 to the MCP Registry. The registry still serves
  2.4.0, and republishing needs an interactive `mcp-publisher login github`.
- Upload the GitHub social preview (repository settings, web UI only).
- Commit and release the mirrored daemon changes in AndOnMac.

## Releases

Steps 1–3 ship together as 2.6.0. Phase 5 and Phase 6 ship as separate
releases. All changes go through feature branches, pull requests, and a
self-review.

## Out of scope

- `BrowserSession` over relay: it requires local adb and stays documented as a
  USB-only feature.
- License tiers or paid limits: DroidPath stays fully open source.
