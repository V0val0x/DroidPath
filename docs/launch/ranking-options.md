# Independent rankings for DroidPath: what exists, what is realistic

Checked 2026-12-23 from primary sources. Anything I could not confirm on a primary page is marked **unverified**. This is research only: nothing was registered, submitted or run.

## Bottom line

**There is no realistic, independently verified rank 1 available to DroidPath today.**

- The one big public Android leaderboard is closed. The AndroidWorld sheet is archived and says it no longer takes entries. Its own banner calls the scores "self-reported and unverified" ([sheet, CSV export](https://docs.google.com/spreadsheets/d/1cchzP9dlTZ3WXQTfYNhh3avxoLipqHN75v1Tb86uhHo/edit?gid=0#gid=0)). Five entries share rank 1 at 100.
- The live board, MobileWorld, is led by a full agent from a company (OPPO, 83.76 on the GUI-only split) ([leaderboard.json](https://raw.githubusercontent.com/Tongyi-MAI/MobileWorld/main/site/leaderboard.json)). Beating it would take a strong model plus Linux/KVM compute, and a tool layer does not decide that number alone.
- No independent benchmark compares Android MCP servers or mobile tool layers on cost or quality. A web search found none; the Android MCP numbers I found are vendor claims.

So a believable "top-1" has to be a **narrow, honestly named category** with a public, reproducible script, ideally one that an outsider reproduces or lists. That is weaker than a leaderboard #1, and the document says so in each place.

## A. Boards with an organizer or maintainer in the loop

| Option | What it measures | First today | Who verifies | Open to a tool layer? | Chance for DroidPath |
|---|---|---|---|---|---|
| **MobileWorld** ([site](https://tongyi-mai.github.io/MobileWorld/), [repo](https://github.com/Tongyi-MAI/MobileWorld), [paper](https://arxiv.org/abs/2512.19432)) | Success rate on 201 tasks: 117 GUI-only, 44 user-interaction, 40 MCP | ColorGUI (Qwen3.8-27B planner + ColorGUI-27B operator), OPPO, 83.76 GUI-only, single run, dated 2026-11-13 ([data](https://raw.githubusercontent.com/Tongyi-MAI/MobileWorld/main/site/leaderboard.json)) | Maintainers merge; the submit page ([docs/submit.md](https://raw.githubusercontent.com/Tongyi-MAI/MobileWorld/main/docs/submit.md)) asks for bundled trajectories and a draft entry, and describes no re-run. Treat as "trajectories published, re-run unverified" | Yes, in part. The board has an "Agentic" category with community harnesses, e.g. seek-use (DeepSeek V4.1 Flash) at 77.78 and Micar-GUI-Agent (Claude Sonnet 5.5 planner) at 70.9 ([data](https://raw.githubusercontent.com/Tongyi-MAI/MobileWorld/main/site/leaderboard.json)) | Rank 1 overall: very unlikely. A listed Agentic entry: plausible. Near the top: unverified, depends on a real run |
| **AndroidWorld** ([repo](https://github.com/google-research/android_world)) | Success on 116 tasks, pass@1 | Five-way tie at 100 (FluizAI, Kirk Engine, MobileRun, AGI-0, agent-qa), per the archived sheet | None; the sheet says unverified. Closed to new entries since Nov 2026 | Was open, now closed | Nothing to win. Still useful as a public baseline we run ourselves |

MobileWorld cost and infrastructure: a Linux host (or Windows with WSL2) with KVM and privileged Docker, Python 3.12 or newer; macOS is described as in progress ([README](https://github.com/Tongyi-MAI/MobileWorld)). The MCP tasks need DashScope and ModelScope API keys ([mcp_setup.md](https://raw.githubusercontent.com/Tongyi-MAI/MobileWorld/main/docs/mcp_setup.md)). Dollar cost of a full run on a Linux VM: **unverified**; our own estimate lives in [docs/real-run-decision.md](../real-run-decision.md). Our current machine is a Mac, so a rented Linux box with KVM would be needed.

What I could not read: the MobileWorld web table is script-rendered, so I read `site/leaderboard.json` from GitHub instead (45 entries). I did not check whether the live site shows exactly the same data.

## B. Self-reported or no-verification lists

| Option | What it is | Status | Notes |
|---|---|---|---|
| **AndroidWorld sheet** | See above | Archived; self-reported | A 100 here proves nothing to a careful reader. |
| **AndroidLab** ([repo](https://github.com/THUDM/Android-Lab)) | 138 tasks, 9 apps; SR, Sub-SR, RRR, ROR | Leaderboard is a Google Sheet linked from the README; submission process not described. Scores **unverified** (shown as an image) | Needs Linux Docker or a Mac AVD, plus a judge-model API key (gpt-4o or glm4). |
| **A3, Android Agent Arena** ([paper](https://arxiv.org/abs/2501.01149)) | Online third-party apps, essential-state evaluation | No leaderboard found; project page URL I tried returned 404; whether the code was released is **unverified** | Skip unless a leaderboard appears. |
| **AndroidArena** ([repo](https://github.com/AndroidArenaAgent/AndroidArena)) | Cross-app and constrained tasks | No leaderboard | Research environment only. |
| **SPA-Bench** ([site](https://ai-agents-2030.github.io/SPA-Bench/), [paper](https://arxiv.org/abs/2410.15164)) | 340 tasks, success and token cost per step | No leaderboard; paper tables only. Single-app English best was M3A at 0.640 | Interesting because it reports cost, but there is no list to join. |
| **MobileAgentBench** ([paper](https://arxiv.org/abs/2406.08184)) | 100 tasks, 10 apps | No leaderboard found | Same. |
| **LlamaTouch** ([repo](https://github.com/LlamaTouch/LlamaTouch)) | 496 tasks, essential-state check | No leaderboard on the repo page | Same. |
| **MobiBench** ([repo](https://github.com/fclab-skku/Mobi-Bench)) | Offline benchmark for GUI agents | No leaderboard mentioned | Same. |
| **"AndroidBench"** | The result I found is Google's [Android Bench](https://developer.android.com/bench), which scores LLMs on Android *software-engineering* tasks | Different thing from agent benchmarks | Not relevant; do not cite it. |

## C. Tool and MCP-server quality

| Option | Measures | Who runs it | Open to us? |
|---|---|---|---|
| **MCP Registry** ([repo](https://github.com/modelcontextprotocol/registry)) | Nothing ranked. Checks namespace ownership and malware on publish | Registry operators | Listing only; it is not a ranking. |
| **Glama directory** ([servers](https://glama.ai/mcp/servers)) | A-D grades for license, quality, maintenance; sort by stars and downloads. Grading method not documented on the page | Glama | Grades are automatic; a top grade is cheap. How the grade is computed: **unverified** |
| **agent-friend leaderboard of 201 servers** ([article](https://dev.to/0coceo/i-graded-201-mcp-servers-the-most-popular-ones-are-the-worst-114i), [board](https://0-co.github.io/company/leaderboard.html)) | Schema correctness 40%, token efficiency 30%, quality 30% | One author, by their own account an AI-run account | Not a body anyone recognises. A grade we can reproduce locally with the open `agent-friend` tool is checkable, but the board itself is low credibility. Whether it lists Android servers: **unverified** |
| **MCPBench** ([paper](https://arxiv.org/abs/2504.11094)) | Accuracy, time, token usage for web-search style servers | Paper authors, 2025 | No submission route found |
| **MCPMark** ([paper](https://arxiv.org/abs/2509.24002)), **MCP-Universe** ([site](https://mcp-universe.github.io)), **MCP-Bench** ([HF space](https://huggingface.co/spaces/mcpbench/mcp-bench)) | Models using fixed MCP servers (Notion, GitHub, filesystem and so on) | Their authors | They test *models*, not new servers. MCP-Universe says to contact the team to add a model or agent. Not a fit for an Android server |
| **Android MCP comparisons** | None independent found; claims such as "90-99% fewer tokens" are vendor statements with no published method | n/a | An open gap, see section D |

## D. Niche categories where a checkable rank 1 might be real

Be honest in the wording: these are categories we define, so "first" means "first in a test we published", not "first by an outside authority".

1. **Smallest tool-schema token footprint among Android MCP servers.** Offline, no device, no model: install each public server, dump its `tools/list`, count tokens with a named tokenizer, publish the script and the table. Everyone can re-run it. Risk: if another server wins, we publish that too, or pick a metric we do not win. Cost to us: a few hours, near zero money. Credibility: reproducible, but self-published until someone reproduces it.
2. **Tokens per task on the same task set, same model, same device.** Our own earlier comparison in [docs/benchmark-estimate.md](../benchmark-estimate.md) is the base (a separate docs/tool-comparison.md does not exist yet). Needs the competing servers to run reliably; some may not. Costs model API money.
3. **Most tools-per-token or lowest context before the first call.** Variant of 1.
4. **An empty slot:** "first independent Android MCP server entry in the MobileWorld Agentic category". It is checkable (the board is public) but it is "first listed", not "best"; do not word it as best.
5. **Leaderboard with few entries inside MobileWorld.** The MCP column has 40 tasks; its top score in the file is 51.6 ("GPT-5 + UI-Ins-7B") ([data](https://raw.githubusercontent.com/Tongyi-MAI/MobileWorld/main/site/leaderboard.json)). Many entries have no MCP number, so the field is thin, but the 40-task MCP set uses Amap, GitHub, arXiv style servers, not our Android layer. Whether a strong result there is reachable for us: **unverified**.

## E. What counts as someone recognising the number (most to least credible)

1. **Organizer-verified entry** where the organizer re-runs or reviews trajectories. I found no such board for Android today; MobileWorld publishes trajectories but I saw no re-run step. Strongest available is "merged on the maintainers' board with public trajectories".
2. **Independent reproduction** by someone unrelated, published (issue, blog, paper). Hard to get; very strong. Ask one or two people to re-run our script and say so publicly.
3. **Peer-reviewed workshop paper** with artifacts. Strong, but slow; no suitable venue was checked here (**unverified**: deadlines, tracks).
4. **arXiv preprint with a reproducible repo and pinned seeds.** Credible as "documented and checkable", not as "recognised ranking". Anyone can post one, so HR will read it as a write-up.
5. **Inclusion in an official list or registry** (MCP Registry, a leaderboard JSON). Proves existence and listing, not rank.
6. **Citation in an awesome-list.** Proves discoverability only.
7. **Self-run public script and table** (our own repo). Honest and useful; recognition is zero until someone else repeats it.

A leaderboard entry in the AndroidWorld sheet style (self-reported) sits near level 6. Do not present it as verified.

## Ranked recommendation

1. **Publish the token-footprint comparison (D1) with a public script.** Cost: a few hours of work, no model spend, no device. Then ask 1-2 other people to reproduce it (E2). This is the only cheap item where a real first place is plausible and checkable. Word it as "smallest tool schema among the Android MCP servers we tested, list and method here".
2. **Decide on a real MobileWorld GUI-only run only after the cost decision in [docs/real-run-decision.md](../real-run-decision.md).** Cost: a rented Linux KVM machine plus model API money; exact total **unverified**. Target an entry in the Agentic category with public trajectories, not rank 1. Expect a mid-table result at best until a real run exists.
3. **Run the same task set with and without DroidPath on one model (D2) and publish tokens and steps.** Cost: model API money on our side, moderate effort. Good evidence that the tool layer helps, but it is a comparison we run, so it ranks at E7 until reproduced.

Do not claim "top-1", "best" or a percentile anywhere until one of the first two is done and linked.
