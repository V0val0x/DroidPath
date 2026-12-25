#!/usr/bin/env bash
set -euo pipefail

# Turnkey runner for the live public MobileWorld leaderboard (Tongyi-MAI/MobileWorld).
# Target to beat (GUI-only, as of 2026-12-15): 83.76%.
# Requires a Linux/WSL2 host with KVM, Docker, Python 3.12, and MobileWorld installed.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AGENT_PY="$REPO_ROOT/benchmarks/mobileworld/droidpath_agent.py"
MODEL="${MODEL:-claude-sonnet-5-5}"
MAX_ROUND="${MAX_ROUND:-50}"
STEP_WAIT="${STEP_WAIT:-3}"
LOG_ROOT="${LOG_ROOT:-traj_logs/droidpath}"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: MobileWorld requires Linux (or WSL2) with KVM + Docker. Current OS: $(uname -s)" >&2
  exit 1
fi
[[ -e /dev/kvm ]] || { echo "ERROR: /dev/kvm not found. Enable KVM virtualization." >&2; exit 1; }
command -v docker >/dev/null || { echo "ERROR: docker not found." >&2; exit 1; }
command -v mw >/dev/null || { echo "ERROR: 'mw' CLI not found. Install Tongyi-MAI/MobileWorld first." >&2; exit 1; }
if [[ -z "${ANTHROPIC_API_KEY:-}" ]]; then
  echo "ERROR: ANTHROPIC_API_KEY is not set. Set a spend cap on the API key before running." >&2
  exit 1
fi

export DROIDPATH_MW_MAX_ROUND="$MAX_ROUND"
export DROIDPATH_MW_VISION="${DROIDPATH_MW_VISION:-1}"
export DROIDPATH_MW_AUTO_CONFIRM="${DROIDPATH_MW_AUTO_CONFIRM:-0}"
export DROIDPATH_BINARY="${DROIDPATH_BINARY:-$REPO_ROOT/target/release/droidpath-mcp}"
export DROIDPATH_DAEMON_JAR="${DROIDPATH_DAEMON_JAR:-$REPO_ROOT/android-daemon/build/dist/android-daemon.jar}"

echo "=== Running MobileWorld eval: model=$MODEL max_round=$MAX_ROUND vision=$DROIDPATH_MW_VISION auto_confirm=$DROIDPATH_MW_AUTO_CONFIRM ==="
exec mw eval \
  --agent_type "$AGENT_PY" \
  --model_name "$MODEL" \
  --llm_base_url unused \
  --max_round "$MAX_ROUND" \
  --step_wait_time "$STEP_WAIT" \
  --log_file_root "$LOG_ROOT" \
  "$@"
