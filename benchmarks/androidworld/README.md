# AndroidWorld harness for DroidPath

Goal: measure DroidPath against a recognised benchmark with the same model on both sides, so the number answers one question: does the DroidPath observation and action layer help an agent.

Status: runs end to end on a Mac (Apple Silicon, Android Studio emulator `AndroidWorldAvd`, Pixel 6 class, Android 13). One-click launcher: `run_benchmark.command` (stage in `logs/stage.txt`: smoke, pilot, full; reads `ANTHROPIC_API_KEY` from the repo `.env` without printing it; progress in `logs/run.log`). A smoke run of three tasks and a pilot have been executed; see `docs/benchmarks.md` for numbers. Samples this small show direction only, not a ranking.

## Arms

| Arm | Observation and actions | Command |
|---|---|---|
| `droidpath` | DroidPath's nine MCP tools (UI tree, A* routing), Anthropic tool use, one model turn per AndroidWorld step | `--agent droidpath` |
| `m3a_claude` | AndroidWorld's reference M3A agent (screenshot with marks plus accessibility elements), same model through `claude_wrapper.py` | `--agent m3a_claude` |

Use one model id for both arms. AndroidWorld results depend on the whole system (model plus scaffold), so published leaderboard numbers for other agents are not comparable to a tool-layer result.

## Setup (macOS or Linux with acceleration)

1. Follow the AndroidWorld README: AVD named `AndroidWorldAvd` (Pixel 6, API 33), start it from the command line with `-no-snapshot -grpc 8554`.
2. `conda create -n android_world python=3.11.8`, clone `google-research/android_world`, `pip install -r requirements.txt`, `pip install -e .`.
3. `pip install anthropic droidpath`, build or install `droidpath-mcp`, set `ANTHROPIC_API_KEY`.
4. First run only: add `--perform_emulator_setup` to `run_eval.py`.

## Smoke test before the full run

```bash
python run_eval.py --agent droidpath --model <model> --tasks ClockStopWatchRunning --n_task_combinations 1
python run_eval.py --agent m3a_claude --model <model> --tasks ClockStopWatchRunning --n_task_combinations 1
```

Confirmed on the first runs: DroidPath's daemon (UiAutomation) and AndroidWorld's accessibility forwarder cannot run at the same time; with the daemon up, AndroidWorld reports `Could not get a11y tree` and later tasks fail on infrastructure. The harness therefore starts the daemon in `reset()` and stops it after every episode (`end_episode`, `pkill -f DaemonMain`). Other things the launcher handles: Python 3.11 is required, one app's first-run setup may fail (a documented local patch makes that non-fatal), `DROIDPATH_DAEMON_JAR` points at `android-daemon/build/dist/android-daemon.jar` because the jar next to `target/release/droidpath-mcp` was stale and lacked `--connect-retries`, and `ANDROID_SERIAL=emulator-5554` keeps adb away from a physical phone. New models reject the `temperature` parameter, so it is not sent.

Agent traces for DroidPath episodes are saved per run in `runs/<run>/traces/episode_NNN.json`.

## Protocol (fix it before looking at results)

- Suite: `android_world` family, all 116 tasks, `--n_task_combinations 3`, `--task_random_seed 30`, same for both arms.
- Run the DroidPath arm twice: default (safety gate on) and `--auto_confirm`. Report both; the first shows what the gate costs, the second isolates navigation quality.
- Infrastructure failures (emulator crash, adb loss) are rerun and counted separately; never silently dropped.
- Keep the run directories (`runs/<timestamp>`, with `meta.json`) as the raw logs and link them from the report.
- Summarise: `python summarize.py runs/<droidpath-run> runs/<m3a-run> --in_price <usd per M input tokens> --out_price <usd per M output tokens>`.

## What to report

Success rate, median steps, median seconds, mean tokens and cost per episode, weakest task templates, number of safety-gate stops, model id, DroidPath commit, date, emulator image. State plainly that the model and scaffold affect the result.

## Hypotheses to test, not claims

- Fewer tokens and less time per episode for the same model, because the tree is text and A* routing skips intermediate turns.
- Lower success on tasks that need app launch, clipboard, file or camera operations and visual judgement: DroidPath has nine tools, mobile-mcp exposes 35 (see `docs/migrate-from-mobile-mcp.md`). Closing those gaps is plan items 5.4 and 3.x.

## Reference points (other systems, not comparable one to one)

- AndroidWorld paper: best baseline agent M3A 30.6%, humans 80% (arXiv 2405.14573).
- Minitap mobile-use multi-agent system reports 100% on all 116 tasks (arXiv 2602.07787).
- Public leaderboards list many 2026 agents between roughly 70% and 97%; check the current table before quoting (for example the AndroidWorld Google sheet and llm-stats.com).

## Other recognised benchmarks to add later

AndroidDaily (real closed-source apps, arXiv 2605.27761), AndroidLab, MobileMiniWob++ (already inside the AndroidWorld `miniwob` families). Add each as a new harness folder only after the AndroidWorld result exists.
