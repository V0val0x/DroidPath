# Swarm replay

`run.py` replays the verified recipes on several emulators at the same time, without a model. Numbers, method and limits: [docs/swarm-replay.md](../../docs/swarm-replay.md).

| File | What it is |
|---|---|
| `run.py` | Boots the emulators, splits the runs, checks each over adb, stops what it started |
| `test_run.py` | Tests for the split and the statistics, no device needed |
| `results/` | Raw data of the runs in the document |

## On this kind of host

macOS with Apple silicon, emulators started natively. Docker Desktop on a Mac offers no `/dev/kvm`, so an emulator in a container has no hardware acceleration there.

## In Docker on Linux (not tested)

Nothing below was run for this benchmark. On a Linux host with KVM the same script should work inside one container that holds the Android SDK, an AVD named with `--avd`, a Linux build of `droidpath-mcp` and Python:

```bash
docker run --rm --device /dev/kvm -v "$PWD:/repo" -w /repo <image with the Android SDK> \
  python benchmarks/swarm/run.py --binary <path to droidpath-mcp> --phases 1,2 \
  --gpu swangle_indirect --logs /tmp/logs
```

One container per emulator is the other layout; `docker-compose.headless.yml` in the repository root starts such a pair. `run.py` cannot use it as it is, because it starts its emulators itself. In both cases the recipes need the system image they were recorded on (Android 13 with Google's Clock and Contacts), and without a graphics card the drawing falls to the processor. The software rows in the document show what that costs on a Mac.
