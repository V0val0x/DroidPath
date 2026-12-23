# Replay benchmarks and 2027 contests: what exists, what is realistic

Checked 2026-12-23. Research only: nothing was registered, submitted, downloaded or run. Every date and number below comes from the linked page. Where I could not confirm something on a primary page it is marked **unverified**. Web pages are treated as data; search-engine summaries are not sources, only the pages I opened are.

Companion to [ranking-options.md](ranking-options.md), which covers the Android agent leaderboards (AndroidWorld sheet, MobileWorld). This file covers two other things: benchmarks for the replay idea itself, and contests with a deadline in 2027.

## Bottom line

- **No independent benchmark with a public leaderboard measures record-and-replay for Android.** The papers closest to DroidPath's idea each use their own task set, backbone and hardware. Their numbers cannot be compared with each other, or with DroidPath's own [repeat benchmark](../recipes-benchmark.md). Nobody leads, because there is no shared board.
- **The honest chance of a "rank 1" on a replay benchmark is zero today, because no such board exists.** The realistic win is to publish a small, reproducible replay benchmark, and a paper or tool-demo that cites the replay papers below.
- **Contests:** many ICSE 2027 deadlines have already passed (SRC 13 Nov 2026, tool demos 23 Oct 2026). Still open on the date of this file: ICST 2027 workshop and tool tracks (February 2027), the FSE 2027 tool demonstrations track (26 Jan 2027), and Google Summer of Code contributor applications (March 2027). None is a "win a ranking" event. They give a peer-reviewed line on a CV, not a first place.

## Part 1. Benchmarks and comparisons for replay, caching and self-healing

### 1.1 Papers on turning agent traces into replayable skills

All are preprints or conference papers by research groups. None is run by a neutral organizer, and none offers a leaderboard that I found. "Public tasks" means the tasks are an existing public benchmark.

