# Changelog

All notable changes to **DroidPath** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.8.0] - 2026-12-27

### Added
- **Native OpenTelemetry OTLP/HTTP trace exporter (`crates/droidpath-core/src/mcp/otel.rs`):** built-in JSON-over-HTTP exporter (`POST /v1/traces`) over `tokio` + `rustls` with no collector sidecar required. Supports `--otlp-endpoint`, `--otlp-header`, and `--otlp-service-name` (plus standard `OTEL_EXPORTER_OTLP_*` / `OTEL_SERVICE_NAME` environment variables) for Dynatrace, Jaeger, Grafana Tempo, and any OTLP/HTTP backend. Emits structured spans (`droidpath.synthetic_flow`, `droidpath.tree_read`, `droidpath.route`, `droidpath.action`, `droidpath.safety_gate`, `droidpath.telemetry`) with zero PII (no typed text, arguments, URLs, or screen labels). See `docs/observability-otel.md`.
- **Deterministic QA & Synthetic Flow runner (`droidpath-mcp run-flow`):** executes YAML/JSON flows (`examples/flows/settings_smoke.yaml`) with parameter substitution (`--param key=value`), `--dry-run` validation without a device, PII-safe JUnit XML export (`--junit`), and explicit exit codes (`0` pass, `1` failure, `2` config error, `3` safety gate stop).
- **Reusable GitHub Action (`action.yml`):** composite action for PR flow validation (`dry-run: "true"`), scheduled emulator/device synthetic checks, `$GITHUB_STEP_SUMMARY` tables, JUnit XML upload, and masked OTLP trace export. See `docs/github-action.md`.
- **Framework adapters & migration guide (`examples/integrations/`):** runnable adapters and tests for OpenAI Agents SDK, CrewAI, LangChain, Gemini CLI, and OpenCode/Cline, plus `docs/migrate-from-mobile-mcp.md`.
- **Local LLM eval, Bank-Drain safety benchmark & Community Leaderboard:** offline 18-scenario local LLM evaluation suite (`benchmarks/local_llm_eval/`), Bank-Drain safety benchmark (`benchmarks/safety_benchmark/`), 4-model live results, Community Leaderboard (`benchmarks/leaderboard/`), and a fully local private phone agent example (`examples/local-private-agent/`).
- **Simplified Chinese documentation (`README_ZH.md`):** full Simplified Chinese README alongside English and Russian.

### Changed
- **Claims CI & supply chain:** expanded `docs-claims` CI check across all storefront and launch markdown files, and ignored compile-time unmaintained `RUSTSEC-2024-0370` in `deny.toml`.

## [2.7.2] - 2026-12-25

### Added
- **`android_get_setting` (new public API, the 16th tool):** a read-only tool that reads one stored setting over adb: `bluetooth_on`, `wifi_on`, `airplane_mode_on` or `screen_brightness`. Every other key is refused, and it only ever runs `settings get`. Python SDK: `client.get_setting(key)` returns a `StoredSetting`. A recipe check on a switch can name the setting behind it (`"setting": {"key": "wifi_on", "expected": "off"}`), which is read in addition to the screen; `wifi_off` and `bluetooth_off` do so. An older server or relay mode leaves this check out with a note in `RecipeResult.notes`.

### Fixed
- **Recipes, false success on a busy phone:** a switch that showed "off" only because Android was restarting the service behind it counted as done. Final checks now need two fresh reads in a row, "already off" is watched on the recorded page before the tap is left out, and on an overloaded phone the state of a switch is not accepted: the run stops and says why. Cause, numbers and limits: `docs/swarm-replay.md`.
- **`android_launch_app`:** waits up to 25 s instead of 10 s for the app to start.
- **`include_screen`:** JSON results carry `stale` or `still_changing` when their screen is old or still moving, as text results already did.

### Changed
- **Dependencies:** the unmaintained `chrono` crate (RUSTSEC-2026-0543) is replaced by `time`. The timestamp text in graph files, traces and exports is unchanged, and files from older versions still load.

## [2.7.1] - 2026-12-24

### Fixed
- **Bundled daemon jar:** the npm package 2.7.0 shipped the 2.6.0 daemon jar (it was built before the version bump), and the server refuses to deploy a daemon of another version. The jar is rebuilt, and `scripts/release.sh verify` now fails when the bundled jar does not carry the release version. The jar attached to the GitHub release 2.7.0 was correct.
- **Windows:** `droidpath-mcp` ran its main future on the 1 MiB main thread and overflowed the stack on `android_navigate_to_node` without a route; it now runs on a thread with a larger stack.

## [2.7.0] - 2026-12-24

### Changed
- **Benchmark agent loop (AndroidWorld harness):** each step shows "Step k of N" with a warning for the last three, the last step hands the state to the checker (`forced_finish` in the trace), one `task_complete` per episode is sent back if it came in the same turn as an unobserved change, and the prompt explains that a blocked step cannot be confirmed in benchmark mode: such an episode ends as `needs_confirmation`, is counted separately and is still a failure. A tap whose target moved earlier in the same turn is not sent. The safety gate defaults are unchanged. Not yet measured with a model.

