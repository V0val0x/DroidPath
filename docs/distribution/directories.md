# Directory and launch copy

Ready-to-paste text. Every number points to a committed log; nothing here quotes the AndroidWorld pilot
(its DroidPath arms are not publishable, see `benchmarks/androidworld/RESULTS_2026-12-08.md`).
Submissions are made by the maintainer; this file only prepares the text.

## Core facts (reuse everywhere)

- One line: Persistent A* UI router and live accessibility (Shadow DOM) MCP server for autonomous Android control.
- Fifteen MCP tools over stdio or HTTP/SSE. Rust core, Kotlin on-device daemon, Python SDK, Node CLI. Windows, Linux, macOS. MIT.
- Measured (Pixel 10a, `benchmarks/logs/agentic_live_2026-12-08.json`): fresh tree read 37.68 ms steady-state vs 2,504.7 ms for
  `adb uiautomator dump`; tree payload 11.7 KB vs 29.4 KB.
- Safety: payments, transfers, sends and deletes return `requires_confirmation`; secure screens pause the agent.
- Not claimed: end-to-end task success rates against third-party suites.

## awesome-mcp-servers style list entry

```
- [V0val0x/DroidPath](https://github.com/V0val0x/DroidPath) - Android control for agents: live accessibility tree, a remembered screen graph with A* routing, fifteen MCP tools, confirmation gate for payments and deletes. Rust, MIT.
```
Check the target list's own format and category (mobile / device control) before opening the pull request.

## Glama

`glama.json` already lists the maintainer. Claim the server on glama.ai and paste the one-line description above.

## Show HN

Title: `Show HN: DroidPath, an MCP server that gives AI agents a map of your Android phone`

Body:
> Agents that drive Android usually take a screenshot at every step. DroidPath instead reads the live accessibility tree from a small
> on-device daemon and keeps a graph of screens it has already seen, so "open Display > Night Light" can be planned as one route
> instead of a loop of screenshots and model calls. It speaks MCP (fifteen tools), has a Python SDK, and an optional Companion app
> that runs recorded recipes on the phone itself.
>
> What I measured on a Pixel 10a: a fresh tree read takes about 38 ms versus about 2.5 s for `uiautomator dump`, and the tree is
> about 40% of the XML size. Logs are in the repo. What I have not shown yet: success rates on a full agent benchmark; the first
> AndroidWorld pilot was a harness result, not a verdict, and I am not publishing it.
>
> Payments, transfers and deletes stop at a confirmation step. It needs adb and USB debugging, no root. Feedback welcome, especially
> on screens where the accessibility tree is empty.

(The 40% figure is 11.7 KB / 29.4 KB on the Pixel; the emulator free benchmark shows 32-34%.)

## Product Hunt

- Tagline (60 chars max): `A map of your Android phone for AI agents`
- Description: `Open-source MCP server and companion app. Agents read the live screen as labelled text and follow remembered routes between screens instead of screenshotting every tap.`
- First comment: the Show HN body, shortened. Lead with the Companion app for non-developers only once a signed release exists
  (see `docs/for-everyone.md`).

## Reddit

- r/mcp, r/LocalLLaMA: lead with "works with local models through MCP", link `docs/integrations.md`.
- r/androiddev: lead with the accessibility-service approach and the safety gate; expect questions about Play policy
  (Play distribution is not planned, see ADR-003) and say so plainly.
- Read each subreddit's self-promotion rules first.

## Before any launch

- [ ] Registry entry is the latest version and shows install instructions (`docs/distribution/publishing.md`).
- [ ] `https://v0val0x.github.io/DroidPath/` shows the current page and figures.
- [ ] A signed Companion APK is attached to the release if the Companion is part of the pitch.
- [ ] One 30-second screen recording of a real run (record it on a device; do not use a mock).
