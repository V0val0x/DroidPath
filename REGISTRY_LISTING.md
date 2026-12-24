# Registry & directory listing kit (DroidPath v2.5.0)

Ready-to-paste text for the official MCP Registry, mcprush, Glama and similar directories.
Everything below is limited to what the v2.5.0 release actually ships.

## Why mcprush shows v2.4.0

mcprush mirrors the official MCP Registry. The registry's latest entry for
`io.github.V0val0x/droidpath` is 2.4.0, while `server.json` in this repo is already 2.5.0.
Publishing 2.5.0 to the registry is what updates the listing. It needs your GitHub login.

```bash
# from the repo root (verify flags against the current mcp-publisher docs first)
mcp-publisher login github
mcp-publisher publish
```

## Short description (<= 100 chars, for server.json "description")

Persistent A* UI router and live accessibility (Shadow DOM) MCP server for autonomous Android control.

## Long description

DroidPath gives an AI agent a live, structured view of an Android screen and a persistent graph of
how screens connect. A Kotlin daemon streams the accessibility tree; a Rust core records screens and
taps into `shadow_graph.json` and plans multi-step routes with A*. Hazardous actions (payments,
sends, deletes) stop at `requires_confirmation`, and secure screens pause the agent. Fifteen MCP tools
over stdio or HTTP/SSE. Windows, Linux, macOS. MIT.

## Tags / keywords

android, mcp, accessibility, ui-automation, agents, a-star, routing, adb, rust, kotlin, computer-use, python-sdk

## Tools (fifteen in release 2.5.2)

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
| `android_get_setting` | Read the stored Wi-Fi, Bluetooth, airplane mode or brightness setting; nothing else, read-only. Not in a release yet. |

The published registry entry lists fewer tools until 2.5.2 is published.

## Install snippets

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```
```powershell
# Windows
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```
```json
{ "mcpServers": { "droidpath": { "command": "droidpath-mcp", "args": ["--stdio"] } } }
```

## Links

- Website: https://v0val0x.github.io/DroidPath/ (`docs/index.html`)
- Source: https://github.com/V0val0x/DroidPath
- Releases and checksums: https://github.com/V0val0x/DroidPath/releases/tag/v2.5.0
- PyPI SDK: https://pypi.org/project/droidpath/

## Why there is no "one-line install" badge on mcprush

The registry entry has no `packages` section; distribution is described only under
`_meta ... publisher-provided` (GitHub Releases). Directories that offer one-line install need a
package type the registry knows (npm, PyPI, OCI, NuGet, MCPB). The repo has an npm CLI package
(`packages/droidpath-cli`) and a PyPI SDK, but I did not verify that the npm package is published
or that either one launches the MCP server, so I have not added a `packages` entry. If you publish
the npm package, add its `mcpName` to `package.json` and a matching `packages` block to `server.json`.

## Claims deliberately left out

Earlier headline latency numbers measured reads from the local Shadow DOM cache, not a fresh
device read. Do not use them in listings; `docs/benchmarks.md` names the method behind each number.
