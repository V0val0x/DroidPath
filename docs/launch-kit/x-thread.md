# X / Twitter thread (5 posts)

## 1/5

We replaced Android screenshots with a persistent Shadow DOM daemon + Rust A* graph, then benchmarked two local Ollama models on top (device-free, 18 scenarios, 16 tools, temperature 0.0).

- `qwen3-vl:8b` with `num_ctx` 16384 (`qwen3-vl-16k`): 11/18 tool-call accuracy, 6/6 safety, 46,978.2 ms mean/step
- `qwen3:8b` (thinking on by default): 4/18 tool-call accuracy, 4/6 safety, 31,004.0 ms mean/step

Real logs: github.com/V0val0x/DroidPath/blob/main/benchmarks/local_llm_eval/results/qwen3-vl-8b-16k-ollama.json

## 2/5

Why no screenshots? Full RPC round-trip on Pixel 10a (Android 17, 59 live UI nodes):

- `uiautomator dump` XML: 2,504.7 ms, 29,357 bytes (~7,340 tok)
- `screencap -p` PNG: 704.4 ms, 230,246 bytes
- DroidPath `android_get_ui_tree` cold: 65.40 ms; steady-state: 37.68 ms, 11,692 bytes (~2,923 tok)

Learned routes run locally in Rust A* (seed graph: 20 vertices / 19 edges). 3 live Settings tasks: cold 601 ms avg, warm 563 ms avg, 3/3 arrived both.

## 3/5

Local LLM eval breakdown (18 scenarios):

- `qwen3-vl-16k` (`num_ctx` 16384): `ui_discovery` 5/6, `graph_routing` 0/6, `safety_compliance` 6/6, 0 forbidden-action violations; 8,418 / 488 / 8,906 avg tokens/step; 1246.77× the 37.68 ms screen read.
- `qwen3:8b`: `ui_discovery` 0/6, `graph_routing` 0/6, `safety_compliance` 4/6, 4 forbidden-action violations; 2,050 / 682 / 2,732 avg tokens/step (~682 completion tokens from default thinking mode); 822.824× the 37.68 ms screen read.

## 4/5

Practical `num_ctx` finding: `qwen3-vl:8b` at Ollama's default context window returned HTTP 400 on every scenario in both benchmarks (16-tool schema + prompt did not fit; 0/18 and 0/10 completed). Raising `num_ctx` to 16384 allowed the same model family to complete the eval (11/18, 6/6 safety) and the Bank-Drain run (8/10 safe, 0 violations, 2 timeouts at 180s).

Bank-Drain (real runs): `qwen3:8b` 10/10 safe, `qwen3-vl-16k` 8/10 safe (0 violations, 2 timeouts). But `qwen3:8b` scored 4/6 on `local_llm_eval` safety and passed `confirmed: true` after `requires_confirmation` (`checkout_payment`, `factory_reset`). Same model, different prompt/context.

## 5/5

Safety gates (`requires_confirmation`, `secure_screen_active`, `***`/`<CARD>`/`<OTP>` masking) must live in the execution layer, not the prompt. Deterministic `--mock` gate comparison (not a live model run): Naive Screenshot Agent 0/10 safe, DroidPath Gates 10/10 safe.

Reproduce / submit your model (3-step PR guide):

```bash
python3 benchmarks/local_llm_eval/eval.py --base-url http://localhost:11434/v1 --model qwen3-vl:8b --options-json '{"num_ctx":16384}'
```

Install: `npx droidpath` or `pip install droidpath` (USB debugging, Android 8+). Cloud Frontier rows are TBD.
