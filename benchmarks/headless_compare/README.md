# Headless two-arm comparison

Compare DroidPath with a pure-vision VLM on the same AndroidWorld suite, in a
headless Docker emulator, with the same model id for both arms.

No result exists yet. This folder only has the runner, the reporter and their
tests. Nothing here has produced a number, and there is no report to quote.

## Prerequisites

- `docker` with Compose v2
- `/dev/kvm` (Linux host, or a VM with nested virtualisation)
- `ANTHROPIC_API_KEY` in the environment
- The AndroidWorld Python environment described in
  `benchmarks/androidworld/README.md` (`android_world`, `anthropic`, `droidpath`)

`run.py` checks `docker`, `/dev/kvm` and `ANTHROPIC_API_KEY` before it starts and
names what is missing.

## Run

```bash
# See the exact commands without starting anything.
python benchmarks/headless_compare/run.py --dry-run --model <model-id>

# Start the emulator, run both arms, stop the emulator.
python benchmarks/headless_compare/run.py --model <model-id> --n-task-combinations 1
```

Useful options: `--tasks` (comma separated task templates), `--task-random-seed`,
`--console-port`, `--output-dir`, `--keep-compose`.

The runner starts `docker compose -f docker-compose.headless.yml up -d --wait`,
then calls `benchmarks/androidworld/run_eval.py` once with `--agent droidpath`
and once with `--agent m3a_claude`. Both calls get the same `--model`. Runs land
in `runs/<timestamp>/<arm>` by default, so they stay inside this folder.
`--keep-compose` leaves the emulator up for a second run.

## Report

Prices are USD per million tokens and are required. There is no default.

```bash
python benchmarks/headless_compare/report.py runs/<stamp>/droidpath runs/<stamp>/m3a_claude \
  --in-price <usd per M input tokens> --out-price <usd per M output tokens> \
  --json-out report.json --md-out report.md
```

The table has Success Rate, Latency, Tokens and Cost, plus n, the model id, the
DroidPath commit and the date. The JSON has the same data per arm.

- A value that was not recorded prints `no data`, never `0`.
- The pure-vision arm often has no token data, so its Tokens and Cost cells are
  `no data` unless your API logs provide them.
- Different model ids or different task sets between the two arms are an error,
  not a comparison.

## Input format

`report.py` reads what `run_eval.py` writes: `meta.json` plus one JSON file per
episode from AndroidWorld's `IncrementalCheckpointer`. It is stdlib only and
does not import `android_world`. Episodes with `exception_info` are excluded
from the metrics and counted separately.

## Tests

```bash
python -m pytest -q benchmarks/headless_compare/test_report.py
```
