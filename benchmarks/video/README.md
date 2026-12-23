# Demo video: verified recipes

A 58-second video without sound, in English and Russian, each as 1920x1080 and 1080x1920. It follows `docs/launch/video-script-recipes-60s.md`.

| File | What it is |
|---|---|
| `record.py` | Runs the recipes on one emulator and saves the screen, the output and the times. No model, no cost |
| `render.py` | Draws the video from these takes with Pillow and ffmpeg |
| `captions.json` | All on-screen text, `en` and `ru` |
| `gated_force_stop.json` | Hand-written macro for the scene that stops at `requires_confirmation` |

```bash
~/Library/Android/sdk/emulator/emulator -avd <name> -no-snapshot -read-only -grpc 8554 -no-window &
python record.py --binary <droidpath-mcp> --daemon_jar <android-daemon.jar> --out <folder outside git>
python render.py --out <same folder>
```

`record.py` needs `android_env` and `grpcio` (both come with the AndroidWorld setup). It resets Wi-Fi, brightness and the Clock data, and accepts emulators only. `render.py` uses the macOS fonts Menlo and Georgia. Frames and videos stay outside git.

## What is real and what is not

| Scene | Origin |
|---|---|
| 1. A model finds the way | An animation of `benchmarks/recipes/traces/wifi_off.jsonl`, the calls a model made in the pilot of 2026-12-22. No model runs in the video, the pace is invented and the screen says so. Long lines are cut, lines without a label are left out |
| 2. Replay, and three more tasks | Real runs of `run-recipe` on an emulator, real time. The log comes from the run's own trace |
| 3. Settings in German | Real run at 2x speed. The recipe stops at step 1 |
| 4. Force stop | Real run at 2x speed. The macro is written by hand, because a trace with such a stop cannot be compiled |
| Measured | Figures from [docs/recipes-benchmark.md](../../docs/recipes-benchmark.md). `render.py` stops if they are no longer in that file |

The seconds in scenes 2 to 4 are the wall-clock time of the whole command, with starting the server and the on-device daemon. The benchmark figures leave that start out, so the two do not compare directly. The commands on screen leave out `--deploy`, `--daemon-port` and `--json`.

The top 7% of the phone picture is cut off: this emulator image draws a pointer debug line there. The takes used are the first ones recorded, none was picked out.