### Added
- **`droidpath quickstart`:** checks adb, the device, the server and the Python SDK, downloads the server when it is missing (SHA-256 checked), starts the helper and prints the commands for a first recipe with the device filled in. It asks for `--serial` when several devices are attached and leaves a port alone that another device or program uses.
- **`record`:** `python -m droidpath record` (also `npx droidpath record`) does a task step by step (`launch`, `tap`, `type`, `key`, `wait`, `open`, `check`) and saves a checked recipe. A step that needs confirmation or a protected screen ends the recording and nothing is saved.
- **`first_page` on `android_launch_app`:** opens the app on its first page instead of the page it was left on, so a recorded task starts from the same place each time. Off by default; `record` uses it.
- **First recipe guide:** `docs/quickstart-recipes.md`, in English and Russian.
- **Python SDK:** `DroidPathClient(trace_dir=...)` records a trace; `DROIDPATH_DAEMON_PORT` sets the port; the server is also found in `~/.droidpath/bin`.
- **Traces:** each line carries the `status` of the result when there is one.
- **Clearing a field:** `android_type_text` with an empty `text` empties the focused field. It needs the on-device daemon; without it the tool returns an error, because adb can only insert.
- **Verified recipes (Python SDK):** `recipe_from_trace`, `run_recipe`, `Recipe` and `Postcondition` compile a successful trace into a model-free replay with postconditions, a one-shot fallback and an audit list. Traces with a confirmation or secure-screen stop are refused, and `confirmed` is never stored or sent.
- **Verified recipes, replay:** recorded coordinates become elements that are looked up on the live screen; a missing or ambiguous element stops the run with the step number and a hint to record again. New checks for the app in front and for a switch state, checks derived from the last screen, and an optional BACK or HOME after a failure.
- **`compile-recipe` and `run-recipe`:** new commands of `python -m droidpath`, also forwarded by `npx droidpath`. `export-test` accepts recipe files.
- **`recipes/verified/`:** six recipes compiled from recorded agent runs, with a repeat benchmark in `benchmarks/recipes/` and results in `docs/recipes-benchmark.md` (one emulator, no physical phone).
- **`include_screen` on acting tools:** the result carries the new screen, so an agent needs no separate `android_get_ui_tree` call after each action.
- **`format: "compact"` on `android_get_ui_tree`:** one text line per element instead of JSON, about 8 times smaller on 14 measured app screens. Text inside a pressable row is joined to the row, and field, switch and focus states are shown.
- **`append` on `android_type_text`:** keeps the text in the field and adds to its end. The result says whether the old text was replaced, kept, or the text went in at the cursor.
- **`android_launch_app` with a wrong package:** the `not_found` result lists the packages that can be launched.
- **`tap_scale` on screenshots:** multiply image coordinates by it to get tap coordinates.
- **`droidpath doctor --fix`:** runs the safe repairs (adb server start, adb forward) and prints the commands for everything else. It does not install packages or change device settings.
- **`droidpath-mcp trace junit <file.jsonl> [--out file.xml]`:** exports a recorded trace as JUnit XML.
- **`droidpath-mcp trace export <file.jsonl> [--format json|csv] [--out file]`:** exports a recorded trace as a flat audit table (seq, timestamp, tool, duration, error flag, status) with a JSON Schema in `schemas/trace-audit.schema.json`. No arguments, labels or result previews; CSV cells are made safe against spreadsheet formulas.
- **Supply-chain checks:** `deny.toml` and a `cargo-deny` job in CI, with notes in `docs/security-audit.md`. The first CI run is still pending.
- **Project docs:** `GOVERNANCE.md` and `docs/release-process.md` added; `SECURITY.md` refreshed.
- **Tests:** validation, timeout and hazard-gate tests for `android_launch_app`, `android_wait_for` and `android_set_slider`.
- **`droidpath start` and `droidpath doctor` without adb:** both exit 1 and print an install hint for each platform. Before, `doctor` exited 0.
- **Free benchmark metadata:** the result JSON carries `device_model`, `android_version` and `adb_version` (null when adb cannot supply them).
- **`check_claims.py --json`:** prints a list of `{path, line, message}` objects.
- **Desktop HUD:** pressing F fits the whole graph in the viewport.
- **More key names in `android_keyevent`:** TAB, SPACE, ESCAPE, MENU, DPAD_UP/DOWN/LEFT/RIGHT/CENTER, PAGE_UP, PAGE_DOWN, MOVE_HOME and MOVE_END; an unknown name gets an error that lists examples.
- **AndroidWorld harness, app preparation:** `prepare_apps.py` checks and repairs the app snapshots that AndroidWorld restores before each episode, and `run_eval.py` stops before the first model call when one is missing. `monkey` launches work on emulator images without hardware keys, so VLC gets its database.

