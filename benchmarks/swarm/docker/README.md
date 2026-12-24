# Swarm replay in Docker on Linux

**UNTESTED: written without running Docker. Docker Desktop on Mac has no KVM; use a Linux host, for example a public GitHub Actions ubuntu runner.**

Approach: [budtmo/docker-android](https://github.com/budtmo/docker-android), one container per emulator, each with a distinct adb port on the host (15555, 15556, ...). Nothing here was built or run. Every image tag and version is a variable marked `TODO`; fill them in from the image's own README.

## What you need

- Linux x86_64 with KVM: `ls /dev/kvm` must exist and your user must be allowed to use it.
- Docker with Compose.
- A Linux build of the server and the daemon jar, copied into this folder before `docker compose build`:

```bash
cargo build --release -p droidpath-mcp && cp target/release/droidpath-mcp benchmarks/swarm/docker/
(cd android-daemon && ./scripts/build-dex.sh) && cp android-daemon/build/dist/android-daemon.jar benchmarks/swarm/docker/
```

## Steps

```bash
cd benchmarks/swarm/docker
printf 'BASE_TAG=...\nIMAGE_TAG=...\nDEVICE=...\n' > .env   # TODO: values from the image's README
docker compose up -d --build
adb connect localhost:15555 && adb connect localhost:15556
adb devices
```

## Open problem

`benchmarks/swarm/run.py` boots its own emulators and names them `emulator-<port>`. It cannot attach to emulators that are already running in containers, and `adb connect` gives them serials like `localhost:15555`. So this setup gives you the containers and the adb ports, but not yet a run. Two ways to close the gap, neither written or tried:

1. Run `run.py` inside one container that has the Android SDK and an AVD, as described in the [README of the script](../README.md#in-docker-on-linux-not-tested). Then the compose file is not needed.
2. Change `run.py` to accept existing serials. That is a change to the benchmark and should be reviewed on its own.

Without KVM the emulator is far too slow for the recipes' time limits. A recorded system image (Android 13 with Google's Clock and Contacts) is also needed, as for a native run.

If you try it, say what worked and what did not: see "Run it yourself" in [docs/swarm-replay.md](../../../docs/swarm-replay.md).
