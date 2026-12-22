# DroidPath strategy: how to show quality without promising a leaderboard place

Written 2026-12-22. Nobody can guarantee a top place in a benchmark, and this document does not. It lists what DroidPath does differently, how each point can be measured cheaply, and what to fix first. Numbers of other projects come from the sources linked in [benchmark-estimate.md](benchmark-estimate.md). Our own numbers are only those with a result file in the repository.

## 0. Facts that frame the plan

- The AndroidWorld leaderboard is saturated: several 2026 systems report 90 to 100% ([benchmark-estimate.md](benchmark-estimate.md) lists sources and caveats). A new entry at 60 to 70% would not stand out in that table, and the official table is archived (see [benchmarks/androidworld/README.md](../benchmarks/androidworld/README.md)).
- We have no valid agent score. The only quotable number is 54 of 54 scripted episodes, which is explicitly not an agent score.
- So the pitch cannot be "highest success rate". It has to be something a table does not show: price per solved task, steps, repeatability, safety and audit trail, local operation. Each of those is measurable, and most of the measuring code already exists.

## 1. What DroidPath does differently, and how to measure each point

| Claim | What exists in the repo | Measure (free or cheap) | Status |
|---|---|---|---|
| Fewer model turns: every action returns the new screen | `tree_hash_changed`, settled results ([RESULTS_scripted.md](../benchmarks/androidworld/RESULTS_scripted.md)) | Model turns per episode, from traces of any run | Mechanism measured; turns per episode with a model **not measured** |
| Compact screen text (tokens per screen) | `benchmarks/free/tree_diff.py`, `free_bench.py` | Tokens per screen against a `uiautomator dump` and against a screenshot, over a fixed set of screens | Script exists; run results for the current build not in the repo |
| Repeat routes without the model (A* over a persistent graph) | Layer 3 router, `shadow_graph.json` | Latency of a replayed route, number of model calls for the second run of the same goal | Latency measured earlier; "model calls saved" **not measured** |
| Determinism and repeatability | Scripted runs, seed 30 | Same task N times, pass rate and variance; for agent runs, the same with temperature fixed | Scripted 54 of 54; agent repeatability **not measured** |
| Safety gate and audit trail | `requires_confirmation`, `secure_screen_active`, JSONL traces, `trace export`, `trace junit` | Scripted hazardous actions must all stop; fraction of destructive steps that reach the device in an agent run | Gate tests exist in the test suite; end-to-end rate in agent runs **not measured** |
| Local first, no screenshots to a cloud | Shadow DOM text only, PII scrubbing, local MCP | Bytes sent to the model per episode; count of screenshots (should be 0 in tree-only mode) | Not measured, easy to log from the tool loop |
| MCP integration for any client | `droidpath-mcp`, SDK, CLI | Time from install to first successful tool call on a clean machine | Not measured |

Cheap additions, each a small script on top of existing traces, none needs a paid model:

1. `trace stats`: from a JSONL trace compute steps, tool errors, confirmation stops, bytes returned per call. The `trace export` command already writes the columns; a stats view is a short addition.
2. A cost report in the harness summary: dollars per episode and per solved episode, from the token counts the tool loop already records (`cost_usd` in `common/tool_loop.py`).
3. A repeatability mode in `oracle_run.py`: run each task K times with identical parameters and report the spread.

## 2. Cheapest path to a strong, reproducible AndroidWorld number

Levers, ordered by how much I expect them to matter. This ordering is a judgment based on the failures seen in the first pilot and on the harness design, not a measured ranking.

1. **Harness correctness first.** The first pilot was invalid because the grader read an empty screen and the history was rewritten. These are fixed, but the loop has not run with a model since. A wrong harness costs more than any other lever. Free check: the existing plumbing tests plus a dry run with a scripted fake model.
2. **Screen tree fidelity.** Checkers read `content_description` and state labels (stopwatch wanted "Pause", the tree showed "Stop"). Free check: `tree_diff.py` on the pilot screens, then fix the daemon mapping where labels are missing.
3. **Verify before complete.** The agent must read the real state (adb-backed settings, list contents) before it declares success. This is a prompt and tool-loop change, testable with the fake-model dry run.
4. **Action primitives.** Launch app, append text, set slider, wait for a label already exist. Gaps show up only in real runs; the audit in [AUDIT_FREE.md](../benchmarks/androidworld/AUDIT_FREE.md) lists the remaining uncertain groups (VLC, OsmAnd, drawing, WebView).
5. **Retries and recovery.** Re-read the screen after a failed tap, scroll-search, dismiss a heads-up notification. Partly built into `android_explore_and_click`.
6. **Model and effort choice.** Probably the largest lever of all, and the only one that costs money to test. Decide after levers 1 to 3, with a capped run (`--max_usd`).
7. **Prompt and caching.** Caching only lowers cost, not success. Prompt tuning must use a different seed from the reported one (protocol in the harness README).

What to claim if there is no top place. Only what is measured and labelled:

- Dollars per solved episode against the screenshot baseline with the same model (the harness already runs both arms).
- Steps and model turns per episode.
- Spread over repeats.
- Share of risky actions that were stopped, with no false pass-through.
- Tokens per screen.

A lower cost at a similar success rate is a real result and is easier to defend than a rank in a saturated table. If DroidPath is cheaper but worse, say so.

## 3. One bold idea: verified recipes compiled from successful traces

Idea: let a model solve a task once, then keep the successful trace as a **recipe** with parameters, checks and an audit trail. Later runs replay the recipe through DroidPath's tools with no model at all, and fall back to the model only when a check fails. Cost per repeat approaches zero, the run is deterministic and every step is logged.

What exists already: the Python SDK has `Macro`, `MacroStep`, `MacroParameter`, `MacroRecorder` (`packages/droidpath-sdk-python/src/droidpath/macros.py`) with validation, parameter substitution and save/load. JSONL traces record every tool call. The router already replays routes without a model.

What is missing, in order of effort:

1. Convert a JSONL trace (or a `MacroRecorder` capture) into a macro, dropping reads and failed steps. Small.
2. Add a postcondition per recipe (a label that must be on screen, or an adb check) so a replay can tell success from drift. Medium; this is the hard part.
3. A replay mode that runs the recipe, runs the check, and on failure hands the goal and current screen to a model. Medium.
4. A benchmark number for it: cost of run 2 to N of the same task against run 1. Free for the replay part, because replays need no model.

Honest limits: recipes fit repeated tasks on a stable app version, not novel goals. AndroidWorld parameters change per episode, so replay needs parameterised steps, and some tasks (answering questions from screen content) are not replayable at all. A recipe approach would not raise the first-run success rate; it lowers the cost and variance of repeats. 
**Status (prototype):** `packages/droidpath-sdk-python/src/droidpath/recipes.py` now covers items 1 to 3: trace compilation (reads, errors and drift steps dropped; traces with a confirmation or secure-screen stop are refused), declarative postconditions (label present or absent, text contains), and a model-free replay with a one-shot fallback and an audit list. It is tested only against fake clients and hand-written traces. What remains: no real-device validation, no measured repeat cost (item 4), no replay of the 18 scripted templates as recipes, and first-run success is not improved. Postcondition quality decides whether replay catches drift, and that is unmeasured.

## 4. What this document does not claim

- No expected rank, no guarantee of a result.
- No cost or success number from a model run, because none exists.
- "Everyone will want DroidPath" is not something a benchmark or a document can establish. A reproducible cost, safety and repeatability result that others can rerun is the strongest honest evidence available.
