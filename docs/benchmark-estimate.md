# AndroidWorld pilot: expected result before spending money

Written 2026-12-22. **This is a judgment, not a measurement.** No model has run through the repaired harness, so there is no valid agent score yet (see [benchmarks/androidworld/README.md](../benchmarks/androidworld/README.md)). Nothing here may be quoted as a DroidPath result.

## What the pilot is

The 18 task templates that the scripted runs cover (Wi-Fi, Bluetooth, brightness, stopwatch, timer, contacts, SMS, Markor note and folder, calendar event, expense, camera photo, open app), 3 parameter sets each, seed 30, so 54 episodes. They are among the simpler templates, chosen because they can be scripted. A pilot score on them says nothing about the other 98 templates.

## What we know without a model (free, already measured)

- Scripted policies pass 54 of 54 episodes through DroidPath's tools and are graded by AndroidWorld's own checkers ([RESULTS_scripted.md](../benchmarks/androidworld/RESULTS_scripted.md)). So for these 18 templates the tools, the UI tree and the grader are sufficient. A failure in a paid run will mostly be the model or the prompt, not a missing tool.
- Not an agent score. The scripts know each task in advance.
- The only agent numbers we have (0 of 20 for DroidPath, 17 of 20 for the screenshot baseline, 2026-12-08) come from a broken harness and are invalid.

## What others report (sources, read 2026-12-22)

Numbers are as the sources state them. The sources mix self-reported and imported results, and scaffolds differ, so none of this is like for like.

