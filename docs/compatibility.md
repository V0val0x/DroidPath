# Compatibility matrix (skeleton)

Fill only with what was actually tested. Date and commit every row.

## Devices

| Device | Android | Root needed | Daemon deploy | Tree read | Navigate | Tested on | Notes |
|---|---|---|---|---|---|---|---|
| Pixel 10a | TODO | no | ok | ok (0.32 ms) | ok | TODO date, commit | self-measured |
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
- `FLAG_SECURE` screens return `secure_screen_active`; the agent must pause.
- Apps that hide accessibility nodes (games, some banking apps) give empty trees.
- Possible conflict with other accessibility or UiAutomation users (AndroidWorld forwarder): unverified, see `benchmarks/androidworld/README.md`.
