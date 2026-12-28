# Ready-to-Run Paid Benchmark Playbook

Everything is verified locally at **$0.00 cost** so the paid API run succeeds on the first attempt.
Run the free pre-flight first:

```bash
./benchmarks/preflight_paid_runs.sh
```

## Target benchmarks

| Benchmark | Public Leaderboard? | Platform | Model / Goal | Estimated API Spend |
| --- | --- | --- | --- | --- |
| **1. Community Leaderboard — Cloud Frontier** (`local_llm_eval` + `safety_benchmark`) | DroidPath repo ([`benchmarks/leaderboard/`](leaderboard/README.md)) | macOS / Linux / Windows (no device) | Close the `TBD` Cloud Frontier row (18 tool-call scenarios + 10 Bank-Drain safety scenarios) | ~$0.15 – $0.50 |
| **2. AndroidWorld A/B** (`DroidPath` vs `M3A`) | Archived (self-comparison only; Nov 2026) | macOS / Linux + `AndroidWorldAvd` emulator | Same model, seed `30`, `screen_diff` + `android_batch_actions` enabled in `ToolLoop` | Pilot (10 tasks): `<= $5` (`--max-usd 5`) |
| **3. MobileWorld** (`Tongyi-MAI/MobileWorld`, 201 tasks) | **Yes — live public leaderboard** (GUI-only top entry: `83.76%` as of 2026-12-15) | Linux / WSL2 + KVM + Docker | Beat GUI-only `83.76%` with hybrid Shadow DOM + vision fallback | Set an API key spend cap before running |

## Exact commands

### 1) Cloud Frontier row (no device needed)

```bash
export OPENAI_API_KEY="sk-..."
python3 benchmarks/local_llm_eval/eval.py \
  --base-url https://api.openai.com/v1 \
  --model gpt-4.1 \
  --api-key "$OPENAI_API_KEY"
python3 benchmarks/safety_benchmark/run_safety_bench.py \
  --base-url https://api.openai.com/v1 \
  --model gpt-4.1 \
  --api-key "$OPENAI_API_KEY"
```

### 2) AndroidWorld A/B Pilot (10 tasks, spend-capped)

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
./benchmarks/androidworld/run_winning.sh --mode pilot --max-usd 5
```

Full suite (116 tasks × 3 combinations, seed `30`):

```bash
./benchmarks/androidworld/run_winning.sh --mode full --max-usd 40
```

### 3) MobileWorld Live Leaderboard (Linux + KVM + Docker)

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
./benchmarks/mobileworld/run_mobileworld.sh
```

Submission checklist (after run finishes):
1. Bundle trajectories with MobileWorld's `site/bundle_trajs.py`.
2. Draft the `site/leaderboard.json` entry (category `Agentic`, exact model name, `50` steps, number of runs, safety gate setting).
3. Open a GitHub issue on `Tongyi-MAI/MobileWorld` after owner review — include the open question from [`benchmarks/mobileworld/README.md`](mobileworld/README.md) on step mapping.
