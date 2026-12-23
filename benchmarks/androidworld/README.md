# AndroidWorld harness for DroidPath

Question this harness answers: does the DroidPath observation and action layer help an agent, with the same model on both sides?

There is **no valid agent score yet**. The pilot of 2026-12-08 (0 of 20) measured a broken harness, see the correction in [RESULTS_2026-12-08.md](RESULTS_2026-12-08.md). Scripted runs without a model are in [RESULTS_scripted.md](RESULTS_scripted.md).

The official leaderboard is archived since November 2026: it is saturated (several systems report 100%) and takes no new entries. Use this benchmark for comparisons of our own, not for a place in a table. For a live leaderboard see [../mobileworld](../mobileworld/README.md).

## Two kinds of runs

| Run | What it shows | Costs money |
|---|---|---|
| `oracle_run.py` | Scripts that already know the task drive DroidPath, AndroidWorld grades. Finds faults in the tools and the harness. **Not an agent score.** | no |
| `run_eval.py --agent droidpath` | A Claude model with DroidPath tools | yes |
| `run_eval.py --agent m3a_claude` | AndroidWorld's M3A agent (screenshots plus elements) with the same model | yes |

## Dry run of the whole pipeline (free)

`dry_run.py` runs the real `run_eval.py` (suite, DroidPathAgent, ToolLoop, DeviceGuard, `release_for_grading`, `--max_usd`, the three-failures stop, traces, `meta.json`, checkpointer) with a scripted fake model instead of `anthropic.Anthropic`. It reads no API key and bills nothing. **A pass is not an agent score**: the fake model is a few scripts of ours, picked by the goal text, and `meta.json` says `"dry_run": true`.

```bash
export GRPC_ENABLE_FORK_SUPPORT=false
python dry_run.py --scenario mixed    # 2 passes and 3 scripts that fail on purpose; grading must agree
python dry_run.py --scenario budget   # fake usage is $0.045 a turn; --max_usd 0.1 must stop the run
python dry_run.py --scenario outage   # every "API" call fails; the run must stop after 3 episodes
```

Emulator mode needs the setup below (emulator on `emulator-5554`, built `droidpath-mcp`, daemon jar); pass `--droidpath_binary` / `--daemon_jar` when they are not in the default places. The exit code is non-zero when the pipeline does not behave as the scenario promises. Without an emulator, `pytest test_dry_run.py` covers the same scenarios against a stubbed AndroidWorld and a simulated Settings app.

## Setup

1. Follow the AndroidWorld README: AVD `AndroidWorldAvd` (Pixel 6, API 33), started with `-no-snapshot -grpc 8554`.
2. Python 3.11; install `android_world`, then `pip install anthropic` and the SDK from `packages/droidpath-sdk-python`.
3. Build `droidpath-mcp` (release) and `android-daemon/build/dist/android-daemon.jar`.
4. First run only: `run_eval.py --perform_emulator_setup`.

## Commands

```bash
python oracle_run.py --repeats 3
```

```bash
python run_eval.py --agent droidpath --model claude-sonnet-5-5 --tasks ClockStopWatchRunning --max_usd 1
```

```bash
python summarize.py --strict runs/<droidpath-run> runs/<m3a-run>
```

`--max_usd` (default 5) stops the run before the next episode once the estimated spend reaches it. Three infrastructure failures in a row also stop it.

## What the harness takes care of

- **One emulator only.** `common/device_guard.py` pins adb to the emulator and refuses every other serial. Without it DroidPath uses the first adb device, which may be a personal phone. AndroidWorld gets the same adb: its library restarts the shared adb server after any failed command, which drops the connections and port forwards of every other device on the machine.
- **Grading after the daemon.** DroidPath's UiAutomation daemon suspends other accessibility services. After it stops, AndroidWorld's forwarder returns an empty screen *without an error*, so every checker that reads the screen scores 0. `release_for_grading` reconnects it, restores the Wi-Fi state that the reconnect changes, and fails loudly if the screen is still empty.
- **No shared memory.** Each episode starts with an empty navigation graph.
- **Append-only history.** Current models reject or ignore their own thinking blocks if earlier messages change, so old trees are not cut out. Prompt caching covers the repeated part.
- **Safety gate.** The model's own `confirmed=true` is removed unless `--auto_confirm` is set. The prompt says that nobody can confirm in this mode, so a blocked step ends with `task_complete` status `infeasible` and the reason in the reply text.
- **Step budget.** AndroidWorld allows `int(10 * task.complexity)` steps (`suite_utils._allocate_step_budget`), one per `agent.step`, i.e. per model turn; a `get_ui_tree` turn counts too, the harness itself spends no step (the first screen is in the goal message). Each turn shows "Step k of N" and the last three get a finish-now warning. AndroidWorld scores an episode 0 when `done` is false at the limit, whatever the phone shows, so on the last step the agent returns `done=True` and the state is checked as it is. The trace marks this with `forced_finish`; count such episodes separately from ones the model ended itself. A question without `task_complete` has no answer and still fails.
- **Verify before completing.** The prompt asks the model to look at a screen after its last change. If `task_complete(complete)` arrives in the same turn as a state-changing call with no read after it, the loop sends it back once per episode instead of accepting it. Not task-specific; whether it helps has not been measured.

## Protocol (fixed before looking at results)

- All 116 tasks, `--n_task_combinations 3`, `--task_random_seed 30`, one model and one effort level for both arms.
- DroidPath arms, reported separately: gate on; `--auto_confirm`; `--auto_confirm --vision`.
- Publish the `--strict` number: episodes lost to exceptions count as failures. Rerun an episode only for a fault of the emulator, and say how many were rerun.
- About 6 templates need pixels (list in RESULTS_2026-12-08.md). They stay in the total; a tree-only subtotal may be shown next to it.
- Keep `meta.json` and the traces of every published run.
- Do not tune the prompt on the tasks being reported. Use a different seed for development.
