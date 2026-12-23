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
4. First run only: `run_eval.py --perform_emulator_setup`. It downloads and installs the apps.
5. Check the result, because AndroidWorld only logs a setup step that failed:

```bash
python prepare_apps.py --check
```

```bash
python prepare_apps.py
```

The second command repeats AndroidWorld's own setup for every installed app that has no snapshot. It is free, needs no model, and clears the data of those apps on the emulator. It leaves out `osmand`, whose setup downloads maps; name it with `--apps osmand` to include it. Run one copy at a time: two of them fight over the screen.

AndroidWorld's setup expects every first-run dialog. On an emulator where a dialog was already answered, the app is reported as `FAILED ... Target text "..." not found` although it works. Open the app, check that its main screen appears without a dialog, then save that state:

```bash
python prepare_apps.py --apps contacts --as_is
```

### `/data/data/org.videolan.vlc/app_db does not exist`

VLC creates its database on its first start from the launcher. AndroidWorld does that with `monkey`, which aborts with exit code 251 (`SYS_KEYS has no physical keys`) on emulator images without hardware keys, so VLC is installed but was never opened. The adb shim in `common/device_guard.py` now adds `--pct-syskeys 0`. On an emulator set up before that change, run this once:

```bash
python prepare_apps.py --apps vlc
```

`run_eval.py` stops before the first model call when an app of the chosen tasks has no snapshot. `--allow_unprepared_apps` overrides that; `meta.json` lists the apps under `apps_without_snapshot`.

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
- **Safety gate.** The model's own `confirmed=true` is removed unless `--auto_confirm` is set. With the gate on, a blocked step tells the model that nobody can approve it during the run: it finishes what is not blocked and ends with status `needs_confirmation`. The episode still counts as a failure; `summarize.py` shows how many failures followed a gate stop.
- **Step budget.** AndroidWorld allows `int(10 * task.complexity)` steps (`suite_utils._allocate_step_budget`), one per `agent.step`, i.e. per model turn; a `get_ui_tree` turn counts too, the harness itself spends no step (the first screen is in the goal message). Each turn shows "Step k of N" and the last three get a finish-now warning. AndroidWorld scores an episode 0 when `done` is false at the limit, whatever the phone shows, so on the last step the agent returns `done=True` and the state is checked as it is. The trace marks this with `forced_finish`; count such episodes separately from ones the model ended itself. A question without `task_complete` has no answer and still fails. M3A neither tells its model the limit nor finishes at it; mention this next to a comparison. Traces hold `steps`, `max_steps` and the results of the last turn.
- **Verify before completing.** The prompt asks the model to look at a screen after its last change. If `task_complete(complete)` arrives in the same turn as a state-changing call with no read after it, the loop sends it back once per episode instead of accepting it. Not task-specific; whether it helps has not been measured.
- **Stale coordinates.** The model may send several calls in one turn. When an earlier one moves the target of a later tap (typing opens the keyboard and the dialog jumps), the tap is not sent and the model gets the new position.

## Protocol (fixed before looking at results)

- All 116 tasks, `--n_task_combinations 3`, `--task_random_seed 30`, one model and one effort level for both arms.
- DroidPath arms, reported separately: gate on; `--auto_confirm`; `--auto_confirm --vision`.
- Publish the `--strict` number: episodes lost to exceptions count as failures. Rerun an episode only for a fault of the emulator, and say how many were rerun.
- About 6 templates need pixels (list in RESULTS_2026-12-08.md). They stay in the total; a tree-only subtotal may be shown next to it.
- Keep `meta.json` and the traces of every published run.
- Do not tune the prompt on the tasks being reported. Use a different seed for development. The 8 templates of the 2026-12-23 probe (seed 30) were used to find faults in the tools and the harness, so a later run on them is not independent evidence.