### Fixed
- **`android_explore_and_click` without a tap:** when the label was on the screen but not marked as clickable (rows of a popup menu), or the screen already matched the target, nothing was tapped and the answer was still `arrived_via_graph`. It is now `not_tapped` with a reason and, if there is one, the element to tap by coordinates. The Python SDK treats it as a step that did not reach its goal.
- **Confirmation for popup-menu rows:** `android_tap_element` and `android_long_press` by coordinates, and sideways swipes, also judge a label under the point that belongs to no clickable element, so "Delete" in a contact's menu waits for confirmation. A tap on plain text that contains such a word is held as well.
- **Confirmation for payment dialogs:** "OK" in "Pay $20.00 to Alex?" and "Continue" under "Your card will be charged $20.00 today." wait for confirmation. The text around the button is read for paying, buying, subscribing and sending money, in English and Russian.
- **Typed text is no longer saved:** `shadow_graph.json`, the desktop app, SDK agent memory, recorded macros and the Companion graph leave out what was typed and what text fields show. A saved route that reaches a typing step stops with `needs_text` and asks for the text; a recorded macro gets a required parameter `text_1`, `text_2`, ... for it. Old graphs and memory databases are cleaned when they are opened, and the graph file is readable by its owner only. The Companion app learns its routes again once.
- **Traces recorded with the Python SDK did not compile:** the SDK sends `confirmed: false` on some calls, and `compile-recipe` took that for an approval. Only a plain `false` is accepted, and it is not stored; anything else is still refused.
- **Failed or blocked steps with a long result:** the trace cut the result before its status, so `compile-recipe` and the JUnit and audit exports could take the step for a good one.
- **Shortened links in recipes:** a trace hides the query of a URL, and the recipe then opened `?***`. Such a step is now refused.
- **`run-recipe` messages:** the error of the failed tool is shown, and a missing helper, device or an old server is named instead of the advice to record again. With several devices attached it asks for `--serial` before anything is sent.
- **Protected screen while a recipe reads the compact screen:** the run stops for a person, as it did for the JSON form.
- **Devices that are not ready:** `droidpath doctor` and `start` say when a phone is unauthorized or offline and what to do. Before, they reported no device.
- **`ANDROID_SERIAL`:** the npm commands, `record` and `run-recipe` follow it.
- **Windows virtual environments:** the npm command uses the active environment for the Python commands; `py -3` skipped it.
- **Taps on a screen that is still moving:** right after `android_launch_app` or during a scroll, `android_explore_and_click` could tap where a row had been a moment before and open the row next to it. The target is now looked up again by its label or id and tapped only when it is in the same place in two fresh reads and the screen, or the target itself, has been quiet for 250 ms. This also holds for saved routes and for `android_tap_element`, `android_long_press` and `android_set_slider` when they search by label or id. A target that is still moving after 2.5 s is not tapped and the result says so. The confirmation gate judges the tree that is tapped. Taps by raw coordinates are sent as before.
- **Taps that lists ignored:** injected touches now carry the finger tool type. Before it was "unknown", and lists that choose their touch handler by tool type dropped every tap without an error: in the system file manager no file or folder could be opened.
- **`include_vision` on recent Android versions:** the daemon copies the hardware screenshot before it reads pixels. Before, the image was missing and the result held `unable to getPixel()` (seen on Android 13).
- **`android_launch_app` under an open notification shade:** the shade is closed after the start, so the app is in front. Before, the result said `launched` while the shade still covered the app.
- **`android_set_slider` by `content_desc`:** a slider that exposes its label as text (the brightness slider does) is found too.
- **`state_after` read too early:** actions wait until the screen has reacted and is quiet (5 s at most), so `tree_hash_changed` is no longer `false` for a screen that opens a second later. Results arrive later than before: a tap on a settings row answers in about 1.5 to 2.8 s on the test emulator.
- **`android_explore_and_click` and row descriptions:** "Display" no longer opens Accessibility because its description starts with that word; the search scrolls on to the Display row.
- **`android_launch_app` with inner-class activities:** names such as `.Shell$HomeActivity` are quoted for the device shell, so apps like YouTube start.
- **Stale UI tree after typing or a screen change:** the daemon reads the screen again, without Android's node cache, once it has been quiet for 200 ms. Window changes are read without the cache at once.
- **`android_type_text` in forms:** the daemon drops the node cache before it looks for the focused field, so text no longer goes to the field that had the focus before.
- **Partial text matches:** an element labelled exactly as asked by its description wins over text that only contains the word, and prose that cannot be tapped is no longer a match for a word inside it.
- **Python SDK sockets and pipes:** the websocket client closes its socket when the handshake fails, and `DroidPathClient.close()` closes the process pipes once their reader threads have stopped.
- **Blocked `android_type_text` in traces:** the trace keeps the `requires_confirmation` status, so it is no longer exported as a passed test.
- **Explore auto-scroll:** swipe coordinates are computed in 64-bit and clamped, so extreme bounds from the daemon cannot overflow `i32`.
- **A momentary blank window reported as a secure screen:** between two windows an app has no accessibility root for a moment. Actions, `include_screen` and `android_get_ui_tree` now wait up to 3 s for it to pass, as `android_wait_for` did; a screen that stays blank and a biometric prompt are reported as before, and input to them is still refused.
- **Protected screens in `format: "compact"`:** the text starts with `secure_screen_active` instead of falling back to a JSON tree without a word about it, and results that carry no `screen` for this reason say `secure_screen: true`.
- **Screen read while the next page is still loading:** a keyboard or a bare status bar no longer counts as a loaded page, so the longer quiet period applies.
- **Compact screen text:** the status bar is left out while a dialog is open too, and a settings page of the keyboard app is shown instead of `keyboard: open`.
- **`requires_confirmation` without an instruction:** blocked `android_long_press` by label, `android_open_url` and `android_launch_app` now say to ask the user and repeat the call with `confirmed: true`, like the other tools.
- **Input sent twice:** when the daemon does not confirm a tap, swipe, key or text in time, the call returns an error that asks to read the screen. Before, the same input was sent again through adb, which could tap or type twice.
- **`android_set_slider` when nothing matches:** the error lists what is on the screen, like the other tools, instead of one bare sentence.

