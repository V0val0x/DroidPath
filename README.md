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
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/v0val0x/droidpath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

**English** | [Русский](README_RU.md) | [简体中文](README_ZH.md) | [Website](https://v0val0x.github.io/DroidPath/) | [60-second video](https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath_v2.6_60s_web.mp4) | [Guide](docs/guide.md)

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

**npm.** Starts the helper on the phone. For the client configs it uses a `droidpath-mcp` binary from `~/.droidpath/bin` or `PATH`, which the installer above puts there:

```bash
npx -y droidpath start --configure
```

**Python SDK.** Needs the `droidpath-mcp` binary too. Install it inside a virtual environment:

```bash
pip install droidpath
```

**No computer.** The [Companion app](android-app) (arm64) runs DroidPath on the phone itself.

</details>

Then ask your agent:

> Open Settings on my phone, go to Battery and tell me the charge level.

If something does not connect, `npx -y droidpath doctor` checks adb, the phone, the helper and the client configs. `npx -y droidpath doctor --fix` also runs the safe repairs (adb server start, adb forward) and prints the commands for the rest.

## What's new in v2.7.2

- **16 MCP tools** (including `android_get_setting`). All tools: [guide](docs/guide.md).
- **[Local private agent](examples/local-private-agent/)**: a fully local phone agent (Hermes Agent + Ollama + DroidPath), no cloud.
- **[Offline local LLM eval](benchmarks/local_llm_eval/)** and **[Bank-Drain safety benchmark](benchmarks/safety_benchmark/)** with real qwen3 results.
- **[Community Leaderboard](benchmarks/leaderboard/)** for reproducible model runs, plus the **[37.68 ms screen-read challenge](docs/challenge-032ms.md)** ([method/logs](docs/benchmarks.md)).

## How it works

Many phone agents take a screenshot, ask a model where to tap, and repeat for every step. DroidPath reads the accessibility tree, the same list of buttons and labels Android gives to screen readers.

1. **It reads names, not pixels.** The agent gets "Directions, button, at 209, 1696" and does not have to find it in a picture.
2. **It remembers routes.** Steps that led to a new screen are saved in a map. The next time, one `android_navigate_to_node` call walks the whole known path.
3. **It stops when it matters.** Payments, sending and deleting return `requires_confirmation`. Password fields are masked on the phone. Navigation, waits and direct input stop on screens that Android marks as secure.

A screen read took `37.68 ms` on a Pixel 10a, against `704.4 ms` for a PNG screenshot over adb ([log](benchmarks/logs/agentic_live_2026-12-08.json), [method](docs/benchmarks.md)).

## What we measured

All of it comes from scripts in this repository, on an emulator, without any model call or leaderboard. We wrote DroidPath and these tests, so read them as a description of our own setup, not as a ranking.

**Size of one screen description**, average of 14 Settings and stock-app screens, o200k tokens (a proxy, not the count of any specific model), against the raw `uiautomator dump` of 5422 tokens:

| Output | Tokens | Interactive elements kept | Labels kept |
|---|---:|---:|---:|
| agent-device `snapshot`, interactive only | 248 | 97% | 93% |
| Android-MCP `Snapshot` | 269 | 74% | 93% |
| **DroidPath `include_screen`** | 295 | 100% | 100% |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99% | 97% |
| DroidPath `android_get_ui_tree` | 2051 | 100% | 100% |

DroidPath is not the smallest here: the shortest output, from agent-device, is about 19% smaller and keeps fewer elements. What the `include_screen` text offers is a small size with nothing dropped. Per screen numbers, the other tools, versions, commands and limits: [tool comparison](docs/tool-comparison.md). To repeat it: [`benchmarks/compare_tools`](benchmarks/compare_tools/README.md).

**Task success on a small AndroidWorld sample.** On 18 of the 116 task templates (the simpler ones), with our own harness and the same model for both arms, DroidPath passed 50 of 54 episodes and a screenshot agent 46 of 52, at about $0.04 against about $0.34 estimated per episode. This is not a leaderboard result and does not cover the full suite. Details and caveats: [estimate and pilot](docs/benchmark-estimate.md).

**Safety.** Of five risky taps tried on an emulator, DroidPath held back three and let through "Force stop" and the "OK" that confirms an uninstall, because it judged only the label under the tap. The gate now also reads the dialog around an agreeing button and stops on uninstall, delete, force-stop, clear-data and similar questions (English and Russian). Re-run on an emulator with a one-command test (50 scenarios): 38 of 39 plainly risky taps were held back (the last one sent nothing and says so), 0 of 41 harmless taps were stopped; where a button does not say what it does, the gate is still weak (5 of 8 held), it wrongly stops harmless labels such as "Charge level", and unnamed icons and other languages are not covered. The fixes were written with these scenarios in view. Details, open holes and how to repeat it: [gate test](docs/gate-test.md). The original test is in the [tool comparison](docs/tool-comparison.md).

## What it is not good at

- **Games, maps and drawn content.** If an app does not describe something to Android, the tree does not have it. In the demo above, the café names in the result list are missing from the tree. Pass `include_vision: true` to add a screenshot.
- **Full trees are not small.** `android_get_ui_tree` averaged 2051 tokens over 14 screens, and a live screen was about 2,900 tokens once ([log](benchmarks/logs/agentic_live_2026-12-08.json)), more than one screenshot. The short `include_screen` text and known routes are what keep a task cheap.
- **iOS.** DroidPath is Android only.
- **Proof on a public benchmark.** There is no AndroidWorld leaderboard result: the official table is archived, and our pilot above covers a sample of easy templates only. The first pilot scored 0 of 20 and we [published it](benchmarks/androidworld/RESULTS_2026-12-08.md), then found faults in our harness that made it invalid. A run over all 116 templates is not done yet.

## Pick your way in

| You want to | Start here |
|---|---|
| Control a phone from Cursor, Claude, Gemini or VS Code | [Client setup](docs/integrations.md) |
| Write Python that drives a phone | [Python SDK](packages/droidpath-sdk-python/README.md) |
| Record a phone task once and repeat it as a test | [First recipe in five minutes](docs/quickstart-recipes.md) |
| Turn an agent session into a repeatable test | [Recipes](recipes/README.md) and `droidpath export-test` |
| Use Anthropic computer use on Android | [Adapter](docs/computer-use.md) |
| Reach a phone on another network | [Self-hosted relay](docs/relay.md) |
| Run many emulators in Docker | [Headless setup](docs/headless-docker.md) |
| Use it without writing code | [DroidPath for everyone](docs/for-everyone.md) |

All 16 tools, the architecture and building from source are in the [guide](docs/guide.md). How it differs from mobile-mcp, Droidrun, Maestro and Appium, with sources: [comparison](docs/comparison.md).

## Help out

[Good first issues](docs/good_first_issues.md) are small and described step by step. Bug reports with a phone model and Android version help the most, because every vendor changes something. See [CONTRIBUTING](CONTRIBUTING.md) and the [security policy](SECURITY.md).

If DroidPath saved you time, a star helps other people find it.

[MIT License](LICENSE)
