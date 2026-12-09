# Compatibility matrix (skeleton)

Fill only with what was actually tested. Date and commit every row.

## Devices

| Device | Android | Root needed | Daemon deploy | Tree read | Navigate | Tested on | Notes |
|---|---|---|---|---|---|---|---|
| Pixel 10a | 17 (API 37) | no | ok | ok (historical figure: 0.32 ms was a local Shadow DOM cache read; no log was kept and it was not re-measured. For a measured device latency see `docs/benchmarks.md`, method "full RPC round-trip from the host") | ok | 2026-12-08, commit b2d4fd2 | standalone mode; A* route 2 hops in 1 ms, replay 477/460 ms; arm64 APK |
| Emulator API 33 (AndroidWorld AVD) | 13 | no | TODO | TODO | TODO | not yet | needed for benchmarks |
| Samsung (One UI) | TODO | | | | | not tested | |
| Xiaomi (HyperOS) | TODO | | | | | not tested | aggressive background limits |
| Android 14 / 15 / 16 | | | | | | not tested | |

## MCP clients

| Client | Config snippet in README | Works | Tested on |
|---|---|---|---|
| Claude Desktop | TODO | TODO | |
| Claude Code | TODO | TODO | |
| Cursor | TODO | TODO | |
| Cline / Windsurf | TODO | TODO | |

## Known limits to document
- Install channels are not interchangeable: GitHub Releases/Obtainium, F-Droid and Play each sign with a different key, so switching requires uninstalling, which deletes recipes, schedules and the screen graph.
- The Companion APK is arm64-only (`arm64-v8a`).
- `FLAG_SECURE` screens return `secure_screen_active`; the agent must pause.
- Apps that hide accessibility nodes (games, some banking apps) give empty trees.
- Possible conflict with other accessibility or UiAutomation users (AndroidWorld forwarder): unverified, see `benchmarks/androidworld/README.md`.
