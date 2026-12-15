# Free audit: which AndroidWorld tasks can DroidPath's 9 tools pass? (2026-12-08)

Method: read android_world task code (no model calls, cost 0). Agent tools today: get_ui_tree, tap_element, explore_and_click, navigate_to_node, swipe, keyevent, type_text, graph_stats, list_devices (+ task_complete pseudo-tool).
Verdicts are my reading of the code, not measured results.

| Group (tasks) | Checker reads | Needs beyond current tools | Verdict |
|---|---|---|---|
| System: Wifi/Bluetooth on/off (8 incl. Verify) | adb `settings get global wifi_on` etc. | open Settings (no launch tool: HOME + drawer search) | feasible; Verify tasks need only a correct "already on" answer from real state, not the status-bar icon |
| System: Brightness (4) | adb `settings get system screen_brightness` == 255 / 1 | slider drag (swipe) | feasible but fragile; M3A also failed Max |
| Clock: Timer, Stopwatch (3) | ui_elements, content_description | keypad entry; tree must expose content_desc | blocked until tree fidelity is checked (we saw text "Stop", empty desc vs expected "Pause") |
| Contacts, SMS, Phone (15) | sqlite/adb | text entry, app launch | feasible; call-answer tasks need telephony events |
| Markor notes/files (14), Files (2) | file contents on device | text entry, long-press for some | mostly feasible; Transcribe Receipt/Video need vision |
| Calendar (8), Expense (9), Recipe (13) | app sqlite | forms, date pickers, long lists (scroll) | feasible but long; *FromImage / *FromGallery need vision |
| Camera (2), AudioRecorder (2) | files created | permission dialogs, shutter/record taps | feasible |
| VLC (2), Retro music (4), Simple Draw Pro (1), OsmAnd (3), Gallery (1) | app state/files | custom views, drawing via swipe | uncertain; custom views may expose poor trees |
| Browser (4) + MiniWoB (WebView) | page state | WebView tree, coordinates | uncertain; likely weak without vision |
| Information retrieval (answer questions) | answer text | read tree, scroll | best fit for tree-only agents |

Counts come from class definitions (98 classes incl. base/Verify variants); the official suite is 116 task templates. Not exact.

## Concrete blockers to fix before any paid run
1. No app-launch tool.
2. Agent trusts the status bar instead of reading real state; no verify-before-complete.
3. Tree fidelity: content_description and state labels (checked/enabled) must match uiautomator; test free with a diff script.
4. Vision-only tasks (about 6) are out of reach for a tree-only agent; report them separately, not as failures.

## Free benchmarks (no API cost)
- Oracle replay: scripted (non-LLM) action lists executed through DroidPath tools and graded by the real AndroidWorld `is_successful`. Shows the ceiling of tools+tree, and catches harness bugs like the Wifi mismatch. Cost: 0.
- Tree-fidelity diff: DroidPath tree vs `uiautomator dump` on the same screens; metrics: missing nodes, missing content_desc, tokens per screen. Cost: 0, and token compression is DroidPath's actual selling point.
- Latency/throughput: tree fetch ms, A* route replay ms, repeated 100x. Cost: 0.
- Safety-gate test: scripted hazardous actions must return requires_confirmation / secure_screen_active. Cost: 0.
- Model-based but free: local open model (e.g. via Ollama) on AndroidWorld or MobiBench (arXiv 2512.12634, offline a11y-tree dataset). Quality will be lower and hardware-dependent; not tested.
