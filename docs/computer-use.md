# Computer-use adapter

Drop-in [Anthropic computer-use](https://docs.anthropic.com/en/docs/build-with-claude/computer-use)
backend for Android, powered by [DroidPath](https://github.com/V0val0x/DroidPath).

A screenshot-only computer-use loop uploads a full image and re-sends it every
turn. This adapter keeps the same `computer` tool contract but executes actions
through DroidPath's structured accessibility layer, so each observation carries
the live UI tree plus a compressed JPEG, and each action is safety-gated by
DroidPath before it reaches the device.

```bash
pip install "droidpath[computer-use]"
```

```python
import anthropic
from droidpath import DroidPathClient
from droidpath_computer_use import ComputerUseAdapter

with DroidPathClient(deploy=True) as client:
    adapter = ComputerUseAdapter(client)
    state = adapter.screen_state()
    tools = [adapter.toolset_definition()]  # computer_toolset_20260801

    # Send `state.content_blocks()` to the model, then execute its tool_use blocks:
    result = adapter.execute_tool_use(tool_use_block)
```

The adapter is model-agnostic: it produces Anthropic `tool_result` blocks and
accepts both the current `computer_toolset_20260801` member tools
(`left_click`, `type`, `key`, `scroll`, `screenshot`, ...) and the legacy
`computer_20250124` action object. Member `tool_result` blocks carry the
required `toolset_name: "computer"`.

## Action mapping

| Computer-use action | DroidPath call | Notes |
| --- | --- | --- |
| `left_click` | `android_tap_element` | Screenshot coordinates are scaled to device pixels |
| `double_click` | two `android_tap_element` calls | 80 ms apart |
| `triple_click` | three `android_tap_element` calls | 80 ms apart |
| `left_click_drag` | `android_swipe` | `start_coordinate` or the previous click |
| `mouse_move` | none | Tracks the cursor; Android has no hover input |
| `type` | `android_type_text` | Unicode supported |
| `key` | `android_keyevent` | `Return`, `BackSpace`, `Tab`, arrows, `Escape` mapped |
| `scroll` | `android_swipe` | Direction-aware, distance clamped to the screen |
| `wait` | none | Clamped to 5 s |
| `screenshot` | `android_get_ui_tree(include_vision=True)` | Returns image + tree |
| `right_click` / `middle_click` | rejected | Not meaningful on Android |
| `hold_key` / `left_mouse_down` / `left_mouse_up` / `zoom` | rejected | No Android equivalent through DroidPath |

Unsupported key combos (`ctrl+c`, `cmd+…`, `alt+…`) are rejected instead of being
silently dropped. Coordinates are validated as finite, non-negative numbers and
clamped to the display; malformed coordinates return an error tool result.

## Safety gates

DroidPath's human-in-the-loop statuses are preserved:

| DroidPath status | Adapter behaviour |
| --- | --- |
| `requires_confirmation` | `blocked=True`, tool result `is_error=True`, never retried automatically |
| `secure_screen_active` / `FLAG_SECURE` | All input refused, screenshot omitted, agent is told to ask the user to unlock |
| `needs_selection` | Normal refinement result with up to 20 candidates |
| `no_route`, `target_not_found`, `path_deviation`, `needs_text` | Failed tool result, no blind retry |

## Cost, latency and success

Reproduce with:

```bash
cargo build -p droidpath-mcp
python benchmarks/compare_computer_use.py --json report.json
```

The harness runs the same five Settings tasks against the same mock Android
daemon, with both policies implemented as scripted oracles. Locating a tap uses
the same accessibility data in both policies; the difference under test is the
observation format and the number of model turns, not the model's reasoning.
Vision tokens use Anthropic's documented `ceil(width * height / 750)` image
formula for a 540x1200 JPEG. Latency is measured tool time plus a configurable
`--model-latency-ms` constant (default 1950 ms per model turn); it does not
include real network or LLM variance.

Reference run (Python 3.12, macOS arm64, debug build, 2026-12-07):

| Task | Vision turns | DroidPath calls | Vision tokens | DroidPath tokens | Vision $/task | DroidPath $/task | Vision latency | DroidPath latency | Success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Open Night Light | 3 | 1 | 7,022 | 2,230 | $0.02539 | $0.00789 | 6.1 s | 2.0 s | ✅ / ✅ |
| Open Internet settings | 3 | 1 | 7,079 | 2,231 | $0.02556 | $0.00789 | 6.0 s | 2.0 s | ✅ / ✅ |
| Open Battery settings | 2 | 1 | 4,717 | 2,192 | $0.01703 | $0.00778 | 4.0 s | 2.0 s | ✅ / ✅ |
| Open Apps settings | 2 | 1 | 4,717 | 2,190 | $0.01703 | $0.00777 | 4.0 s | 2.0 s | ✅ / ✅ |
| Open About phone | 2 | 1 | 4,719 | 2,194 | $0.01704 | $0.00778 | 4.0 s | 2.0 s | ✅ / ✅ |
| **Total** | **12** | **5** | **28,254** | **11,037** | **$0.10204** | **$0.03911** | **24.0 s** | **10.0 s** | **5/5 vs 5/5** |

Aggregate: **2.56× fewer tokens**, **2.61× lower cost**, **2.4× lower modeled
latency**, identical task success. Prices assume $3/M input and $15/M output
tokens (Claude Sonnet class); override with `--input-price` / `--output-price`.
The debug binary's graph work dominates measured tool time; release builds are
faster.

## Live API verification

The adapter is exercised against the real Anthropic API (opt-in, needs a key):

```bash
ANTHROPIC_API_KEY=... pytest -q -m live_api tests/test_live_api.py
```

It declares `computer_toolset_20260801`, executes the returned member tools
through `droidpath-mcp` + a mock Android daemon, and asserts every member
`tool_result` carries `toolset_name: "computer"`. The default model is
`claude-sonnet-5-5`; override with `ANTHROPIC_MODEL`.

## Development

```bash
cd packages/droidpath-sdk-python
python3 -m venv .venv && . .venv/bin/activate
pip install -e '../droidpath-sdk-python' -e '.[dev]'
cargo build -p droidpath-mcp --manifest-path ../../Cargo.toml
pytest
mypy src tests benchmarks
ruff check src tests benchmarks examples
```

The test suite includes action-mapping unit tests and live integration tests
against the real `droidpath-mcp` binary, a threaded mock Android daemon, and a
fake `adb`.

## License

MIT. See [LICENSE](https://github.com/V0val0x/DroidPath/blob/main/LICENSE).


### Anthropic computer-use example

```bash
pip install anthropic
ANTHROPIC_API_KEY=... python examples/computer_use.py "Open Night Light"
```

The example needs no DroidPath-specific changes to Anthropic's tool loop; it only
adds `adapter.execute_action(...).tool_result(tool_use_id)`. Safety-blocked
results stop the loop for explicit user handling. `ANTHROPIC_MODEL` can override
the default Claude model.
