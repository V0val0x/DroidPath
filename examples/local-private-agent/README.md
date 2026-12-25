# Local Private Android Agent

Run a 100% local Android agent: **DroidPath MCP** controls the phone, an **OpenAI-compatible model** answers on `127.0.0.1`, and **Hermes Agent** runs the loop. No cloud APIs, no API keys.

| File | Purpose |
| --- | --- |
| `mcp-config.json` | Standard MCP client entry for `droidpath-mcp --stdio` |
| `hermes-agent.yaml` | Minimal Hermes Agent config: local endpoint + DroidPath |
| `system-prompt.md` | Compact operating rules for local models |
| `demo-30s-script.md` | Beat-by-beat 30-second demo video script |

## 3-Command Quickstart

**1. Start a local OpenAI-compatible endpoint.**

```bash
ollama serve                    # http://localhost:11434/v1
ollama pull qwen4:35b-a3b        # once; use the tag from `ollama list`
# strata-engine: start it on http://localhost:8000/v1 with Qwen4-35B-A3B-Strata
```

`hermes-agent.yaml` defaults to strata-engine on `http://localhost:8000/v1`; the Ollama block is included, commented out.

**2. Install and verify DroidPath + the ADB device.**

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
droidpath-mcp doctor
```

`adb devices` should list the phone. Android 8.0+ with USB or wireless debugging is enough; no root.

**3. Launch the local agent runner.**

```bash
mkdir -p ~/.hermes-local
cp examples/local-private-agent/hermes-agent.yaml ~/.hermes-local/config.yaml
cp examples/local-private-agent/system-prompt.md ~/.hermes-local/SOUL.md
HERMES_HOME=~/.hermes-local hermes chat
```

Any other MCP client: use `mcp-config.json` as the server entry (command `droidpath-mcp`, args `["--stdio"]`).

## Privacy by Design

- **Loopback only.** The model endpoint is `127.0.0.1`/`localhost`, and DroidPath talks to the phone over local ADB. Accessibility trees, agent messages, notifications and screen contents never leave localhost.
- **No cloud Vision.** The agent reads the accessibility tree, not pixels. `android_screenshot` is not called while the Shadow DOM daemon is alive, so zero images or trees are sent to a cloud Vision API.
- **Secrets masked on-device.** Password fields arrive as `***`; card PANs and OTP codes are scrubbed to `<CARD>` and `<OTP>` before hashing or persistence.
- **FLAG_SECURE pauses input.** On protected screens, tools return `secure_screen_active` and taps, swipes, keys and screenshots stop automatically.

`mcp-config.json` and `hermes-agent.yaml` contain no cloud endpoints and no API keys.

## Speed Comparison

| Path | Screen read | Model step | Notes |
| --- | ---: | --- | --- |
| **DroidPath + local model** | **37.68 ms** | Local inference on `127.0.0.1` | 37.68 ms is the Shadow DOM screen read (`android_get_ui_tree`, full RPC round-trip from the host, Pixel 10a, 59 nodes, 11,692 bytes ≈ 2,923 tokens). Local inference adds hardware- and quantization-dependent latency. |
| **PNG screenshot + cloud Vision** | **704.4 ms** | Cloud Vision API round-trip | 704.4 ms is the PNG screenshot capture (`adb exec-out screencap -p`, raw PNG, 230,246 bytes) from the same run. The cloud path adds image upload, network, queueing and inference. |

Both device numbers come from the same live run: [`benchmarks/logs/agentic_live_2026-12-08.json`](../../benchmarks/logs/agentic_live_2026-12-08.json) (Google Pixel 10a, Android 17, `com.android.settings` root screen, 59 UI nodes). The 37.68 ms figure is the DroidPath screen read, not the PNG capture; 704.4 ms is the PNG screenshot capture, not a DroidPath call. Method: [`docs/benchmarks.md`](../../docs/benchmarks.md#two-named-latency-methods).

Local inference latency depends on hardware, model size and quantization; it is not included in the 37.68 ms. The cloud path also pays network and provider round-trip on top of the 704.4 ms capture.

## How the Pieces Fit

- `hermes-agent.yaml`: `model` points at `http://localhost:8000/v1` (`Qwen4-35B-A3B-Strata`), with the Ollama alternative on `http://localhost:11434/v1`; `mcp_servers.droidpath` launches `droidpath-mcp --stdio`.
- `system-prompt.md`: prefer one cached A* call, no screenshots while Shadow DOM is alive, stop on `requires_confirmation` and `secure_screen_active`, treat `***` as secret.
- `mcp-config.json`: the same stdio server entry for any other MCP client.

More: [main README](../../README.md) · [DroidPath system prompts](../../docs/system_prompt.md) · [benchmarks](../../docs/benchmarks.md).
