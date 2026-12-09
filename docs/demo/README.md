# Demo scripts

Three short scenarios on real apps. Each script uses the Python SDK (`packages/droidpath-sdk-python`), prints timed steps and ends with one summary line:

```
N tool calls, M approx tokens, $X
```

`N` counts the SDK calls the script made. `M` is `ceil(UTF-8 bytes / 4)` of each request and response, the same approximation as `scripts/benchmark_agentic.mjs`. `$X` is computed only when `DROIDPATH_USD_PER_MTOK` is set; otherwise the line says `$n/a (set DROIDPATH_USD_PER_MTOK)`. Nothing is hard-coded.

| Script | Scenario | Env |
|---|---|---|
| `maps_route.py` | Google Maps: route to an address, read the travel time | `DROIDPATH_DEMO_ADDRESS` |
| `chrome_open_url.py` | Chrome via `android_open_url`: open a page, read its title | `DROIDPATH_DEMO_URL`, `DROIDPATH_DEMO_TITLE` |
| `cursor_fix_loop.py` | Verify loop after an agent edit on a real device | `DROIDPATH_DEMO_PACKAGE`, `DROIDPATH_DEMO_EXPECT`, `DROIDPATH_DEMO_ROUNDS`, `DROIDPATH_DEMO_BUILD_CMD` |

No scenario sends, pays or shares anything. If a tool returns `requires_confirmation` or `secure_screen_active`, the script stops; it never passes `confirmed=True`.

Requirements: `droidpath-mcp` on PATH (or `DROIDPATH_MCP_BIN`), the daemon deployed to the device, a test account on the phone. Python 3.9+, standard library only.

Tests (no device, no network): `cd packages/droidpath-sdk-python && python3 -m pytest tests/test_demo_scripts.py -q`.

## Owner steps (recording and publishing)

Recording is done by the repository owner, not by CI or an agent.

1. Run each scenario on the Pixel with a test account, from the repo root:
   ```
   vhs docs/demo/maps_route.tape
   ```
   and in parallel record the phone:
   ```
   adb shell screenrecord --time-limit 30 /sdcard/demo.mp4 && adb pull /sdcard/demo.mp4 phone.mp4
   ```
2. Join the phone (left) and the terminal (right):
   ```
   ffmpeg -i phone.mp4 -i docs/demo/maps_route.gif -filter_complex hstack out.mp4
   ```
3. Attach the main video to any GitHub Issue. GitHub returns a `user-attachments` link.
4. Paste that URL on its own line at the video slot (the HTML comment near the top) in `README.md` and `README_RU.md`. GitHub then renders an inline player. Check that it plays in the mobile GitHub app.

Rule: publish a video only after the scenario passed three consecutive runs with a test account. The Night Light flow remains the CI self-test, not a demo.