| Agent | AndroidWorld success | Source |
|---|---|---|
| M3A, original paper (GPT-4 Turbo variant) | 30.6% of 116 tasks; humans 80.0% | [AndroidWorld paper](https://arxiv.org/html/2405.14573v3) |
| UI-TARS (aggregator listing) | 46.6% | [benchmarklist.com](https://benchmarklist.com/benchmarks/androidworld/) |
| Agent S2 (aggregator) | 54.3% | same |
| V-Droid, Llama 8B (aggregator) | 59.5% | same |
| UI-Venus-Navi-72B | 65.9% | [community leaderboard sheet](https://docs.google.com/spreadsheets/d/1cchzP9dlTZ3WXQTfYNhh3avxoLipqHN75v1Tb86uhHo/edit) |
| Claude Code (Opus 4.7), CLI approach | 71.8% | [arXiv 2606.19388](https://www.alphaxiv.org/abs/2606.19388.md) |
| MAI-UI-235B | 76.7% | leaderboard sheet |
| Gemini-2.5-Pro + UI-TARS-1.5 (AgentProg) | 78.0% | leaderboard sheet |
| askui AndroidVisionAgent (Claude Sonnet 4.5 + 4.0), unverified import | 94.8% | [llm-stats / listing via search](https://llm-stats.com/benchmarks/androidworld-sr) |

I did not find numbers for SeeAct or AppAgent that I could verify, so they are left out. Several 2026 papers claim 90 to 100%, so the benchmark is saturated for the best systems. Our own README already says the official leaderboard is archived.

## Expected pilot result (18 templates, 54 episodes, one strong current model)

| Case | Success | Why |
|---|---|---|
| Pessimistic | 20 to 35% | The harness has never run with a valid agent. Prompt and loop faults (declares done without checking, wrong state read, stopwatch and timer fields) repeat what the first pilot showed. |
| Realistic | 50 to 70% | Tools proved sufficient by the scripted runs, tasks are the easy ones, modern models score 70% and more on the full suite with weaker scaffolds. Lost episodes go to timing, text entry, date and time pickers and long forms (calendar, expense). |
| Optimistic | 80 to 90% | Needs a clean first run with the model following the verify-before-complete prompt. |

My single best guess is about 60%. Treat that as a guess with a wide band (the 54 episodes alone give about ±13 points of statistical noise at 60%).

## Main risks of a bad result

1. **Screen parsing.** The tree must show `content_description` and state labels the way the checkers expect. The stopwatch checker wanted "Pause" while the tree showed text "Stop". There is a free tree diff script, but it has not been run against every pilot screen.
2. **Timing.** Actions now wait for a quiet screen (tap 1250 ms median). Slow screens can hit adb timeouts under load.
3. **Text entry.** The `append_text` path in the daemon was built outside the repo; the jars in `dist/` are not rebuilt (memory note of 2026-12-16). A pilot must use a freshly built daemon.
4. **State-checked tasks.** Wi-Fi, Bluetooth and brightness are graded from adb settings. An agent that trusts the status bar fails them.
5. **Safety gate.** With the gate on, a legitimate step such as sending an SMS stops at `requires_confirmation`, and the harness removes the model's own `confirmed=true`. Report gate-on and `--auto_confirm` arms separately, as the protocol says.
6. **Model and price.** Results depend on the model and effort. Prices in `common/tool_loop.py` were set as of 2026-11 and must be checked before a run.

## Not checked without a real run

- Any agent behavior: prompt quality, loop stalls, wrong-screen recovery, refusal and truncation handling in practice.
- Real token use per step, hence real cost.
- Whether the repaired grading path (`release_for_grading`) holds across 54 consecutive episodes.
- Vision-only templates (about 6 of 116) are outside the pilot and outside a tree-only agent.

## Cheap smoke checks on the emulator (no model, no money)

1. `python oracle_run.py --repeats 3` on a freshly built daemon. Expect 54 of 54 again. It catches regressions in tools and grading.
2. `benchmarks/free/tree_diff.py` on the pilot screens: DroidPath tree against `uiautomator dump`, looking for missing `content_desc` and state labels (risk 1).
3. A stubbed-model dry run of `run_eval.py` with a fake client that returns a fixed tool call sequence. It exercises the loop, the budget guard (`--max_usd`) and `release_for_grading` for all 54 episodes without an API call. If it does not exist yet, it is the first thing to write.

## Cost of the pilot (estimate, not measured)

Assumptions: 54 episodes, 15 to 30 model turns each, tool results of about 1 to 2k tokens per turn, prompt cache on, 300 to 800 output tokens per turn. Prices from `common/tool_loop.py` (USD per million tokens: input, output, cache read).

| Model | Price (in / out / cache read) | Per episode | 54 episodes |
|---|---|---|---|
| claude-sonnet-5-5 | 2 / 10 / 0.10 | about $0.15 to $0.60 | about $8 to $32 |
| claude-opus-5-5 | 4 / 20 / 0.20 | about $0.30 to $1.20 | about $16 to $65 |

A figure of $10 per task, mentioned earlier, is far above this arithmetic unless a high thinking effort or screenshots are used. I cannot rule that out without a real run. The harness has a hard cap: `--max_usd` stops new episodes once the estimated spend reaches it, so a first run with `--max_usd 5` on 3 to 5 templates bounds the loss.

## Free checks run on 2026-12-22 (results)

Setup: current `main` (a0d93ac) built outside the repo, daemon jar of 2026-12-16 (it contains the `append_text` change), Android 13 arm64 emulator `AndroidWorldAvd`, AndroidWorld 55ddaf5. A physical phone was attached to the machine and was not touched; the harness pins adb to the emulator.

- **Plumbing tests with a scripted fake model** (`common`, `androidworld/test_droidpath_agent.py`): 25 of 25 passed. This covers the tool loop, the gate, history handling and daemon release. It is not a run through AndroidWorld with a fake model.
- **Scripted oracle on the emulator** (`oracle_run.py --repeats 3`, seed 30): **53 of 54 passed**, 0 infrastructure faults ([results/scripted_2026-12-22.json](../benchmarks/androidworld/results/scripted_2026-12-22.json)). The one failure is the first `CameraTakePhoto` episode on a fresh emulator; the next two passed. I have not diagnosed it, a first-run camera dialog is a guess. Still not an agent score.
- **Tree against `uiautomator dump`** (`tree_diff.py`, three Settings screens): recall 0.938 (Wi-Fi, 1 of 16 labels missing: "Searching for networks…"), 0.947 (Display, "Colors" missing), 1.0 (Bluetooth). Only three screens, so this says little about other apps. The stopwatch screen, where a mismatch was seen before, was not checked here.

What this changes in the estimate: nothing in the range above. It supports the claim that tools and grading hold on this build, and it leaves the agent loop, cost per episode and the stopwatch/timer label question untested. The verdict stands: one capped run before any 54-episode pilot.

## Dry run with a scripted fake model (2026-12-22, later)

`benchmarks/androidworld/dry_run.py` runs the real `run_eval.py` pipeline (suite, DroidPathAgent, tool loop, device guard, grading release, budget guard, checkpointer, `summarize.py`) with a fake model client, on the local emulator, at zero cost. Facts from the run:

- Mixed scenario, 5 episodes: three oracle-style scripts passed (Wi-Fi on, Bluetooth off, add contact), a do-nothing script and a wrong-tap script failed. AndroidWorld's own grading agreed with all five, so a wrong run is graded as wrong.
- Budget guard: with `--max_usd 0.1` and fake usage the run stopped after the first episode. The stop happens before the next episode, so the spend can overshoot the cap by one episode (fake $0.45 against $0.10). With real prices, set the cap with one episode of margin.
- API outage: three failed episodes in a row stopped the run as designed.
- Grading after the daemon release worked in every episode. No harness bug found.
- Seen on the way, not harness bugs: `android_launch_app` and `android_get_ui_tree` sometimes return a status-bar-only tree for a few seconds after launch (a real model needs `android_wait_for` or a retry), and the compact tree sometimes falls back to JSON.

This removes risk 1 of the earlier list for the plumbing only. It says nothing about model behavior, and a passing fake run is not an agent score. The first capped paid run is still needed and needs Kirill's separate go-ahead and a key.

## First capped model run (2026-12-22, ran after Kirill approved a $5 cap)

Setup: `run_eval.py --agent droidpath --model claude-sonnet-5-5 --tasks SystemWifiTurnOn,SystemBluetoothTurnOff,ContactsAddContact --n_task_combinations 1 --task_random_seed 30 --max_usd 5`, safety gate on, no vision, default effort, DroidPath a0d472d, AndroidWorld 55ddaf5, local Android 13 emulator. One episode per task. The API key came from the project's git-ignored `.env`; it is in no log or result file.

| Result | Value |
|---|---|
| Success | 3 of 3 (Wi-Fi on, Bluetooth off, add contact), graded by AndroidWorld's checkers |
| Median steps | 6 |
| Median time per episode | 39 s |
| Total estimated spend | $0.12 (about $0.04 per episode), against the $5 cap |

How to read it: this is **3 easy episodes, one parameter set each**. It shows that the repaired loop, the tools and the grading work end to end with a real model, and that the cost per easy episode is cents, not dollars. It does not show a success rate: with 3 episodes the 95% interval for "3 of 3" is roughly 29 to 100%. The spend is the harness's own estimate from token counts and the prices in `common/tool_loop.py`, not a bill; per-episode cost was not stored in the summary ("n/a"), and only 2 of 3 episode trace files were written (not investigated). The baseline arm (screenshot agent with the same model) was not run, so there is no comparison.

Updated estimate for the 54-episode pilot: the first run moves the pessimistic end up (the loop is not broken) and the cost estimate down by an order of magnitude on these task types (cents per episode; the earlier table of $0.15 to $0.60 per episode looks too high for easy templates, 54 episodes would then be a few dollars on Sonnet, to be confirmed). Success: I now put the realistic band at 60 to 85% on these 18 templates, with the harder ones (calendar, expense, timer, camera) still the likely losses. Still a judgment. A reasonable next step is the 54-episode pilot at `--max_usd 15` with the baseline arm on the same tasks, which is a decision for Kirill.

## Pilot results (2026-12-22, ran after Kirill approved a $15 cap)

Setup: claude-sonnet-5-5 for both arms, seed 30, 18 task templates (the ones with scripted policies) x 3 parameter sets, local Android 13 emulator, DroidPath a0d472d, AndroidWorld 55ddaf5, default effort, safety gate on for DroidPath, no vision. DroidPath arm: `--max_usd 5`. Screenshot arm: AndroidWorld's M3A agent with the same model, `--max_usd 8`. Run directories are outside the repository; the summary numbers below come from `summarize.py --strict` and a read of the episode result files.

| Arm | Episodes | Success | 95% interval (Wilson) | Median steps | Median time | Estimated spend |
|---|---:|---:|---|---:|---:|---:|
| DroidPath | 54 of 54 | 50 of 54 = 92.6% | about 82 to 97% | 6 | 39 s | $2.16 (about $0.04 per episode) |
| M3A screenshots | 27 of 54 (stopped by its cap) | 27 of 27 | about 87 to 100% | not extracted | not extracted | $8.29 (about $0.31 per episode) |

Total spend of the pilot by the harness's estimate: $10.45, plus $0.12 of the earlier 3-episode trial. The M3A arm crossed its $8 cap by $0.29 (the cap is checked between episodes) and stopped as designed; I did not rerun it. The spend figures are token-count estimates with the prices in `common/tool_loop.py`, not a bill.

What the numbers support:

- **DroidPath: 92.6% on these 18 easy templates**, 54 episodes, no episode lost to infrastructure. 16 of the 18 templates passed 3 of 3 (48 of 48 episodes), including clock, contacts, Markor, calendar, expense, camera, SMS, Wi-Fi and Bluetooth. The 4 failures are all brightness: `SystemBrightnessMax` 1 of 3 and `SystemBrightnessMin` 1 of 3.
- **Cost**: about 7 times cheaper per episode than the screenshot agent on the same model (about $0.04 against $0.31), measured over different episode sets (all 54 against the first 27), so read it as an order of magnitude, not an exact ratio. Both numbers are estimates.
- **Success is not different from the screenshot arm** on the 27 episodes both ran (27 of 27 for both: Camera, Clock x3, Contacts x2, Expense, Markor x2, in alphabetical order, the easier half). The comparison on the harder half does not exist because the screenshot arm was stopped.

What it does not support:

- It is not an AndroidWorld score. It covers 18 of 116 templates, chosen because they can be scripted, which are among the simpler ones. Do not compare it with the leaderboard rows quoted above.
- The screenshot arm is incomplete. No statement about DroidPath being better or worse on success is justified.
- One seed, one model, one effort level, one emulator image.

Brightness failures, cause found afterwards (see the addendum below): not the slider. The 4 DroidPath episodes ended at the 10-step limit without calling `task_complete`, which AndroidWorld scores as 0.

Revised view of the earlier estimate: the realistic band of 60 to 85% in the section above was too low for these 18 templates; the measured 92.6% sits above it (the measured value is inside the optimistic range). For the full 116-template suite no estimate is justified from this run.

Next steps, all cheap: (1) reproduce and fix brightness without a model; (2) finish the screenshot arm on the remaining 27 episodes at about $8 to get a like-for-like comparison, which needs a new decision from Kirill; (3) extend the template set beyond the 18 scriptable ones, where failures will be more informative.

### Addendum: brightness fix and the finished screenshot arm (2026-12-23)

**Brightness root cause and fix** (commit dc912de on `main`; reproduced on the emulator without a model). The slider tool reached the target in 16 of 16 calls from 8 different starting values, so the slider was not the problem. All 4 failed DroidPath episodes ended at the 10-step limit without `task_complete`. In those episodes the notification shade stayed open after `android_launch_app` returned "launched", which cost about 2 steps (reproduced in 6 of 6 launches over an open shade), and one more step was lost because the slider lookup by `content_desc` found nothing when the label is stored as text. The fix closes a covering shade on launch and lets `android_set_slider` fall back from `content_desc` to text. Not yet re-run with a model, so the effect on the success rate is unmeasured; by the subagent's count two of the four episodes would have finished within 9 steps. The pilot episodes above ran on a0d472d, before this fix. Still open: the daemon does not expose a slider's real value, so the tool cannot report it to the model (needs a Kotlin change).

**Screenshot arm (M3A, same model), resumed from its checkpoint with `--max_usd 9`:** it stopped by that cap after 52 of the 54 episodes (the two missing are `SystemWifiTurnOn` episodes). Estimated spend $8.29 + $9.16 = $17.45, about $0.34 per episode.

| Arm | Episodes | Success | 95% interval (Wilson) | Median steps | Median time | Est. spend per episode |
|---|---:|---:|---|---:|---:|---:|
| DroidPath | 54 | 50 of 54 = 92.6% | about 82 to 97% | 6 | 39 s | about $0.04 |
| M3A screenshots | 52 | 46 of 52 = 88.5% | about 77 to 95% | 7 | 60 s | about $0.34 |

- Both arms passed every episode of 16 templates (the M3A run missing two of the Wi-Fi-on ones) and both failed brightness: DroidPath 2 of 6, M3A 0 of 6. Without the two brightness templates: DroidPath 48 of 48, M3A 46 of 46.
- **Success difference is not distinguishable**: 92.6% against 88.5% on 54 against 52 episodes, with overlapping intervals and the same two failing templates.
- **Cost difference is large**: about 8 times per episode in these estimates (token-count estimates, not bills), and DroidPath was faster (median 39 s against 60 s) with one step fewer in the median.
- Spend over the whole pilot by the harness's estimate: $2.16 (DroidPath) + $17.45 (M3A) + $0.12 (earlier trial) = about $19.7. That is above the $15 cap of the first approval; the extra $9 for finishing the screenshot arm was approved separately by Kirill after topping up the API balance.

Caveats that stay: 18 easy templates of 116, one seed, one model, one emulator image, no leaderboard comparison.

## Probe on harder templates (2026-12-23, after Kirill approved a $5 cap)

Setup: DroidPath arm only, claude-sonnet-5-5, safety gate on, no vision, default effort, code at 8a24e39 (includes the brightness fix dc912de), seed 30, one episode per template, `--max_usd 5`, local emulator. Eight templates outside the earlier 18, chosen from different categories, with no template that needs an image as input.

| Template (category) | Result | Steps (model turns) | Cause when it failed |
|---|---|---:|---|
| NotesTodoItemCount (information retrieval, Joplin) | pass | 7 | |
| RecipeAddMultipleRecipes (data entry, Broccoli) | pass | 18 | |
| SimpleCalendarAddRepeatingEvent (calendar) | pass | 14 | |
| SportsTrackerTotalDistanceForCategoryOverInterval (retrieval, OpenTracks) | pass | 20 | |
| ExpenseDeleteMultiple (deletion) | fail | 5 | **Safety gate.** The destructive tap on the delete button returned `requires_confirmation`; the model, which cannot confirm with the gate on, ended with "infeasible". The task itself asks for the deletion. Expected with the gate on; the arm with `--auto_confirm` was not run. |
| FilesMoveFile (file manager) | fail | 20 | **Tool fault, then the step limit.** DroidPath's taps had no effect on the file list, so the folder never opened. See the root causes below. |
| MarkorMergeNotes (Markor) | fail | 14 | **Agent.** The merged text was right, but the note was saved as `mIObBbo4.md`; the goal names it `mIObBbo4`. See the root causes below. |
| VlcCreatePlaylist (VLC) | not counted | | **Infrastructure.** VLC's database folder `/data/data/org.videolan.vlc/app_db` does not exist on this emulator image, so the task could not be initialised (AndroidWorld logged the exception and skipped it). Excluded. |

Result: **4 of 7 valid episodes passed**; with one episode per template this is a probe, not a rate (95% interval roughly 25 to 84%). Estimated spend: **$0.62** for the whole probe, about $0.09 per valid episode, more than the easy templates ($0.04) as expected from the longer episodes. No episode was rerun.

What this suggests, with low confidence:

- The 92.6% on the easy 18 does not carry over. On harder templates, expect roughly half passing, with losses from the confirmation gate (deletions), the step limit and wrong final states.
- The gate costs successes on tasks that ask for destructive steps. Report gate-on and `--auto_confirm` numbers separately, as the harness protocol says.
- One of the three failures was a DroidPath fault (see below), one the gate, one the agent.

Root causes, found afterwards from the traces and with scripts on the emulator (no model, no cost):

- **FilesMoveFile.** AndroidWorld allows 10 steps per point of complexity, here 20, and the episode used all 20. Every tap on a folder left the screen unchanged, because the daemon sent touches without the finger tool type and the file manager's list ignores those. The same scripted steps fail with the old daemon and pass AndroidWorld's checker with the fixed one.
- **MarkorMergeNotes.** Markor's dialog has a separate extension field that holds `.md`; the model left it. The checker looks for the exact name. A script that clears the field passes, the same script with `.md` fails. The model also lost 4 turns because it sent a tap together with the typing, and the keyboard had moved the button; the harness now holds such a tap back. `android_type_text` could not empty a field either; it can now.
- **ExpenseDeleteMultiple.** The gate blocked the tap on `btn_delete`. Its message told the model to ask the user in chat, which a benchmark run does not have. The gate stays on; the harness now says that nobody can approve and records the episode as `needs_confirmation`. It still counts as a failure.
- **VlcCreatePlaylist.** VLC had never been opened on this emulator, because `monkey` aborts on images without hardware keys. No app had the snapshot that AndroidWorld restores before an episode, so earlier runs here, this probe included, started from the state the previous episode left behind. `prepare_apps.py` repairs both; both VLC templates now initialise. No model has run on them yet.

Estimate for the full 116-template suite (3 parameter sets each, 348 episodes), as a judgment from 54 easy and 7 harder episodes plus the published context:

- Cost: DroidPath arm on Sonnet roughly $0.04 to $0.10 per episode, so about $15 to $35 for 348 episodes; one episode per template (116) is about $5 to $12. A screenshot arm at about $0.34 per episode would cost about $120 for 348 episodes, so a full comparison is expensive. These are extrapolations from small samples.
- Success: if easy templates (about a fifth of the suite) keep about 90% and the rest behave like this probe (about 55%), the full-suite figure lands around 55 to 70%, lower if the roughly 13 vision-dependent templates stay unsolved and the gate is on. The band is wide because the probe is 7 episodes.
- Leaderboard: the official table is archived and saturated (see the section on published numbers above), so a result in that range would not place near the top and cannot be entered; it could still be published as our own measurement with the setup stated.

## Verdict

Do not spend on the full 54-episode pilot yet. The expected result is not "certain failure": the tools are proven, and a realistic outcome is around 50 to 70% on easy templates. But the harness has never produced a valid agent run, so the first paid run is mostly a test of our own loop. Cheaper order:

1. Run the three free smoke checks above and fix what they show.
2. Then one capped run (`--max_usd 5`, Sonnet, 3 to 5 templates, gate on) to see the real cost per episode and the first real failure modes.
3. Only after that decide on the 54-episode pilot and its budget.

Whatever the result, it is a result on 18 easy templates and must be labelled so. It will not be comparable to full-suite leaderboard entries.
