<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg">
  <img alt="DroidPath: Android control for AI agents through the accessibility tree, not screenshots" src="./assets/header-light.svg" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

**Let your AI agent use an Android phone.** DroidPath is an MCP server that tells the agent what is on the screen, taps the right button by name, and stops before anything is paid, sent or deleted. No root, MIT license.

[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&color=blue)](https://github.com/V0val0x/DroidPath/releases)
[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![MCP server score on Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

**English** | [Русский](README_RU.md) | [Website](https://v0val0x.github.io/DroidPath/) | [60-second video](https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath_v2.6_60s_web.mp4) | [Guide](docs/guide.md)

![DroidPath opens Google Maps, filters coffee places by rating and starts a walking route in three tool calls](assets/demo-maps.gif)

<sub>Scripted run of DroidPath tools on an Android emulator. Loading waits are cut.</sub>

## Try it

You need `adb` and an Android 8.0+ phone with USB or wireless debugging turned on.

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

This installs the server, starts the helper on the phone and adds DroidPath to Cursor, Claude, Gemini and Antigravity. It checks SHA-256 of every binary, but it is still a script piped into a shell, so [read it first](scripts/install.sh).

<details>
<summary>Windows, npm, Python, or no computer at all</summary>

**Windows PowerShell**

```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

**npm.** Uses a `droidpath-mcp` binary that is already in `~/.droidpath/bin` or on `PATH`:

```bash
npx -y droidpath start --configure
```

**Python SDK**

```bash
pip install droidpath
```

**No computer.** The [Companion app](android-app) (arm64) runs DroidPath on the phone itself.

</details>

Then ask your agent:

> Open Settings on my phone, go to Battery and tell me the charge level.

If something does not connect, `npx -y droidpath doctor` checks adb, the phone, the helper and the client configs. `npx -y droidpath doctor --fix` also runs the safe repairs (adb server start, adb forward) and prints the commands for the rest.

## How it works

Many phone agents take a screenshot, ask a model where to tap, and repeat for every step. DroidPath reads the accessibility tree, the same list of buttons and labels Android gives to screen readers.

1. **It reads names, not pixels.** The agent gets "Directions, button, at 209, 1696" and does not have to find it in a picture.
2. **It remembers routes.** Steps that led to a new screen are saved in a map. The next time, one `android_navigate_to_node` call walks the whole known path.
3. **It stops when it matters.** Payments, sending and deleting return `requires_confirmation`. Password fields are masked on the phone. Navigation, waits and direct input stop on screens that Android marks as secure.

A screen read took `37.68 ms` on a Pixel 10a, against `704.4 ms` for a PNG screenshot over adb ([log](benchmarks/logs/agentic_live_2026-12-08.json), [method](docs/benchmarks.md)).

## What it is not good at

- **Games, maps and drawn content.** If an app does not describe something to Android, the tree does not have it. In the demo above, the café names in the result list are missing from the tree. Pass `include_vision: true` to add a screenshot.
- **Full trees are not small.** A live screen can be about 2,900 tokens ([log](benchmarks/logs/agentic_live_2026-12-08.json)), more than one screenshot. The saving comes from known routes, where the agent does not need the tree at every step.
- **iOS.** DroidPath is Android only.
- **Proof on a public benchmark.** There is no valid AndroidWorld result yet. The first pilot scored 0 of 20 and we [published it](benchmarks/androidworld/RESULTS_2026-12-08.md), then found faults in our harness that made it invalid. The harness is repaired, the model run is still to come.

## Pick your way in

| You want to | Start here |
|---|---|
| Control a phone from Cursor, Claude, Gemini or VS Code | [Client setup](docs/integrations.md) |
| Write Python that drives a phone | [Python SDK](packages/droidpath-sdk-python/README.md) |
| Turn an agent session into a repeatable test | [Recipes](recipes/README.md) and `droidpath export-test` |
| Use Anthropic computer use on Android | [Adapter](docs/computer-use.md) |
| Reach a phone on another network | [Self-hosted relay](docs/relay.md) |
| Run many emulators in Docker | [Headless setup](docs/headless-docker.md) |
| Use it without writing code | [DroidPath for everyone](docs/for-everyone.md) |

All 15 tools, the architecture and building from source are in the [guide](docs/guide.md). How it differs from mobile-mcp, Droidrun, Maestro and Appium, with sources: [comparison](docs/comparison.md).

## Help out

[Good first issues](docs/good_first_issues.md) are small and described step by step. Bug reports with a phone model and Android version help the most, because every vendor changes something. See [CONTRIBUTING](CONTRIBUTING.md) and the [security policy](SECURITY.md).

If DroidPath saved you time, a star helps other people find it.

[MIT License](LICENSE)
