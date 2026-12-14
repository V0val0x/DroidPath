# DroidPath press kit

Everything a newsletter, MCP directory, podcast or awesome-list maintainer
needs. Facts only: nothing here is aspirational.

## Identity

- **Name:** DroidPath
- **Tagline:** Android execution layer for AI agents
- **One-liner:** Android control for AI agents through the accessibility tree
  instead of screenshots, with a persistent A* graph that remembers routes.
- **Maintainer:** [V0val0x](https://github.com/V0val0x) on GitHub
- **License:** MIT
- **Website / docs:** <https://v0val0x.github.io/DroidPath/>
- **Code:** <https://github.com/V0val0x/DroidPath>

## Short descriptions

- **10 words:** Android control for AI agents, without screenshot guessing.
- **25 words:** DroidPath streams Android's accessibility tree, routes multi-screen flows with a persistent A* graph, and exposes fifteen
  MCP tools.
- **50 words:** DroidPath is an open-source execution layer for Android agents.
  A Kotlin daemon streams accessibility diffs, a Rust core builds a persistent
  screen graph and runs A* routes locally, and the same router is exposed over
  MCP, a Python SDK, an Anthropic computer-use adapter, and a self-hostable
  relay. No root, no account.

## Facts

- Fifteen MCP tools: navigate, explore-and-click, UI tree, graph stats, device
  list, tap, swipe, type text, keyevent, launch app, wait for, set slider, long
  press, open URL, screen info.
- Hosts: Windows, macOS, Linux. Device: Android 8.0+ with USB debugging.
- No root, no Play Store app, no account. The daemon runs through `adb`.
- Optional hybrid vision: compressed JPEG plus the structured tree, blocked on
  `FLAG_SECURE`.
- Hazardous actions stop at `requires_confirmation`, including taps, long
  presses and sliders on hazardous targets; navigation, explore, wait and direct
  input tools stop on secure screens, while safe keys still work.
- Self-hostable WebSocket relay for devices behind NAT.
- Python SDK: macros, SQLite agent memory, macro-aware agent, browser CDP bridge.
- Anthropic computer-use adapter with a reproducible five-task benchmark.
- Android Companion app: standalone mode through an AccessibilityService (no Shizuku, no computer), Shizuku-backed daemon control, relay pairing QR, saved recipes and a local audit log.
- JNI bridge that runs the core A* on the device.

## Verified numbers

| Claim | Evidence |
| --- | --- |
| 37.68 ms steady-state `android_get_ui_tree` vs 2,504.7 ms `uiautomator dump` (66x); method: full RPC round-trip from the host, definitions in `docs/benchmarks.md` | `benchmarks/logs/agentic_live_2026-12-08.json`, Pixel 10a |
| One LLM call for a multi-screen route instead of 4-10 | A* route execution in the Rust core |
| 2.56x fewer tokens, 2.61x lower cost, 5/5 vs 5/5 success (modeled: mock daemon and scripted oracle, no log under `benchmarks/`) | `docs/computer-use.md`, `packages/droidpath-sdk-python/benchmarks/compare_computer_use.py` |

## Assets

- Social/OG image: `docs/assets/og.jpg` (1200x630)
- GitHub social preview: `assets/social-preview.png`
- README thumbnail: `assets/thumbnail.png`
- Motion demo: `assets/demo-droidpath-presentation.gif`
- Launch video (60 s master, 30 s vertical, 15 s teaser): published on
  GitHub Releases (`v2.5.0`, generated from `launch-video/`)

## Suggested links for a listing

- Repository: <https://github.com/V0val0x/DroidPath>
- Landing page: <https://v0val0x.github.io/DroidPath/>
- Getting started: <https://github.com/V0val0x/DroidPath/blob/main/docs/getting-started.md>
- Integrations: <https://github.com/V0val0x/DroidPath/blob/main/docs/integrations.md>
- Benchmarks: <https://github.com/V0val0x/DroidPath/blob/main/docs/benchmarks.md>
- Relay: <https://github.com/V0val0x/DroidPath/blob/main/docs/relay.md>
- Comparison: <https://github.com/V0val0x/DroidPath/blob/main/docs/comparison.md>

## Distribution checklist

Channels that can be closed from this repository or an account:

- [x] GitHub Pages landing page + homepage metadata
- [x] MCP Registry manifest (`server.json`, `io.github.V0val0x/droidpath@2.5.0`)
- [x] Glama listing
- [x] PyPI: `droidpath` 2.5.0 (trusted publishing)
- [x] MCP Registry: `io.github.V0val0x/droidpath` 2.4.0 (2.5.0 manifest in `server.json`)
- [ ] Companion APK distribution (F-Droid / Play policy review)
- [ ] PyPI: `droidpath-computer-use` (needs its own pending publisher)
- [ ] Smithery / mcp.so / PulseMCP / MCP Market (needs an account)
- [ ] awesome-mcp-servers and other awesome lists (pull request)
- [ ] Hacker News / Reddit / LinkedIn launch posts (human-reviewed drafts)
- [ ] YouTube upload of the launch video (needs an account)

## Do not say

- "Works with every app." It does not: accessibility varies by app, and
  `FLAG_SECURE` screens are blocked on purpose.
- "Zero setup." USB debugging has to be enabled once.
- "Cloud service" or "SaaS". DroidPath is local-first, MIT, and has no account.
- Any customer, revenue or star count that is not public on GitHub.