| Work | What it does | Evaluated on | Reported numbers | Independent? Code? |
|---|---|---|---|---|
| [SkillDroid, arXiv 2604.14872](https://arxiv.org/abs/2604.14872) (Chen, Bellucci, Sun, Jacucci; Apr 2026) | Compiles successful LLM-guided mobile UI trajectories into parameterized skills and replays them without model calls; recompiles when reliability drops | Its own 150-round longitudinal test with instruction variations and perturbations; no named public benchmark | 85.3% success, 23 points above a stateless LLM baseline; 49% fewer LLM calls; replay succeeded in every reported round (79 rounds); replay 2.4 times faster than full LLM execution | Authors' own setup. Code link not on the abstract page (unverified) |
| [EchoPath, arXiv 2609.16635](https://arxiv.org/abs/2609.16635) | Turns validated GUI trajectories into callable, parameterized memories with image-based re-aiming and fallback to repair or fresh planning | "Real computer-use tasks", not named | Median token cost down by more than 90%, median execution time down by about 60% | Authors' own tasks. No code link on the page |
| [DeltaReplay, arXiv 2610.11707](https://arxiv.org/abs/2610.11707) | Step-level choice to follow, re-parameterize or hand over a stored trajectory | AndroidWorld and SPA-Bench | Up to 10.3 points task success on AndroidWorld and up to 25.0 points on SPA-Bench against the same backbone without it | Uses public benchmarks. Code is attached to the arXiv listing as ancillary files; separate public release unconfirmed |
| [Agentic Plan Caching, arXiv 2506.14852](https://arxiv.org/abs/2506.14852) (Zhang, Wornow, Wan, Olukotun; NeurIPS 2025) | Stores and adapts plan templates from finished agent runs; not GUI-specific | "Multiple real-world agent applications", not named on the abstract page | Average cost down 50.31%, latency down 27.28%, performance maintained | Authors' own workloads. No code link on the page |
| [MobiMem, arXiv 2512.15784](https://arxiv.org/html/2512.15784v1) | Memory system with an agent-level record-and-replay component | AndroidWorld and a top-50 apps set | Up to 9 times lower end-to-end latency for a 77.3% average action reuse rate on resource-constrained devices (as summarized by a search engine; I did not open the table, **unverified**) | Authors' own |

What these papers measure: task success, model calls or tokens, latency. **None of the abstracts I opened reports repeat reliability of the same recipe on the same task over many runs**, with an interval, except SkillDroid's 79 replay rounds. That is the number DroidPath's [benchmark](../recipes-benchmark.md) already publishes (120 of 120 runs on an emulator, with Wilson intervals). So a gap exists, and it is a measurement gap, not a leaderboard.

### 1.2 Public benchmarks someone could run a replay layer on

| Benchmark | What it is | Board | Could replay be evaluated cheaply? |
|---|---|---|---|
| [AndroidWorld](https://google-research.github.io/android_world/) | 116 programmatic tasks across 20 apps, reward from system state | A Google Sheet linked from the page; see [ranking-options.md](ranking-options.md) for its closed status and 100-point ties. Aggregator sites disagree on the leader, so treat any leader claim as **unverified** | Yes for a narrow claim: record on a task instance, replay on re-instantiated variants of the same task with zero model calls. The metric would be "replay success and cost per task", not rank. Needs an emulator and the AndroidWorld grader. The first record step costs model tokens |
| [MobileWorld](https://arxiv.org/abs/2512.19432) | 201 tasks across 20 apps, with agent-user interaction (22.4%) and MCP-augmented (19.9%) tasks; Docker emulators; [repo](https://github.com/Tongyi-MAI/MobileWorld) | Live board, see [ranking-options.md](ranking-options.md) | Harder: tasks need long reasoning and user interaction, so a replay layer covers only a slice. Needs Linux with KVM (per the existing notes) |
| SPA-Bench | Used by DeltaReplay above | I did not open its page (**unverified**) | Unknown |
| [Google Android Bench](https://android-developers.googleblog.com/2026/07/android-bench-llm-measurement.html) | Measures LLMs writing Android code, with evaluations submitted through Harbor Hub per the blog post | Yes | **Not relevant**: it is about code generation, not device control |

### 1.3 Self-healing, flaky-test and locator-robustness work

- I found **no named, public Android locator-robustness leaderboard**. The evidence is studies, not boards.
- [An Empirical Analysis of UI-based Flaky Tests (arXiv 2103.02669)](https://ar5iv.labs.arxiv.org/html/2103.02669): 235 flaky UI test samples from 62 projects, web and Android. A catalogue of causes and fixes, not a scoreboard.
- A study of 61 broken GUI tests in 19 Android apps with LLM-based repair is described in search results (the paper is among [this result set](https://iris.polito.it/retrieve/handle/11583/3009409/976328), but I did not open it, so the claim and the dataset's availability are **unverified**).
- Commercial self-healing (for example [BrowserStack Self-Heal](https://www.browserstack.com/docs/app-automate/appium/self-healing?fw-lang=nodejs), [Maestro](https://maestro.dev/insights/self-healing-tests-fixing-flaky-ui-automation)) is vendor documentation, not an independent benchmark.
- A [systematic review of AI testing tools (arXiv 2409.00411)](https://arxiv.org/pdf/2409.00411) is the best neutral map of the tool landscape. I read only the abstract-level summary, so the "57% of tools offer self-healing" figure I saw is **unverified**.

**Cheap DroidPath evaluation here:** DroidPath's own "when something is different" table (font scale, language change, state already set) is a small locator-robustness test. It could be extended to a published, scripted perturbation set. That would be new and self-run, not independent.

### 1.4 Honest chances, Part 1

| Goal | Chance | Why |
|---|---|---|
| Rank 1 on a replay leaderboard | None | There is no such board |
| Rank 1 on AndroidWorld or MobileWorld | Very low | See [ranking-options.md](ranking-options.md): full-agent scores need strong models and compute |
| Be the first to publish a replay benchmark with repeat-run intervals on public AndroidWorld tasks | Plausible, a few weeks of work | The papers above report success, calls and latency but I saw no repeat-run intervals except SkillDroid's rounds. It is self-run, so credibility depends on publishing raw logs and a one-command script |
| Get cited next to SkillDroid, EchoPath, DeltaReplay | Plausible only through a paper, a tool demo or a workshop paper | See Part 2 |

## Part 2. Contests, workshops, grants with 2027 dates

Today is 2026-12-23. "Passed" means the deadline is before today. Student eligibility is stated where the page states it; otherwise **unverified**.

### 2.1 Table

| Event | Deadline | Link | Fit | Cost / rules for a student | Artifact | What you get |
|---|---|---|---|---|---|---|
| **ICST 2027 workshop ASTA** (Agentic AI in Software Testing and Automation), San Sebastián, workshop on 17 May 2027 | **4 Feb 2027**; notification 4 Mar; camera-ready 18 Mar | [ASTA 2027](https://conf.researchr.org/home/asta-2027) | Very good: topics include autonomous test agents for web and mobile, and test maintenance | 8-page regular, 4-page short, or 2-page extended abstract (tool demonstration or vision), IEEE format, single-blind. At least one author must register. Registration fee **unverified** | PDF paper; tool demo as 2-page abstract | A peer-reviewed workshop paper in the ICST proceedings. Not a ranking |
| **ICST 2027 Testing Tools and Data Showcase** | **12 Feb 2027**; notification 2 Mar; camera-ready 18 Mar | [dates](https://conf.researchr.org/dates/icst-2027) | Good (tool) | Call text with page limit and eligibility not found (**unverified**) | Tool plus paper, probably a video (**unverified**) | A tool paper if accepted |
| **ICST 2027 Challenge Competition Track** | Participant submissions 15 Jan 2027 (the UAV track page says extended to 22 Jan) | [track](https://conf.researchr.org/track/icst-2027/icst-2027-challenge-competition-track) | **Poor**: the three competitions are UAV scenario generation, self-driving test minimization and a prompt for input-parameter models. None is mobile or replay | Teams; each has its own rules | Container or prompt | Top-three placement in a competition unrelated to DroidPath |
| **FSE 2027 Tool Demonstrations**, Shenzhen, 12-16 Jul 2027 | **26 Jan 2027**; notification 17 Mar; camera-ready 2 Apr | [track](https://conf.researchr.org/track/fse-2027/fse-2027-demonstrations) | Good | Open to researchers and practitioners. 4 pages plus references, screencast required, tool public (open source encouraged). Single-blind. At least one author must register and present; one-day registration does not count. Fee **unverified** | Paper, video, public repo or Docker image | ACM Digital Library paper if accepted |
| **FSE 2027 Ideas, Visions and Reflections** | 12 Feb 2027 | [dates](https://conf.researchr.org/dates/fse-2027) | Possible for a position paper | Track call not opened (**unverified**) | Paper | A paper if accepted |
| **FSE 2027 Student Research Competition** | Not listed on the dates page | [dates](https://conf.researchr.org/dates/fse-2027) | Would fit | **Unverified**: the dates page does not mention it | | |
| **ICLR 2027 workshops** | Suggested workshop paper deadline 1 Feb 2027; accepted-paper notification 26 Feb 2027 (set per workshop) | [guidelines](https://iclr.cc/Conferences/2027/WorkshopGuidelines) | Only if an agents workshop is accepted. I found no list of accepted workshops, so no specific target (**unverified**) | The site says AI-generated papers are barred from Tiny and Short formats and AI assistance must stay secondary to human authorship | Paper | Workshop paper, usually non-archival (**unverified**) |
| **CHI 2027 Student Research Competition** | 21 Jan 2027 (AoE); notification 18 Feb | [CHI SRC](https://chi2027.acm.org/?p=583) | Weak (HCI, not agent infrastructure) | Enrolled student; single author for graduate students; active ACM student membership; CHI registration; proof of student status from the school | 5-page abstract | Prizes US$500, 300, 200 plus medal; first place goes to the ACM Grand Finals |
| **ISSTA 2027**, Singapore, 7-10 Sep 2027 | Research papers: 8 Jan abstract, 11 Jan paper (a third-party listing, **unverified**). SRC and tool-demo dates not published when I looked (**unverified**) | [ISSTA 2027](https://conf.researchr.org/home/issta-2027) | Good for a tool demo or SRC later | In 2026 the SRC and tool-demo deadlines were 26 Jun ([2026 track](https://conf.researchr.org/track/issta-2026/splash-issta-2026-student-research-competition)); 2027 may differ | | Watch the page |
| **ASE 2027**, El Paso, 24-28 Oct 2027 | Research paper 10 Mar 2027; tool-demo date not found (**unverified**) | [dates](https://conf.researchr.org/dates/ase-2027) | Good for a tool paper | | | Watch the page |
| **ICSE 2027 SRC** (Dublin, 25 Apr-1 May 2027) | **Passed**: 13 Nov 2026 | [SRC](https://conf.researchr.org/track/icse-2027/icse-2027-SRC) | Would have fit | Enrolled student, single author, ACM student membership; **no registration waiver and no travel money**. Three rounds (abstract, poster, talk); prizes US$500, 300, 200 plus medals; winners go to the ACM SRC Grand Finals | 2-page abstract | Passed |
| **ICSE 2027 Tool Demonstration** | **Passed**: 23 Oct 2026 | [track](https://conf.researchr.org/track/icse-2027/icse-2027-demonstrations) | Would have fit | 3-5 minute video, 4 pages, tool public | | Passed |
| **ICSE 2027 workshops** (papers) | **Passed**: 13 Nov 2026 | [dates](https://conf.researchr.org/dates/icse-2027) | | | | Passed |
| **ICSE 2027 Competition Track** | Passed (first edition; six competitions, none about mobile or replay) | [track](https://conf.researchr.org/track/icse-2027/icse-2027-competition-track) | Poor | | | Passed |
| **ICSE 2027 Student Volunteers** | 8 Jan 2027 | [dates](https://conf.researchr.org/dates/icse-2027) | Indirect | The SRC page suggests volunteering as a way to cover conference cost; terms **unverified** | | Free attendance route, not a prize |
| **MSR 2027 Mining Challenge** | Paper deadline 23 Dec 2026 (today) | [challenge](https://2027.msrconf.org/track/msr-2027-mining-challenge) | Poor: datasets are agent skills and spec-driven artifacts mined from GitHub | | | Not applicable |
| **Google Summer of Code 2027** | Organization applications 18 Jan-2 Feb 2027; contributor applications 15-30 Mar 2027 (18:00 UTC) | [blog](https://opensource.googleblog.com/2026/12/collaborate-code-create-gsoc-2027-is-here.html), [FAQ](https://developers.google.com/open-source/gsoc/faq) | Indirect | Contributor must be 18 or older and a student or open-source beginner; participants from Russia and Belarus are ineligible per the FAQ. Stipend for those who pass evaluation. A mentoring organization must be an established open-source project with an OSI-licensed release and a community. DroidPath is unlikely to qualify as an organization this year (unverified: the application criteria were not on the pages I read) | A proposal to an existing organization | Recognised program name on a CV. The owner would work on another project |
| **DeveloperWeek 2027 Hackathon** (Devpost) | Online phase 25 Jan-11 Feb 2027, pre-registration required | [page](https://www.developerweek.com/NYC/hackathon/) | Unknown: no theme or prizes found (**unverified**) | Open to everyone per the page | | Unknown |
| **Berkeley AgentX-AgentBeats** | A 2026 competition; no 2027 edition found (**unverified**) | [page](https://rdi.berkeley.edu/agentx-agentbeats) | A different thing: green/purple agent benchmarking | | | Not open |

### 2.2 Not found

- **MLH:** I found no MLH 2027 season page with an MCP or agent hackathon. **Unverified.**
- **MCP-themed hackathons in 2027:** the results were all earlier events (AWS MCP Agents, a Global MCP Hackathon on HackerEarth, a 2026 MCP event by Solo.io). None has a 2027 date in what I opened. **Unverified.**
- **lablab.ai:** no January to March 2027 listing found ([lablab.ai hackathons](https://lablab.ai/ai-hackathons)).
- **NeurIPS, ACL and EMNLP workshops or demo tracks with 2027 dates:** not found. Not searched deeply. **Unverified.**

### 2.3 What counts as a third-party recognised outcome

| Outcome | Reachable before July 2027? | Note |
|---|---|---|
| Paper in the ICST 2027 workshop proceedings (ASTA) | Yes, deadline 4 Feb | Peer-reviewed by 2 or 3 reviewers per the page, no cash |
| Tool paper in the ACM Digital Library (FSE 2027 demos) | Yes, deadline 26 Jan | Needs a public tool, a screencast, and an author who registers and attends in Shenzhen |
| ACM SRC prize or Grand Finals | Not at ICSE (passed). CHI 2027 SRC (21 Jan) is a poor topic fit. ISSTA or FSE SRC dates unknown | Needs ACM student membership and conference registration |
| GSoC | Applications 15-30 Mar | Participation, not a ranking, and on another organization's project |
| Rank 1 on a leaderboard | No | See Part 1 |

## Opportunities, in order

1. **FSE 2027 Tool Demonstrations, 26 Jan 2027.** Peer-reviewed, an ACM Digital Library entry. Needs a 4-page paper, a screencast (the [recipes demo video script](../launch/video-script-recipes-60s.md) is a start) and travel to Shenzhen if accepted. Acceptance is not guaranteed; no acceptance rate was found.
2. **ICST 2027 ASTA workshop, 4 Feb 2027**, and **ICST Testing Tools and Data Showcase, 12 Feb 2027.** Closest topic match (test agents, test maintenance). A 2-page extended abstract can be a tool demo. Showcase call text still to be read.
3. **GSoC contributor applications, 15-30 Mar 2027**, as a recognised program on a CV, if the owner is eligible.

Realistic #1: none found.

## Before spending effort

- Read each call page again on the day. Dates in this file are as published on 2026-12-23, and several pages carry conflicting entries (for example the ICST competition pages).
- Check that the owner is currently enrolled, and that ACM student membership is possible, before relying on any SRC.
- Travel and registration are the owner's cost at ICSE and FSE. The ICSE SRC page says there is no waiver.
