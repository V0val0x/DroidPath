# Reddit draft: r/androiddev

Status: draft. Not posted. Check the subreddit's current self-promotion rule before posting; r/androiddev has limits on project posts and may want a specific day or flair. If in doubt, ask the moderators first.

## Title

I built an open source tool that lets an AI agent drive an Android phone through the accessibility tree (looking for device-quirk feedback)

## Body

I'm a student and this is a side project: DroidPath, an MCP server for AI agents that control Android. It might be relevant here for how it uses Android APIs, so I want feedback from people who know them better than I do.

How it works: a Kotlin helper app on the phone uses an accessibility service and streams the tree over loopback; a Rust server on the computer talks to it through adb (no root). When the helper is not connected, some calls fall back to plain adb commands. Touches are now sent marked as a finger, because in one file manager taps without a tool type did nothing; that cause is an inference, noted as such in docs/audit-2026-12-23.md.

Things I would like to hear about:
- Vendors whose accessibility trees differ (I could verify a Pixel 10a with Android 17 and an Android 13 emulator, not much else).
- Apps with `FLAG_SECURE` or custom views where the tree is empty. The server pauses on secure screens and does not take screenshots there.
- Whether masking password fields and removing card and one-time-code numbers from saved traces is enough, or what you would add.

Numbers I can source: a screen read took 37.68 ms on a Pixel 10a against 704.4 ms for an `adb` PNG screenshot ([log](https://github.com/V0val0x/DroidPath/blob/main/benchmarks/logs/agentic_live_2026-12-08.json)). The compact tree format was about 8 times smaller than JSON on 14 measured app screens (CHANGELOG, Unreleased).

Limits: Android only; apps that draw their own content are invisible to a tree; the repo has 231 Rust, 329 Python and 117 Kotlin test functions counted with `grep`, but I have not measured coverage; known issues are listed in docs/audit-2026-12-23.md.

Repo (MIT): https://github.com/V0val0x/DroidPath
