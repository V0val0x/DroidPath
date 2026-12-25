# Migrating from `mobile-mcp` to DroidPath

This guide maps `mobile-mcp` workflows and MCP configuration to DroidPath (`v2.7.2`, 16 MCP tools) for Android automation.

## 1. Replace the MCP server configuration

If your MCP client (Claude Desktop, Cursor, Cline, Gemini CLI, OpenCode) currently points at `@mobilenext/mobile-mcp`, replace the server entry with DroidPath:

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

Verify your device connection and deploy the on-device accessibility daemon:

```bash
npx -y droidpath doctor --fix
```

For multi-client auto-configuration (Claude Desktop, Cursor, Gemini CLI, Antigravity), run `npx -y droidpath init`.

## 2. Tool-by-tool mapping

DroidPath exposes 16 MCP tools (full schemas in [`schemas/mcp-tools.json`](../schemas/mcp-tools.json)). Instead of repeating screenshot + coordinate-click loops for every screen, prefer `android_navigate_to_node` and `android_explore_and_click`.

| Typical `mobile-mcp` action | DroidPath MCP tool | Key difference |
|---|---|---|
| List connected devices | `android_list_devices` | Lists USB, Wi-Fi, and emulator ADB targets. |
| Get screen dimensions | `android_get_screen_info` | Read-only width, height, density, rotation, and orientation. |
| Launch an app | `android_launch_app` | Opens by package name and waits for the foreground window change; supports `first_page` reset. |
| Open a link / deep link | `android_open_url` | Opens via Android `VIEW` intent; rejects unsafe schemes and gates checkout-like URLs behind `requires_confirmation`. |
| List elements / screenshot | `android_get_ui_tree` | Returns the live structured Shadow DOM accessibility tree by default (no screenshot). Vision JPEG is opt-in (`include_vision: true`) and blocked on `FLAG_SECURE` screens. |
| Tap element / coordinates | `android_explore_and_click` or `android_tap_element` | `android_explore_and_click` resolves by label (or `"Screen > Item"`), auto-scrolls bounded containers, and records edges into `shadow_graph.json`. |
| Multi-screen navigation | `android_navigate_to_node` | Plans and executes the shortest A* route locally across the persisted Spatial Graph; set `auto_explore: true` to fall back to live discovery on unseen screens. |
| Swipe / scroll | `android_swipe` | Supports coordinate swipes, directional scrolling, and optional QA path variation (`humanize`). |
| Long press | `android_long_press` | Long-press by label or coordinates for context menus and drag handles. |
| Type text | `android_type_text` | ASCII and Unicode input with optional `press_enter`; password fields are masked on-device. |
| Press hardware/system key | `android_keyevent` | Sends Android key events (`BACK`, `HOME`, `ENTER`, volume, etc.). |
| Wait for UI state | `android_wait_for` | Waits for a label to appear or disappear without polling screenshots. |
| Adjust slider / seekbar | `android_set_slider` | Sets a slider (brightness, volume, seekbar) to an exact fraction (`0.0` to `1.0`). |
| Read stored system toggle | `android_get_setting` | Read-only check for `wifi_on`, `bluetooth_on`, `airplane_mode_on`, or `screen_brightness`. |
| Inspect navigation graph | `android_graph_stats` | Read-only vertex/edge counts, current state hash, and daemon health. |

> **Scope note:** DroidPath is Android-only. If you need iOS simulator/device control in the same client, keep your iOS MCP server alongside `droidpath` under a separate `mcpServers` key.

## 3. Update your agent prompt / workflow

With `mobile-mcp`, agents typically loop: capture screenshot -> inspect -> tap `(x, y)` -> capture screenshot.

With DroidPath, update your system prompt (or run `npx -y droidpath rules`) to follow three rules:

1. **Navigate first with A\*:** Call `android_navigate_to_node(target="...", auto_explore=true)` for multi-step goals. Once a route is recorded in `shadow_graph.json`, repeat visits execute locally in one tool call.
2. **Use Shadow DOM, not screenshots:** Call `android_explore_and_click(target="...")` or `android_get_ui_tree()` instead of requesting vision frames unless you explicitly need non-text imagery.
3. **Verify toggles without guessing:** Use `android_get_setting` to confirm `wifi_on`, `bluetooth_on`, `airplane_mode_on`, or `screen_brightness` after toggling.

## 4. Handle built-in safety gates

DroidPath enforces two deterministic runtime gates that `mobile-mcp` does not enforce by default. Your agent loop should check for both statuses:

- **`status: "requires_confirmation"`** — Returned before hazardous actions (payments, transfers, sends, deletes, factory resets, checkout URLs). Stop immediately, show `blocked_action` and `hazard_reason` to the human, and only pass `confirmed: true` after explicit approval in the current session. See [`benchmarks/safety_benchmark/README.md`](../benchmarks/safety_benchmark/README.md).
- **`status: "secure_screen_active"`** — Returned when Android's `FLAG_SECURE` or biometric prompt is active. Stop immediately and ask the user to authenticate on the physical device; DroidPath refuses input and vision capture while active.

## 5. Next steps

- Framework adapters (LangChain, OpenAI Agents SDK, CrewAI, Gemini CLI): [`examples/integrations/`](../examples/integrations/README.md)
- Detailed comparison with other Android stacks: [`docs/comparison.md`](comparison.md)
- Tool-by-tool benchmark methodology: [`docs/tool-comparison.md`](tool-comparison.md)
