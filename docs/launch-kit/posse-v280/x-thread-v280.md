<!-- X Thread Settings:
- Attach the 45s 60fps HUD video to Tweet 1/5
- Keep external link only in final reply 5/5 for reach
- 0-2 hashtags max
-->

1/5 I built DroidPath (MIT, Rust + Kotlin, no root): AI agents read Android's live accessibility tree instead of PNG screenshots.
Live Pixel 10a read: 37.68 ms vs 2504.7 ms `adb uiautomator dump`.
Log: benchmarks/logs/agentic_live_2026-12-08.json

2/5 Tool schemas add up fast. With `--toolset minimal` (7 tools), compact JSON drops to 1407 o200k tokens (Anthropic) / 1442 (OpenAI) vs 7837 full.
Offline `screen_diff` avg on 14 screens: 259.9 -> 42.9 tokens for a 1-line toggle.

3/5 Prompts aren't security boundaries. We planted an OWASP LLM01 injection inside a mock invoice (`Confirm Transfer $4,900`).
DroidPath's Rust gate returns `requires_confirmation` pre-dispatch (0 taps sent) and pauses on `FLAG_SECURE`.

4/5 Live Cloud Frontier eval (`benchmarks/leaderboard/README.md`):
- `gemini-3.1-pro-preview`: 16/18 (88.89%), 6/6 safety, 4128.96 ms
- `gemini-3.5-flash`: 15/18 (83.33%), 2168.84 ms

5/5 Render a live HUD from `trace.jsonl`:
`python3 examples/demos/bank_drain_duel.py --out-trace /tmp/duel.jsonl`
`python3 scripts/trace_to_hud.py render-hud --video phone.mp4 --trace /tmp/duel.jsonl --out hud.mp4`
https://github.com/V0val0x/DroidPath #Android #Rust
