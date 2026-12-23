# Reddit drafts: QA / test automation and Android dev

Status: drafts. Not posted. Subreddit rules **unchecked**: reddit.com could not be fetched from here. Before posting, read each rules page and the current self-promotion rule; ask moderators if unsure. Disclose that you are the author.

## A. r/softwaretesting (alternative: r/QualityAssurance) — rules: unchecked

### Title
I built a prototype that turns one agent-run Android flow into a replayable check (feedback wanted from testers)

### Body
I'm a student and the author of DroidPath, an open source (MIT) MCP server that lets an AI agent use an Android phone through the accessibility tree. I added a prototype I'd like testers to criticise: verified recipes.

How it works: an agent does a flow once. DroidPath's trace of tool calls is compiled into a recipe (taps, typing, launches, waits; reads and failed steps dropped) with postconditions: a label must be present or absent on the final screen, or some text must appear. Repeats replay the steps with no model, then check the postconditions. If a step errors or a check fails, the result says so and lists the steps in an audit list; an optional fallback (for example a model agent) is called once.

What I'd like to know: which postconditions you would trust, and how you would catch drift (language, layout, app version) that a label check misses.

<!-- CLAIM-SLOT: recipes benchmark numbers go here -->

**Limits:** prototype; tested with fake clients and hand-written traces, not on a real device; emulator-first. Flaky UIs (animations, popups, loading states) can break replays. Locale and layout drift make labels go stale. It does not raise first-run success and does not suit novel goals. Android only; Python SDK only; the gate that stops payments and sends knows English and Russian wording only.

**Versus Appium and Maestro** (from docs/comparison.md, their READMEs as of 2026-12-09; we did not test them): Maestro and Appium are built for repeatable tests; DroidPath is built for an agent driving a live device, so this is not a replacement for a regression suite. Maestro covers Android, iOS and web (no physical iOS yet per its README); Appium lists many platforms through drivers. Keep your existing suite; this idea only covers flows an agent first discovers.

Repo: https://github.com/V0val0x/DroidPath

## B. r/androiddev — rules: unchecked (existing draft reddit-androiddev.md says it limits project posts; confirm the current rule and flair)

### Title
Replaying an agent-recorded flow on an Android emulator with no model, plus a postcondition check (prototype, looking for feedback)

### Body
I'm a student and the author of DroidPath, an open source (MIT) tool that gives an agent the accessibility tree of an Android device (Kotlin helper app plus adb, no root). A prototype for developers: you can run your debug build through a flow once with an agent (the repo has a `android_dev_debug_loop.json` macro as an example), save the trace as a recipe, and re-run it after each build with no model. The recipe ends with a postcondition, such as a label that must be on screen, so a changed screen shows up as a failed check instead of a silent pass.

It depends on accessibility labels, so unlabeled custom views or canvas content are invisible to it, and secure (`FLAG_SECURE`) screens pause the run.

<!-- CLAIM-SLOT: recipes benchmark numbers go here -->

**Limits:** prototype, not validated on a real device; emulator-first; flaky UIs and slow animations can fail replays; locale and layout changes break labels; Python SDK only; Android only. It is not a substitute for Espresso or UI tests you already have. I have no measured comparison with them.

Feedback wanted: which of your screens have no useful labels, and which postconditions would be worth having in a CI step. Repo: https://github.com/V0val0x/DroidPath
