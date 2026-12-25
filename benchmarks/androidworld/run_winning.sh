#!/usr/bin/env bash
set -euo pipefail

# Turnkey A/B runner for AndroidWorld (DroidPath vs M3A on the same model and seed).
# Usage:
#   ./run_winning.sh --dry-run            # $0.00 pipeline check with scripted fake model
#   ./run_winning.sh --mode pilot         # 10-task A/B pilot (--max_usd 5)
#   ./run_winning.sh --mode full          # full 116-task x 3 combinations (--seed 30)

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AW_DIR="$REPO_ROOT/benchmarks/androidworld"
PYTHON="${PYTHON:-/Users/kirillzaitsev/droidpath_bench/venv311/bin/python}"
MODEL="${MODEL:-claude-sonnet-5-5}"
MAX_USD="${MAX_USD:-5}"
SERIAL="${SERIAL:-emulator-5554}"
SEED="${SEED:-30}"
MODE="pilot"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --mode) MODE="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --max-usd) MAX_USD="$2"; shift 2 ;;
    --serial) SERIAL="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

export GRPC_ENABLE_FORK_SUPPORT=false

MCP_BIN="$REPO_ROOT/target/release/droidpath-mcp"
DAEMON_JAR="$REPO_ROOT/android-daemon/build/dist/android-daemon.jar"

[[ -x "$PYTHON" ]] || { echo "ERROR: Python not found at $PYTHON (override with PYTHON=...)" >&2; exit 1; }
[[ -x "$MCP_BIN" ]] || { echo "ERROR: Missing $MCP_BIN. Run: cargo build --release -p droidpath-mcp" >&2; exit 1; }
[[ -f "$DAEMON_JAR" ]] || { echo "ERROR: Missing $DAEMON_JAR" >&2; exit 1; }

if ! adb devices | awk '{print $1}' | grep -qx "$SERIAL"; then
  echo "ERROR: Emulator $SERIAL is not attached. Start AndroidWorldAvd with:" >&2
  echo "  ~/Library/Android/sdk/emulator/emulator -avd AndroidWorldAvd -no-snapshot -grpc 8554" >&2
  exit 1
fi

cd "$AW_DIR"
echo "=== Preflight: prepare_apps.py --check ==="
"$PYTHON" prepare_apps.py --check

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "=== Dry run (\$0.00): dry_run.py --scenario mixed ==="
  exec "$PYTHON" dry_run.py --scenario mixed \
    --droidpath_binary "$MCP_BIN" \
    --daemon_jar "$DAEMON_JAR"
fi

if [[ -z "${ANTHROPIC_API_KEY:-}" ]]; then
  echo "ERROR: ANTHROPIC_API_KEY is not set. Export it or pass --dry-run." >&2
  exit 1
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DP="runs/winning_${MODE}_droidpath_${STAMP}"
OUT_M3A="runs/winning_${MODE}_m3a_${STAMP}"

COMMON_ARGS=(
  --model "$MODEL"
  --task_random_seed "$SEED"
  --max_usd "$MAX_USD"
)

if [[ "$MODE" == "full" ]]; then
  COMMON_ARGS+=(--n_task_combinations 3)
elif [[ "$MODE" == "pilot" ]]; then
  COMMON_ARGS+=(--n_task_combinations 1 --tasks
    ClockStopWatchRunning,ContactsAddContact,FilesMoveFile,MarkorCreateNote,OsMandFavorite,SettingsWifiOn,SimpleCalendarAddOneEvent,SimpleSmsSend,SystemBrightnessMax,VlcCreatePlaylist)
else
  echo "ERROR: --mode must be 'pilot' or 'full', got '$MODE'" >&2
  exit 2
fi

echo "=== Arm 1/2: DroidPath (--auto_confirm --vision) -> $OUT_DP ==="
"$PYTHON" run_eval.py --agent droidpath --auto_confirm --vision \
  --droidpath_binary "$MCP_BIN" \
  --daemon_jar "$DAEMON_JAR" \
  --output_path "$OUT_DP" \
  "${COMMON_ARGS[@]}"

echo "=== Arm 2/2: M3A baseline -> $OUT_M3A ==="
"$PYTHON" run_eval.py --agent m3a_claude \
  --output_path "$OUT_M3A" \
  "${COMMON_ARGS[@]}"

echo "=== Strict Summary ==="
"$PYTHON" summarize.py --strict "$OUT_DP" "$OUT_M3A"
