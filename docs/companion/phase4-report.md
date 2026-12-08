# Phase 4 device report: on-device A\* through JNI

Date: 2026-12-08
Device: Pixel 10a (`61061JEA307110`), Android 17
App: DroidPath Companion debug build, standalone mode (AccessibilityService on 27289)

## What was exercised

A debug-only self-check (`DebugSelfCheck`, gated on the debuggable flag and
triggered by an explicit broadcast) performed this sequence inside the app:

1. Snapshot the live screen and hash it with the Rust `ScreenLayoutHasher`
   through `NativeRouter.nativeScreenHash`.
2. Tap "Recipes", snapshot and hash again; tap "Schedule", snapshot and hash
   again, recording both transitions in `shadow_graph.json`.
3. Ask `NativeRouter.nativeShortestPath` for the route from the first hash to
   the last one.
4. Walk the UI back to the start screen, replay every hop by target label and
   verify each landing hash against the route.

## Results

| Measurement | Value |
| --- | --- |
| Native A\* on the two-hop graph | `hops=2`, `expanded=2`, 1 ms |
| Observation hop 1 (tap + settle + snapshot) | 924 ms |
| Observation hop 2 (tap + settle + snapshot) | 936 ms |
| Replay hop 1 (tap + hash verification) | 477 ms, matched |
| Replay hop 2 (tap + hash verification) | 460 ms, matched |

adb baseline on the same device, measured from the host:

| Command | Time |
| --- | --- |
| `adb shell input tap` | 160 ms |
| `adb shell uiautomator dump` | 2.3-2.8 s |

A host-side hop needs a tap plus a tree dump, roughly 2.5 s. The on-device
path needs no adb process, no XML dump and no host round trip: replay verified
each hop in under half a second, and the route itself was computed on the
phone in 1 ms.

The observation hops include a deliberate 800 ms settle, so they are not the
lower bound; the replay numbers reflect the actual tap-plus-verify cost.

## Caveats

- The route was two hops inside the Companion UI, not a system settings flow.
  It exercises the same snapshot, hash, graph and A\* code paths, but a longer
  real-world flow (Settings → Display → Night Light) should be added to the
  dogfood week.
- Timings are single runs, not statistical samples.
- The self-check logs hashes and timings only, never UI text.
