# DroidPath: Checked, Model-Free Replay of Agent-Recorded Android UI Tasks

> Reading copy made from `main.tex` by `make_md.py`. Edit the `.tex` file, not this one. Draft, not submitted, LaTeX not compiled yet.

Author: TODO name, TODO affiliation, TODO e-mail

# Abstract

Language-model agents can operate Android apps, but they pay for a model call at every step, may take another path on every run, and can press a button that nobody approved. DroidPath is an open-source tool server that addresses the repeated part of this work. It gives an agent the screen as compact text taken from the accessibility tree, records the agent’s tool calls, and compiles a successful recording into a *recipe*. A recipe replays without a model, finds each recorded element again on the live screen, checks declared postconditions, and stops with the failing step when the screen has changed. Actions recognized as hazardous wait for a person, and protected screens pause the run. In a preliminary evaluation by the author, six recipes reached their goal in 120 of 120 replays on one emulator, and five separately recorded ones in 100 of 100 replays on one phone. A small tap test also exposed a hole in the confirmation gate, which we describe with its fix. The demonstration shows recording, replay, a deliberate failure, and a stop at a risky action. Screencast: **\[TODO: public link\]**.

# Introduction

An agent that drives a phone usually works in a loop: read the screen, ask a model for the next action, perform it, and read the screen again. This suits a task that nobody has scripted. It suits the hundredth repetition of the same task less well, for three reasons.

**Cost.** Every step sends a description of the screen to the model. In our pilot on 18 of the simpler AndroidWorld (Rawles et al. 2025) task templates, an agent using DroidPath needed a median of 6 steps and 39 s per episode, at an estimated \$0.04. That is little for one run, but it is paid again for each repetition.

**Repeatability.** The model decides anew each time. A run that passed yesterday says little about the path taken today, which is awkward for regression checks.

**Safety.** A tap on “Uninstall” looks to a tool server like any other tap. If the tool layer does not distinguish them, the only safeguard is the model’s own judgment.

Classic UI test frameworks such as Appium (Appium contributors 2026) and Maestro (mobile.dev 2026) make runs repeatable, but someone has to write and maintain the script. DroidPath connects the two worlds: a model solves the task once, and the recording becomes a script with checks. We target two groups. Practitioners get repeatable device tasks and smoke checks from an agent session. Researchers get an open platform with traces, replay, and raw benchmark data for studying when a recorded agent run can be reused.

This paper contributes a description of the tool, the design of its recipes and safety stops, and a preliminary evaluation that includes the cases in which the tool stopped or failed.

# The Tool

**Figure 1.** Architecture (placeholder for the final drawing). The recipe runner is an ordinary client of the tool server, so replays pass the same confirmation gate as an agent.

## Architecture

Figure 1 shows the parts. A daemon on the device follows accessibility events and keeps a current copy of the accessibility tree, which we call the *shadow DOM*. A server written in Rust exposes 15 tools over the Model Context Protocol (MCP), among them reading the screen, tapping, typing, waiting, and navigating. The server also stores observed transitions between screens as a graph and can walk a known route in one call. The phone needs USB or wireless debugging, but no root access.

## Compact Screen Text

Android’s raw hierarchy dump is long. DroidPath can return one line per element instead, with its center, class, label, resource id, and state:

    540,889 LinearLayout "Wi-Fi"
    965,889 Switch #switch_widget [off]

An acting tool can attach this text to its result, after waiting for the screen to settle, so that an agent needs no separate call to see what happened. A screenshot remains available on request for content that has no accessibility nodes.

## Recipes

A *recipe* is a list of tool calls, an anchor for each tap, parameters, and postconditions.

**Compile.** The compiler reads the trace of a successful run. It drops reads and failed steps and turns named values, such as a contact’s name, into parameters. A recorded coordinate is not kept as the target. The compiler looks up which element was at that point on the preceding screen and stores its class, label, resource id, and row as an *anchor*. If no such element is found, compilation fails unless the user explicitly accepts raw coordinates.

**Check.** Postconditions state what the final screen must show: a label is present or absent, some text appears, a given app is in front, or a switch is on or off. They can be written by hand or proposed from the last recorded screen, and a check that does not hold on that screen is rejected. A recipe without postconditions is marked unverified and does not run by default.

**Replay.** For each tap the runner searches the live screen for the anchor. Exactly one match must exist; it is tapped where it is now. A missing or duplicate match is retried for a short time and then ends the run with the step number. A switch that is already in the recorded end state is left alone. After the last step the postconditions are evaluated on the live screen, and only they decide on success. An optional fallback, such as a model-driven agent, can be called at most once; the same postconditions then judge its result.

