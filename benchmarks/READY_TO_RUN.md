# Ready-to-Run Paid Benchmark Playbook (Live Leaderboards Only)

AndroidWorld's official leaderboard is archived/saturated (since Nov 2026), so **we do not spend API budget running it**.
This playbook focuses strictly on live, open-submission benchmarks where DroidPath can win a verifiable top spot on the first try.

Run the **$0.00 pre-flight** first:

```bash
./benchmarks/preflight_paid_runs.sh
```

## Live target benchmarks

| Benchmark | Public Leaderboard? | Platform | Goal | Estimated API Spend |
| --- | --- | --- | --- | --- |
| **1. MobileWorld** (`Tongyi-MAI/MobileWorld`, 201 tasks: 117 GUI-only, 44 User-Int, 40 MCP) | **Yes — live & accepting submissions** (`Agentic` category; `Qwen-UI-Agent` ~82.1% overall / `83.76%` GUI-only in repo snapshot) | Linux / WSL2 + KVM + Docker (e.g., short-lived Ubuntu 24.04 KVM VM) | Hybrid Shadow DOM (`screen_diff` + `android_batch_actions`) + vision fallback (`DROIDPATH_MW_VISION=1`) | Set an API key spend cap before running |
| **2. Community Leaderboard — Cloud Frontier** (`local_llm_eval` + `safety_benchmark`) | DroidPath repo ([`benchmarks/leaderboard/`](leaderboard/README.md)) | macOS / Linux / Windows (no device) | Close the `TBD` Cloud Frontier row (18 tool-call scenarios + 10 Bank-Drain safety scenarios) | ~$0.15 – $0.50 |

## 1) MobileWorld (Primary Public Leaderboard)

Requires a **Linux/WSL2 host with KVM + Docker** (a `GEMINI_API_KEY` from AI Studio only calls Gemini models — it cannot provision Google Cloud VMs; for GCP use `gcloud auth login` with a billing/trial account and create an `n2-standard-8` VM with `--enable-nested-virtualization`).

Bootstrap a fresh Ubuntu 24.04 KVM VM in one command:

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/benchmarks/mobileworld/setup_ubuntu_kvm.sh | bash
```

Then run using **`GEMINI_API_KEY`** (defaults to `gemini-3.1-pro-preview` with multimodal vision fallback via `OpenAICompatClient`), or `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`:

```bash
export GEMINI_API_KEY="AIza..."
export DROIDPATH_MW_VISION=1         # hybrid Shadow DOM + vision fallback for images/canvas
export DROIDPATH_MW_AUTO_CONFIRM=0   # set 1 only if disclosed in submission notes

# Full 201-task evaluation (add --help or task filters for a smoke test first)
./benchmarks/mobileworld/run_mobileworld.sh
```

Prepare the official `Tongyi-MAI/MobileWorld` submission bundle and `site/leaderboard.json` entry:

```bash
python3 benchmarks/mobileworld/prepare_submission.py \
  --traj-dir traj_logs/droidpath \
  --model "DroidPath + claude-sonnet-5-5" \
  --gui-only <SCORE> --user-int <SCORE> --mcp <SCORE> \
  --out-json /tmp/droidpath_mobileworld_entry.json
```

Then run the printed `uv run python site/bundle_trajs.py ... --with-screenshots` command inside `MobileWorld`, review the open question on step mapping in [`benchmarks/mobileworld/README.md`](mobileworld/README.md), and open an issue/PR on `Tongyi-MAI/MobileWorld` with the bundle and JSON snippet.

## 2) Cloud Frontier Row (No Device Needed, ~$0.15–$0.50)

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
