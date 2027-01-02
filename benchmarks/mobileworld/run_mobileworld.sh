#!/usr/bin/env bash
set -euo pipefail

# Turnkey runner for the live public MobileWorld leaderboard (Tongyi-MAI/MobileWorld).
# Supports GEMINI_API_KEY (recommended), ANTHROPIC_API_KEY, or OPENAI_API_KEY.
# Requires a Linux/WSL2 host with KVM, Docker, Python 3.12, and MobileWorld installed.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AGENT_PY="$REPO_ROOT/benchmarks/mobileworld/droidpath_agent.py"
MAX_ROUND="${MAX_ROUND:-50}"
STEP_WAIT="${STEP_WAIT:-3}"
LOG_ROOT="${LOG_ROOT:-traj_logs/droidpath}"

if [[ -z "${MODEL:-}" ]]; then
  if [[ -n "${GEMINI_API_KEY:-}" ]]; then
    # Default to Flash (~7x cheaper than gemini-3.1-pro-preview); override MODEL=gemini-3.1-pro-preview if needed.
    MODEL="gemini-2.5-flash"
  elif [[ -n "${ANTHROPIC_API_KEY:-}" ]]; then
    MODEL="claude-sonnet-5-5"
  else
    MODEL="gpt-4.1"
  fi
fi

if [[ -z "${GEMINI_API_KEY:-}" && -z "${ANTHROPIC_API_KEY:-}" && -z "${OPENAI_API_KEY:-}" ]]; then
  echo "ERROR: Set GEMINI_API_KEY, ANTHROPIC_API_KEY, or OPENAI_API_KEY (with a spend cap)." >&2
  exit 1
fi

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: MobileWorld requires Linux (or WSL2) with KVM + Docker. Current OS: $(uname -s)" >&2
  exit 1
fi
[[ -e /dev/kvm ]] || { echo "ERROR: /dev/kvm not found. Enable KVM virtualization." >&2; exit 1; }
command -v docker >/dev/null || { echo "ERROR: docker not found." >&2; exit 1; }
command -v mw >/dev/null || { echo "ERROR: 'mw' CLI not found. Install Tongyi-MAI/MobileWorld first." >&2; exit 1; }

LLM_BASE_URL="${LLM_BASE_URL:-unused}"
if [[ -n "${GEMINI_API_KEY:-}" && "$MODEL" == gemini* && "$LLM_BASE_URL" == "unused" ]]; then
  LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai"
fi

export DROIDPATH_MW_MAX_ROUND="$MAX_ROUND"
export DROIDPATH_MW_VISION="${DROIDPATH_MW_VISION:-1}"
export DROIDPATH_MW_AUTO_CONFIRM="${DROIDPATH_MW_AUTO_CONFIRM:-0}"
export DROIDPATH_MW_MAX_PROMPT_TOKENS="${DROIDPATH_MW_MAX_PROMPT_TOKENS:-1500000}"
export DROIDPATH_MW_COMPACT_HISTORY="${DROIDPATH_MW_COMPACT_HISTORY:-1}"
export DROIDPATH_MW_MAX_USD="${DROIDPATH_MW_MAX_USD:-2.0}"
export DROIDPATH_MW_MAX_ERRORS="${DROIDPATH_MW_MAX_ERRORS:-3}"
export DROIDPATH_BINARY="${DROIDPATH_BINARY:-$REPO_ROOT/target/release/droidpath-mcp}"
if [[ -z "${DROIDPATH_DAEMON_JAR:-}" ]]; then
  if [[ -f "$REPO_ROOT/android-daemon/build/dist/android-daemon.jar" ]]; then
    DROIDPATH_DAEMON_JAR="$REPO_ROOT/android-daemon/build/dist/android-daemon.jar"
  else
    DROIDPATH_DAEMON_JAR="$REPO_ROOT/packages/droidpath-cli/assets/android-daemon.jar"
  fi
fi
export DROIDPATH_DAEMON_JAR

echo "=== Running MobileWorld eval: model=$MODEL base=$LLM_BASE_URL max_round=$MAX_ROUND max_usd=$DROIDPATH_MW_MAX_USD max_errors=$DROIDPATH_MW_MAX_ERRORS vision=$DROIDPATH_MW_VISION auto_confirm=$DROIDPATH_MW_AUTO_CONFIRM ==="
exec mw eval \
  --agent_type "$AGENT_PY" \
  --model_name "$MODEL" \
  --llm_base_url "$LLM_BASE_URL" \
  --max_round "$MAX_ROUND" \
  --step_wait_time "$STEP_WAIT" \
  --log_file_root "$LOG_ROOT" \
  "$@"
