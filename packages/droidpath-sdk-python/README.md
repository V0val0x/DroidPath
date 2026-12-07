# droidpath — Python SDK

Official Python client for [DroidPath](https://github.com/V0val0x/DroidPath), the
sub-millisecond Shadow DOM execution layer for autonomous Android agents.

It spawns `droidpath-mcp --stdio`, performs the MCP handshake, and exposes all
nine DroidPath tools as typed Python methods. No MCP client framework required.

```bash
pip install droidpath
```

Until the PyPI release is live, install from the repository:

```bash
git clone https://github.com/V0val0x/DroidPath.git
pip install ./DroidPath/packages/droidpath-sdk-python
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
| Hand-write JSON schemas for every call | Nine typed methods with validation |
| Parse `content[]` blocks and `isError` | `ToolResult.data`, `.status`, `.image`, `.require_ok()` |
| Blocked event loop or lost stderr | Thread-safe client, bounded stderr tail, timeouts |
| Manual daemon deploy | `deploy=True` or `client.deploy()` |

## Requirements

- Python 3.9+
- `droidpath-mcp` from the [latest release](https://github.com/V0val0x/DroidPath/releases)
  on `PATH`, or `DROIDPATH_MCP_BIN=/path/to/droidpath-mcp`
- One Android device with USB debugging, or a running `android-daemon`

## The nine tools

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

`navigate_to_node` and `explore_and_click` return structured statuses
(`arrived`, `needs_selection`, `requires_confirmation`, `secure_screen_active`,
`no_route`, ...) instead of raising, so agent loops can branch on them:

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

## Entitlements and usage

Free usage needs no configuration. Paid tiers activate with a signed license:

```python
from droidpath import UsageGuard, UsageMeter, load_entitlements

guard = UsageGuard(load_entitlements(), UsageMeter())
guard.require_and_consume("agent", "agent_runs")
print(guard.status())
```

Keys look like `DP1.<payload>.<signature>` and are verified with
`DROIDPATH_LICENSE_SECRET` (never embedded in the SDK). Tiers are `free`, `pro`,
and `team`; daily counters live in `~/.droidpath/usage.json`. `DroidPathAgent`
and `run_macro` accept an optional `usage=UsageGuard(...)` and deny work when the
feature or quota is exhausted, without silently downgrading.

## Portable macros

Record a sequence of tool calls once and replay it on any device, including
through the cloud relay:

```python
from droidpath import DroidPathClient, MacroParameter, MacroStore

with DroidPathClient() as client:
    with client.recording(
        "open_display",
        parameters=(MacroParameter("target", required=False, default="Display"),),
    ) as recording:
        client.navigate_to_node("Display", auto_explore=True, step_timeout_ms=5000)
    macro = recording.finish()

    store = MacroStore()
    store.save(macro)
    run = client.run_macro(macro)
    print(run.success, run.stopped_reason)
```

Macros are versioned JSON (`schema_version`), support `${parameter}` placeholders,
and never auto-confirm hazardous actions: `requires_confirmation`,
`secure_screen_active`, `needs_selection`, and route failures stop the run.
`run.dry_run()` plans without touching the device. `MacroStore` keeps a local
library under `~/.droidpath/macros` with import/export. A full example lives in
`examples/macros.py`.

## Browser content (Chrome DevTools Protocol)

Chrome's native UI is in the accessibility tree, but its web content is one
opaque `WebView` node. `BrowserSession` bridges to Chrome's existing DevTools
socket so the page itself is readable and clickable:

```python
from droidpath import BrowserSession, pick_tab

with BrowserSession(serial="61061JEA307110") as browser:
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
