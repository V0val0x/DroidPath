#!/usr/bin/env bash
set -euo pipefail

# One-command bootstrap for a fresh Ubuntu 24.04 KVM VM (GCP nested KVM, Hetzner, AWS, or bare-metal Linux)
# to run the live public Tongyi-MAI/MobileWorld leaderboard with DroidPath + GEMINI_API_KEY.

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: Run this script on an Ubuntu Linux host with KVM (not $(uname -s))." >&2
  exit 1
fi
if [[ ! -e /dev/kvm ]]; then
  echo "ERROR: /dev/kvm not found. Enable nested virtualization (GCP: --enable-nested-virtualization)." >&2
  exit 1
fi

WORK_DIR="${WORK_DIR:-$HOME/droidpath-mw}"
mkdir -p "$WORK_DIR"

echo "=== 1/5 Installing system deps (Java 17, build tools, Docker if missing) ==="
sudo apt-get update -qq
APT_PKGS=(git curl build-essential pkg-config libssl-dev openjdk-17-jdk unzip)
if ! command -v docker >/dev/null; then
  APT_PKGS+=(docker.io)
fi
sudo apt-get install -y -qq "${APT_PKGS[@]}"
if getent group docker >/dev/null 2>&1; then
  sudo usermod -aG docker "$USER" || true
fi

echo "=== 2/5 Installing Rust & uv ==="
if ! command -v cargo >/dev/null; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  # shellcheck disable=SC1091
  source "$HOME/.cargo/env"
fi
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "=== 3/5 Cloning & building DroidPath (release MCP + daemon JAR) ==="
if [[ ! -d "$WORK_DIR/DroidPath" ]]; then
  git clone --depth 1 https://github.com/V0val0x/DroidPath.git "$WORK_DIR/DroidPath"
fi
cd "$WORK_DIR/DroidPath"
cargo build --release -p droidpath-mcp
if [[ -f packages/droidpath-cli/assets/android-daemon.jar ]]; then
  echo "Using bundled daemon JAR: packages/droidpath-cli/assets/android-daemon.jar (no Android SDK needed)"
elif [[ -f android-daemon/gradlew && -n "${ANDROID_HOME:-}" ]]; then
  (cd android-daemon && ./gradlew build --no-daemon)
else
  echo "NOTE: Set ANDROID_HOME or copy android-daemon.jar to $WORK_DIR/DroidPath/android-daemon/build/dist/android-daemon.jar"
fi

echo "=== 4/5 Cloning Tongyi-MAI/MobileWorld ==="
if [[ ! -d "$WORK_DIR/MobileWorld" ]]; then
  git clone --depth 1 https://github.com/Tongyi-MAI/MobileWorld.git "$WORK_DIR/MobileWorld"
fi
cd "$WORK_DIR/MobileWorld"
uv sync
uv pip install -e "$WORK_DIR/DroidPath/packages/droidpath-sdk-python"

cat <<EOF

=== 5/5 READY ===
Re-login (or run 'newgrp docker') if Docker was just installed, then run:

  export GEMINI_API_KEY="AIza..."
  cd "$WORK_DIR/MobileWorld"
  "$WORK_DIR/DroidPath/benchmarks/mobileworld/run_mobileworld.sh"

When finished, generate the submission entry & bundle command:

  python3 "$WORK_DIR/DroidPath/benchmarks/mobileworld/prepare_submission.py" \\
    --traj-dir traj_logs/droidpath \\
    --model "DroidPath + gemini-3.1-pro-preview" \\
    --gui-only <SCORE> --user-int <SCORE> --mcp <SCORE>
EOF
