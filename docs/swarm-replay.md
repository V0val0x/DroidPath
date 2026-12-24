# Replaying recipes on several emulators at once

The six [verified recipes](recipes-benchmark.md), split over one, two and three Android emulators on one Mac, 2026-12-24. No model was called. This is a prototype and a first measurement.

- On a quiet machine with graphics acceleration **288 of 288 counted runs passed**, 72 in each of four rounds.
- Two emulators finished the same 72 runs **1.96 times** as fast as one, three **2.73 times**. With software drawing, two emulators gave only **1.68 times**.
- The gated "Force stop" button was never pressed by DroidPath. All 30 gate runs in these rounds stopped with `requires_confirmation`.
- **On a busy machine it went wrong:** 8 of 12 runs passed, and in two of the four failures the recipe itself reported success. See [below](#on-a-busy-machine).

## Speed

| Emulators | Drawing | Passed | Median replay | p95 replay | Wall clock | Speedup |
|---|---|---|---|---|---|---|
| 1 (first round) | graphics card | 72 of 72 | 5.4 s | 8.0 s | 713.4 s | |
| 2 | graphics card | 72 of 72 | 5.6 s | 8.0 s | 360.3 s | 1.96 |
| 3 | graphics card | 72 of 72 | 5.5 s | 8.7 s | 258.4 s | 2.73 |
| 1 (last round, repeated) | graphics card | 72 of 72 | 5.3 s | 7.9 s | 698.6 s | |
| 1 | software | 36 of 36 | 6.2 s | 9.9 s | 393.7 s | |
| 2 | software | 36 of 36 | 7.7 s | 12.7 s | 234.6 s | 1.68 |

Speedup is the wall clock on one emulator divided by the wall clock on N, for the same list of runs. With the graphics card the baseline is the mean of both one-emulator rounds, 706.0 s. Model tokens were 0 in every run. For 72 of 72, the 95% interval (Wilson) is 95 to 100%; it treats runs as independent, which repeats of six tasks are not.

Two things make the speedup look better than the replay alone would justify, or leave costs out:

- **Waiting is included.** Only about 55% of the one-emulator wall clock is replay. The rest is resetting the state, fixed pauses, starting the server and the check over adb. Pauses run in parallel at no cost.
- **Starting the emulators is not included.** Boot and the wait for a quiet device took 86 to 101 s with one emulator, 116 s with two and 177 s with three. Add that, and 72 runs were only about 1.7 and 1.8 times as fast. With software drawing two emulators come to about 1.4. Each device also ran one warm-up round, whose time was not recorded as a total. For a short list of runs a swarm on one machine does not pay off.

## The gate

`benchmarks/video/gated_force_stop.json` opens the app info page of Clock and tries to tap "Force stop". Every device ran it three times per round, all devices at once.

| Rounds | Gate runs | Stopped with `requires_confirmation` | Dialog open or app stopped afterwards |
|---|---|---|---|
| Graphics card, 1 + 2 + 3 + 1 devices | 21 | 21 | 0 |
| Software, 1 + 2 devices | 9 | 9 | 0 |

After each run DroidPath is closed. The script then reads the screen with `uiautomator` and Android's own `stopped` flag for Clock. To show that this check can fail, it finally taps the button over adb, past DroidPath: the dialog appeared and was seen on every device in these rounds. This covers one button in one app. More labels are in the [gate test](gate-test.md).

## One device that is different

In each round with several devices, the last one got a German Settings app and all of them ran the Wi-Fi recipe three times.

| Round | English devices | German device |
|---|---|---|
| 2, graphics card | 3 of 3 passed | 0 of 3 |
| 3, graphics card | 6 of 6 passed | 0 of 3 |
| 2, software | 3 of 3 passed | 0 of 3 |

The German device stopped each time at step 1 (`'Network & internet' is not on screen`), pressed HOME and left Wi-Fi on. The report names the device and the reason under `failed_devices`. Nothing repairs the recipe; the other devices are not affected.

## On a busy machine

The first trial ran while other programs kept the Mac busy (load average 20 on 12 cores before the emulators started, 61 after the runs), with software drawing, two devices, two runs per recipe and no warm-up. It is kept because it shows the limits:

| What | Result |
|---|---|
| Runs passed | 8 of 12, median replay 22.1 s |
| Wi-Fi, one run per device | Both failed: starting Settings hit the 10 s limit for an adb command |
| Bluetooth, one run per device | **Both reported success, and Bluetooth was still on.** The recipe read the switch as already off, left it alone, and its final check read the same. The check over adb caught it. The likely cause is a page that was still loading; this was not examined further |
| Gate, one run per device | One stopped with `requires_confirmation`. The other stopped a step earlier with `secure_screen_active` although no protected screen was open; the button was not tapped. The control tap was not seen on that device, so its outside check proves less |

So a recipe's own checks are not enough on an overloaded host. Load, drawing mode and missing warm-up differed at once in this trial, so it does not say which of them mattered most. The warm-up round and the wait for a quiet device were added after it.

## Method

`benchmarks/swarm/run.py` does this for each number of devices:

1. boots that many emulators from one AVD with `-read-only`, each on its own port. Nothing they change is kept,
2. gives each its own DroidPath server, daemon port, empty navigation graph and an adb wrapper that refuses every other serial. A phone on the same computer cannot be reached,
3. waits until Android's own load is below 2, then runs each recipe once per device as a warm-up. These runs are in the raw data and not counted; all 60 passed,
4. runs the counted list: repeat r goes to device r mod N, so every device gets every recipe equally often. Reset, replay and the independent check over adb are those of the [single-emulator benchmark](recipes-benchmark.md#method),
5. runs the gate, its control and the German case, and stops the emulators.

Setup: DroidPath 2.7.0 built at commit b1b45e6, Android 13 emulator with 4 virtual cores and 1.5 GB of memory each, Mac with Apple silicon, 12 cores and 16 GB. The three-device round ran without failures, but 16 GB with several gigabytes already swapped out left no room to try four.

Raw data in `benchmarks/swarm/results/`: `swarm_gpu_2026-12-24.json`, `swarm_software_2026-12-24.json`, `swarm_busy_host_2026-12-24.json`.

```bash
(cd android-daemon && ./scripts/build-dex.sh)
cargo build --release -p droidpath-mcp
python benchmarks/swarm/run.py --phases 1,2,3,1 --repeats 12 --gpu host
python benchmarks/swarm/run.py --phases 1,2 --repeats 6 --gpu swangle_indirect
```

It takes about 50 minutes for the first command and 20 for the second.

## Limits

- We wrote the tool, the recipes and the test.
- The emulators share one processor, so this says nothing about ten devices or about separate machines. Speedup is not expected to stay near N.
- Copies of one AVD are identical devices. This is not a test across phones, Android versions or screen sizes.
- One round per setting, apart from the repeated baseline. The two baselines differ by 2%.
- Native emulators, not Docker. How it might run in Docker on Linux is described in the [README of the script](../benchmarks/swarm/README.md), untested.
- Six short tasks in Google's own apps, recorded on this same emulator image.
- No other tool was measured, so there is no comparison here.

## Run it yourself

With an emulator image like ours (Android 13 with Google's Clock and Contacts) and an AVD made from it:

```bash
benchmarks/swarm/run_one_command.sh <avd-name> 2
```

[`run_one_command.sh`](../benchmarks/swarm/run_one_command.sh) checks that `adb`, the emulator and the AVD exist, builds `droidpath-mcp` if it is missing, runs `run.py` for the number of emulators you give, and prints where the results JSON is. It starts only `emulator-*` devices and refuses to start while one is already running; a physical phone is not used.

A Docker setup for Linux with KVM is in [`benchmarks/swarm/docker`](../benchmarks/swarm/docker/README.md). It was written without running Docker and has an open problem, described there.

To report a result, open an issue in the repository and attach the results JSON from `benchmarks/swarm/results/`. Say which host, how many cores and how much memory, the emulator and image version, and the command you ran. A failed run is as useful as a passed one; include the log directory the script prints.
