# DroidPath vs other Android automation stacks

Every tool below is good at something. This page is about which layer you need,
not which project is "best".

| | **DroidPath** | Appium / UiAutomator2 | Maestro | Raw `adb` + `uiautomator` | Screenshot-only computer use |
| --- | --- | --- | --- | --- | --- |
| Primary user | Autonomous AI agents | QA engineers, test suites | QA and product teams | Scripts and ops | General-purpose vision agents |
| Observation | Incremental Shadow DOM diffs from an on-device daemon | WebDriver XML tree per request | YAML-driven view hierarchy | Full XML dump per call | JPEG/PNG every turn |
| Latency | ~38 ms steady-state tree reads (Pixel 10a) | Round trip per command | Round trip per step | ~2.4 s per dump on a Pixel 10a | Network + image tokens every turn |
| Multi-screen routing | Persistent A* graph executed on-device-side | Test code drives each step | Flow file drives each step | Manual scripts | Model reasons over each screenshot |
| LLM calls per flow | One for a known route | None (code), or one per model step | None (script), or one per model step | None | One per action |
| Structured failure feedback | PII-redacted deltas, closest candidates, next actions | WebDriver error | Step failure | stderr / empty XML | Whatever the model notices |
| Hazard gating | `requires_confirmation` built in | App-level | App-level | None | Prompt-level |
| FLAG_SECURE handling | Vision and input pause | Depends on app | Depends on app | Screenshot black or fails | Black image |
| Setup | Rust MCP server + Kotlin daemon | Appium server + driver | Maestro CLI | `adb` + shell | Any model + screenshot tool |

## When DroidPath is the right layer

- Your agent needs to **act across several screens** and you want the route
  executed locally rather than re-planned every turn.
- You care about **token cost and latency**, so a structured tree beats a JPEG.
- You need **safety gates** for payments, deletes, or locked screens.
- You want **one interface** (MCP) that works from Python, TypeScript, Claude
  computer use, or a relayed device behind NAT.

## When something else is the better tool

- **Appium/UiAutomator2** if you already have a WebDriver test suite and a
  large page-object codebase.
- **Maestro** if you want a small YAML flow runner for smoke tests without an
  LLM in the loop.
- **Raw adb** for one-off ops scripts where you control every command.
- **Screenshot-only computer use** for apps with no accessibility tree at all
  (games, canvas, DRM video), where vision is the only channel. DroidPath keeps
  hybrid vision available for exactly those cases.

## Mixing them

DroidPath is not a replacement for a test framework. A common setup is:
DroidPath for the agent's live device control, Appium or Maestro for the
regression suite, and a relay for devices that are not on the same network.
