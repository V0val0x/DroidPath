#!/usr/bin/env bash
# Builds libdroidpath_android.so for the Android Companion app.
#
# Requires: the aarch64-linux-android Rust target and an Android NDK.
#   rustup target add aarch64-linux-android
#   sdkmanager "ndk;<version>"
#
# The resulting library is copied into the app's jniLibs directory, which is
# generated and git-ignored.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
NDK="${ANDROID_NDK_HOME:-}"

if [[ -z "$NDK" ]]; then
  NDK="$(ls -d "$SDK"/ndk/* 2>/dev/null | sort -V | tail -1 || true)"
fi
if [[ -z "$NDK" || ! -d "$NDK" ]]; then
  echo "No Android NDK found. Install one with: sdkmanager 'ndk;<version>'" >&2
  exit 1
fi

API="${ANDROID_API_LEVEL:-29}"
HOST_TAG="darwin-x86_64"
if [[ "$(uname -s)" == "Linux" ]]; then
  HOST_TAG="linux-x86_64"
fi
TOOLCHAIN="$NDK/toolchains/llvm/prebuilt/$HOST_TAG"
CLANG="$TOOLCHAIN/bin/aarch64-linux-android${API}-clang"
if [[ ! -x "$CLANG" ]]; then
  echo "Missing NDK clang: $CLANG" >&2
  exit 1
fi

export PATH="$TOOLCHAIN/bin:$PATH"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$CLANG"
export CC_aarch64_linux_android="$CLANG"
export AR_aarch64_linux_android="$TOOLCHAIN/bin/llvm-ar"

cd "$ROOT"
cargo build -p droidpath-android --target aarch64-linux-android --release

DEST="$ROOT/android-app/app/src/main/jniLibs/arm64-v8a"
mkdir -p "$DEST"
cp "$ROOT/target/aarch64-linux-android/release/libdroidpath_android.so" "$DEST/"
echo "Built $DEST/libdroidpath_android.so"
