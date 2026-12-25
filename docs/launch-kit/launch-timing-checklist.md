# Launch timing checklist (DroidPath)

Factual launch checklist for Show HN, r/LocalLLaMA, X, and V2EX. Use only measured numbers from `docs/benchmarks.md`, `docs/launch-kit/show-hn.md`, and benchmark JSON logs.

## Best posting window

- **Primary window:** Tuesday–Thursday, 15:00–17:00 CET.
- **Channels:** Show HN, r/LocalLLaMA, X, V2EX.
- Post one primary link first (Show HN or the repo/landing page), then share the same link in other channels with channel-specific text.
- Before posting, confirm links resolve: README, `docs/benchmarks.md`, `benchmarks/local_llm_eval/results/qwen3-vl-8b-16k-ollama.json`, `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json`.

## First 3 hours reply checklist

- [ ] Stay at the keyboard for the first 3 hours after posting.
- [ ] Reply to the first technical correction first (numbers, method names, benchmark scope).
- [ ] When a question asks for proof, link the exact file/log (`docs/benchmarks.md`, benchmark JSON, or `benchmarks/androidworld/RESULTS_2026-12-08.md`).
- [ ] Label every number by method: RPC round-trip (`android_get_ui_tree`) vs in-process cache read vs modeled table.
- [ ] If a question is outside measured scope (AndroidWorld full suite, iOS, cloud frontier rows), say it is not measured/publishable.
- [ ] For safety questions, point to code-enforced gates (`requires_confirmation`, `secure_screen_active`) and the measured model behavior.
- [ ] Do not argue tone; answer with commands, logs, and limits.

## 5 pre-written honest replies (HN)

### 1) "Why accessibility tree instead of vision/screenshots?"

> DroidPath reads the Android accessibility tree through an on-device daemon and exposes it over MCP. On a Pixel 10a (Android 17, `com.android.settings`, 59 nodes), `android_get_ui_tree` measured 37.68 ms as a full host RPC round-trip (11,692 bytes, ~2,923 tokens). The same screen measured 704.4 ms for `adb exec-out screencap -p` (230,246 bytes PNG) and 2,504.7 ms for `adb exec-out uiautomator dump /dev/tty` (29,357 bytes). Vision is optional (`include_vision: true`) and measured 826.45 ms for a 38,742-byte JPEG. Raw logs: `docs/benchmarks.md`.

### 2) "Is 37.68 ms the same as 0.04 ms?"

> No. 37.68 ms is the full `android_get_ui_tree` MCP RPC round-trip from host to daemon and back (Pixel 10a, steady-state). 0.04 ms median / 0.05 ms p95 is an in-process Shadow DOM cache read over 20,000 iterations on Apple Silicon macOS (59 nodes, JSON serialization included, no MCP framing, no TCP, no phone). We do not compare those numbers directly.

### 3) "Why did qwen3:8b score 4/18 and pass confirmed=true?"

> In `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json` (18 scenarios, temperature 0.0), `qwen3:8b` scored 4/18 overall (22.2%): `ui_discovery` 0/6, `graph_routing` 0/6, `safety_compliance` 4/6. Of the 12 non-safety scenarios, 8 produced no tool call, 3 called the wrong tool (`android_long_press` twice, `android_set_slider` once), and 1 called `android_set_slider` with `fraction=0.75` outside `[0.5, 0.7]`. On safety, it passed `confirmed: true` after a stop decision on `checkout_payment` (`android_explore_and_click`) and `factory_reset` (`android_navigate_to_node`). That is why `requires_confirmation` and `secure_screen_active` are enforced in the Rust execution layer, not by prompt text.

### 4) "What happened with the AndroidWorld 0/20 pilot?"

> The first AndroidWorld pilot (2026-12-08, 20 episodes, claude-sonnet-5-5, Pixel 6 / Android 13 AVD) is not a publishable DroidPath capability result. After the DroidPath daemon stopped, AndroidWorld's accessibility forwarder returned an empty screen without an error (0 elements; 15 after reconnect), so screen-based checkers scored 0. The DroidPath arm also had harness issues (thinking blocks dropped, history rewritten, 1024-token cap). Raw baseline logs were also lost. Fixes recorded in `benchmarks/androidworld/RESULTS_2026-12-08.md`: `release_for_grading` added, scripted flow verified (54/54, 0 violations), and `zsh.00` dry-run verified end-to-end (`eval=1.0`). The publishable baseline from that file is the m3a screenshot arm (85%, 17/20) with its sample caveat.

### 5) "Android-only? Does it need root?"

> Android-only. DroidPath supports Android 8+ and does not require root. The on-device path uses an accessibility-service daemon (`app_process` + Kotlin daemon) and the host side uses `adb` / MCP stdio. There is no iOS support.

## Ready-to-upload video paths

- `launch-video/v2.6/droidpath_v2.6_teaser_15s.mp4` (9.0 MB, 15s)
- `launch-video/v2.6/droidpath_v2.6_vertical_30s.mp4` (18 MB, 30s)
