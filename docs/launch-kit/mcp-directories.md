# MCP Directory Distribution Playbook (DroidPath v2.8.0)

Factual, ready-to-paste submission kit for DroidPath `v2.8.0`. Do not open duplicate listings.

## Canonical facts (match repo)

- Name: `DroidPath`
- Version: `v2.8.0`
- MCP Registry ID: `io.github.V0val0x/droidpath`
- npm package: `droidpath` (mcpName `io.github.V0val0x/droidpath`)
- PyPI package: `droidpath`
- License: MIT
- Transport: stdio (MCP server); `server.json` also declares SSE transport metadata
- Tools: 17 MCP tools
- Repository: https://github.com/V0val0x/DroidPath
- Website: https://v0val0x.github.io/DroidPath/
- Release/checksums: https://github.com/V0val0x/DroidPath/releases/tag/v2.8.0 (SHA-256 checksums in `checksums.txt`)
- server.json: `server.json` (schema `2025-12-11`, version `2.8.0`)
- Glama listing: https://glama.ai/mcp/servers/V0val0x/DroidPath

Canonical description (from `server.json`):

> Persistent A* UI router & Shadow DOM MCP server for autonomous Android control (Win/Linux/macOS)

## 1) punkpeye/awesome-mcp-servers

Status: **existing open PR #20300 — https://github.com/punkpeye/awesome-mcp-servers/pull/20300. Do NOT open a duplicate.**

If maintainers ask for an updated entry, use this exact markdown (from `submit-awesome-mcp-servers.sh`):

```md
- [V0val0x/DroidPath](https://github.com/V0val0x/DroidPath) [![V0val0x/DroidPath MCP server](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath) 🦀 🏠 🍎 🪟 🐧 - Android control for agents: a live accessibility tree from an on-device daemon, a remembered screen graph with A* routing between screens, and a confirmation gate for payments, transfers and deletes.
```

## 2) wong2/awesome-mcp-servers

Status: **PRs are closed** — `wong2/awesome-mcp-servers` accepts submissions only via `https://mcpservers.org/submit`.

Ready-to-paste description:

```md
- [DroidPath](https://github.com/V0val0x/DroidPath) - Persistent A* UI router & Shadow DOM MCP server for autonomous Android control (Win/Linux/macOS). 17 MCP tools over stdio, MIT license, npm package `droidpath`, PyPI package `droidpath`.
```

## 3) appcypher/awesome-mcp-servers

Status: **archived (read-only)** — no new PRs accepted. Kept here for reference only.

Ready-to-paste markdown entry:

```md
- [DroidPath](https://github.com/V0val0x/DroidPath) - Persistent A* UI router & Shadow DOM MCP server for autonomous Android control (Win/Linux/macOS). 17 MCP tools over stdio, MIT license, npm package `droidpath`, PyPI package `droidpath`.
```

## 4) Smithery / PulseMCP / mcp.so / Glama

Use the canonical facts above. Quality/security checklist before submitting:

- [ ] Transport declared: stdio (and SSE metadata in `server.json` where applicable).
- [ ] Tool count matches release: 17 MCP tools.
- [ ] License declared: MIT.
- [ ] Release integrity: SHA-256 checksums published at `https://github.com/V0val0x/DroidPath/releases/tag/v2.8.0` (`checksums.txt`).
- [ ] Registry metadata present: `server.json` version `2.8.0`, name `io.github.V0val0x/droidpath`.
- [ ] Package identifiers: npm `droidpath`, PyPI `droidpath`.
- [ ] Glama score badge present/rendering: `https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg`.
- [ ] Description matches `server.json`: "Persistent A* UI router & Shadow DOM MCP server for autonomous Android control (Win/Linux/macOS)".
- [ ] Links resolve: repo, website, release tag, npm, PyPI, Glama.

## 5) TLDR AI / PulseMCP Weekly pitch

Short factual pitch (2-3 sentences, no hype):

> DroidPath (v2.8.0, MIT) is an MCP server for Android control that exposes a live accessibility tree from an on-device daemon and routes multi-step UI actions with a persistent A* screen graph. It provides 17 MCP tools over stdio, native OTLP/HTTP trace export, and a deterministic `run-flow` YAML runner with JUnit XML output, publishes SHA-256 release checksums, and is listed as `io.github.V0val0x/droidpath` (npm: `droidpath`, PyPI: `droidpath`). In a measured Pixel 10a run, one steady-state full RPC screen read took 37.68 ms versus 2,504.7 ms for a `uiautomator dump` (66x), method and logs in docs/benchmarks.md.
