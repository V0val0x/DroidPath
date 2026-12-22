# MobileWorld adapter for DroidPath

**Status: never run on the real benchmark.** MobileWorld needs Linux (or WSL2), Docker and KVM; a Mac cannot run it. The adapter is written against commit `0379388` (2026-11-25) and tested with stubs only. There is no score.

[MobileWorld](https://github.com/Tongyi-MAI/MobileWorld) has 201 tasks: GUI-only 117, user interaction 44, MCP 40. Its leaderboard accepts community results. On 2026-12-15 the best GUI-only entry was 83.76.

## Run

1. Linux host with KVM, Docker and Python 3.12. Install MobileWorld as its README says and start its containers.
2. In the same environment: `pip install anthropic`, plus the SDK from `packages/droidpath-sdk-python`. Build `droidpath-mcp` for Linux and the daemon jar. Set `ANTHROPIC_API_KEY`.
3. Check one task first. `mw eval --help` lists the task filter.

```bash
mw eval --agent_type /path/to/DroidPath/benchmarks/mobileworld/droidpath_agent.py --model_name claude-sonnet-5-5 --llm_base_url unused --max_round 50 --step_wait_time 3 --log_file_root traj_logs/droidpath
```

There is no spending limit in this adapter: MobileWorld starts the episodes. Set a limit on the API key.

| Variable | Default | Meaning |
|---|---|---|
| `DROIDPATH_MW_MAX_ROUND` | 50 | must equal `--max_round`; on the last step the daemon is released before grading |
| `DROIDPATH_MW_VISION` | 1 | the model may ask for a screenshot |
| `DROIDPATH_MW_AUTO_CONFIRM` | 0 | 1 turns the safety gate off; state it in the submission |
| `DROIDPATH_MW_EFFORT` | model default | effort level |
| `DROIDPATH_BINARY`, `DROIDPATH_DAEMON_JAR` | repo build | paths |

## To check on the first real run

- The host can reach the container's emulator through the published adb port, without an authorisation prompt.
- MobileWorld's checkers work after the daemon stops. AndroidWorld's did not, see `../androidworld/README.md`.
- The daemon works on the API 34 x86_64 image.

## Open question for the maintainers, to settle before submitting

DroidPath acts on the device itself, so the trajectory shows `wait` for each step and the real calls are in the `prediction` text. One call such as `android_explore_and_click` may scroll several times, and reading the screen costs no step. The maintainers have to agree that this is comparable with agents limited to 50 single gestures.

## Submit

MobileWorld's `docs/submit.md` describes it: bundle with `site/bundle_trajs.py`, draft the `site/leaderboard.json` entry (category `Agentic`, every model listed, 50 steps, number of runs), open a GitHub issue with both. Submitting is public and needs the owner's approval.
