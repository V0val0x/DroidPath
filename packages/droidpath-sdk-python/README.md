# droidpath — Python SDK

Official Python client for [DroidPath](https://github.com/V0val0x/DroidPath), the
low-latency Shadow DOM execution layer for autonomous Android agents.

It spawns `droidpath-mcp --stdio`, performs the MCP handshake, and exposes all
all sixteen DroidPath tools as typed Python methods. No MCP client framework required.

```bash
pip install droidpath
```

```python
from droidpath import DroidPathClient

with DroidPathClient(deploy=True) as client:
    result = client.navigate_to_node("Night Light", auto_explore=True)
    print(result.status, result.data)
```

## Why a dedicated SDK

| Raw MCP plumbing | `droidpath` SDK |
| --- | --- |
| Spawn subprocess + frame NDJSON + correlate IDs | `DroidPathClient()` does it |
| Hand-write JSON schemas for every call | Sixteen typed methods with validation |
| Parse `content[]` blocks and `isError` | `ToolResult.data`, `.status`, `.image`, `.require_ok()` |
| Blocked event loop or lost stderr | Thread-safe client, bounded stderr tail, timeouts |
| Manual daemon deploy | `deploy=True` or `client.deploy()` |

## Requirements

- Python 3.9+
- `droidpath-mcp`, which this package does not contain. `npx -y droidpath quickstart`
  downloads it to `~/.droidpath/bin`, where the SDK finds it. Or take it from the
  [latest release](https://github.com/V0val0x/DroidPath/releases) and put it on `PATH`
  or in `DROIDPATH_MCP_BIN=/path/to/droidpath-mcp`
- One Android device with USB debugging, or a running `android-daemon`

## The sixteen tools

```python
client.navigate_to_node("Display > Night Light", auto_explore=True)
client.explore_and_click("Battery Saver")
client.get_ui_tree(include_vision=True)
client.graph_stats()
client.list_devices()
client.tap_element(text="OK")
client.swipe(500, 1600, 500, 400, duration_ms=250)
client.type_text("hello", press_enter=True)
client.keyevent("BACK")
client.launch_app("com.android.settings")
client.wait_for("Night Light", timeout_ms=3000)
client.set_slider(resource_id="com.android.systemui:id/slider", fraction=0.5)
client.long_press("Photos", duration_ms=600)
client.open_url("https://example.com")
client.screen_info()
client.get_setting("bluetooth_on").on  # stored value: True, False or None
```

Wait for a label to appear and then disappear, instead of sleeping
(`examples/basic.py`):

```python
client.wait_for("Night Light", state="appeared", timeout_ms=3000).require_ok()
client.wait_for("Night Light", state="disappeared", timeout_ms=3000).require_ok()
```

Every method returns a `ToolResult`:

```python
result = client.get_ui_tree()
result.require_ok()          # raises DroidPathToolError on isError
nodes = result.nodes         # list[dict]
payload = result.data        # parsed JSON or raw text
image = result.image         # ImageContent | None
image.save("screen.jpg")     # decode base64 and write
```

`navigate_to_node`, `explore_and_click` and the direct input methods return
structured statuses (`arrived`, `needs_selection`, `not_tapped`, `requires_confirmation`,
`secure_screen_active`, `no_route`, ...) instead of raising, so agent loops can
branch on them:

```python
result = client.explore_and_click("Send")
if result.status == "requires_confirmation":
    ask_human(result.data["blocked_action"], result.data["hazard_reason"])
elif result.status == "secure_screen_active":
    wait_for_unlock()
elif result.status == "needs_selection":
    for candidate in result.data["candidates"][:20]:
        print(candidate)
```

`tap_element`, `set_slider`, `swipe`, `type_text` and `keyevent` accept
`confirmed=True` after a human approves a hazardous target; without it they
return `requires_confirmation`. All six direct input methods (`tap_element`,
`long_press`, `set_slider`, `swipe`, `type_text`, `keyevent`) return
`secure_screen_active` on secure screens, where safe keys (Home, Back, volume,
power, recents, wake) still work. Recorded macros never store or replay an
approval.

## QA input variation

`natural_timing=True` on `tap_element`, `swipe` and `type_text` varies the touch
point inside the element bounds, the touch duration, the swipe path and the
typing pace. It is off by default and meant for testing touch targets, gesture
handling and text fields. The result text carries the seed, and `timing_seed`
repeats the same variation:

```python
import re

first = client.tap_element(text="OK", natural_timing=True)
seed = int(re.search(r"seed=(\d+)", first.text).group(1))
again = client.tap_element(text="OK", natural_timing=True, timing_seed=seed)
```

## Vision fallback

`auto_vision_fallback=True` on `get_ui_tree`, `explore_and_click` and
`tap_element` attaches a JPEG with numbered boxes only when the tree has fewer
than 5 labelled nodes or the last two element lookups missed. It is off by
default and never captures a `FLAG_SECURE` screen:

```python
result = client.get_ui_tree(auto_vision_fallback=True)
if result.image:
    result.image.save("marked.jpg")
    print(result.data["vision"]["marks"])
```

## Media fixtures

`push_media` copies an image or video into the device gallery and waits until
MediaStore lists it. `cleanup_media` removes the file and its entry again:

```python
from droidpath import cleanup_media, push_media

pushed = push_media("fixtures/photo.jpg", serial="emulator-5554")
print(pushed.remote_path, pushed.indexed)
cleanup_media(pushed)
```

## Health checks

`check_health` reads the live screen once and reports whether it is usable.
`ensure_healthy` retries with exponential backoff and restarts the server
process if it has exited, for long unattended runs:

```python
from droidpath import DroidPathClient, check_health, ensure_healthy

with DroidPathClient() as client:
    print(check_health(client))
    print(ensure_healthy(client, attempts=5))
```

## Export a macro as a test

`export_test` turns a recorded macro into a standalone pytest file that replays
fixed tool calls, with no model. The generated test fails instead of confirming
a gated step:

```bash
python -m droidpath export-test recipes/browser_open_and_find.json \
  -o test_browser.py \
  -p url=https://example.com -p expected_text="Example Domain"
```

`npx droidpath export-test` forwards the same arguments from the npm CLI and
needs Python and the `droidpath` package installed. A verified recipe file works
too: the test then also checks the recipe's postconditions.

## Recipes

`recipes/` ships six versioned macros for common flows, including two
human-in-the-loop recipes that stop at a hazardous step. Parameters and the
first-run caveats are in `recipes/README.md`:

```python
from droidpath import DroidPathClient, Macro

macro = Macro.load("recipes/browser_open_and_find.json")
with DroidPathClient() as client:
    run = client.run_macro(
        macro,
        {"url": "https://example.com", "expected_text": "Example Domain"},
        dry_run=True,
    )
    print(run.success, run.stopped_reason)
```

## Verified recipes

A verified recipe is a successful trace turned into a replay that needs no model
and checks its own result. The short way is `record`, which does a task step by
step and saves it ([five-minute guide](https://github.com/V0val0x/DroidPath/blob/main/docs/quickstart-recipes.md)):

```bash
python -m droidpath record battery.json --goal "Open the Battery page" \
  --do "launch com.android.settings" --do "tap Battery" --do "check Battery usage"
```

To compile the trace of a script or an agent session, record with
`DroidPathClient(trace_dir="traces")` or `droidpath-mcp --trace <dir>`, use
`include_screen: true` on each action, and call
`android_get_ui_tree(format: "compact")` after typing, because a trace hides the
result of typed text. Then compile and run:

```bash
python -m droidpath compile-recipe trace.jsonl -o wifi_off.json --name wifi_off --goal "Turn Wi-Fi off"
python -m droidpath run-recipe wifi_off.json --serial emulator-5554 --on-failure home
```

`npx droidpath compile-recipe` and `npx droidpath run-recipe` forward the same
arguments. `run-recipe` exits with 0 when it passed, 1 when it failed and 3 when
it stopped for a person. `--dry-run` prints the steps, `--json` the full result.

```python
from droidpath import DroidPathClient, Recipe, recipe_from_trace, run_recipe
from droidpath.recipes import label_present

recipe = recipe_from_trace(
    "trace.jsonl", "contact", "Create a contact",
    parameters={"name": "***"},           # traces redact typed text; one per text, in order
    postconditions=[label_present("${name}")],
    derive=True,                          # add checks read from the last screen
)
recipe.save("contact.json")
with DroidPathClient(serial="emulator-5554") as client:
    result = run_recipe(client, recipe, {"name": "Ada"}, on_failure="home")
print(result.success, result.failed_step, result.stopped_reason, result.hint)
```

- **Checks:** `label_present`, `label_absent`, `text_contains`, `package_is` and
  `element_state` (a switch is on or off). A check that does not hold on the last
  screen of the trace is refused. Read the derived checks before you trust them.
- **Taps:** a recorded coordinate is replaced by the element that was there. The
  replay looks for that element on the live screen and taps it where it is now.
  When it is missing or there twice, the run stops, names the step and says that
  the task should be recorded again. A switch that already has the recorded end
  state is left alone.
- **Failure:** nothing is sent after the first failed step. `on_failure="back"` or
  `"home"` presses that key once to leave the screen. Finished steps are not undone.
- **Gated actions:** traces with a `requires_confirmation` or
  `secure_screen_active` stop, or with `confirmed`, are refused. A replay stops at
  once on those statuses, never sends `confirmed`, presses nothing and skips the
  fallback.
- **Fallback:** a `fallback(goal, screen)` callable, for example your agent, runs
  once after a failed step or check. The checks then decide about success.
- A recipe with no check is `unverified` and needs `allow_unverified=True`.

Six recipes and their measured replay numbers are in `recipes/verified/` and
`docs/recipes-benchmark.md`. A recipe does not raise the success rate of a first run.

## Agent memory and macro-aware agent

`AgentMemory` stores episodes and facts in local SQLite, and `DroidPathAgent`
runs a goal through a planner while reusing the same macro model:

```python
from droidpath import AgentMemory, DroidPathAgent, DroidPathClient, RulePlanner

memory = AgentMemory()
with DroidPathClient() as client:
    agent = DroidPathAgent(client, planner=RulePlanner(), memory=memory)
    run = agent.run("open Display and touch")
    print(run.success, run.summary)

    for episode in memory.recall("display"):
        print(episode.goal, episode.outcome, episode.score)
```

Planners implement `decide(goal, context) -> AgentDecision`. The SDK includes
`RulePlanner` (no API key), `ScriptedPlanner` (tests), and `AnthropicPlanner`
when `anthropic` is installed. Decisions can call any MCP tool or replay a
`Macro`; `requires_confirmation` and `secure_screen_active` always stop the loop.
Every run is written back to memory as an episode.

## Browser content (Chrome DevTools Protocol)

Chrome's native UI is in the accessibility tree, but its web content is one
opaque `WebView` node. `BrowserSession` bridges to Chrome's existing DevTools
socket so the page itself is readable and clickable:

```python
from droidpath import BrowserSession, pick_tab

with BrowserSession(serial="emulator-5554") as browser:
    tab = pick_tab(browser.tabs(), url_prefix="https://example.com")
    print(browser.page_text(tab))          # visible page text
    print(browser.element_rect(tab, "a"))  # CSS-pixel rect
    browser.click(tab, "a")                # scroll into view and click
    for node in browser.accessibility_tree(tab):
        print(node.get("role", {}).get("value"))
```

`BrowserSession` creates one temporary `adb forward` on entry and removes it on
exit; nothing in Chrome is reconfigured. The `Accessibility` CDP domain is
enabled and disabled on the same connection. Requires a local `adb` (not
relay-only mode) and Chrome with USB debugging enabled. This is different from
`DroidPathClient`, which handles the Android UI around the browser.

## Concurrency

One client process can serve many threads. Requests are correlated by JSON-RPC
id, so out-of-order responses are safe:

```python
from concurrent.futures import ThreadPoolExecutor

with DroidPathClient() as client, ThreadPoolExecutor(max_workers=8) as pool:
    stats = list(pool.map(lambda _: client.graph_stats(), range(32)))
```

## Timeouts and failures

- `DroidPathTimeout` — no response within the per-call deadline. The request is
  removed from the pending table; late responses are ignored.
- `DroidPathConnectionError` — the subprocess exited or its pipes closed.
  `client.stderr_tail` contains the last lines emitted by the server.
- `DroidPathRpcError` — a JSON-RPC error object (`code`, `message`, `data`).
- `DroidPathProtocolError` — malformed response envelope or bad `content[]`.
- `DroidPathToolError` — raised only by `ToolResult.require_ok()`.

Tool-level failures do **not** raise by default. This mirrors MCP and keeps
agent loops in control of recovery.

## Relay mode (no USB / no adb)

```python
with DroidPathClient(
    relay_url="wss://relay.example.com",
    relay_token="client-shared-secret",
    relay_device_id="pixel-8",
) as client:
    print(client.get_ui_tree().nodes)
```

The SDK passes `--relay/--relay-token/--device-id` to `droidpath-mcp`, which
bridges the relay WebSocket to the same local A* router. See
[`docs/relay.md`](https://github.com/V0val0x/DroidPath/blob/main/docs/relay.md).

## Handshake compatibility

The SDK sends MCP `initialize` with protocol version `2025-03-26`. If an older
server answers `-32601 Method not found`, startup continues and tools remain
usable (`client.server_info` stays `None`).

## Development

```bash
cd packages/droidpath-sdk-python
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
cargo build -p droidpath-mcp --manifest-path ../../Cargo.toml
pytest
mypy src tests
ruff check src tests
```

The test suite includes a threaded NDJSON mock of `android-daemon`, a fake
`adb`, and end-to-end tests against the real Rust binary.

## License

MIT. See [LICENSE](https://github.com/V0val0x/DroidPath/blob/main/LICENSE).
