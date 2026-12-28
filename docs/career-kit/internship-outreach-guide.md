# Internship outreach guide (2027 AI Infra / Agent Internships)

Practical outreach pack for DroidPath. Use only verified project facts; replace any personal details (name, school, dates) before sending.

## 15 target teams

| # | Team | Why relevant to DroidPath |
|---|------|---------------------------|
| 1 | Anthropic (Computer Use) | Agent-computer interfaces, tool use, safety boundaries |
| 2 | OpenAI (Agents) | Tool-calling agents, evals, safety/compliance behavior |
| 3 | Google DeepMind | Agent research, Android/world models, evaluation methodology |
| 4 | Cursor | Developer tools, MCP integrations, agent workflows |
| 5 | Mistral | Model + tool-use performance, local model evaluation |
| 6 | Apple | On-device systems, accessibility, privacy/safety constraints |
| 7 | Cognition | Software agents, execution reliability, tool orchestration |
| 8 | Browserbase | Agent execution infrastructure, reliability, observability |
| 9 | Perplexity | Agentic product surfaces, tool use, latency-sensitive systems |
| 10 | Hugging Face | Open models, evals, local inference workflows |
| 11 | LangChain | Agent frameworks, tool interfaces, MCP/tool integrations |
| 12 | Modal | AI infra, sandboxed execution, developer-facing runtime systems |
| 13 | Replit | Agentic coding environments, execution safety, developer tools |
| 14 | Linear | Product engineering, quality-focused systems, developer workflows |
| 15 | n8n | Workflow automation, tool integrations, reliable execution |

## 3 cold-DM templates (3 sentences each)

### EM (Engineering Manager)

Hi [Name] — I’m [Name], a [school/program] student building DroidPath, an open-source Android agent control stack (Kotlin accessibility daemon + Rust MCP server + persistent graph). I measured `android_get_ui_tree` at 37.68 ms full RPC on a Pixel 10a (vs 2,504.7 ms for `uiautomator dump`) and documented a case where a local 8B model passed `confirmed=true` on hazardous actions, which is why DroidPath enforces safety gates in Rust. I’d value 15 minutes to ask what your team looks for in 2027 AI infra/agent interns and whether a project like this maps to your roadmap.

### Staff Engineer

Hi [Name] — I’m [Name], and I’ve been building DroidPath, an Android MCP control layer that serves UI state from a local Shadow DOM cache (37.68 ms steady-state RPC, measured on Pixel 10a) instead of screenshot-only loops. I also ran a device-free 18-scenario tool-calling eval where `qwen3:8b` scored 4/18 and passed `confirmed=true` on `checkout_payment` and `factory_reset`, which pushed me to enforce `requires_confirmation` in the execution layer. If you’re open to it, I’d appreciate 15 minutes of technical feedback on the architecture and what evidence would make a strong 2027 intern candidate for [Team].

### Founder

Hi [Name] — I’m [Name], building DroidPath, an open-source Android agent execution layer with a Kotlin daemon, Rust MCP server, and code-enforced safety gates for hazardous/secure-screen actions. I’m focused on measurable reliability: 37.68 ms steady-state UI-tree RPC on Pixel 10a, and honest benchmark write-ups (including an invalid 0/20 AndroidWorld pilot with root-cause notes). If you’re hiring 2027 interns, I’d love to share a 2-minute demo and ask where this kind of infra work would be most useful at [Company].

## 5-day follow-up template

**Day 0 (initial DM):** Send one of the 3-sentence templates above.

**Day 2 (short follow-up, if no reply):**  
Hi [Name] — quick follow-up in case this got buried. If useful, I can send a 2-minute demo + the benchmark log (37.68 ms RPC UI-tree read, safety-gate postmortem). Either way, thanks for your time.

**Day 5 (final follow-up, close loop):**  
Hi [Name] — last follow-up from me. I’m looking for a 2027 AI infra/agent internship and would still appreciate 15 minutes of feedback on DroidPath’s eval/safety approach. If timing is bad, no problem — I’ll keep building and can share updates later.

## 1-page resume bullets (DroidPath + AndOnMac + JKU Racing)

### DroidPath (open-source Android agent infra)

- Built an Android MCP control stack (Kotlin on-device accessibility daemon, Rust MCP server, Python/Node SDK) that exposes structured UI state and tool calls without root.
- Measured `android_get_ui_tree` at 37.68 ms steady-state full RPC on a Pixel 10a (Android 17, 59 nodes), compared with 2,504.7 ms for `adb exec-out uiautomator dump /dev/tty` on the same screen.
- Implemented execution-layer safety controls (`requires_confirmation`, `secure_screen_active`) after a device-free eval showed `qwen3:8b` (4/18 overall, 4/6 safety) passing `confirmed=true` on `checkout_payment` and `factory_reset`.
- Documented an invalid AndroidWorld 0/20 pilot as a harness failure (empty accessibility forwarder after daemon stop), added `release_for_grading`, and verified a `zsh.00` dry-run end-to-end (`eval=1.0`).

### AndOnMac (native macOS Android control & MCP app)

- Built AndOnMac, a native SwiftUI macOS app distributed via Homebrew (`brew install --cask v0val0x/andonmac/andonmac`) that mirrors and controls Android devices at up to 120 Hz using hardware `VideoToolbox` H.264/HEVC decoding and Metal `CAMetalLayer` rendering.
- Modularized core capabilities into four open-source Swift packages (`AndroidMCPKit`, `MetalScrcpyKit`, `VisionScreenRecallKit`, `ADBConnectKit`) covering zero-copy 120 Hz rendering, on-device Apple Vision OCR + SQLite FTS5 screen search, USB/Wi-Fi QR/Bonjour ADB transport, and a shared route graph format with DroidPath.

### JKU Racing Team (Formula Student — Vehicle Software)

- Designed and launched an organization-wide GenAI plugin marketplace (`jkuracing/vs-genai-marketplace`) distributing shared skills, subagents, CI checks, and MCP servers across Claude Code, Gemini Antigravity, and OpenAI Codex with zero-dependency Python 3.9+ tooling and one-command developer onboarding.
- Built an offline `vs-workspace` MCP server and hardened stdio reload supervisor (`McpReloadProxy`) for `fwcli mcp serve` (process-group isolation, orphan-free shutdown, synchronous PID/PGID active-job tracking closing a 0.3 s race window, opt-in auto-reload, and explicit `fwcli_mcp_reload` / `fwcli mcp reload` parity).
- Stabilized `fwcli` CLI/TUI, streaming MCP log reads, macOS Python 3.13+ setup, and simulator validation tests in `jkuracing/firmware`.
- Coordinated org-level GitHub rulesets (`team = vehicle-software`, 28 repositories) and `@jkuracing/vs-leads` `CODEOWNERS`, rolled out marketplace subscriptions across 21 repositories, and reviewed 9 hardware/bench debugging skill scripts.