### Security
- **The "OK" of a dangerous dialog stops for confirmation:** the gate now also reads the window around a button. OK, Yes, Continue, Remove and similar labels, and the positive button of a standard dialog, return `requires_confirmation` when that window asks to uninstall, delete, force stop, clear data, reset or disable, or says that data will be deleted. This covers taps, long presses, explore, saved routes, ENTER-like keys and automatic popup closing, in English and Russian. "Cancel" and the "OK" of other dialogs stay free. Before, the "OK" of an uninstall dialog removed the app.
- **"Force stop" stops for confirmation**, and so does "Остановить" on an app's page.
- **Saved routes never repeat a publish tap:** `Post`, `Post now`, `Publish` and similar whole labels stop a route with `requires_confirmation`, including routes saved earlier. Direct taps keep their rules.
- **Dependencies:** `serde_json` 1.0.157 and `url` 2.5.9 fix four RustSec advisories (RUSTSEC-2026-0650, -0649, -0659, -0592). Seven `cargo audit` warnings remain; see `docs/security-audit.md`.
- **Relay token errors:** a rejected device or client token closes with a message that names the token kind and the fix, and the comparison no longer returns early on a length mismatch. The close code is unchanged.
- **More hazardous targets stop for confirmation:** unlabelled icons with ids such as `delete`, `btnDelete`, `pay`, `checkout`, `sendButton`; "Clear data", "Clear storage", "Empty trash", "Format SD card", "Очистить данные", "Очистить корзину", "Форматировать", "Заплатить"; and controls that say it only in their description.
- **`android_keyevent` with leading zeros:** `066` is ENTER for Android and now stops for confirmation like `66` when a hazardous button is on screen.
- **Passwords in the saved graph:** text that `android_type_text` puts into a password, PIN or card-code field is no longer recorded in `shadow_graph.json`. Before, only card and one-time-code numbers were removed from it. Text typed into other fields is still stored.

## [2.6.0] - 2026-12-14

### Added
- **QA input variation (`natural_timing`, `timing_seed`):** `android_tap_element`, `android_swipe` and `android_type_text` can vary the touch point inside the element bounds, the touch duration, the swipe path and the typing pace. Off by default; the result reports the seed, and `timing_seed` repeats a failing run.
- **`auto_vision_fallback`:** off by default on `android_get_ui_tree`, `android_explore_and_click` and `android_tap_element`; attaches a compressed screenshot with numbered boxes when fewer than 5 labelled nodes are visible or after 2 misses in a row. Never captures `FLAG_SECURE` screens.
- **SDK media fixtures (`push_media`, `cleanup_media`):** copy an image or video into the `DroidPath` gallery folders, wait for MediaStore to index it, and remove it afterwards.
- **SDK health checks (`check_health`, `ensure_healthy`):** probe the live screen once, or retry with exponential backoff and restart the server process when it has exited.
- **Model-free test export (`export_test`, `python -m droidpath export-test`, `npx droidpath export-test`):** turn a recorded macro into a standalone pytest file that replays fixed tool calls, with parameter overrides and an optional final `android_wait_for`. The npm command needs Python and the `droidpath` package.
- **Recipes (`recipes/`):** six versioned macros for common flows, including two human-in-the-loop recipes that stop at a hazardous step, with parameter docs and pytest export examples.
- **`android_launch_app` `foreground_confirmed`:** the result now says whether the launched package is the foreground window.
- **`android_wait_for` `has_ui_tree`:** the result now says whether a tree was available, so a timeout without a tree is not read as a missing label.
- **Python SDK `deploy()`:** now passes `daemon_jar` to `droidpath-mcp deploy`, along with the existing `serial` and `daemon_port`.
- **Python SDK confirmation parameters:** `tap_element(..., confirmed=True)` and `set_slider(..., confirmed=True)` proceed after a human approves a hazardous target; recorded macros never store or replay an approval.
- **Desktop HUD A\* route highlight:** the graph view marks the planned, active and finished route edges.

