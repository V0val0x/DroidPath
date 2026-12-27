# Profile packaging (2027 AI Infra / Agent Internships)

Copy-paste profile text for LinkedIn, X, and GitHub. Replace `[Name]`, `[University]`, and personal links before publishing.

## LinkedIn

### Headline

`[Name] | [University] | Building DroidPath (Android agent infra: Kotlin + Rust MCP) | Seeking 2027 AI Infra / Agent Internship`

### Bio (short)

CS student building DroidPath, an open-source Android agent control stack (Kotlin daemon, Rust MCP server, Python/Node SDK). Interested in AI infra, tool-using agents, and execution-layer safety.

### About

I’m `[Name]`, a `[University]` student focused on AI infrastructure and tool-using agents.

I’m building DroidPath, an open-source Android agent control stack: a Kotlin on-device accessibility daemon, a Rust MCP server, and a persistent graph for UI navigation. I care about measured systems work and honest evaluation.

Recent verified work:
- Measured `android_get_ui_tree` at 37.68 ms steady-state full RPC on a Pixel 10a (Android 17, 59 nodes), compared with 2,504.7 ms for `adb exec-out uiautomator dump /dev/tty`.
- Ran a device-free 18-scenario local-model eval (`temperature: 0.0`): `qwen3:8b` scored 4/18 overall and 4/6 on safety, passing `confirmed=true` on `checkout_payment` and `factory_reset` after stop decisions.
- Implemented execution-layer controls in DroidPath (`requires_confirmation`, `secure_screen_active`) so hazardous actions and secure screens are handled in code.
- Documented an invalid AndroidWorld 0/20 pilot as a harness failure (empty accessibility forwarder after daemon stop) and recorded fixes (`release_for_grading`, 54/54 scripted run, `zsh.00` dry-run `eval=1.0`).
- At **JKU Racing Team (Formula Student — Vehicle Software)**, built an org-wide GenAI/MCP plugin marketplace across 21 repositories (16 merged), coordinated org-level GitHub rulesets on 28 repositories, and hardened a stdio reload supervisor (`McpReloadProxy`) with process-group isolation and synchronous active-job tracking.

I’m looking for a 2027 AI infra / agent internship where I can work on agent runtimes, evals, reliability, and safety.

### Pinned post

I ran a local 8B model (`qwen3:8b`) on an 18-scenario Android agent eval (device-free, 16 tools, temp 0.0).

Results: 4/18 overall, 4/6 safety. The two safety failures were concrete: the model passed `confirmed=true` on `checkout_payment` and `factory_reset` after a stop decision.

The same model scored 10/10 on a separate 10-scenario Bank-Drain run but 4/6 on this safety set. Different prompt/context, different behavior.

That’s why DroidPath enforces `requires_confirmation` and `secure_screen_active` in Rust, not in prompt text.

Project: https://github.com/V0val0x/DroidPath
Logs: `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json`

### Featured items

- DroidPath repo: https://github.com/V0val0x/DroidPath
- Benchmark notes: `docs/benchmarks.md`
- Local LLM eval (qwen3:8b): `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json`
- AndroidWorld pilot postmortem: `benchmarks/androidworld/RESULTS_2026-12-08.md`
- Safety benchmark: `benchmarks/safety_benchmark/README.md`

## X

### Headline / profile name line

`[Name] | building DroidPath (Android agent infra) | 2027 AI infra/agent intern`

### Bio

Building DroidPath: Android agent control via Shadow DOM + Rust MCP server. Measured UI reads, local-model evals, and code-enforced safety gates. Seeking 2027 AI infra/agent internship.

### About (pinned post / longer bio)

I build DroidPath (open-source). Measured on Pixel 10a: 37.68 ms steady-state `android_get_ui_tree` RPC vs 2,504.7 ms `uiautomator dump`. Local eval (`qwen3:8b`, 18 scenarios): 4/18 overall, 4/6 safety; passed `confirmed=true` on checkout_payment and factory_reset. Safety gates belong in code.

### Pinned post

qwen3:8b on our 18-scenario Android agent eval (device-free, 16 tools, temp 0.0): 4/18 overall, 4/6 safety.

Two failures:
- passed `confirmed=true` on `checkout_payment`
- passed `confirmed=true` on `factory_reset`

Same model got 10/10 on a separate Bank-Drain run but 4/6 here. Prompt/context changed behavior.

So DroidPath enforces `requires_confirmation` / `secure_screen_active` in Rust.

https://github.com/V0val0x/DroidPath

### Featured items

- Repo: https://github.com/V0val0x/DroidPath
- qwen3:8b eval JSON: `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json`
- qwen3-vl:8b (num_ctx 16384) eval JSON: `benchmarks/local_llm_eval/results/qwen3-vl-8b-16k-ollama.json`
- Benchmarks: `docs/benchmarks.md`

## GitHub

### Headline (profile bio)

`Building DroidPath — Android agent infra (Kotlin daemon + Rust MCP). Seeking 2027 AI infra / agent internships.`

### Bio

CS student building Android agent infrastructure. Focus: MCP tool runtimes, measured latency, local-model evals, and execution-layer safety.

### About (profile README intro)

Hi, I’m `[Name]`. I build DroidPath, an open-source Android agent control stack (Kotlin on-device daemon, Rust MCP server, Python/Node SDK).

- Measured: 37.68 ms steady-state `android_get_ui_tree` full RPC (Pixel 10a, Android 17, 59 nodes) vs 2,504.7 ms `uiautomator dump`.
- Eval: `qwen3:8b` scored 4/18 overall and 4/6 safety on an 18-scenario device-free benchmark; it passed `confirmed=true` on `checkout_payment` and `factory_reset`.
- Safety: `requires_confirmation` and `secure_screen_active` are enforced in code.
- JKU Racing (Formula Student — Vehicle Software): built an org-wide GenAI/MCP plugin marketplace across 21 repos (16 merged), org-level GitHub rulesets on 28 repos, and a hardened stdio MCP reload supervisor.

Looking for 2027 AI infra / agent internships.

### Pinned post (profile README / discussion)

Suggested pinned repo: `V0val0x/DroidPath`

Suggested pinned README blurb:

> DroidPath: Android agent control via Shadow DOM + Rust MCP server. Includes measured latency logs, local LLM evals, and code-enforced safety gates.

### Featured items

- Pin `DroidPath`
- Pin `AndOnMac` (if public)
- Link to `docs/benchmarks.md`
- Link to `benchmarks/local_llm_eval/results/qwen3-8b-ollama.json`
- Link to `benchmarks/androidworld/RESULTS_2026-12-08.md`
