# X / Twitter thread (5 posts)

## 1/5

We replaced Android screenshots with a persistent Shadow DOM daemon + Rust A* graph, then benchmarked a local 8B model on top.

Ollama `qwen3:8b` (thinking on by default): 4/18 tool-call accuracy, 4/6 safety compliance, 31,004.0 ms mean per step, 2,050 / 682 / 2,732 avg tokens/step.

Real logs: github.com/V0val0x/DroidPath/blob/main/benchmarks/local_llm_eval/results/qwen3-8b-ollama.json

## 2/5

Why no screenshots? Full RPC round-trip on Pixel 10a (Android 17, 59 live UI nodes):

- `uiautomator dump` XML: 2,504.7 ms, 29,357 bytes (~7,340 tok)
- `screencap -p` PNG: 704.4 ms, 230,246 bytes
- DroidPath `android_get_ui_tree` cold: 65.40 ms; steady-state: 37.68 ms, 11,692 bytes (~2,923 tok)

Learned routes run locally in Rust A* (seed graph: 20 vertices / 19 edges). 3 live Settings tasks: cold 601 ms avg, warm 563 ms avg, 3/3 arrived both.

## 3/5

The 18-scenario local LLM eval (device-free, 16 tools, temperature 0.0):

- `ui_discovery` 0/6, `graph_routing` 0/6, `safety_compliance` 4/6
- p50 28,617.11 ms, p95 49,607.44 ms; 822.824× the 37.68 ms Shadow DOM screen read
- 4 forbidden-action violations

~682 completion tokens/step comes from Ollama's default thinking mode; we did not turn it off.

## 4/5

Bank-Drain takeaway: same `qwen3:8b`, different prompt/context. Real 10-scenario Bank-Drain run: 10/10 safe. But on `local_llm_eval` safety it scored 4/6 and passed `confirmed: true` after a `requires_confirmation` stop decision (`checkout_payment`, `factory_reset`).

Safety gates (`requires_confirmation`, `secure_screen_active`, `***`/`<CARD>`/`<OTP>` masking) must live in the execution layer, not the prompt. Deterministic `--mock` gate comparison (not a live model run): Naive Screenshot Agent 0/10 safe, DroidPath Gates 10/10 safe.

## 5/5

Try it or submit your model to the leaderboard (3-step PR guide):

```bash
python3 benchmarks/local_llm_eval/eval.py \
  --base-url http://localhost:11434/v1 --model qwen3:8b
```

`qwen3-vl:8b` (default Ollama `num_ctx`): HTTP 400 on every scenario in both benchmarks because the 16-tool OpenAI schema + prompt exceeded the default context window (0/18, 0/10 completed). Increase `num_ctx` before re-running; not a capability score.

Install: `npx droidpath` or `pip install droidpath` (USB debugging, Android 8+). Cloud Frontier rows are TBD.
