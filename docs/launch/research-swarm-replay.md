# Research: "record once, replay in a Docker swarm at 0 tokens, small local model repairs"

Checked 2026-12-24 from project READMEs, docs and arXiv abstracts (WebFetch / WebSearch). Nothing was signed up for, installed or paid. "unknown" = the page I read did not say; it does not mean "no". Pages were read through a summarising fetcher, so exact wording should be re-checked before quoting.

Hypothesis: a model records a recipe once; a swarm of headless Android emulators in Docker replays it in parallel at 0 tokens; when a screen changes, a small local model repairs the recipe.

## 1. Does the combination exist?

Columns: **Rec** = recipe/script created from an LLM agent run; **NoLLM** = replay without a model; **Par** = parallel runs; **Dock** = headless emulators in Docker documented; **Heal** = self-heal with a model (local small model marked).

| Tool | Rec | NoLLM | Par | Dock | Heal | Sources |
|---|---|---|---|---|---|---|
| Maestro (OSS + Cloud) | partly: with its MCP an agent writes YAML flows ([repo](https://github.com/mobile-dev-inc/maestro)) | yes, YAML flows | Cloud only ("hundreds of tests in parallel", [repo](https://github.com/mobile-dev-inc/maestro)) | not mentioned | unknown. Its own article describes flakiness tolerance, not locator healing ([maestro.dev](https://maestro.dev/insights/self-healing-tests-fixing-flaky-ui-automation)); competitors say AI features sit in paid tiers (unverified) | [docs](https://docs.maestro.dev/) |
| Appium + device farms | no | yes | yes (farm side) | not by Appium itself | only via add-ons below | [AWS DF](https://docs.aws.amazon.com/devicefarm/latest/developerguide/welcome.html) |
| AWS Device Farm | no | yes (Appium, instrumentation) | yes: "multiple devices in parallel" | no (hosted devices and emulators) | unknown | [docs](https://docs.aws.amazon.com/devicefarm/latest/developerguide/welcome.html) |
| Firebase Test Lab | no (Robo test explores without code) | yes | unknown | no (hosted) | no | [docs](https://firebase.google.com/docs/test-lab/android/get-started) |
| BrowserStack App Automate | no | yes | yes (product page lists parallel testing) | no | yes, AI/ML locator healing at run time; model location unknown | [AI agents](https://www.browserstack.com/app-automate/ai-agents) |
| LambdaTest, mabl, Katalon, Testim | unknown: my search returned no vendor docs for them | | | | | not verified |
| pCloudy AutoHeal, Kobiton | no | yes | unknown | no | yes, vendor claim, not verified | [pCloudy](https://www.pcloudy.com/ai-self-healing-agent/) |
| Healenium | no | yes | via Selenium grid | self-hosted Docker Compose | yes, ML (not an LLM); Appium listed | [repo](https://github.com/Healenium/healenium) |
| utham9/self-healing | no | yes | n/a | n/a | yes, LLM only for a closed "which index" question; hosted providers named, Ollama not mentioned, can run with LLM off | [repo](https://github.com/utham9/self-healing) |
| DroidRun / Mobilerun | partly: trajectories recorded, macros replay with "No LLM, no tokens" | yes (macros) | partly: "fleet of devices", example is a sequential loop | emulator yes; a Dockerfile exists, use not explained | not mentioned | [repo](https://github.com/droidrun/droidrun), [docs](https://docs.mobilerun.ai/) |
| mobile-mcp | video only | no | unknown | Dockerfile present, no usage | no | [repo](https://github.com/mobile-next/mobile-mcp) |
| Android-MCP (CursorTouch) | not mentioned | no | not mentioned | not mentioned | no | [repo](https://github.com/CursorTouch/Android-MCP) |
| agent-device | yes: save working steps as `.ad` scripts, export Maestro YAML | yes | yes: parallel agents get separate devices | not mentioned | not mentioned | [repo](https://github.com/callstackincubator/agent-device) |
| AppAgent | exploration writes docs, not a replay | no (needs a multimodal model at run time) | no | no | no | [repo](https://github.com/TencentQQGYLab/AppAgent) |
| Mobile-Agent (X-PLUG) | not mentioned | no | not mentioned | not mentioned | no | [repo](https://github.com/X-PLUG/MobileAgent) |
| Midscene | unknown (page silent on caching) | unknown | unknown | unknown | unknown | [repo](https://github.com/web-infra-dev/midscene) |
| budtmo/docker-android | no | n/a | normal version: no multiple emulators per container; Pro "soon" | yes, needs `--device /dev/kvm`, Ubuntu only | no | [repo](https://github.com/budtmo/docker-android) |
| google/android-emulator-container-scripts | no | n/a | not addressed | yes, needs KVM, "experimental" | no | [repo](https://github.com/google/android-emulator-container-scripts) |
| redroid | no | n/a | not addressed (it is a runtime) | yes, Linux + binder/ashmem modules, `--privileged`, amd64 and arm64 | no | [docs](https://github.com/remote-android/redroid-doc) |
| Waydroid | no | n/a | no | no, uses LXC-style namespaces, not Docker | no | [repo](https://github.com/waydroid/waydroid) |
| Genymotion SaaS | no | n/a | yes, but pay-as-you-go limit reportedly 2 devices | cloud, not Docker | no | [search](https://www.genymotion.com/pricing) (third-party Q&A figures, unverified) |

**Academic prior art for the record-compile-replay-repair part** (abstracts only, code release not confirmed on either page):
- SkillDroid: successful LLM runs compiled into parameterised skills, replayed with no LLM calls, recompiled when reliability drops; 85.3% over 150 rounds, 49% fewer LLM calls ([arXiv 2604.14872](https://arxiv.org/abs/2604.14872)). The abstract has a "1000%" typo.
- Record-template-replay of UI transitions with reuse/adapt/discard: about 80% fewer LLM tokens on AndroidWorld, 70.7-79.8% action reuse on real devices ([arXiv 2610.31712](https://arxiv.org/abs/2610.31712)).
- AutoDroid-V2: a small local model writes a script from app documentation ([arXiv 2412.18116](https://arxiv.org/abs/2412.18116), via search result).
- LLM repair of Android Appium tests: 73.8% fixed after one interaction, 91.8% after several, ahead of Healenium-Appium ([Politecnico di Torino thesis/paper](https://iris.polito.it/retrieve/handle/11583/3009409/976328), via search result, not opened).

**Reading.**
1. Each piece exists separately: record from an agent and replay without a model (SkillDroid, DroidRun macros, agent-device `.ad`), parallel emulator runs (farms, docker-android), model-based healing (BrowserStack, pCloudy, Healenium, utham9, papers).
2. I found no single open tool that documents all of: agent trace -> verified recipe -> Docker emulator swarm -> small local model repair. That is absence in my search, not proof. I did not read every repo's code, and several pages said "unknown".
3. The idea of "record once, replay free" is not new, so it cannot be our claim. SkillDroid and the replay paper do it with numbers. What is not shown anywhere I looked: postconditions checked over adb on every step plus a safety gate, running as a swarm.
4. The Docker swarm is infrastructure, not a moat: KVM hosts and docker-android/redroid already exist, and one emulator needs real cores (section 3).
5. "Small local model repairs" is an open claim we would have to prove: no source above shows a local small model repairing mobile recipes with measured numbers. Our own recipe benchmark shows what happens today without repair: a German UI stops the recipe, as intended ([recipes-benchmark.md](../recipes-benchmark.md)).

## 2. Two other directions

**(a) On-device / Edge AI mode** (small model on phone or laptop reads the compact screen text).
- Pros: compact `include_screen` text is ~295 tokens/screen ([tool-comparison.md](../tool-comparison.md)), which suits small context windows; privacy story; no API cost; measurable on AndroidWorld.
- Cons: small models are weak at multi-step tasks; heavy engineering; we have no valid agent score yet (memory notes).
- Who else: OpenPhone, a 3B on-device GUI agent paired with a cloud model ([arXiv 2510.22009](https://arxiv.org/pdf/2510.22009v2)); AutoGLM-Phone-9B weights on Hugging Face, but the agent runs on a computer and the model can be local through vLLM/SGLang ([repo](https://github.com/zai-org/Open-AutoGLM)); AutoDroid-V2. I did not verify Google AICore/Gemini Nano agent support (search returned nothing).
- Honest status: crowded in research, but no one I found pairs it with a verified-recipe and safety layer.

**(b) Safety-gated, audited layer for headless agent swarms.**
- Pros: matches what DroidPath already has (gate, recorded risky-tap table); no ranking exists for tool-layer safety ([top1-and-growth.md](top1-and-growth.md) section C); swarms raise the stakes of unattended taps.
- Cons: gate still needs a device re-measurement after the uninstall-"OK" fix; hard to prove "audited" without a log format others can check.
- Who else: SpockAdb has default-deny confirmation on 8 destructive tools and an audit log, but it is an IDE plugin ([doc](https://raw.githubusercontent.com/WahdanZ/SpockAdb/master/docs/MCP.md)); DroidMind leaves confirmation to the client ([security doc](https://raw.githubusercontent.com/hyperb1iss/droidmind/main/docs/user_manual/security.md), via search); PolicyLayer is a commercial gateway in front of MCP servers (vendor pages, unverified); mobile-mcp has URL/auth controls but no confirmation step ([repo](https://github.com/mobile-next/mobile-mcp)).
- Gap, still: nobody I found does gate + audit log + fleet in one open tool. Same caveat as above.

## 3. Where to run Docker Android emulators for free

| Place | Facts (source) | Limits / unknown |
|---|---|---|
| Mac with Docker Desktop | Google's container scripts: "Docker Desktop on macOS and Windows is not supported for KVM acceleration" ([repo](https://github.com/google/android-emulator-container-scripts)). docker-android: "Ubuntu OS only" ([repo](https://github.com/budtmo/docker-android)). Android docs: a VM-accelerated emulator cannot run inside another VM such as Docker ([docs](https://developer.android.com/studio/run/emulator-acceleration)). Apple silicon nested virtualisation: community reports only ([search](https://docs.docker.com/desktop/vmm)) | Mac has no `/dev/kvm`. Run the emulator natively on macOS (Hypervisor.Framework per the same Android doc) instead of in Docker. redroid on Docker Desktop for Mac: not documented, binder/ashmem modules are Linux kernel features ([redroid doc](https://github.com/remote-android/redroid-doc)); I did not test |
| GitHub Actions, Linux x64 | Hardware acceleration for Android on 2-vCPU Linux runners since 2024-04; enable KVM with a udev rule ([changelog](https://blog.github.com/changelog/2024-04-02-github-actions-hardware-accelerated-android-virtualization-now-available/)). Public repos: Linux x64 runner 4 vCPU / 16 GB / 14 GB SSD, free and unlimited; private: 2 vCPU / 8 GB ([runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), [billing](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions)) | Private repos on Free plan: $12 of compute a month, about 2,000 Linux 2-core minutes (the page's figure is money; the minutes are its arithmetic). Job time limit: not checked. Disk 14 GB is tight for system images. 4 vCPU suggests 1 to 2 emulators per job; that number is my estimate, not measured. Do not treat CI as a long-running swarm host |
| Linux arm64 runners | `ubuntu-24.04-arm`, 4 vCPU / 16 GB on public repos ([runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)) | KVM on arm64 runners: unknown. Needs arm64 system images ([Android docs](https://developer.android.com/studio/run/emulator-acceleration)) |
| Oracle Cloud Always Free (Ampere A1) | Oracle docs: 4 OCPU / 24 GB total across A1 instances ([docs](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm)). One third-party post says it was cut to 2 OCPU / 12 GB in June 2026, unconfirmed ([dev.to](https://dev.to/tinyvpslab/oracle-free-tier-limits-2026-the-a1-halving-15ki)) | Whether `/dev/kvm` is exposed on OCI Ampere VMs: unknown, test on the instance. arm64 images only. Sign-up with a card is the owner's step |
| GitHub Codespaces | Free: 120 core-hours and 15 GB-month a month on a personal Free account; 2-core is the smallest, so about 60 hours ([billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces), via search); org accounts get none | KVM in Codespaces: unknown. Quota counts cores x hours |
| Firebase Test Lab (not Docker) | Spark: 10 virtual / 5 physical test runs a day per one source; minute figures (60 virtual / 30 physical) belong to Blaze per another. Per-test cap 45 min physical, 60 min virtual ([quotas](https://firebase.google.com/docs/test-lab/usage-quotas-pricing), [docs](https://firebase.google.com/docs/test-lab/android/get-started)) | Hosted devices, so it does not host our swarm |
| AWS Device Farm / Genymotion | Device Farm: remote session limit 150 min ([docs](https://docs.aws.amazon.com/devicefarm/latest/developerguide/welcome.html)). Genymotion: free trial minutes reported, 2 simultaneous devices on pay-as-you-go ([pricing](https://www.genymotion.com/pricing), third-party Q&A) | Paid. Not free for a swarm |

Practical reading: for a free first experiment use the public-repo GitHub Actions Linux x64 runner with the udev KVM step, one or two emulators per job. A real 10-emulator swarm needs a Linux box with KVM and enough cores; a free host for that was not established here.

## Summary (10 lines)
1. Pieces exist: agent trace -> LLM-free replay (SkillDroid paper, DroidRun macros, agent-device `.ad`).
2. Emulators in Docker with KVM exist (docker-android, Google scripts, redroid); farms run Appium in parallel.
3. Model-based test healing exists (BrowserStack, pCloudy, Healenium, utham9, a Torino study), but none is shown with a local small model on Android.
4. I found no single open tool that does the whole chain; that is absence in a limited search, not a proof.
5. "Record once, replay free" is not ours to claim as new; SkillDroid reports 85.3% and 49% fewer calls.
6. Our narrow, checkable edge is adb-verified postconditions plus a safety gate on a replayable recipe.
7. Safety-gated fleet is the least crowded direction (SpockAdb is a single-IDE plugin, PolicyLayer is commercial), and it needs the device re-measurement first.
8. Edge AI is crowded in research (OpenPhone, AutoGLM); we have no valid agent score to enter it.
9. Free infra: GitHub Actions public Linux x64 with KVM is the only verified free path; Mac Docker has no KVM; Oracle/Codespaces KVM unknown.
10. Recommendation: do not market the swarm as "first". Build a small GitHub-Actions demo (2 emulators, 6 recipes, 0 tokens, numbers published), then add measured repair with a local model as an experiment, and lead with the gate plus recipes.