### Security
- **Send buttons need confirmation:** the hazard rules had no entry for sends, so a `Send` button was tapped without `requires_confirmation`, although the docs promised a stop. Whole labels such as `Send`, `Send message` and `Отправить`, and resource ids such as `btn_send`, are now gated in the core and in the Companion. Entries such as `Send feedback` stay free.
- **Direct input tools run the hazard and secure-screen checks:** `android_tap_element`, `android_long_press` and `android_set_slider` now return `requires_confirmation` for hazardous targets (Pay, Send, Delete...), including raw coordinate taps; `confirmed: true` after a human approves lets the action through. All six direct input tools (`android_tap_element`, `android_long_press`, `android_set_slider`, `android_swipe`, `android_type_text`, `android_keyevent`) now return `secure_screen_active` on secure screens; safe keys (Home, Back, volume, power, recents, wake) still work there.
- **Slide to pay and ENTER:** a sideways swipe that starts on a hazardous label, and ENTER, SPACE, DPAD_CENTER or `press_enter` while a Send or Pay button is on screen, stop with `requires_confirmation` until `confirmed: true`.
- **`android_tap_element` on a still screen:** a lookup by text, id or description no longer returns `element_not_found` when the screen has not changed for more than a second.
- **`android_wait_for` daemon connect:** when it is the first call of a session, it connects to the daemon instead of timing out without a tree.
- **First direct input call of a session:** it tries to connect first, so it passes the hazard and secure-screen checks too. If the daemon cannot start, input still goes over plain adb without a tree.
- **`android_wait_for` secure-screen grace:** a window without an accessibility root gets up to 3 seconds to draw before it reports `secure_screen_active`; biometric prompts named by the daemon stop it at once.
- **HITL recipes and browser timeout:** the `checkout_hitl` and `message_draft_hitl` recipes wait for the next screen before they tap; `browser_open_and_find` uses the tool's real 15 s maximum.
- **Split demo layout:** `scripts/render_split_demo.py` places phone footage on the right, so the counters no longer cover it.

### Docs
- README and comparison text now name the tools that stop on `FLAG_SECURE` screens (`android_navigate_to_node`, `android_explore_and_click`, `android_wait_for` and the six direct input tools) and say that screenshots are blocked, while safe keys still work.

### Current limitations
- Coordinates cannot be judged when there is no fresh accessibility tree.
- Buttons drawn without a label cannot be recognized.
- Hazard words cover English and Russian only.

## [2.5.2] - 2026-12-09

### Added
- **`android_long_press`:** long-press a node by label, or raw x/y, for a configurable duration.
- **`android_open_url`:** open a web link or deep link through a VIEW intent behind a strict URL guard; hazardous URLs stop at `requires_confirmation`.
- **`android_get_screen_info`:** read-only screen size, density, rotation and orientation. The server now has 15 tools; the Python SDK exposes `long_press`, `open_url` and `screen_info`.
- **Session trace:** `droidpath-mcp --trace <dir>` (or `DROIDPATH_TRACE_DIR`) records every tool call to an owner-only, redacted JSONL file (typed text is never saved), and `droidpath-mcp trace view <file.jsonl> [--out report.html]` renders a self-contained HTML report.
- **Demo scripts:** three real-app scenarios in `docs/demo` (Maps route, Chrome via `android_open_url`, a verify loop) with VHS tapes and the owner recording steps; the summary line counts real SDK calls.

### Docs
- One-line pitch at the top of the README, two named latency methods, a comparison matrix against other Android tools (`docs/comparison.md`) and a CI claims check (`scripts/check_claims.py`) that rejects numbers without a log.
- Tool tables, landing page, `llms.txt` and registry listing updated to 15 tools; the "next release" markers were removed.

### Changed
- Benchmark numbers relabelled (mock tree vs live tree) and numbers without a log were removed; "sub-millisecond" wording replaced by neutral wording in package metadata and the agent rule text.

## [2.5.1] - 2026-12-08

### Added
- **Companion navigation graph:** `shadow_graph.json` persisted in the core `SpatialGraphSnapshot` shape, screen hashing through JNI (`nativeScreenHash`), on-device A* (`nativeShortestPath`), and a Navigate control on the Live screen. Verified on a Pixel 10a: a two-hop route in 1 ms, replayed with per-hop hash checks in 477/460 ms (`docs/companion/phase4-report.md`).
- **Companion daily use:** tap recording into saved recipes, daily schedules with exact alarms and boot re-arming, result notifications, an opt-in token-gated `RUN_RECIPE` broadcast for Tasker/Home Assistant, and battery-settings entry points.
- **Localisation:** all Companion UI, notice and notification strings moved to `strings.xml` with a full Russian translation (`values-ru`).
- **Distribution docs:** `obtainium.json`, `docs/PRIVACY.md`, `docs/companion/distribution.md`, and ADR-003 on Play Store distribution. Release APKs are signed when the keystore secrets are set.