**Failure.** The runner sends no further step after a failure and reports what was missing. It can press Back or Home once to leave the screen. It does not undo completed steps and does not repair the recipe.

## Safety Stops

The gate sits in the server, below both agents and recipes. If a tap matches a known hazardous wording, such as paying, sending, deleting, or uninstalling, the tool does not act and returns `requires_confirmation`. The client is expected to ask a person and only then repeat the call with an explicit approval flag. On screens that Android marks as secure, and on biometric prompts, input tools return `secure_screen_active` and screenshots are blocked.

Recipes tighten this rule. A trace that contains either stop, or a step that was sent with approval, cannot be compiled. Approval is never stored and never sent during replay. If a stop occurs in a replay, the run halts, presses nothing, and does not call the fallback.

# Demonstration Scenario

The demonstration uses the task “turn Wi-Fi off” on an emulator and has four parts. (1) *Record.* We show the trace of an agent that opened Settings and reached the switch in four state-changing calls, and compile it with one command. (2) *Replay.* The recipe runs without a model. The viewer sees each step, the final check on the switch, and an independent reading over adb. (3) *Fail safely.* Settings is switched to German. The same recipe stops at its first tap, reports that “Network & internet” is not on screen, and leaves Wi-Fi untouched. (4) *Stop for a person.* A hand-written macro reaches “Force stop” on an app’s page and halts with `requires_confirmation`. It is hand-written because the compiler refuses such a trace. Attendees can then choose another name and number for the contact recipe or a condition to change, and watch the outcome.

# Preliminary Evaluation

We ask how repeatable replays are, how large the screen text is, and what the gate stops. All scripts and raw results are in the repository.

## Replay

| Device    | Task                         | Passed | Median |    p95 |
|:----------|:-----------------------------|-------:|-------:|-------:|
| Emulator  | Wi-Fi off                    |  20/20 |  6.3 s |  7.9 s |
|           | Bluetooth off                |  20/20 |  7.4 s |  8.5 s |
|           | Brightness to minimum        |  20/20 |  6.8 s |  8.7 s |
|           | Enter a timer                |  20/20 |  5.4 s |  6.1 s |
|           | Start the stopwatch          |  20/20 |  3.5 s |  4.5 s |
|           | Create a contact             |  20/20 | 10.6 s | 12.2 s |
| Pixel 10a | Open Display settings        |  20/20 |  2.3 s |  2.4 s |
|           | Open Battery settings        |  20/20 |  2.3 s |  2.4 s |
|           | Calculator, 12 x 12 |  20/20 |  7.4 s |  7.5 s |
|           | Enter a timer                |  20/20 |  5.2 s |  5.9 s |
|           | Stopwatch cycle              |  20/20 |  3.3 s |  3.3 s |

Recipe replays, 20 runs per task, no model calls. Emulator and phone use different tasks and recordings and must not be added up.

**Setup.** Six recipes were compiled from successful episodes of the pilot mentioned above, in which the model `claude-sonnet-5-5` operated an Android 13 emulator through DroidPath. Before each run a script resets the state over adb and confirms that the goal is not already met. A run passes only if the recipe reports success and a second check outside DroidPath agrees, for example the system setting or the contacts database. On a Pixel 10a with Android 17 we recorded five other harmless tasks with a script, after the emulator’s timer recipe had stopped at its first step there, since the Clock app looks different. The phone ran an older build of the daemon than of the server. **\[TODO: owner: ACM requires a detailed statement here on any use of AI tools in designing the experiments, writing the benchmark code or analyzing the data. State it truthfully, or delete this note if none applies.\]**

**Results.** Table 1 lists the results. On the emulator, 120 of 120 runs passed (95% Wilson interval 97 to 100%), with a median of 6.5 s and a 95th percentile of 11.0 s. On the phone, 100 of 100 passed. In no run did the recipe and the independent check disagree. The times include the checks but not the start of server and daemon, which took a median of 0.5 s on the emulator. The interval treats runs as independent, which repeats of one task on one device are not, so it says little about a further task.

**Changed conditions.** We ran the Wi-Fi recipe five times under each of four changes. With a font scale of 1.3 it passed 5 of 5, tapping rows at their new positions. With Wi-Fi already off it passed 5 of 5 without touching the switch. With Settings in German it failed 5 of 5 as intended, at step 1. With a final check that cannot hold it reported failure in 5 of 5, although all steps had worked.

**Manual work.** The compiler had help. We picked the six episodes by hand from the successful ones, removed three calls of a slip and its repair from the contact trace, and wrote the checks for brightness and timer ourselves. On the phone, it took several attempts before all five recordings compiled. We have not measured how often an arbitrary trace yields a working recipe.

## Size of the Screen Text

