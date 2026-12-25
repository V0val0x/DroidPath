# The 0.32 ms Challenge

Reproduce the Shadow DOM vs `uiautomator dump` gap on your own Android device, offline or live, with zero dependencies.

```bash
python3 scripts/challenge_032ms.py --mock
```

Live run (USB or Wi-Fi ADB device, DroidPath daemon running):

```bash
python3 scripts/challenge_032ms.py --runs 5 --serial <device-serial> --output-md card.md
```

## Methodology: cold vs steady-state

| Method | What is timed | Cold | Steady-state |
|---|---|---|---|
| `adb shell uiautomator dump /dev/tty` | Host `adb` process spawn + shell + `UiAutomation` attach + XML dump to stdout | First invocation pays attach and shell startup | Repeat invocations still pay the `adb` process spawn |
| DroidPath daemon snapshot (`{"cmd":"snapshot"}` on `127.0.0.1:27189`) | One NDJSON snapshot read over an already-open TCP socket | First connect + live snapshot is discarded as warm-up | Median of `--runs` reads on the open socket |

The script reports the **median** of timed runs for each method and computes `Speedup = uiautomator median / DroidPath median`.

Two scopes matter — never mix them in one comparison:

- **Local Shadow DOM cache / steady-state daemon read:** cost of reading the in-memory screen tree without MCP framing or a host RPC. This is the historical `0.32 ms` reference row below.
- **Full RPC round-trip from the host:** `android_get_ui_tree` including MCP framing and connection, what an agent actually sees. On Pixel 10a the measured steady-state value is `37.68 ms` vs `2,504.7 ms` for `uiautomator dump` (66×) — see [`docs/benchmarks.md`](benchmarks.md#two-named-latency-methods) and [`benchmarks/logs/agentic_live_2026-12-08.json`](../benchmarks/logs/agentic_live_2026-12-08.json).

If the DroidPath daemon is not listening, the script prints the exact start steps instead of failing: launch the daemon from the Companion app (Developer mode → Start daemon), forward the port with `adb forward tcp:27189 tcp:27189` if it runs on-device, then re-run. `uiautomator dump` also conflicts with other active `UiAutomation` / AccessibilityService harnesses; stop them first.

## Pixel 10a reference row (attributed)

| Device | uiautomator dump | DroidPath | Speedup | Source |
|---|---:|---:|---:|---|
| Google Pixel 10a (Android 17) — documented reference | 2,423.9 ms | 0.32 ms | 7,575× | [`docs/compatibility.md`](compatibility.md) (historical figure: 0.32 ms was a local Shadow DOM cache read, no log was kept and it was not re-measured; methodology in [`docs/benchmarks.md`](benchmarks.md#two-named-latency-methods)) |

`--mock` reproduces this row deterministically without a device. It is a reference card, not a fresh measurement on your hardware.

## Community results template

Copy this table into an issue, PR, or social post with your own numbers:

```markdown
### The 0.32 ms Challenge — my result

| Device | Android | uiautomator dump | DroidPath | Speedup |
|---|---|---:|---:|---:|
| <model> | <version> | <median ms> | <median ms> | <Nx> |

- Command: `python3 scripts/challenge_032ms.py --runs 5 --serial <serial>`
- Scope: [ ] local Shadow DOM steady-state daemon read  [ ] full MCP RPC round-trip from host
- Screen: <package / node count>
- Cold note: <first-run connect / first uiautomator attach if observed>
- Log or raw samples: <link or paste>
```

Special thanks to everyone posting real-device numbers — include the scope, the screen, and the raw median so results stay comparable.