### Changed
- `android_type_text` now works through the daemon protocol in standalone and relay mode; the daemon gained a `type_text` command with `ACTION_SET_TEXT` and an optional IME enter.
- The computer-use adapter is part of the Python SDK (`droidpath[computer-use]`) instead of a separate package.
- The Companion requests battery settings through the system screen instead of the exempt-from-optimisation dialog, which Google Play restricts.

### Fixed
- The Companion had no launcher icon.
- The exact-alarm settings button failed on Android 10/11, where the action does not exist.
- The debug self-check receiver was exported in release builds; it now exists only in the debug manifest.
- rustfmt and ruff findings across the Rust crates and the Python SDK.

## [2.5.0] - 2026-12-08

### Added
- **Python SDK (`packages/droidpath-sdk-python`, `pip install droidpath`):** Stdlib-only `DroidPathClient`, all nine tools, structured `ToolResult`, image output, timeouts, concurrency, relay configuration, examples (basic, LangChain, Anthropic), tests, and trusted-publishing workflow.
- **Anthropic Computer-Use Adapter (`packages/computer-use-adapter`, `droidpath-computer-use`):** Drop-in `computer` tool execution, screenshot/accessibility observations, coordinate scaling, key mapping, safety-gate propagation, Anthropic example, unit + live tests, and a reproducible 5-task cost/latency/success benchmark.
- **Cloud Relay (`droidpath-relay`, `--relay`):** Self-hostable WebSocket relay, authenticated device/client roles, per-session streaming, one-consumer pairing, Rust local relay bridge, `droidpath-mcp --relay`, Kotlin `RelayBridge`, `--relay` / `--device-id` / `--relay-token`, docker-compose + docs, auth/offline/latency tests, and relay-mode serial/ADB-forward bypass.
- Release version synchronization for both Python packages.

### Stage 2-4 (SDK product layers)
- **Portable macros:** versioned, parameterized macro documents with `${parameter}` substitution, recording through real tool calls, replay through the same MCP transport (works over relay), safety stops, dry run, and a local `MacroStore` library.
- **Agent memory and macro-aware agent:** SQLite episodic/factual memory with keyword recall, `DroidPathAgent` planner loop, `RulePlanner`/`ScriptedPlanner`/optional `AnthropicPlanner`, shared macro model, and automatic episode recording.
- **Browser content bridge:** stdlib-only Chrome DevTools Protocol client (`BrowserSession`) for page text, element rects, clicks, and accessibility trees, with automatic temporary `adb forward` cleanup.

### Companion (Android app)
- **Standalone mode without Shizuku:** `AccessibilityService` hosts the daemon NDJSON protocol on `127.0.0.1:27289` (hello/snapshot/ping/tap/swipe/keyevent), with gesture dispatch and global actions, so the MCP server and recipes work on the phone alone.
- **Shizuku runtime:** the app starts and stops the daemon through a Shizuku UserService, applies relay settings from Developer mode (URL, device id, device/consumer tokens), shows a pairing QR, and keeps the daemon in a foreground service with a watchdog.
- **Consumer shell:** first-run onboarding, live screen tree with tap, task interpreter, plan review, run screen with stop, recipe library with the Night Light recipe, hazard blocking before taps, and a local JSONL audit log.
- **On-device A* through JNI:** `crates/droidpath-android` exposes the core `AStarPathfinder` to the Companion; verified on a Pixel 10a.
- **PyPI:** `droidpath 2.4.0` published with trusted publishing.

### Current limitations
- Relay mode currently returns an explicit error for `android_type_text`, which needs a local ADB companion.
- `BrowserSession` needs a local `adb` and is unavailable in relay-only mode.

## [2.4.0] - 2026-12-03

### Added
- **Daemon Build Version in `hello` Handshake (`daemon_version`):** The Kotlin daemon now reports its build version (generated single-source-of-truth from the Gradle project version) in the TCP `hello` frame; the Rust client parses it backward-compatibly (`None` for pre-2.4.0 daemons) and surfaces it through `android_graph_stats` `connection_state` so agents can assert daemon/client compatibility. The stale `android-daemon` Gradle version (previously pinned at `1.0.0`) now tracks the workspace release.
- **Release Automation (`scripts/release.sh`):** One-command fail-closed release tooling — `bump <version>` rewrites every version location (Cargo workspace, both `package.json`, `tauri.conf.json`, `server.json` version + `checksumsUrl`, `android-daemon` Gradle), `verify` runs the drift guard, `tag` requires a clean tree, and `publish` pushes `main` + tag to trigger the Release workflow.
- **Pre-Release Version Consistency Drift Guard:** New `version_consistency_tests` fail the build when any of the seven version locations, the `server.json` `checksumsUrl` release tag pin, or the `CHANGELOG.md` entry drift from the compiled release version.
- **CodeQL Security Scanning for Real Code:** Expanded weekly CodeQL analysis beyond workflow files to the full stack — Rust (buildless CodeQL extraction), buildless Java/Kotlin (`android-daemon`), and JavaScript/TypeScript (`packages/droidpath-cli`, Desktop HUD frontend).
- **aarch64 Linux Desktop HUD Bundles:** Release workflow now builds `.deb`/`.AppImage` Desktop HUD bundles on `ubuntu-24.04-arm` in addition to x86_64, matching the existing aarch64 MCP binary coverage.
- **Rust Lint Gates in CI:** `cargo fmt --all -- --check` and `cargo clippy --workspace --all-targets -- -D warnings` now run on every push/PR, and the workspace was reformatted to pass them.
- **Launch Content:** Added the Habr launch article (`docs/habr_article.md`, RU), GitHub social preview and thumbnail assets wired into both READMEs.

