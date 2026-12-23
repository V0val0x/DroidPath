# Product Hunt draft

Status: draft. Not posted. Product Hunt wants a hunter or the maker's own account, a gallery and a first comment; do not ask for upvotes in the text.

## Name

DroidPath

## Tagline (60 characters max)

Let your AI agent use an Android phone, safely

(Alternative: An MCP server that gives AI agents an Android phone)

## Description (260 characters max)

Open source MCP server for Android. Your agent reads the screen as text, taps buttons by name, and stops before payments, sends or deletes. No root, MIT license, works with Cursor, Claude, Gemini and VS Code.

## Topics

Open Source, Artificial Intelligence, Developer Tools, Android

## Gallery

1. `assets/demo-maps.gif` (scripted run on an emulator, already in the repo)
2. The recorded 60 second video from `video-script-60s.md`, when it exists
3. A screenshot of the `requires_confirmation` stop

## Maker comment

Hi, I'm Kirill, a student. I built DroidPath because agents that use a phone usually take a screenshot at every step, which is slow and costs a lot. DroidPath reads the Android accessibility tree, the list of buttons and labels that screen readers use, so the agent works with names, and a route it has already used runs as one tool call.

What is true today:
- 15 MCP tools, a Rust server, a Kotlin helper app on the phone, a Python SDK and a Node.js CLI. MIT license, no root.
- A screen read took 37.68 ms on a Pixel 10a against 704.4 ms for an adb screenshot ([log](https://github.com/V0val0x/DroidPath/blob/main/benchmarks/logs/agentic_live_2026-12-08.json)).
- Payments, sends and deletes stop with `requires_confirmation`; password fields are masked; secure screens pause the agent.
- On my own harness, not the public leaderboard, on 18 of 116 AndroidWorld task templates with the same model in both arms: DroidPath 50 of 54 episodes, a screenshot agent 46 of 52, at an estimated $0.04 versus $0.34 per episode (docs/benchmark-estimate.md).

<!-- CLAIM-SLOT: token comparison result goes here -->

Limits: Android only; apps that draw their own content are invisible to the tree; there is no valid full-benchmark score yet; the safety gate reads English and Russian words only.

I would like to hear which phones and apps break it. Thank you for looking.
