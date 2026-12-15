# Scripted AndroidWorld runs, 2026-12-15

**This is not an agent score and must not be compared with any leaderboard.** The scripts know each task in advance. The result shows that DroidPath's tools and UI tree are sufficient to finish these tasks, and that the harness grades them correctly.

18 of the 116 task templates, 3 parameter sets each, seed 30: **53 of 54 episodes passed, no infrastructure faults.** Per episode: median 10 tool calls (screen reads included), median 7.9 s of acting time.

| Passed | Templates |
|---|---|
| 3 of 3 | CameraTakePhoto, ClockStopWatchPausedVerify, ClockStopWatchRunning, ClockTimerEntry, ContactsAddContact, ContactsNewContactDraft, ExpenseAddSingle, MarkorCreateFolder, OpenAppTaskEval, SimpleCalendarAddOneEvent, SimpleSmsSend, SystemBluetoothTurnOff, SystemBluetoothTurnOn, SystemBrightnessMax, SystemBrightnessMin, SystemWifiTurnOff, SystemWifiTurnOn |
| 2 of 3 | MarkorCreateNote |

The failure: the script tapped a field at y=819, in the two passing episodes the same field was at y=962. The likely cause is that the tree was read while the dialog was still moving for the keyboard. An agent that taps by coordinates can hit the same problem.

How to read the number:

- The templates were chosen because they are scriptable, so this says nothing about the other 98. They are among the simpler ones.
- The scripts were corrected between earlier runs (12 of 18, then 4 of the 6 that had failed). The 53 of 54 comes from one uninterrupted run after that work. An earlier attempt was stopped after 17 episodes because of two faults in the harness environment on macOS, both fixed.

Faults found this way and fixed on this branch:

- `android_set_slider` with fraction 0.0 reported success without moving the slider.
- AndroidWorld graded an empty screen after the DroidPath daemon had stopped.
- AndroidWorld's reconnect turned Wi-Fi back on before grading.
- `android_env` restarted the shared adb server after any failed command, cutting off other devices.
- gRPC's fork handlers crashed adb and `droidpath-mcp` at start on macOS.

Setup: DroidPath c635031, AndroidWorld 55ddaf5 (with a local patch that makes one app's failed first-run setup non-fatal), Android 13 arm64 emulator on an M2 Pro. Raw log: [results/scripted_2026-12-15.json](results/scripted_2026-12-15.json).

```bash
python oracle_run.py --repeats 3
```
