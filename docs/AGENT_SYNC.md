# Agent sync: DroidPath v2.6.0

Shared board for Claude, SubQ (through OpenCode) and Antigravity. Read it before you start and update it after every sub-stage.

Rules: never touch files locked by another agent or somebody else's uncommitted changes. Claude works on `feat/claude-v2.6`. Nobody pushes to `main` without Kirill's command. Commit with explicit paths (`git commit -- <paths>`), because the index holds staged files that belong to other work.

## Stages

| Stage | Owner | Status | Locked Files |
|---|---|---|---|
| 1.1 Consistency audit | SubQ | DONE:subq | none |
| 1.2 Core gaps in launch_app / wait_for / set_slider | Claude | IN_PROGRESS:claude | `crates/droidpath-core/src/mcp/protocol.rs`, `crates/droidpath-core/tests/agentic_v23_tests.rs`, `packages/droidpath-sdk-python/**` |
| 1.3 Storefront sync | SubQ | TODO | `README.md`, `README_RU.md`, `docs/benchmarks.md`, `docs/relay.md`, `docs/comparison.md`, `schemas/*.json` |
| 2.1 Onboarding design | Claude | TODO | none |
| 2.2 Onboarding files and packaging | SubQ | TODO | `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, `packaging/**`, `packages/droidpath-cli/**` except `assets/android-daemon.jar` |
| 3.1 export-test, auto_vision_fallback, natural_timing, push_media | Claude | TODO | `crates/droidpath-core/**`, `android-daemon/src/**`, `packages/droidpath-sdk-python/**` |
| 3.2 Tests, recipes, benchmark skeleton | SubQ | TODO | `recipes/**`, new files only in `benchmarks/` |
| 4.1 Demo renderer and launch kit | SubQ | TODO | `scripts/render_split_demo.py`, `docs/launch/**`, `docs/good_first_issues.md` |
| 4.2 A* route highlight in the Desktop HUD, visual review | Antigravity | TODO | `apps/droidpath-desktop/**` |
| 5 Verification | Claude | TODO | none |

## Uncommitted work that predates this branch (do not touch)

`.gitignore`, the staged files in `benchmarks/androidworld/`, `packages/droidpath-cli/assets/android-daemon.jar`, `_design-shots/`, `docs/superpowers/plans/2026-12-09-viral-videos.md`, `repomix-output.xml`.

## Handoff Notes

### 1.1 (subq)
- `android_type_text` over the relay is already described correctly everywhere except the historical 2.5.0 changelog entry, which stays as history.
- No `(next release)` markers are left outside the changelog and the roadmap.
- `launch_app`, `wait_for` and `set_slider` exist in Rust, all schemas and the SDK. Missing: a Rust test for `set_slider` and dedicated Python tests for all three.
- The old in-process cache figure has no log, and `scripts/check_claims.py` forbids it. The measured figure is 37.68 ms for a full RPC.
