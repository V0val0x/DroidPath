# Registry & directory listing kit (DroidPath v2.8.0)

Ready-to-paste text for the Official MCP Registry (`io.github.V0val0x/droidpath`), Glama, mcprush, and similar MCP directories.
Everything below is limited to what the `v2.8.0` release actually ships.

## Publishing updates to the Official MCP Registry

`server.json` is kept in sync with `v2.8.0` and includes the npm `droidpath` package (`npx -y droidpath mcp`) alongside GitHub Releases metadata. To publish a new release entry:

```bash
mcp-publisher login github
mcp-publisher publish
```

## Short description (<= 100 chars, for `server.json` `"description"`)

Persistent A* UI router & Shadow DOM MCP server for autonomous Android control (Win/Linux/macOS)

## Long description

DroidPath gives an AI agent a live, structured view of an Android screen and a persistent graph of
how screens connect. A Kotlin daemon streams the accessibility tree; a Rust core records screens and
taps into `shadow_graph.json` and plans multi-step routes with A*. Hazardous actions (payments,
sends, deletes) stop at `requires_confirmation`, and `FLAG_SECURE` screens pause the agent. Seventeen
MCP tools over stdio or HTTP/SSE. Windows, Linux, macOS. MIT.

## Tags / keywords

android, mcp, accessibility, ui-automation, agents, a-star, routing, adb, rust, kotlin, computer-use, python-sdk

## Tools (seventeen in release v2.8.0)

| Tool | One-line description |
|---|---|
| `android_navigate_to_node` | Shortest multi-step route to a screen or element over the persisted graph; `auto_explore` falls back to live discovery. |
| `android_explore_and_click` | Find and tap one element on the current screen (or `Screen > Item`) with bounded auto-scroll and edge recording. |
| `android_get_ui_tree` | Compact live UI tree; optional JPEG (`include_vision`), off by default and blocked on secure screens. |
| `android_graph_stats` | Read-only graph telemetry: vertices, edges, daemon status. |
| `android_list_devices` | Lists USB, Wi-Fi and emulator ADB targets. |
| `android_tap_element` | Tap by coordinates or selector; misses return structured feedback. |
| `android_swipe` | Touch swipe or drag with graph recording. |
| `android_type_text` | ASCII/Unicode text entry with optional ENTER. |
| `android_keyevent` | System and hardware key events. |
| `android_launch_app` | Open an app by package name; returns the foreground window. |
| `android_wait_for` | Wait for a label to appear or disappear. |
| `android_set_slider` | Set a slider (brightness, volume) to an exact fraction. |
| `android_long_press` | Long-press a label or x/y for context menus and drag handles. |
| `android_open_url` | Open a web link or deep link through a VIEW intent; unsafe schemes rejected, checkout-like URLs need confirmation. |
| `android_get_screen_info` | Read-only screen size, density, rotation and orientation. |
| `android_get_setting` | Read the stored Wi-Fi, Bluetooth, airplane mode or brightness setting; nothing else, read-only. |
| `android_batch_actions` | Execute an ordered batch of actions in one round trip, stopping immediately on safety gates or errors. |

## Install snippets

```bash
# Zero-friction MCP server via npm (downloads verified binary + launches stdio)
npx -y droidpath mcp

# Python SDK
pip install droidpath
```

```bash
# macOS / Linux prebuilt binary installer
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

```powershell
# Windows prebuilt binary installer
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

```json
{
  "mcpServers": {
    "droidpath": {
      "command": "npx",
      "args": ["-y", "droidpath", "mcp"]
    }
  }
}
```

## Links

- Website: https://v0val0x.github.io/DroidPath/ (`docs/index.html`)
- Source: https://github.com/V0val0x/DroidPath
- Releases and checksums: https://github.com/V0val0x/DroidPath/releases/tag/v2.8.0
- npm CLI / MCP wrapper: https://www.npmjs.com/package/droidpath
- PyPI SDK: https://pypi.org/project/droidpath/
- Official MCP Registry: `io.github.V0val0x/droidpath`

## Claims deliberately left out

Earlier headline latency numbers measured reads from the local Shadow DOM cache, not a fresh
device read. Do not use them in listings; `docs/benchmarks.md` names the method behind each number.
