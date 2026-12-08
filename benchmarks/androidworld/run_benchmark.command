#!/bin/bash
# One-click AndroidWorld A/B run for DroidPath. Double-click in Finder, or run in Terminal.
# Reads ANTHROPIC_API_KEY from the repo's .env without printing it. Progress goes to logs/run.log.
# Stage is read from logs/stage.txt: smoke (default) | pilot | full
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
LOGDIR="$HERE/logs"; mkdir -p "$LOGDIR"
LOG="$LOGDIR/run.log"
STAGE="$(cat "$LOGDIR/stage.txt" 2>/dev/null || echo smoke)"
MODEL="$(cat "$LOGDIR/model.txt" 2>/dev/null || echo claude-sonnet-5-5)"
WORK="$HOME/droidpath_bench"; mkdir -p "$WORK"
say() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
fail() { say "FAILED: $*"; echo "FAILED: $*" > "$LOGDIR/STATUS"; exit 1; }
echo "RUNNING stage=$STAGE" > "$LOGDIR/STATUS"
: > "$LOG"
say "stage=$STAGE model=$MODEL host=$(uname -sm)"

# --- key (never echoed)
if [ -f "$REPO/.env" ]; then set -a; . "$REPO/.env"; set +a; fi
[ -n "${ANTHROPIC_API_KEY:-}" ] && say "ANTHROPIC_API_KEY present (length ${#ANTHROPIC_API_KEY})" || fail "ANTHROPIC_API_KEY missing in .env"

# --- Android SDK
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
[ -d "$SDK" ] || fail "Android SDK not found at $SDK"
export ANDROID_HOME="$SDK" ANDROID_SDK_ROOT="$SDK"
export PATH="$SDK/platform-tools:$SDK/emulator:$SDK/cmdline-tools/latest/bin:$PATH"
say "SDK=$SDK"
for t in adb emulator; do command -v $t >/dev/null || fail "$t not found in SDK"; done
SDKMGR="$(command -v sdkmanager || true)"; AVDMGR="$(command -v avdmanager || true)"
say "sdkmanager=${SDKMGR:-none} avdmanager=${AVDMGR:-none}"
say "installed AVDs: $(emulator -list-avds | tr '\n' ' ')"

# --- Python 3.11
PY=""
for c in python3.11 python3.12 python3; do command -v $c >/dev/null && "$c" -c 'import sys;sys.exit(0 if sys.version_info>=(3,11) else 1)' && PY="$(command -v $c)" && break; done
[ -n "$PY" ] || fail "no Python >= 3.11 (install with: brew install python@3.11)"
say "python=$PY ($($PY -V))"
VENV="$WORK/venv"
[ -d "$VENV" ] || "$PY" -m venv "$VENV" || fail "venv"
. "$VENV/bin/activate"

# --- AndroidWorld
if [ ! -d "$WORK/android_world" ]; then git clone --depth 1 https://github.com/google-research/android_world "$WORK/android_world" >>"$LOG" 2>&1 || fail "clone android_world"; fi
if ! python -c 'import android_world' 2>/dev/null; then
  say "installing android_world deps (several minutes)"
  (cd "$WORK/android_world" && pip install -q -r requirements.txt && pip install -q -e .) >>"$LOG" 2>&1 || fail "pip install android_world"
fi
python -c 'import anthropic' 2>/dev/null || pip install -q anthropic >>"$LOG" 2>&1 || fail "pip anthropic"
python -c 'import droidpath' 2>/dev/null || pip install -q -e "$REPO/packages/droidpath-sdk-python" >>"$LOG" 2>&1 || fail "pip droidpath sdk"
say "python deps ok"

# --- AVD (Pixel 6, API 33, AndroidWorldAvd)
AVD=AndroidWorldAvd
if ! emulator -list-avds | grep -qx "$AVD"; then
  [ -n "$AVDMGR" ] && [ -n "$SDKMGR" ] || fail "no AVD '$AVD' and cmdline-tools missing; create it in Android Studio: Pixel 6, Tiramisu API 33, name $AVD"
  ARCH=$([ "$(uname -m)" = arm64 ] && echo arm64-v8a || echo x86_64)
  IMG="system-images;android-33;google_apis;$ARCH"
  say "creating AVD with $IMG"
  yes | sdkmanager --licenses >/dev/null 2>&1
  sdkmanager "$IMG" >>"$LOG" 2>&1 || fail "sdkmanager image"
  echo no | avdmanager create avd -n "$AVD" -k "$IMG" -d pixel_6 --force >>"$LOG" 2>&1 || fail "avdmanager create"
fi

# --- start emulator
if ! adb devices | grep -q '^emulator-5554'; then
  say "starting emulator"
  nohup emulator -avd "$AVD" -no-snapshot -grpc 8554 -no-audio -no-boot-anim >"$LOGDIR/emulator.log" 2>&1 &
fi
adb wait-for-device
for i in $(seq 1 120); do [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 5; done
[ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] || fail "emulator did not boot"
say "emulator booted: $(adb shell getprop ro.build.version.release | tr -d '\r') $(adb shell getprop ro.product.cpu.abi | tr -d '\r')"

# --- runs
cd "$HERE"
COMMON="--model $MODEL --adb_path $(command -v adb) --task_random_seed 30"
SETUP=""; [ -f "$LOGDIR/setup.done" ] || SETUP="--perform_emulator_setup"
case "$STAGE" in
  smoke) SEL="--tasks ClockStopWatchRunning,SystemWifiTurnOn,SystemBrightnessMax --n_task_combinations 1";;
  pilot) SEL="--tasks ClockStopWatchRunning,SystemWifiTurnOn,SystemBrightnessMax,SystemBluetoothTurnOn,ClockTimerEntry,ContactsAddContact,SimpleSmsSend,MarkorCreateNote,SimpleCalendarAddOneEvent,CameraTakePhoto --n_task_combinations 2";;
  full)  SEL="--n_task_combinations 3";;
  *) fail "unknown stage $STAGE";;
esac
say "arm 1/3: m3a_claude (screenshot baseline)"
python run_eval.py --agent m3a_claude $COMMON $SEL $SETUP >>"$LOGDIR/m3a.log" 2>&1; say "m3a exit=$?"
touch "$LOGDIR/setup.done"
say "arm 2/3: droidpath (safety gate on)"
python run_eval.py --agent droidpath $COMMON $SEL >>"$LOGDIR/droidpath.log" 2>&1; say "droidpath exit=$?"
say "arm 3/3: droidpath --auto_confirm"
python run_eval.py --agent droidpath --auto_confirm $COMMON $SEL >>"$LOGDIR/droidpath_auto.log" 2>&1; say "droidpath_auto exit=$?"
say "runs dirs:"; ls -d "$HERE"/runs/* 2>/dev/null | tee -a "$LOG"
echo "DONE stage=$STAGE" > "$LOGDIR/STATUS"; say "DONE"
