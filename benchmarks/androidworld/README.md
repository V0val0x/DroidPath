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
- **Safety gate.** The model's own `confirmed=true` is removed unless `--auto_confirm` is set.

## Protocol (fixed before looking at results)

- All 116 tasks, `--n_task_combinations 3`, `--task_random_seed 30`, one model and one effort level for both arms.
- DroidPath arms, reported separately: gate on; `--auto_confirm`; `--auto_confirm --vision`.
- Publish the `--strict` number: episodes lost to exceptions count as failures. Rerun an episode only for a fault of the emulator, and say how many were rerun.
- About 6 templates need pixels (list in RESULTS_2026-12-08.md). They stay in the total; a tree-only subtotal may be shown next to it.
- Keep `meta.json` and the traces of every published run.
- Do not tune the prompt on the tasks being reported. Use a different seed for development.
