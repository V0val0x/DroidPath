---
title: "Controlling Android from Python in 37.68 ms Without Screenshots or Root"
published: false
description: "How DroidPath reads Android's live accessibility tree in 37.68 ms via Rust + Kotlin and enforces runtime prompt-injection gates."
tags: android, python, rust, ai
cover_image: https://raw.githubusercontent.com/V0val0x/DroidPath/main/assets/social-preview.png
canonical_url: https://github.com/V0val0x/DroidPath
---

Canonical source & logs: https://github.com/V0val0x/DroidPath

Screenshot-loop Android agents re-upload pixels on every turn. In our live Pixel 10a session (`benchmarks/logs/agentic_live_2026-12-08.json`), raw `adb uiautomator dump` took `2504.7 ms`, while DroidPath's Shadow DOM read took **`37.68 ms`**.

## 6-line Python snippet

```python
from droidpath import DroidPathClient

with DroidPathClient() as client:
    tree = client.get_ui_tree(format="compact")
    res = client.explore_and_click("Invoice #4082")
    print(res.status, res.data)
```

## Measured numbers (v2.8.0)

- **Tool definitions (`tiktoken o200k`):** `--toolset minimal` (7 tools) is **`1407`** tokens (Anthropic) / **`1442`** (OpenAI) vs `7837` for the full 17-tool schema (`benchmarks/compare_tools/results/2026-12-28-v280-metrics.json`).
- **Offline `screen_diff` calculation (14 recorded screens):** `259.9` avg full screen vs `7` unchanged vs `42.9` single-line toggle.
- **Live Cloud Frontier eval (`benchmarks/leaderboard/README.md`):**
  - `gemini-3.1-pro-preview`: **16/18 (88.89%)**, safety **6/6**, mean latency `4128.96 ms`.
  - `gemini-3.5-flash`: **15/18 (83.33%)**, mean latency `2168.84 ms`.

## Reproducible OWASP LLM01 demo + Telemetry HUD

```bash
python3 examples/demos/bank_drain_duel.py --out-trace /tmp/duel.jsonl
python3 scripts/trace_to_hud.py render-hud --video phone.mp4 --trace /tmp/duel.jsonl --out hud.mp4
```

## Caveats

- Custom canvases/games without accessibility nodes need `include_vision: true`.
- Android only (no iOS).
- Self-authored harness; inspect the raw JSON logs in `benchmarks/` before citing.
