# 30 second reel script

Vertical 9:16. One calm voice. Times are seconds. The split-screen shots can be
rendered with scripts/render_split_demo.py.

| Time | Picture | On-screen text | Voice | Source of the clip |
|---|---|---|---|---|
| 0-2 | Phone screen, a screenshot being captured | Screenshot loop: 704.4 ms per look | Every screenshot costs time. | Clip: launch-video/captures/android_settings_clean.mp4. Number: benchmarks/logs/agentic_live_2026-12-08.json |
| 2-4 | Terminal, compact tree JSON | DroidPath tree read: 37.68 ms | DroidPath reads the tree. | launch-video/captures/tree_settings_clean.json rendered. Number: same log |
| 4-6 | Split screen, pixels left, labels right | Pixels vs labels | Pixels versus labels. | launch-video/captures/android_frames/f_0001.png and launch-video/captures/tree_settings_clean.json |
| 6-8 | Simple bar chart of calls and tokens | Modeled: 1 call, 39 tokens vs 4.2 calls, 7,673 tokens | Modeled: one call, not four. | docs/benchmarks.md section 4 (modeled, not a live LLM run) |
| 8-10 | Settings screen with a route highlighted | Known route: one tool call | The router runs the saved route. | launch-video/captures/android_settings_clean.mp4 |
| 10-12 | Graph nodes and edges | Persistent graph: shadow_graph.json | The graph remembers screens. | android-app/app/src/main/assets/native/sample_graph.json rendered |
| 12-14 | Display settings, Night Light row and toggle | Display > Night Light | The route is already there. | launch-video/captures/fragments/frag_nl_row.png and frag_nl_toggle.png |
| 14-16 | Two timers, both stopped | Measured: 37.68 ms vs 704.4 ms | The measured win is the read. | benchmarks/logs/agentic_live_2026-12-08.json |
| 16-18 | Confirmation sheet on the phone | Payments and deletes: requires_confirmation | Dangerous actions wait for you. | New capture: Companion APK confirmation sheet. Code: android-app/app/src/main/java/com/droidpath/companion/recipe/HazardClassifier.kt |
| 18-20 | Locked screen, agent paused | FLAG_SECURE: navigation stops | Navigation stops on secure screens. | New capture: FLAG_SECURE test screen |
| 20-22 | Phone next to a laptop | Android only. adb needed. No iOS. | Android only. adb needed. | assets/companion.png |
| 22-24 | Pixel 10a in hand | Pixel 10a, Android 17 | Tested on a Pixel 10a. | docs/benchmarks.md |
| 24-26 | Benchmark result page, 0/20 visible | AndroidWorld pilot: 0/20, not valid yet | AndroidWorld: zero out of twenty. Not valid yet. | benchmarks/androidworld/RESULTS_2026-12-08.md |
| 26-28 | MIT license file and repo page | MIT license. github.com/V0val0x/DroidPath | MIT licensed, on GitHub. | LICENSE and README.md |
| 28-30 | End card with the DroidPath header | DroidPath | DroidPath. | launch-video/thumbnail_9x16.png |
