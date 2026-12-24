# Verified recipes: repeat benchmark

Six recipes, 20 runs each, on one Android emulator, 2026-12-23. No model was called. **120 of 120 runs reached the goal**, and a second check over adb confirmed each one. The median replay took 6.5 s.

This measures how cheap and how repeatable a replay is. It is not a success rate for an agent, for other apps or for other phones. A separate run on one real phone is [below](#physical-phone-pixel-10a). The same recipes on several emulators at once: [swarm-replay.md](swarm-replay.md).

| Task | Passed | 95% interval (Wilson) | Median time | p95 time | Tool calls | Model tokens |
|---|---|---|---|---|---|---|
| Turn Wi-Fi off | 20 of 20 | 84 to 100% | 6.3 s | 7.9 s | 5 | 0 |
| Turn Bluetooth off | 20 of 20 | 84 to 100% | 7.4 s | 8.5 s | 6 | 0 |
| Brightness to minimum | 20 of 20 | 84 to 100% | 6.8 s | 8.7 s | 5 | 0 |
| Enter a 16 min 35 s timer | 20 of 20 | 84 to 100% | 5.4 s | 6.1 s | 7 | 0 |
| Start the stopwatch | 20 of 20 | 84 to 100% | 3.5 s | 4.5 s | 4 | 0 |
| Create a contact (new name and number each run) | 20 of 20 | 84 to 100% | 10.6 s | 12.2 s | 10 | 0 |
| All | 120 of 120 | 97 to 100% | 6.5 s | 11.0 s | 4 to 10 | 0 |

There were no failed runs, no infrastructure faults and no run where the recipe reported success and adb disagreed. Time covers the replay with its checks. Starting the server and the on-device daemon took another 0.5 s in the median and is not included. The interval treats runs as independent. Repeats of one task on one emulator are more alike than that, so the "All" row says little about a seventh task.

Raw data: [benchmarks/recipes/results/repeats_2026-12-23.json](../benchmarks/recipes/results/repeats_2026-12-23.json).

## When something is different

Five runs of the Wi-Fi recipe per change:

| Change | Result | What happened |
|---|---|---|
| Font size 1.3 | 5 of 5 passed | Rows moved; the recipe tapped them at their new place |
| Wi-Fi already off | 5 of 5 passed | The switch was left alone, one tool call fewer |
| Settings app in German | 0 of 5 passed, as intended | Stopped at step 1: `'Network & internet' is not on screen`. Pressed HOME, Wi-Fi untouched |
| A final check that cannot hold | 0 of 5 passed, as intended | All steps worked, the run was still reported as failed |

A stop at a gated action or a protected screen is covered by unit tests with a fake client, not by these runs.

## Where the recipes come from

The recipes are compiled from real tool calls of a model. They were recorded in the paid pilot of 2026-12-22 ([benchmark-estimate.md](benchmark-estimate.md)); AndroidWorld graded all six source episodes as passed. Nothing was paid for this benchmark. The extracted calls are in `benchmarks/recipes/traces/`.

The compiler was not left alone with them:

- The six episodes were picked by hand from the successful ones.
- In the contact episode the model tapped a key instead of the phone field, typed the number into the last name and repaired it. Those three calls were removed by hand.
- The checks for brightness (`0%`) and the timer (`00h 16m 35s`) were written by hand. The other checks were derived from the last recorded screen.

So the result shows that these traces can be replayed. It does not show how often a trace can be turned into a working recipe without help.

## Method

For each run, `benchmarks/recipes/run_repeats.py`:

1. closes the app and resets the state over adb (Wi-Fi and Bluetooth on, brightness 128, clock data cleared, contacts deleted),
2. confirms over adb that the goal is not already met,
3. starts a new DroidPath server with an empty navigation graph and replays the recipe,
4. stops DroidPath and reads the result over adb. A run passes only when the recipe and this check both say so.

| Task | Independent check |
|---|---|
| Wi-Fi | `settings get global wifi_on` and `cmd wifi status` |
| Bluetooth | `settings get global bluetooth_on` |
| Brightness | `settings get system screen_brightness` is 0 or 1 |
| Timer | `uiautomator dump` shows `00h 16m 35s` |
| Stopwatch | the clock app's own preferences say it is running |
| Contact | the contacts database holds that name with that number |

Tasks ran in turn (one run of each, then the next round). p95 is the nearest-rank value, so with 20 runs it is the second slowest. Setup: DroidPath 2.6.0 at commit 8788076, Android 13 emulator (Pixel-size screen, English, stock Google apps) on an Apple silicon Mac.

```bash
python benchmarks/recipes/build_recipes.py
python benchmarks/recipes/run_repeats.py --binary <path to droidpath-mcp>
```

The script accepts emulators only. It deletes contacts and clock data.

## Compared with a model run

| | Cost per run | Median time |
|---|---|---|
| Recipe replay (this page) | $0, no model tokens | 6.5 s |
| DroidPath with a model, pilot | about $0.04 | 39 s |
| Screenshot agent with the same model, pilot | about $0.34 | 60 s |

The two model rows are estimates from token counts, not bills, and are averages over 18 task templates, not over these six tasks ([benchmark-estimate.md](benchmark-estimate.md)). Read them as an order of magnitude. A recipe also needs one successful run first, and that run costs what a model run costs. A model can handle a task it has not seen; a recipe cannot.

## What would break a recipe

- **App updates** that rename, remove or duplicate a label the recipe looks for.
- **Another language**, as in the German run. Recipes store the labels of the recording.
- **Another phone maker or Android version**, where Settings has other pages and names.
- **Layouts that drift** so that a row is no longer on the first screen. A recorded tap does not scroll to find its element.
- **Unexpected dialogs**, for example a first-run screen or a permission request.
- **State the recording did not have**, such as an existing timer.

In these cases the recipe is meant to stop, name the step and suggest a new recording. It does not repair itself, and it does not undo steps that are already done. A weak final check can still let a wrong result pass, so read the checks of a recipe before you rely on it.

Not tested: third-party apps, app updates, long recipes, and recipes recorded by users. On a physical phone only the five harmless tasks below were tested.

## Physical phone (Pixel 10a)

Five other recipes, 20 runs each, on one Pixel 10a with Android 17 in English, connected over USB, 2026-12-23. No model was called. **100 of 100 runs reached the goal** and an independent check agreed each time. Do not add these numbers to the emulator table: the tasks, the recordings and the checks are different.

| Task | Passed | 95% interval (Wilson) | Median time | p95 time | Tool calls | Model tokens |
|---|---|---|---|---|---|---|
| Open Settings > Display and touch | 20 of 20 | 84 to 100% | 2.3 s | 2.4 s | 3 | 0 |
| Open Settings > Battery | 20 of 20 | 84 to 100% | 2.3 s | 2.4 s | 3 | 0 |
| Calculator: enter 12 x 12, read 144 | 20 of 20 | 84 to 100% | 7.4 s | 7.5 s | 7 | 0 |
| Clock: enter 16 min 35 s, do not start | 20 of 20 | 84 to 100% | 5.2 s | 5.9 s | 8 | 0 |
| Clock: start, stop and reset the stopwatch | 20 of 20 | 84 to 100% | 3.3 s | 3.3 s | 6 | 0 |

Raw data: [benchmarks/recipes/results/phone_repeats_2026-12-23.json](../benchmarks/recipes/results/phone_repeats_2026-12-23.json).

**The emulator recipes were not reused.** An earlier try to replay the emulator's timer recipe on this phone stopped safely at step 1, because Clock looks different there. The five recipes were recorded again on the phone.

**The recordings are scripted.** `benchmarks/recipes/run_phone_repeats.py --record` taps through each task in a fixed order and compiles the trace. No agent found the way, and the labels and checks were written by hand. It took several attempts before all five compiled:

- `android_explore_and_click` right after opening Settings sometimes read the rows while the opening animation still moved them, and opened Storage instead of Battery. The final check caught it. The recipes use an anchored tap instead, which reads the settled screen first. The problem in `android_explore_and_click` is not fixed.
- Two labels were wrong at first ("Pause" is "Stop" in this version of Clock, and the timer label has a comma).
- A long list of saved timers cut the trace short before the tab bar, so the stopwatch is recorded from another tab.

The 100 runs started after these changes. None was left out or repeated.

**Independent checks.** For Settings, `dumpsys activity` must name the page's own fragment. For Calculator and Clock, a screenshot over adb is read by macOS text recognition. For the stopwatch a second screenshot right after Start must show a time above zero; the time for taking it is not counted.

**Start state.** Before each run Settings was on its first page, the calculator empty and Clock on another tab. The Clock recipes stop if their tab is already open, and the Settings recipes stop if the row is scrolled away.

**What changed on the phone.** Nothing was installed, deployed or deleted, and no setting was changed. The run used the DroidPath daemon that was already running, a build older than the server. Calculator's first-use tip was closed, and a search page left open in Settings was closed. Calculator shows 144 without pressing equals, so its history has no new entry. Saved timers were not touched. Afterwards the calculator was empty, the stopwatch at zero and the launcher in front.

**Limits.** One device, one Android version, English, stock Google apps, USB, short harmless tasks, all within 20 minutes. Repeats of one task on one phone are alike, so the intervals say nothing about other tasks or phones.