| Output                         | Tokens | Interactive | Labels |
|:-------------------------------|-------:|------------:|-------:|
| agent-device, interactive only |    248 |         97% |    93% |
| Android-MCP                    |    269 |         74% |    93% |
| DroidPath, compact text        |    295 |        100% |   100% |
| agent-device, full             |    431 |        100% |    96% |
| mobile-mcp                     |   1304 |        100% |    97% |
| DroidPath, JSON tree           |   2051 |        100% |   100% |
| raw `uiautomator` dump         |   5422 |        100% |   100% |

Average size of one screen description over 14 screens (o200k tokens), and the share of interactive elements and labels of the raw dump that it keeps.

We read the same 14 emulator screens, mostly Settings and stock apps, with several open-source tools and counted tokens with a public tokenizer (Table 2; the repository lists two more tools). DroidPath is not the smallest: its compact text is 19% larger than the interactive-only snapshot of agent-device (Callstack 2026a). In exchange it kept all 190 interactive elements and all but one of 207 labels. Its JSON tree is among the largest outputs. The size of one screen is also not the cost of a task, which depends on the number of steps.

## The Confirmation Gate

In a single run, we sent the same taps by coordinates through DroidPath, agent-device, Android-MCP (CursorTouch 2026), and mobile-mcp (Mobile Next 2026) with default settings. Five were risky. DroidPath held back three (“Uninstall”, “Clear storage”, and “ERASE ALL DATA”); the other tools sent all five. DroidPath also sent two: “Force stop”, and the “OK” in “Do you want to uninstall this app?”, which removed the app. Four harmless taps passed in every tool.

The miss had a simple cause. The gate judged only the label under the tap, and “OK” is harmless in most dialogs. The gate now also reads the window around an agreeing button and knows “Force stop”. Unit tests on the saved screens cover both cases, and one recorded emulator run shows “Force stop” being held. The full comparison has not been repeated. **\[TODO: to be re-measured: insert the results of docs/gate-test.md, with both missed risky taps and wrongly stopped harmless taps, once that file exists\]**

A gate also costs successes. In a probe of seven harder tasks, one that asked for a deletion failed because nobody was there to confirm it.

# Limitations and Threats to Validity

**Author bias.** We wrote the tool, the tasks, and the tests. Raw data and scripts are public so that others can repeat them; no independent group has done so to our knowledge.

**Generality.** The study covers one emulator image and one phone, English, stock apps, and short tasks. The phone recordings are scripted, not found by an agent. We did not test third-party apps, app updates, or long recipes.

**Replay.** Anchors depend on labels, so a translation or a renamed button ends a recipe. A recorded tap does not scroll to find its element. A weak postcondition can accept a wrong result, and derived checks need a human look.

**Gate.** It matches words in English and Russian only. It cannot recognize a button without a label, it can stop harmless rows that contain a word such as “charge”, and it may miss a protected window while the keyboard is open. It reduces risk and is no substitute for supervision.

**Accessibility.** Games and other drawn content often expose no nodes, and there DroidPath needs a screenshot and a model.

# Related Work

**Device layers for agents.** mobile-mcp (Mobile Next 2026) and Android-MCP (CursorTouch 2026) expose devices to MCP clients. agent-device (Callstack 2026a) is the closest tool to ours. It also saves an exploration as a script, replays it with selectors, and reports a divergence with the failing step (Callstack 2026b). DroidPath differs in compiling a recorded trace afterwards, in requiring postconditions before a recipe counts as verified, and in refusing to compile or replay past a confirmation stop. We compared screen text and taps with agent-device, but not replay.

**Test frameworks.** Appium (Appium contributors 2026) offers WebDriver-based automation on many platforms, and Maestro (mobile.dev 2026) runs readable YAML flows and also ships an MCP server. Both support iOS, which DroidPath does not. For a maintained test suite they are the more natural choice.

**GUI agents.** UI-TARS (Qin et al. 2025) acts from screenshots alone, and AndroidWorld (Rawles et al. 2025) provides 116 tasks with programmatic success checks. We used a subset of the latter to obtain traces and make no claim about the full suite.

**Reuse of agent runs.** SkillDroid (Chen et al. 2026) compiles successful mobile trajectories into parameterized skills that replay without model calls. EchoPath (Zhao et al. 2026) re-aims stored coordinates by image and falls back to repair or planning. DeltaReplay (Bai et al. 2026) decides at each step whether to follow, adapt, or leave a stored trajectory. Agentic Plan Caching (Zhang et al. 2026) reuses plan templates beyond GUIs. The idea of replaying agent runs is thus not new. These systems mostly aim at new or varied tasks, whereas a recipe repeats one known task, does not match instructions or repair itself, and prefers an early stop. Results are not comparable, since tasks, models, and devices differ.

# Availability and Maturity