### Fixed
- **Kotlin Daemon Version Drift:** `android-daemon` reported `1.0.0` while the rest of the stack shipped `2.3.x`; the Gradle version is now generated into the daemon binary and enforced in sync by the drift guard.

## [2.3.0] - 2026-11-22

### Added
- **Autonomous Agent Infrastructure Repositioning (`README.md`, `docs/integrations.md`):** Repositioned DroidPath as high-performance execution infrastructure for autonomous Android AI agents with ready-to-run guides for **MCP**, **LangChain**, **CrewAI**, **OpenAI Function Calling**, and **Anthropic SDK**.
- **Standardized JSON Schema Exports (`schemas/` + `/schemas/*` HTTP + CLI `schemas`):** Single-source schema export from `DroidPathMcpServerCore::tool_definitions()` into OpenAI, Anthropic, and MCP formats via `droidpath-mcp schemas`, `droidpath schemas`, `GET /schemas/{openai,anthropic,mcp}.json`, and drift-checked static files under `schemas/` and `packages/droidpath-cli/assets/schemas/`.
- **Opt-In Hybrid UI Tree + Vision Streaming (`include_vision: true`):** Added Kotlin daemon `UiAutomation.takeScreenshot()` JPEG compressor (`capture_vision`) and multimodal MCP `[text, image/jpeg]` tool output on `android_get_ui_tree` — strictly opt-in (`false` by default) and hard-blocked on `FLAG_SECURE` screens.
- **Self-Correcting Agentic Failure Feedback Loop (`telemetry.rs` + `state.rs`):** On failed element lookups (`android_tap_element` / `android_explore_and_click`) or `PathDeviationError`, returns structured PII-redacted telemetry (`screen_delta`, newly appeared nodes, ranked `closest_candidates`, and `suggested_next_actions`) without calling `uiautomator dump` over a live Shadow DOM stream.
- **Headless Docker-Android Fleet Support:** Added `--daemon-port 0` dynamic ephemeral port allocation, `--wait-boot` (`sys.boot_completed`), `UiAutomation.connect()` backoff retries, `ADB_SERVER_SOCKET` support, auth-gated `--bind-host` (`DROIDPATH_BIND_HOST` + `DROIDPATH_AUTH_TOKEN`), graceful `SIGTERM`, `docker-compose.headless.yml`, and `docs/headless-docker.md`.
- **Live & Replay Agentic Benchmarks (`scripts/benchmark_agentic.mjs`, `docs/benchmarks.md`):** Verified live on unlocked Google Pixel 10a (`com.android.settings`, 54 nodes): `0.32 ms` steady-state Shadow DOM tree vs `2,423.9 ms` `adb uiautomator dump` (`7,575×` faster), `100%` (3/3) live E2E task success (`603 ms` Cold-Start / `561 ms` Warm A*), `452.33 ms` / `38.6 KB` Hybrid Vision JPEG vs `235.3 KB` raw PNG, and `$0.12` vs `$23.02` Pure Vision / `$88.20` XML per 1,000 tasks.

### Fixed
- **Shadow DOM Priority in `android_tap_element`:** Skips `adb shell uiautomator dump` fallback whenever live Shadow DOM is already fresh, preventing `exit 137` collisions and ensuring deterministic structured failure feedback on real hardware.

## [2.2.1] - 2026-11-22

### Added
- **MCP `ToolAnnotations` & 100% Schema Coverage:** Added `McpToolAnnotations` (`title`, `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) across all 9 MCP tools, documented every parameter with explicit coordinate units/constraints/defaults (`android_swipe` raised from 33% to 100%), removed internal jargon, and added explicit sibling usage guidance and return/error contracts.
- **Glama Registry Container & GitHub Security Posture:** Added multi-stage `Dockerfile` and `.dockerignore`, Dependabot vulnerability/update configuration (`.github/dependabot.yml`), CodeQL static analysis workflow (`.github/workflows/codeql.yml`), and full GitHub Community Standards (`CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `ACCESSIBILITY.md`, issue & PR templates).

### Fixed
- **MCP `initialize` Protocol Negotiation:** Negotiates requested `protocolVersion` across `2024-11-05`, `2025-03-26`, and `2025-06-18` so both legacy and strict MCP 2025 inspectors complete handshake cleanly.

