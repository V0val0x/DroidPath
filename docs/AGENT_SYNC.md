# Agent sync: DroidPath v2.6.0

Shared board for Claude, SubQ (through OpenCode) and Antigravity. Read it before you start and update it after every sub-stage.

Rules: never touch files locked by another agent or somebody else's uncommitted changes. Claude works on `feat/claude-v2.6`. Nobody pushes to `main` without Kirill's command. Commit with explicit paths (`git commit -- <paths>`), because the index holds staged files that belong to other work.

## Stages

| Stage | Owner | Status | Locked Files |
|---|---|---|---|
| 1.1 Consistency audit | SubQ | DONE:subq | none |
| 1.2 Core gaps in launch_app / wait_for / set_slider | Claude | DONE:claude | none |
| 1.3 Storefront sync | SubQ | DONE:subq | none |
| 2.1 Onboarding design (`docs/onboarding.md`) | Claude | DONE:claude | none |
| 2.2 Onboarding files and packaging | SubQ | DONE:subq | none |
| 3.1 export-test, auto_vision_fallback, natural_timing, push_media, health | Claude | DONE:claude | none |
| 3.2 Tests, recipes, benchmark skeleton | SubQ | DONE:subq | none |
| 4.1 Demo renderer and launch kit | SubQ | DONE:subq | none |
| 4.2 A* route highlight in the Desktop HUD, visual review | Claude (Antigravity is off today, by Kirill's decision) | DONE:claude | `apps/droidpath-desktop/src/**` |
| 5 Verification | Claude | DONE:claude | none |

## Uncommitted work that predates this branch (do not touch)

`.gitignore`, the staged files in `benchmarks/androidworld/`, `_design-shots/`, `docs/superpowers/plans/2026-12-09-viral-videos.md`, `repomix-output.xml`.

## Handoff Notes

### 1.1 (subq)
- `android_type_text` over the relay is already described correctly everywhere except the historical 2.5.0 changelog entry, which stays as history.
- No `(next release)` markers are left outside the changelog and the roadmap.
- `launch_app`, `wait_for` and `set_slider` exist in Rust, all schemas and the SDK. Missing: a Rust test for `set_slider` and dedicated Python tests for all three.
- The old in-process cache figure has no log, and `scripts/check_claims.py` forbids it. The measured figure is 37.68 ms for a full RPC.

### 1.2, 2.1, 3.1 (claude)
- `natural_timing` and `auto_vision_fallback` are off by default. Without them the wire commands are the same as in 2.5.2.
- Curved swipes need a daemon that announces `curved_swipe`. Older daemons get a straight swipe and the result says so.
- Safety fix: `Send` buttons had no hazard rule. Core and Companion now gate them by whole label and resource id.

### 2.2, 3.2, 4.1 (subq)
- The Homebrew formula has placeholder checksums and fails closed until the 2.6.0 release assets exist.
- `benchmarks/headless_compare/` has a runner and a reporter, and no results. It needs `/dev/kvm` and an API key.
- Recipes were validated against the schemas and ran on an Android 16 emulator.
- `scripts/render_split_demo.py` uses drawtext, then ass/subtitles, then a built-in bitmap font.

### 4.2 contract for Antigravity
Implemented in `apps/droidpath-desktop/src/route-highlight.ts`; `pathComputed` now carries `edgeIds`.
Goal: while a route runs, light it up in the graph view, so the HUD can be recorded for the demo video.
- Input: the existing `hud-event` listener in `apps/droidpath-desktop/src/main.ts`. Its payload is `MacroExecutionEvent`.
- `executionStarted`: clear the old highlight. `stepSettled`: light the edge `report.edgeId`. `completed`: keep the route lit. `failed`: mark the last edge. `awaitingConfirmation`: pulse it in amber.
- Match by `edgeId`, not by `targetHash`: hashes are u64 and lose precision as JavaScript numbers.
- `pathComputed` now carries `edgeIds`, so the whole plan can be shown in advance.
- Visual review: render a real pair of clips with `scripts/render_split_demo.py` in 16:9 and 9:16, and check the overlay on real footage. Check the top of the README and the landing page.

### 5 (claude)
- Green: `cargo fmt`, `cargo clippy --workspace --all-targets -D warnings`, `cargo test --workspace` (161), `pytest -q` (267 passed, 1 skipped), `node --test` (25 passed, 1 skipped), daemon Kotlin tests (62, JDK 17), `scripts/release.sh verify`, `check_claims.py`.
- Live on an Android 16 emulator: typing, tap and swipe with a seed, numbered boxes, media push and cleanup, recovery after a killed daemon and a killed server.
- `pytest -q` uses `target/debug/droidpath-mcp`. If the tool list test fails, that build is old: run `cargo build -p droidpath-mcp`.
- `packages/droidpath-cli/assets/android-daemon.jar` is the 2.6.0 build; the earlier local 2.5.2 file was copied to `Claude outputs/backup-android-daemon-2.5.2-local.jar` (ignored by git).

### 2026-12-14 handoff
- HUD route highlight done.
- Direct input tools are gated.
- All six recipes ran on an Android 16 emulator; the payment and send steps stopped without confirmation.
- 2.6.0 is merged (PR 59), tagged and published on GitHub and PyPI. The Homebrew formula has the real digests.
- Still needs Kirill's accounts: `npm publish`, then `mcp-publisher publish` for the MCP Registry.
- New promo videos are in `launch-video/v2.6/` (local, not in git).
