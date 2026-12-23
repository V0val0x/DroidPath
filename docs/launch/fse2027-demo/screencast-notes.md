# Screencast: does the existing video fit?

Checked 2026-12-23 against the [call](https://conf.researchr.org/track/fse-2027/fse-2027-demonstrations).

**Short answer:** no rule excludes the current video. At 58 seconds without sound it is a trailer, though, and a reviewer
would learn little about how to use the tool. Make a longer cut from the same material.

## Rules against what we have

| Topic | Rule | Current video |
|---|---|---|
| Length | None stated | 58.3 s in all four files |
| Anonymity | None needed, review is single-blind | Shows the name DroidPath and `github.com/V0val0x/DroidPath`, which is fine |
| Hosting | Not stated. A link is required, and accepted videos are linked from the track site | Local files only. Needs a public link that stays valid |
| Sound, subtitles | Not stated | No sound, text on screen |
| Content | "Showcasing their tool in action" | Real replays, a real failure and a real stop. Scene 1 is an animation of a saved trace and says so |

Files, all outside git in `~/droidpath_bench/video/`: `droidpath_recipes_en_horizontal.mp4` (1920x1080, use this one), the
vertical version and two Russian versions. Raw takes are in `takes/`. Scripts: [`benchmarks/video/`](../../../benchmarks/video/README.md).

## Proposed cut: 3 to 4 minutes, English, horizontal

The length is our choice. ICSE 2027 asked for 3 to 5 minutes for its tool demos
([track](https://conf.researchr.org/track/icse-2027/icse-2027-demonstrations), as noted in
[research-replay-and-contests.md](../research-replay-and-contests.md)).

| Time | Scene | Material |
|---|---|---|
| 0:00 to 0:20 | Problem and one sentence about the tool | New title card |
| 0:20 to 0:50 | Architecture | New, the paper's Figure 1 |
| 0:50 to 1:30 | Trace, `compile-recipe`, the resulting JSON with anchors and checks | **New.** The current video does not show compiling |
| 1:30 to 2:00 | Replay in real time, then the adb check | Existing take `wifi_off` |
| 2:00 to 2:20 | Contact recipe with two different names | **New**, shows parameters |
| 2:20 to 2:45 | Settings in German: stop at step 1 | Existing take `german_settings` |
| 2:45 to 3:10 | "Force stop" held for a person | Existing take `gated_force_stop` |
| 3:10 to 3:40 | Results, limits, link | Existing card plus a limits card |

## Keep honest

- Keep the labels "animated from the saved trace", "2x speed" and "hand-written macro".
- Say that the seconds on screen include start-up, while the benchmark figures do not.
- Show 120/120 and 100/100 only with their scope: six short tasks on one emulator, five others on one phone.
- Do not present the "Force stop" scene as proof that the gate is complete. If gate results are shown, show the misses too.
- Record from the tagged release that the paper names, and check that numbers in video and paper match.
- Record on an emulator without accounts or notifications. The current home-screen shot shows only stock icons.
- Add a voice-over or full subtitles, so that the video works without the paper.

## Left to the owner

Upload the video, test the link in a private browser window, and put it in `main.tex` (abstract and availability section) and
in the submission form. Nothing was uploaded.
