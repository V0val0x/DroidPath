# Scripted AndroidWorld runs, 2026-12-15

**This is not an agent score and must not be compared with any leaderboard.** The scripts know each task in advance. The result shows that DroidPath's tools and UI tree are sufficient to finish these tasks, and that the harness grades them correctly.

18 of the 116 task templates, 3 parameter sets each, seed 30: **54 of 54 episodes passed, no infrastructure faults** (DroidPath 2b99dbc plus the search fixes of e41bd8b). Per episode: median 10 tool calls (screen reads included), median 8.5 s of acting time.

The earlier run of c635031 passed 53 of 54 with 7.9 s. The new version is not faster per call, on purpose: an action now waits until the screen is quiet and returns it. Median per call, old to new: tap 206 to 1250 ms, type 137 to 708 ms, launch 899 to 888 ms, read 22 to 113 ms. What the scripts cannot show is the saving for a model: every action carries the new screen, so a step needs one model turn instead of two, and `tree_hash_changed` is right where the old version said "unchanged" for most taps (144 of 294 replies).

Two runs in between passed only 51 of 54. They showed that `android_explore_and_click` found the wanted settings row in 27 of 40 repeated searches with random list positions, and in 79 of 80 after the fixes. The 53 of 54 earlier had hidden this.

| Passed | Templates |
|---|---|
| 3 of 3 | all 18 templates |

How to read the number:

- The templates were chosen because they are scriptable, so this says nothing about the other 98. They are among the simpler ones.
- The scripts were corrected between earlier runs (12 of 18, then 4 of the 6 that had failed). The 53 of 54 comes from one uninterrupted run after that work. An earlier attempt was stopped after 17 episodes because of two faults in the harness environment on macOS, both fixed.

Faults found this way and fixed on this branch:

- `android_set_slider` with fraction 0.0 reported success without moving the slider.
- AndroidWorld graded an empty screen after the DroidPath daemon had stopped.
- AndroidWorld's reconnect turned Wi-Fi back on before grading.
- `android_env` restarted the shared adb server after any failed command, cutting off other devices.
- gRPC's fork handlers crashed adb and `droidpath-mcp` at start on macOS.

Setup: DroidPath e41bd8b (the earlier run: c635031), AndroidWorld 55ddaf5 (with a local patch that makes one app's failed first-run setup non-fatal), Android 13 arm64 emulator on an M2 Pro. Raw logs: [results/scripted_2026-12-15.json](results/scripted_2026-12-15.json) (earlier run), [results/scripted_2026-12-16.json](results/scripted_2026-12-16.json).

```bash
python oracle_run.py --repeats 3
```
