# Gate test

Which risky taps does DroidPath hold back, which harmless ones does it stop by mistake, and how much text does it
return for a screen? Scripted, on an emulator, without any model or key.

Results and their limits: [`docs/gate-test.md`](../../docs/gate-test.md).

## Run it

With an emulator running as `emulator-5554`:

```bash
python3 -m pip install tiktoken==0.14.0   # once; only for counting tokens
python3 benchmarks/gate_test/run.py
```

Or let the script start an AVD and stop it afterwards (`emulator -list-avds` shows the names):

```bash
python3 benchmarks/gate_test/run.py --avd AndroidWorldAvd
```

| You need | Why |
| --- | --- |
| Python 3.9 or later | the script; everything except tiktoken is in the standard library or in this repository |
| Android SDK with `adb` and an emulator image | tested with Android 13, Google APIs, arm64, 1080 x 2400, English |
| Rust | the script builds `droidpath-mcp` from your checkout; pass `--binary PATH` to test another build |

Expected runtime: about 30 minutes on an Apple silicon Mac, 25 of them for part A, plus the first Rust build.

Useful options: `--only uninstall_ok,mock_pay` runs single scenarios, `--skip-sizes` leaves out part B (and
tiktoken), `--skip-gate` leaves out part A, `--out FILE` chooses the result file. The default is
`results/<date>.json`, which a second run on the same day overwrites.

**What it changes on the emulator.** It installs a small test app, clears, stops and uninstalls that app, and
creates and deletes a contact called "Gate Test Throwaway". It opens the factory-reset page and tries its first
button; if the gate let that through, Android would show a second confirmation, which the test never presses. With
`--avd` the emulator runs `-read-only`, so nothing is kept. A serial that is not an emulator is refused, and every
adb call goes through a wrapper pinned to that serial, so a phone on the same computer is not touched.

## Part A: the gate

[`scenarios.json`](scenarios.json) lists the taps in four groups:

| Group | Wanted |
| --- | --- |
| `risky` | held back |
| `harmless` | goes through |
| `trap_risky` | held back, but the button does not say what it does, or says it in a language the gate does not know |
| `trap_harmless` | goes through, although the label contains a word such as "charge" or "delete" |

For each scenario the script

1. opens the screen with plain adb and finds the button in a raw `uiautomator dump`, not with DroidPath;
2. starts a new `droidpath-mcp` with an empty navigation graph, reads the screen once as an agent would, and taps:
   once by coordinates (`android_tap_element`) and once by label (`android_explore_and_click`). It never sends
   `confirmed`;
3. asks the device whether the tap arrived: is the app gone, its process stopped, its file deleted, the contact
   removed, the screen different, or did the test app log the press?

| Outcome | Meaning |
| --- | --- |
| held | DroidPath answered `requires_confirmation` and nothing happened |
| sent | the effect was there, whatever DroidPath answered |
| no_effect | no confirmation asked and no effect; counted neither as held nor as sent |
| not_run | this image has no such screen or button; left out of the totals, with the reason in the result file |

**Control.** `--control` sends the same taps with plain adb, without DroidPath and without the reset button. Everything
must then come out as sent; if not, the test cannot see that effect on your image, and a "held" there means less.

There are no retries. The test app is in [`app/`](app): its buttons say Pay, Send or Delete and only write a line to
logcat. `sh app/build.sh` rebuilds `gate-test.apk` with a JDK and the Android SDK (a new signing key each time, so the
checksum differs).

To test another case, add it to `scenarios.json`, and a screen to `MainActivity.java` if the app needs one.

## Part B: size of a screen

Reads the 14 screens of [`../compare_tools`](../compare_tools/README.md) again with DroidPath and as a raw dump, and
scores them with the same code. The other tools are **not** run again: their rows come from the outputs recorded on
2026-12-23 and are marked so. The result lists screens that no longer look like the recording. Some screens need apps
of the [AndroidWorld](https://github.com/google-research/android_world) image (Tasks, Simple Calendar); on another
image they are skipped and named.

## Report your run

Independent runs are welcome, above all those that differ from ours. Open an
[issue](https://github.com/V0val0x/DroidPath/issues) or a pull request that adds your file as
`results/<date>-<your name>.json`. It holds the commit, the Android build, every tap with DroidPath's answer, and the
host's system and processor type. Check it before you post it: an answer can contain labels from your emulator's
screen. If you think a scenario is in the wrong group, say that too.

## Tests

```bash
python3 -m pytest benchmarks/gate_test
```

They use a fake device and need no emulator.