## [2.2.0] - 2026-11-22

### Added
- **Cross-Device Zero-PII Android Settings Seed Graph (`SeedGraphCatalog`) & Seed-to-Real Hydration:** Pre-populates new graphs with 20 canonical `com.android.settings` screens and 19 deterministic edges (EN/RU + Pixel/AOSP/OneUI/HyperOS/OxygenOS semantic aliases, zero coordinates, zero PII) that automatically hydrate into exact device hashes, selectors, and coordinates on first live traversal (opt-out via `DROIDPATH_DISABLE_SEED_GRAPH=1`). 100% bit-exact `shadow_graph.json` interoperability with AndOnMac `v2.5.0`.
- **Fail-Closed SHA-256 Supply-Chain Verification:** Release workflow now publishes `checksums.txt` for all binaries, desktop bundles, installers, and `android-daemon.jar`; `scripts/install.sh`, `scripts/install.ps1`, and `packages/droidpath-cli` verify SHA-256 fail-closed with 2-hop GitHub → external S3 CDN redirect pinning and atomic installation.
- **Desktop HUD Seed Graph Styling:** Live SVG Spatial Graph Explorer visually distinguishes seeded vs. hydrated vertices and edges, with telemetry counters (`seed_vertex_count`, `hydrated_vertex_count`).
- **Expanded Native Installer MCP Client Auto-Configuration:** `--configure-mcp` (`install.sh`) and `-ConfigureMcp` (`install.ps1`) now support `gemini` and `antigravity` in addition to `cursor`, `claude`, and `all`.
- **Windows CI Runtime Verification for `install.ps1`:** Added real `windows-latest` CI test invoking `powershell.exe -File scripts/install.ps1` against a 2-hop GitHub → S3 CDN mock server (`application/octet-stream` `checksums.txt`, redirect pinning, MCP config generation, and fail-closed tamper rejection).
- **MCP Ecosystem & Registry Readiness:** Added official MCP Registry `server.json`, `glama.json`, `SECURITY.md`, `CHANGELOG.md`, and complete copy-paste configs for Claude Desktop, Cursor, Claude Code, VS Code / Copilot, Gemini CLI, Antigravity, and LM Studio / HTTP SSE.

### Security
- **Strict RFC 6454 Loopback HTTP/SSE Hardening:** Enforced exact loopback `Origin` and `Host` validation plus `Content-Length` enforcement on `droidpath-mcp --http` (`127.0.0.1:8766`).

### Changed
- Reordered README onboarding to lead with 100% working-today native GitHub Release installers (`install.sh` / `install.ps1`) and direct `droidpath-mcp` binary MCP configs, clearly documenting local-clone usage for `packages/droidpath-cli`.

## [2.1.1] - 2026-11-21

### Fixed
- Resolved `ClientSession` resync deadlock in `android-daemon` and guarded snapshot enqueues against losing control frames.
- Added `InputInjector` and TCP cancellation guards plus cold-start `hello` wait synchronization.
- Handled Windows loopback TCP SYN delay in `wait_for_hello` test and cleaned up Clippy lints.

## [2.1.0] - 2026-11-21

### Added
- Native `UiAutomation` input injection (`tap`, `swipe`, `keyevent`) directly over daemon TCP `:27189` with zero-fling 120Hz swipes and automatic `adb` fallback.
- Dynamic cold-start exploration (`android_explore_and_click` and `auto_explore: true`), Luhn `<CARD>` and `<OTP>` PII scrubbing, `Back-to-Root` drift recovery, `Smart Scroll-to-Selector`, `consecutiveFailures` edge decay, and HITL / `FLAG_SECURE` safety gates.
- Unified 2.0s 1x presentation showcase GIF across documentation.

## [2.0.0] - 2026-11-19

### Added
- Cross-platform zero-JVM Rust core (`droidpath-core`) and standalone native MCP CLI (`droidpath-mcp`) for Windows, Linux, and macOS.
- Cross-platform Tauri v2 Desktop HUD (`apps/droidpath-desktop`) with embedded `scrcpy-server` H.264 → WebCodecs mirroring, 3-color Agentic HUD, interactive HITL controls, and live SVG Spatial Graph Explorer.
- Node.js CLI (`packages/droidpath-cli`) and bundled LLM onboarding rules (`.cursorrules`, `CLAUDE.md`, `GEMINI.md`, `docs/system_prompt.md`).

## [1.0.2] - 2026-11-15

### Fixed
- Added swipe fling quiescence and updated showcase HUD visuals.

## [1.0.1] - 2026-11-15

### Fixed
- Hardened HTTP/SSE transport, POSIX shell quoting, and multi-predicate tap matching.

## [1.0.0] - 2026-11-15

### Added
- Initial release of DroidPath: headless Kotlin Shadow DOM daemon (`android-daemon.jar`), persistent Spatial Graph engine, Layer 3 A* symbolic UI router, and MCP server bridge.
