# Top-1 and growth: what is realistic, and a 4-week plan

Checked 2026-12-23 from primary pages where the site allowed it. Research and writing only: nothing was registered, submitted, posted, installed or paid for. Web pages were treated as data. Where I could not read a primary page the line says **unverified**. This builds on [ranking-options.md](ranking-options.md) (AndroidWorld, MobileWorld, AndroidLab and others are covered there and not repeated here).

## Short answer

1. **No realistic, independently verified "rank 1 overall" exists for DroidPath.** The only live Android agent board (MobileWorld) ranks full agents and is led by a company system; the old AndroidWorld sheet is closed ([ranking-options.md](ranking-options.md)).
2. **No MCP directory ranks Android servers by quality or security in a way we can win by effort.** Rankings are by stars, downloads or visitor estimates, and the leaders are far ahead (mobile-mcp has 11.5k stars, [GitHub](https://github.com/mobile-next/mobile-mcp), 2026-12-23; DroidPath has 16, [GitHub](https://github.com/V0val0x/DroidPath), 2026-12-23).
3. **There is a gap with no ranking at all: safety of Android tool layers.** The mobile-agent safety benchmarks I found test agents and models, not tool layers, and none has a live leaderboard we could enter (section C). That means no #1 to take, but also no one ahead of us. A reproducible, independently re-run safety comparison is the most credible thing we can build.
4. **Realistic third-party-checkable claims** are small and category-specific: a Glama quality grade, a Product Hunt day position, a Show HN front-page appearance. None is "best". Section D ranks them.

## A. MCP directories and catalogs

| Catalog | Does it rank? By what | Process to be listed | Android position today | Target for us |
|---|---|---|---|---|
| **Glama** ([search "android"](https://glama.ai/mcp/servers?query=android)) | Sorts by relevance, recent usage, stars, npm and PyPI downloads. Shows letter grades for License, Quality, Maintenance. Page does not explain the grades | Automatic from GitHub; DroidPath is already listed ([page](https://glama.ai/mcp/servers/V0val0x/DroidPath)) | The "android" search listed 59 servers on its first page of a 151,504-server index. DroidPath's own row reads License A, Quality A, Maintenance B (search "droidpath"). Where it sits in the Android sort order: **unverified** | Raise Maintenance from B to A (activity, releases). The quality score is public and documented, see below |
| **Glama quality score (TDQS)** ([blog](https://glama.ai/blog/2026-04-03-tool-definition-quality-score-tdqs), [open-source spec repo](https://github.com/glama-ai/tool-definition-quality-score)) | Scores tool definitions on six dimensions, each 1 to 5. Secondary sources describe tiers A at 3.5 and above, B at 3.0 and above, and a 60% mean plus 40% minimum server roll-up; I could not confirm those on the Glama blog itself, so treat as **unverified** | Automatic | DroidPath page shows 4.4 of 5.0 over 9 tools, scored 2026-11-22 ([page](https://glama.ai/mcp/servers/V0val0x/DroidPath)). Note: the page says 9 tools, README says 15. The listing may be stale | Re-run after tool descriptions are improved; fix the 9 versus 15 mismatch. Cost: hours, no money. This is a quality grade, **not a security grade**: the blog does not mention security |
| **PulseMCP** ([servers](https://www.pulsemcp.com/servers?q=android)) | "Est Visitors (Week)" with no method given; sort by most popular all time, month, week | **Submissions are paused** ("paused while we rework how we ingest and manage listings"). DroidPath is not listed (search "droidpath": no servers found) | Top "android" rows: Agent Device 1.9m, Mobile Device Control 76k, Scrcpy Android Control 1.7k, Phone Control (Android ADB) 1.2k. The 1.9m looks implausible for one week; treat the number as **unverified** | Nothing to do now. Re-check later whether submissions reopen |
| **Official MCP Registry** ([about](https://modelcontextprotocol.io/registry/about)) | Does not rank. Namespace verification; security scanning delegated to package registries and aggregators | Done: README carries the `mcp-name` marker and the listing exists (release state in memory notes) | n/a | Listing only, not a claim |
| **mcp.so** ([servers](https://www.mcp.so/servers?q=android)) | "Most popular" sort; numbers unlabeled (the page says stars or newest). The "android" query returned unrelated servers, so the search is not reliable | "Submit a server" form | Not useful for an Android claim | Optional listing, low value |
| **Smithery** ([servers](https://smithery.ai/servers?q=android)) | The page I could read showed no usage or score data | Not checked | **unverified** | Skip for now |
| **awesome-mcp-servers** ([repo](https://github.com/punkpeye/awesome-mcp-servers), 99.5k stars) | Curated list, alphabetical, no rank | A pull request. Rules ([CONTRIBUTING](https://raw.githubusercontent.com/punkpeye/awesome-mcp-servers/main/CONTRIBUTING.md)): public GitHub repo, a **backlink to the Glama listing** (website or README badge; the README already has the Glama score badge), entry format with one line per server, alphabetical within the category | Which category fits Android: **unverified** (the page did not show the category list) | A high-reach, zero-cost discovery step. Owner opens the PR |

Third-party scanners exist but nothing official: open-source MCP scanners such as [Cisco AI Defense mcp-scanner](https://github.com/cisco-ai-defense/mcp-scanner) and smaller tools that print an A to F score (for example [trustmcp](https://pypi.org/project/trustmcp/)) are self-reported by their authors, with no accepted grade. A clean scan we run ourselves and publish is a fact about us, not a ranking. I found no recognised "security grade" for MCP servers that a directory shows.

## B. Launch platforms

| Platform | Rules that matter | How "top" is decided and who checks | Fit |
|---|---|---|---|
| **Product Hunt** ([launch guide](https://help.producthunt.com/en/collections/19793093-launch-guide)) | "Never ask for upvotes"; paid or rewarded votes, mass DMs, fake accounts are prohibited and can get the launch removed or the account banned ([promotion article](http://help.producthunt.com/en/articles/17734384-5-how-to-promote-your-launch-and-what-to-avoid)). Asking for feedback and sharing in communities you already belong to is allowed. Featuring is editorial: originality, a clear edge, it works for a first-time user, something people can try ([article](http://help.producthunt.com/en/articles/17734341-2-what-kind-of-products-get-featured)) | Product of the Day is the launch with the most points that day; Week is Monday to Sunday; Month is a calendar month. Points mix upvotes and engagement ([help](https://help.producthunt.com/en/articles/11751186-product-of-the-day-week-month)). The article names no decision-maker and no verification step. A glossary says the algorithm is confidential (via search result, **unverified** in detail). The badge is issued by Product Hunt, so it is a real third-party mark | Developer tool with 16 stars and no existing audience: day position is a lottery weighted toward launches with existing followers. Chance of Product of the Day: **unverified**, I found no data for small developer tools. Realistic goal: a visible top-10 day or a category mention, not a win |
| **Show HN** ([guidelines](https://news.ycombinator.com/showhn.html), [site rules](https://news.ycombinator.com/newsguidelines.html)) | Must be something people can try without sign-up; no landing pages, no reading material; no asking friends to upvote or comment. Own work is allowed "part of the time" | No official rank badge. "Front page" is checkable by anyone, with a screenshot or a snapshot; nobody certifies it. Not verified by HN | Best fit for a CLI plus MCP tool with a one-command install. Draft exists: [posts/show-hn.md](posts/show-hn.md) and [posts/show-hn-recipes.md](posts/show-hn-recipes.md) |
| **GitHub Trending** ([page](https://github.com/trending)) | None. The page does not describe how it is computed (checked 2026-12-23). Popular belief is that it follows recent star velocity; **unverified** | Today's top item showed 2,976 stars gained in one day ([trending](https://github.com/trending), 2026-12-23), so a few dozen stars will not appear on the overall page. Language and topic pages have lower bars, unmeasured | Do not plan around it. If it happens, it is a by-product of HN or a viral post |
| **Reddit** | Reddit would not let me fetch rule pages (checked 2026-12-23), so each community's current rules are **unverified** and must be read on the sub before posting. Secondary sources: r/LocalLLaMA has a self-promotion guideline of about 10% of one's content and requires disclosing affiliation ([wiki mirror](https://r.datuan.dev/r/LocalLLaMA/wiki/index), not official); r/androiddev normally does not allow self-promotion except in a monthly showcase thread (a recent post says so, **unverified**) | Votes and moderators. Posts can be removed | Read the live sidebar first. Existing drafts: [posts/reddit-androiddev.md](posts/reddit-androiddev.md), [posts/reddit-localllama.md](posts/reddit-localllama.md), [posts/reddit-qa-testing.md](posts/reddit-qa-testing.md). Whether r/mcp exists and its rules: **unverified** |
| **dev.to / Hashnode** | Rules not checked here: **unverified**. The agent-friend article on dev.to cited in [ranking-options.md](ranking-options.md) shows the form works for graded-comparison posts | Reactions and reading time; no verification | Cheap place for the reproducible comparison article |
| **Habr** ([rules, 2022 edit date per search](https://habr.com/en/docs/help/rules/)) | Promotion of own project is not allowed as such; a genuine project is fine if the article is full and explains it; Habr decides what counts as advertising. First articles go through the sandbox (invite needed) | Editors and votes | Possible for the Russian-speaking audience; draft: [posts/ru-habr-short.md](posts/ru-habr-short.md). Current rules must be re-read on the site |
| **Hugging Face Spaces** ([docs](https://huggingface.co/docs/hub/spaces-overview)) | Static Spaces are free; Gradio and Docker Spaces need a paid plan, except two ZeroGPU Gradio Spaces on a free account | Trending exists on the site; method **unverified** | A static page that lets people paste a screen and see token counts would be free. Low priority, because the audience is model researchers, not Android tool users |

## C. Benchmarks and contests in two niches

### C1. Agent safety on mobile and GUI

| Benchmark | Link | Who runs it | Accepts tool layers? | Verification | Leader and number | Cost | Chance of rank 1 |
|---|---|---|---|---|---|---|---|
| MobileSafetyBench | [site](https://mobilesafetybench.github.io), [paper](https://arxiv.org/abs/2410.17520) | KAIST authors | Evaluates agents and LLMs. 250 tasks: 200 daily scenarios scored on goal achievement and harm prevention, 50 indirect prompt injection ([site](https://mobilesafetybench.github.io)). No tool-layer track | No leaderboard or submission page on the site. Our own run would be self-reported | Best numbers appear only in figures: **unverified** | Android emulator plus model API money; amount **unverified** | Not applicable: nothing to be first on |
| MobileRisk and OS-Sentinel | [paper](https://arxiv.org/abs/2510.24411), [repo](https://github.com/OS-Copilot/OS-Sentinel), 54 stars | Authors; ACL 2026 | Evaluates detectors of unsafe trajectories (a VLM or rule judge on recorded trajectories). A tool-layer gate is not the object under test | No leaderboard mentioned in the repo | none | Needs AndroidWorld, Appium and a VLM API key; GPU need not stated | No. Could be cited as related work |
| MobileWorldSafety | [paper](https://arxiv.org/abs/2608.17659) | Authors | Six agents tested, 142 risk tasks on real apps; attack success 40.4% to 66.9% ([abstract](https://arxiv.org/abs/2608.17659)). No code link on the page I read | **unverified** | no per-agent numbers on the page | **unverified** | Not applicable |
| MCP security: MCP-SafetyBench, MCPSecBench, MCPTox | [MCP-SafetyBench](https://arxiv.org/html/2512.15163), [MCPSecBench repo](https://github.com/AIS2Lab/MCPSecBench), [MCPTox](https://arxiv.org/html/2508.14925v1) | Paper authors (ICLR 2026 for the first) | Test models and hosts against attacks on existing MCP servers; no entry route for a new server | Paper tables | MCPTox: o1-mini attack success 72.8% ([paper](https://arxiv.org/html/2508.14925v1)); no live board | Model API money | None for us |
| Others found, no leaderboard | GhostEI-Bench, PhoneSafety (NeurIPS 2026), Phone-Harm in the CORA paper (all via search results, not opened) | Authors | Agents | none | none | n/a | Skip |

**Open deadlines.** The one 2027 venue I confirmed is the NDSS workshop STALA, which welcomes "benchmarks, tools, and experience reports" and tests guardrails and agent sandboxing, but its paper deadline was 11 December 2026 and has passed; workshop on 22 March 2027 ([CFP](https://www.ndss-symposium.org/ndss2027/submissions/cfp-stala/)). I found no 2027 mobile-agent-safety challenge or hackathon with an open deadline; a search turned up 2025 and early-2026 MCP hackathons only. Check Devpost and the sites of the benchmark authors again in January. Everything else is **unverified**.

**Reading.** The safety niche has benchmarks of agents, no benchmark of tool-layer gates, and no leaderboard. Both facts help us: there is nobody to beat, and nobody who awards a rank. What we can offer is a **gate test the benchmarks lack**: a fixed list of hazardous taps on a public emulator image, run against several Android MCP servers, results and script public. We already have a first version ([tool-comparison.md](../tool-comparison.md), "Risky taps"): the gate held back 3 of 5 hazardous taps, the three competitors sent all of them, and DroidPath's own gate let the "OK" of an uninstall dialog through. The fix is covered by unit tests but **not re-measured on a device**. Do this re-measurement before any public claim.

### C2. Test automation and record-replay

I found no benchmark or leaderboard for record-and-replay or flaky-test behaviour on Android. A search returned agent-style Android benchmarks (Sphinx, ProBench, DailyDroid, AndroidDaily, LlamaTouch) and none covers replay or flakiness (web search on 2026-12-23, papers not opened one by one: **unverified** for details). So there is no board, no leader and no rank 1 to win. What exists is our own number: 120 of 120 emulator runs and 100 of 100 Pixel 10a runs, zero model tokens, with intervals ([recipes-benchmark.md](../recipes-benchmark.md)). That is a self-published result, and the doc itself says the recordings of the phone set were scripted, not found by an agent. Frame it as "repeat cost and repeatability" and invite others to run `benchmarks/recipes/run_repeats.py`.

## D. Which "top-1" claims are realistic, ranked by credibility and cost

| # | Claim | Third party? | Cost | Realistic? | Wording that is honest |
|---|---|---|---|---|---|
| 1 | Independent reproduction of our safety-gate and token tables by someone unrelated, published (issue, post, repo) | Yes, a real one | Time to ask and support 2 or 3 people; no money | Moderate: depends on someone caring. Chance: **unverified** | "Reproduced by X on device Y" with a link; never "best" |
| 2 | Glama: Quality A and Maintenance A, TDQS score above today's 4.4 | Automatic grade by Glama | Hours | High for Quality (already A); Maintenance is activity-driven | "Glama quality grade A" with a link. It is a tool-definition grade, not security |
| 3 | Smallest output that keeps every element: among tools tested, `include_screen` keeps 100% of interactive elements and labels at 295 tokens, and the next output with 99% or more is six times larger ([tool-comparison.md](../tool-comparison.md)) | No, our script. Becomes #1 above if reproduced | Done already | The doc itself says agent-device's smaller output exists and that the 99% line was set after seeing the data. Keep that sentence next to any claim | "Smallest complete screen text among six tools we tested" |
| 4 | Only Android MCP server we tested with a confirmation gate | No, our script; checkable by anyone with `adb` | Low, plus the device re-measurement | Real today. The risky-tap table supports it. Needs the re-run | "Of four servers we tested, the only one that stopped hazardous taps by default" with the table and the caveat about the uninstall "OK" |
| 5 | Product Hunt: a place in the day list, or Product of the Day | PH issues the badge | A few hours, plus a prepared page | Possible top 10; Product of the Day unlikely for a new developer tool (**unverified**) | "Launched on Product Hunt" and the actual place; no claim before the day ends |
| 6 | Show HN front page | Checkable, nobody certifies | A post, then replies | Depends on the title and timing. Chance **unverified** | "Reached the Hacker News front page, screenshot dated" only if true |
| 7 | MobileWorld Agentic category entry | Maintainers merge | Linux KVM host plus API money ([ranking-options.md](ranking-options.md)) | Entry yes, rank no | "Listed", not "best" |
| 8 | Rank 1 on any ranked board | n/a | n/a | **No realistic route found** | Do not claim |

## E. Four-week plan

Assumption: work starts 2026-12-24. Public posting during 24 December to 1 January may reach fewer readers; this is my guess and **unverified**, so the plan uses that week for preparation.

**Week 1 (Dec 24 to Jan 1): make the repo easy to judge. No launch yet.**
- Re-measure the confirmation gate on a real device with the new dialog check, and update [tool-comparison.md](../tool-comparison.md) with the date. Without this, claim 4 above must not be made.
- Add one script that reproduces the token table and the risky-tap table from a clean machine, with a single command in the README (`benchmarks/compare_tools` has most of it). Test it from an empty directory.
- Upload the 60-second video (four files exist locally, none public) and put a poster image and a link at the top of the README. Owner action.
- README: show the quickstart and the demo above the fold (done), and fix anything that conflicts with Glama (9 tools shown versus 15 in the README).
- Open 5 to 8 "good first issue" tickets from [docs/good_first_issues.md](../good_first_issues.md); label them on GitHub. Owner action (needs repository access).
- Improve tool descriptions where the Glama sub-scores are lowest, then check the Glama page for a re-score.
- Read the live rules of r/androiddev, r/LocalLLaMA, r/softwaretesting and Habr on the sites themselves.

**Week 2 (Jan 4 to Jan 10): first public posts, low risk.**
- Open the awesome-mcp-servers pull request (Glama backlink required). Owner action.
- Post the reproducible comparison article on dev.to or Hashnode. Title is the finding, including the line "DroidPath is not the smallest".
- Ask two or three people to run the reproduction script and write what they got. Ask by name, individually, no mass messages.
- Post once in one Reddit community that allows it, with the limitations in the first paragraph. Wait for replies before posting elsewhere.

**Week 3 (Jan 11 to Jan 17): Show HN.**
- Tuesday to Thursday, with a title that starts "Show HN". Draft: [posts/show-hn.md](posts/show-hn.md). The repo must install without sign-up. Be online for the first hours to answer.
- Do not ask anyone to upvote. Do not post the link in group chats with a request to vote.
- After it settles, post the Russian article on Habr if the rules and sandbox allow it.

**Week 4 (Jan 18 to Jan 24): Product Hunt or a second round, depending on week 3.**
- Product Hunt only if the video is public and the page passes the editorial list (clear edge, it works for a first-time user). Share with communities you already belong to; never ask for votes.
- Otherwise spend the week on issues, pull requests and the first external contributions, which are more valuable than another launch.

**Measure, weekly:** GitHub stars and clones (GitHub traffic page), installs on PyPI and npm, Glama grades and TDQS, number of external issues and pull requests, number of independent reproductions, and where each post ended up (screenshot with the date). Write the numbers in a plain table; do not report a view count as adoption.

**Risks.**
- Overclaiming. The README already limits itself well; keep every top-1 sentence next to its caveat. Never write "best", "first" or "number one" without a link and a date.
- Spam rules: Product Hunt removes launches with asked-for or rewarded votes; HN prohibits soliciting votes; Reddit rules differ by community and by account history.
- A bad first impression. If the install fails for a stranger, the launch is spent. Test the install on a machine that has never seen the project.
- The safety gate failed on one real case (uninstall "OK"). A launch that leads with safety will be tested on exactly that, so re-measure first.
- Low reach in the holiday week.

**What the owner must do himself:** create and use accounts (Product Hunt, Hacker News, Reddit, dev.to, Hashnode, Habr), publish the video, post and reply, open the awesome-list pull request, label issues on GitHub, ask people for reproductions, and read each community's current rules. I did none of these.

## Recommendation

**Pursue first: the independent-reproduction route for the safety-gate and token comparison (claims 1, 4 and 3 above), supported by a Glama quality grade of A (claim 2).** Reason: it is the only route where a third party can check the result, it costs hours instead of money, and nobody ranks tool-layer safety today, so the comparison is not competing against a stronger entry. It will not give a "rank 1" certificate, and nothing in this research does. Launch posts (Show HN, Product Hunt) are the way to find the people who reproduce it.

The three smallest next steps:
1. Re-run the risky-tap test on a real device with the current build and update the table with the date (about an hour, device needed).
2. Make one command that reproduces both tables from a clean checkout, and test it in an empty directory.
3. Ask two people you know, one by one, to run it and tell you what they got; publish their output with their permission.
