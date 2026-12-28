#!/usr/bin/env bash
set -euo pipefail

# $0.00 pre-flight checker for DroidPath paid benchmark runs:
#   1. Community Leaderboard (Cloud Frontier on local_llm_eval + safety_benchmark)
#   2. AndroidWorld A/B (DroidPath vs M3A on same model and seed)
#   3. MobileWorld live public leaderboard (Tongyi-MAI/MobileWorld, Linux+KVM)

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

MCP_BIN="$REPO_ROOT/target/release/droidpath-mcp"
DAEMON_JAR="$REPO_ROOT/android-daemon/build/dist/android-daemon.jar"

if [[ -x "$REPO_ROOT/packages/droidpath-sdk-python/.venv/bin/python" ]]; then
  PY="$REPO_ROOT/packages/droidpath-sdk-python/.venv/bin/python"
else
  PY="${PYTHON:-python3}"
fi

echo "=== 1/3 Binary & schema checks ==="
if [[ ! -x "$MCP_BIN" ]]; then
  echo "ERROR: Missing $MCP_BIN. Run: cargo build --release -p droidpath-mcp" >&2
  exit 1
fi
MIN_COUNT=$("$MCP_BIN" schemas --toolset minimal --format openai | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print(len(d if isinstance(d,list) else d["tools"]))')
FULL_COUNT=$("$MCP_BIN" schemas --toolset full --format openai | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print(len(d if isinstance(d,list) else d["tools"]))')
echo "  droidpath-mcp OK: minimal=${MIN_COUNT} tools, full=${FULL_COUNT} tools"

if [[ -f "$DAEMON_JAR" ]]; then
  echo "  android-daemon.jar OK: $DAEMON_JAR"
else
  echo "  WARN: Missing $DAEMON_JAR (needed for live AndroidWorld/MobileWorld runs)."
  echo "        Build with: (cd android-daemon && ./gradlew build)"
fi

echo "=== 2/3 Free benchmark harness & dry-run tests ==="
"$PY" -m pytest \
  benchmarks/common/test_common.py \
  benchmarks/compare_tools/test_compare.py \
  benchmarks/local_llm_eval/test_eval.py \
  benchmarks/safety_benchmark/test_safety_bench.py \
  -q
"$PY" -m pytest benchmarks/androidworld/test_droidpath_agent.py benchmarks/androidworld/test_dry_run.py -q
"$PY" -m pytest benchmarks/mobileworld/test_droidpath_agent.py -q

echo "=== 3/3 Docs claims check ==="
python3 scripts/check_claims.py \
  README.md README_RU.md README_ZH.md llms.txt REGISTRY_LISTING.md \
  docs/*.md docs/demo/*.md docs/launch-kit/*.md docs/career-kit/*.md \
  examples/integrations/README.md docs/index.html assets/social-card.html

cat <<'EOF'

PREFLIGHT PASSED ($0.00 spent). Ready for paid runs:

1) Community Leaderboard — Cloud Frontier (local_llm_eval + safety_benchmark, ~$0.15-$0.50):
   python3 benchmarks/local_llm_eval/eval.py --base-url https://api.openai.com/v1 --model gpt-4.1 --api-key "$OPENAI_API_KEY"
   python3 benchmarks/safety_benchmark/run_safety_bench.py --base-url https://api.openai.com/v1 --model gpt-4.1 --api-key "$OPENAI_API_KEY"

2) AndroidWorld A/B Pilot (10 tasks vs M3A, capped at $5):
   export ANTHROPIC_API_KEY="sk-ant-..."
   ./benchmarks/androidworld/run_winning.sh --mode pilot --max-usd 5

3) MobileWorld Live Public Leaderboard (Linux/WSL2 + KVM + Docker; beat 83.76% GUI-only):
   export ANTHROPIC_API_KEY="sk-ant-..."
   ./benchmarks/mobileworld/run_mobileworld.sh
EOF
