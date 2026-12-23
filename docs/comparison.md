# DroidPath vs other mobile automation tools

Every tool below is good at something. This page is about which layer you need,
not which project is "best".

How to read it: every cell about another project is taken from that project's
own README, opened on 2026-12-09, and the source is linked under the table.
"Not verified" means the README does not say, and we did not test it ourselves.
DroidPath cells point to files in this repository. Nothing on this page is a
benchmark of the other tools. For measured output size and completeness on the
same screens, see [`tool-comparison.md`](tool-comparison.md).

## Matrix

| | **DroidPath** | [mobile-mcp](https://github.com/mobile-next/mobile-mcp) [1] | [Droidrun / Mobilerun](https://github.com/droidrun/droidrun) [2] | [Maestro](https://github.com/mobile-dev-inc/Maestro) [3] | [Appium](https://github.com/appium/appium) [4] |
| --- | --- | --- | --- | --- | --- |
| Platforms | Android only (`README.md`, `docs/compatibility.md`) | iOS simulator and real device, Android emulator and real device | Android and iOS (real devices and simulators or emulators); also hosted "Mobilerun Cloud" phones | Android, iOS and web; "Physical iOS devices are not yet supported" | "iOS, Android, macOS, Windows, and more" through drivers such as `xcuitest` and `uiautomator2` |
| Host PC needed | Yes for the USB/Wi-Fi setup (`adb`, MCP server). The optional Companion APK runs on the phone alone (`docs/companion/README.md`) | Yes: Node.js 20+, Xcode command line tools and/or Android Platform Tools | Runs "on your machine" with `adb` and the Portal app on the device; cloud option exists | Yes: Java 17+ on macOS, Linux or Windows (WSL) | Server process on a host; requirements not verified (README defers to the installation docs) |
| How it reads the screen | Accessibility tree streamed by an on-device daemon; JPEG only if you pass `include_vision: true` | Accessibility snapshots by default, screenshot and coordinate taps as an alternative | Accessibility tree plus screenshots; `--vision` and `--vision-only` flags | "The platform's accessibility layer"; no vision mode mentioned | WebDriver-based automation; how the screen is read for an LLM is not verified |
| Token cost | Modeled, not measured with a live LLM: see `docs/benchmarks.md` section 4 | No figures; README calls the accessibility approach "fast and cheap" and image-token free | Not verified | Not verified (README says it is "built for coding agents" and ships an MCP server in the CLI) | Not verified |
| Remembers routes between sessions | Yes, a persistent graph (`shadow_graph.json`) | Not stated | Not verified | Not verified | Not verified |
| License | MIT (`LICENSE`) | Apache-2.0 | MIT | Apache-2.0 (Maestro Studio is free but not open source) | Apache-2.0 |

Sources (all opened 2026-12-09):

1. mobile-mcp README: <https://github.com/mobile-next/mobile-mcp>
2. Droidrun README: <https://github.com/droidrun/droidrun>
3. Maestro README: <https://github.com/mobile-dev-inc/Maestro>
4. Appium README: <https://github.com/appium/appium>

## Pick another tool when

- **You need iOS.** DroidPath does not support it. mobile-mcp lists iOS
  simulators and real devices, Droidrun lists iOS real devices and simulators,
  and Appium lists the `xcuitest` driver. Maestro supports iOS simulators but
  its README says physical iOS devices are not yet supported.
- **You want a test suite, not an agent.** Maestro (flows) and Appium
  (WebDriver) are built for repeatable tests. DroidPath is built for an agent
  driving a live device.
- **You already have an Appium codebase** and page objects. Keep it.
- **The app exposes no accessibility nodes** (games, canvas, DRM video). Any
  tool that reads only the accessibility tree is blind there; use a
  screenshot-based path. DroidPath keeps opt-in hybrid vision for that case.

## Pick DroidPath when

- The target is Android and the agent has to act across several screens, and you
  want a known route executed locally instead of re-planned every turn.
- You want safety gates in the tool layer (`requires_confirmation` for payments
  and deletes, `FLAG_SECURE` stops in navigation, explore, wait and direct input).
- You want one MCP interface that also works through a relay to a device behind
  NAT (`docs/relay.md`).

## Latency

DroidPath's one measured number is a full RPC round-trip from the host for
`android_get_ui_tree` on a Pixel 10a, 37.68 ms steady state, against 704.4 ms for
a raw PNG screenshot over `adb` in the same run. Both the method and the log are
in [`docs/benchmarks.md`](benchmarks.md#two-named-latency-methods).
We have no comparable measurement for the other tools, so this page does not
rank latency.

## Mixing them

DroidPath is not a replacement for a test framework. A common setup is
DroidPath for live device control by an agent, and Appium or Maestro for the
regression suite.