DroidPath is available under the MIT license at <https://github.com/V0val0x/DroidPath>, with prebuilt packages on PyPI and npm. Version 2.6.0 was released in December 2026. Recipes are a prototype added after that release. **\[TODO: tag a release that contains recipes and archive it, for example on Zenodo, then give version and DOI here\]** The repository contains the emulator and phone recipes, the six source traces of the emulator recipes, the benchmark scripts, and per-run results. The user base is small and we know of no production use. **\[TODO: owner: confirm, and give current figures with a date\]** The screencast is at **\[TODO: public link\]**.

# Conclusion

DroidPath lets a model solve an Android task once and then repeats it without the model, with checks at the end and a stop when the screen or the risk is not as expected. On two devices and short tasks the replays were repeatable, and the deliberate changes led to a pass or a clear stop. The next steps are a repeated and wider gate test, recipes for third-party apps across updates, and a measurement of how many agent traces compile without manual work.

# References

Appium contributors. 2026. *Appium*. GitHub repository. <https://github.com/appium/appium>.

Bai, Yudong, Yihong Chen, Quanming Yao, and Yaqing Wang. 2026. *DeltaReplay: Task-Relative Memory Reuse for Mobile GUI Agents*. <https://arxiv.org/abs/2610.11707>.

Callstack. 2026a. *Agent-Device*. GitHub repository. <https://github.com/callstack/agent-device>.

Callstack. 2026b. *Agent-Device Documentation: Replay and E2E Testing*. <https://agent-device.dev/docs/replay-e2e>.

Chen, Qijia, Andrea Bellucci, Zhida Sun, and Giulio Jacucci. 2026. *SkillDroid: Compile Once, Reuse Forever*. <https://arxiv.org/abs/2604.14872>.

CursorTouch. 2026. *Android-MCP*. GitHub repository. <https://github.com/CursorTouch/Android-MCP>.

Mobile Next. 2026. *Mobile MCP*. GitHub repository. <https://github.com/mobile-next/mobile-mcp>.

mobile.dev. 2026. *Maestro*. GitHub repository. <https://github.com/mobile-dev-inc/Maestro>.

Qin, Yujia, Yining Ye, Junjie Fang, et al. 2025. *UI-TARS: Pioneering Automated GUI Interaction with Native Agents*. <https://arxiv.org/abs/2501.12326>.

Rawles, Christopher, Sarah Clinckemaillie, Yifan Chang, et al. 2025. *AndroidWorld: A Dynamic Benchmarking Environment for Autonomous Agents*. <https://arxiv.org/abs/2405.14573>.

Zhang, Qizheng, Michael Wornow, Gerry Wan, and Kunle Olukotun. 2026. *Agentic Plan Caching: Test-Time Memory for Fast and Cost-Efficient LLM Agents*. <https://arxiv.org/abs/2506.14852>.

Zhao, Yao, Aditya Shanmugham, Swastik Roy, and Yanxun Xu. 2026. *EchoPath: Execution-Level Replayable Memory for GUI Agents*. <https://arxiv.org/abs/2609.16635>.

# Appendix (not counted, not published)

# Walkthrough of the Demonstration

The demonstration runs on an Android 13 emulator in English. It needs no account, no model key, and no personal data. Commands leave out paths and port options. **\[TODO: owner: run every command once from a clean checkout of the tagged release and paste the real output\]**

## Step 1: From trace to recipe

We open the saved trace of the agent run. It lists each tool call and the screen text that followed. Then we compile it:

    python -m droidpath compile-recipe \
      trace.jsonl -o wifi_off.json \
      --name wifi_off --goal "Turn Wi-Fi off"

We show the resulting file: four steps, three anchors (“Network & internet”, “Internet”, and the switch in the row “Wi-Fi”), and the postconditions “Wi-Fi is off” and “Settings is in front”.

## Step 2: Replay without a model

    python -m droidpath run-recipe \
      wifi_off.json --serial emulator-5554

The viewer sees the taps on the device and the log beside it. The run ends with both checks passed. We then read the Wi-Fi state over adb, outside the tool.

## Step 3: A changed screen

We switch Settings to German and run the same recipe with `--on-failure home`. The first tap finds no “Network & internet”. The runner looks again for a short time, stops, names the step, suggests recording again, and presses Home. The state read over adb is unchanged.

## Step 4: A risky action

We run a hand-written macro that opens an app’s page and asks for “Force stop”. The server answers `requires_confirmation`, the run halts, and the app keeps running. We explain why the compiler would refuse a trace of this kind.

## Step 5: Questions and variations

With parameters, the contact recipe accepts another name and number. Attendees may also ask for a larger font, for Wi-Fi to be off already, or for a postcondition that cannot hold.
