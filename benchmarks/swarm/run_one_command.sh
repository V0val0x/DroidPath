#!/usr/bin/env bash
# Replay the verified recipes on N emulators at the same time (no model, no cost).
#
#   benchmarks/swarm/run_one_command.sh <avd-name> [N] [REPEATS]
#
#   avd-name  an AVD from `emulator -list-avds` (Android 13 with Google's Clock and Contacts, see docs/swarm-replay.md)
#   N         number of emulators, default 2
#   REPEATS   runs per recipe, split over the devices, default 12
#
# Environment (all optional):
#   DROIDPATH_MCP_BIN     path to a built droidpath-mcp; otherwise target/release/droidpath-mcp is used and built if missing
#   DROIDPATH_DAEMON_JAR  path to android-daemon.jar; default android-daemon/build/dist/android-daemon.jar
#   ANDROID_HOME          Android SDK; default ~/Library/Android/sdk (macOS) as in run.py
#   SWARM_GPU             value for the emulator -gpu option, for example swangle_indirect on a machine without a GPU
#   SWARM_LOGS            directory for logs, default a new directory under ${TMPDIR:-/tmp}
#
# It starts only emulators named emulator-<port>, on ports 5554 and up, and stops only those. It does not touch a
# physical phone: run.py gives every device an adb wrapper that refuses every other serial. It installs nothing and
# opens no network connection itself; if the server must be built, cargo may fetch crates it does not have yet.
set -euo pipefail

usage() { sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-2}"; }
[ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] && usage 0
[ $# -ge 1 ] || usage 2

AVD="$1"
N="${2:-2}"
REPEATS="${3:-12}"

case "$N" in ''|*[!0-9]*|0) echo "N must be a positive integer, got '$N'" >&2; exit 2;; esac
case "$REPEATS" in ''|*[!0-9]*|0) echo "REPEATS must be a positive integer, got '$REPEATS'" >&2; exit 2;; esac

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO"

SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"

# (a) tools and the AVD
ADB="$(command -v adb || true)"
[ -n "$ADB" ] || [ ! -x "$SDK/platform-tools/adb" ] || ADB="$SDK/platform-tools/adb"
[ -n "$ADB" ] || { echo "adb not found: put platform-tools on PATH or set ANDROID_HOME" >&2; exit 1; }

EMULATOR="$(command -v emulator || true)"
[ -x "$SDK/emulator/emulator" ] && EMULATOR="$SDK/emulator/emulator"
[ -n "$EMULATOR" ] || { echo "emulator not found: set ANDROID_HOME to an SDK that has the emulator package" >&2; exit 1; }

if ! "$EMULATOR" -list-avds | grep -Fxq -- "$AVD"; then
  echo "AVD '$AVD' not found. Available:" >&2
  "$EMULATOR" -list-avds >&2 || true
  exit 1
fi

command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 1; }

# run.py starts its own emulators on ports 5554, 5556, ...; refuse if one of them is already running.
RUNNING="$("$ADB" devices | awk '$1 ~ /^emulator-/ {print $1}')"
if [ -n "$RUNNING" ]; then
  echo "These emulators are already running: $(echo "$RUNNING" | tr '\n' ' ')" >&2
  echo "run.py boots its own on ports 5554 and up. Close them first so they are not mixed up." >&2
  exit 1
fi

# (b) server binary
BIN="${DROIDPATH_MCP_BIN:-$REPO/target/release/droidpath-mcp}"
if [ ! -x "$BIN" ]; then
  if [ -n "${DROIDPATH_MCP_BIN:-}" ]; then
    echo "DROIDPATH_MCP_BIN=$DROIDPATH_MCP_BIN is not an executable file" >&2
    exit 1
  fi
  echo "Building droidpath-mcp (cargo build --release -p droidpath-mcp) ..."
  command -v cargo >/dev/null || { echo "cargo not found; install Rust or set DROIDPATH_MCP_BIN" >&2; exit 1; }
  cargo build --release -p droidpath-mcp
fi
[ -x "$BIN" ] || { echo "build finished but $BIN is missing" >&2; exit 1; }

JAR="${DROIDPATH_DAEMON_JAR:-$REPO/android-daemon/build/dist/android-daemon.jar}"
if [ ! -f "$JAR" ]; then
  echo "Daemon jar not found: $JAR" >&2
  echo "Build it with: (cd android-daemon && ./scripts/build-dex.sh), or set DROIDPATH_DAEMON_JAR" >&2
  exit 1
fi

# (c) run
LOGS="${SWARM_LOGS:-$(mktemp -d "${TMPDIR:-/tmp}/droidpath_swarm_logs.XXXXXX")}"
OUT="$REPO/benchmarks/swarm/results/swarm_$(date +%Y-%m-%dT%H%M%S).json"

ARGS=(--avd "$AVD" --emulator "$EMULATOR" --binary "$BIN" --daemon_jar "$JAR"
      --phases "$N" --repeats "$REPEATS" --logs "$LOGS" --out "$OUT")
[ -z "${SWARM_GPU:-}" ] || ARGS+=(--gpu "$SWARM_GPU")

# run.py finds adb through ANDROID_HOME or PATH
export PATH="$(dirname "$ADB"):$PATH"
export ANDROID_HOME="$SDK"

echo "Starting $N emulator(s) from AVD '$AVD', $REPEATS runs per recipe. This takes a while."
python3 benchmarks/swarm/run.py "${ARGS[@]}"

# (d) where the results are
echo
echo "Results JSON: $OUT"
echo "Logs:         $LOGS"
echo "To send us the result, see the section 'Run it yourself' in docs/swarm-replay.md."
