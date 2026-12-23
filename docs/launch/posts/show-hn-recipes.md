# Show HN draft: verified recipes

Status: draft. Not posted. Post from the owner's own account. Show HN rules not checked (unchecked).

## Title (under 80 characters)

1. Show HN: Record an Android flow once with an agent, replay it with no model
2. Show HN: DroidPath recipes, replayable Android flows with postconditions

## URL

https://github.com/V0val0x/DroidPath

## Opening comment

Hi HN. I'm a student; DroidPath is an open source (MIT) MCP server that lets an agent use an Android phone through the accessibility tree. This post is about one prototype feature: verified recipes.

The idea: let a model solve a flow once. DroidPath already writes every tool call to a JSONL trace. A recipe is that trace compiled into the state-changing steps only (reads, errors and drift steps are dropped), plus postconditions: a label that must be present or absent on the final screen, or text that must appear. A repeat run replays the steps through the same tools with no model, reads the screen, and checks the postconditions. If a step errors or a check fails, an optional fallback (for example a model agent) is called once with the goal and the current screen, and everything is in an audit list.

```python
recipe = recipe_from_trace("trace.jsonl", "battery", "Open Battery",
                           postconditions=[label_present("Battery")])
result = run_recipe(client, recipe, {}, fallback=my_agent)
print(result.success, result.used_fallback, result.audit)
```

Safety rules in the code: a trace with a `requires_confirmation` or secure-screen stop, or any `confirmed` argument, is refused at compile time; replay stops at once on those statuses and never calls the fallback; `confirmed` is never stored or sent; a recipe without a postcondition is "unverified" and refuses to run unless you pass `allow_unverified=True`.

<!-- CLAIM-SLOT: recipes benchmark numbers go here -->

**Limits, honestly:**
- Prototype. Tested with fake clients and hand-written traces; not validated on a real device (docs/strategy.md, section 3). Emulator-first.
- It lowers the cost of repeats. It does not raise first-run success.
- It fits repeated flows on a stable app version, not novel goals. Tasks that need reading an answer from the screen are not replayable.
- Locale and layout drift: labels differ per language, device and app version, so steps and checks can go stale. A check only catches drift it describes; weak postconditions give weak protection, and that is unmeasured.
- Flaky UIs (animations, loading spinners, ads, popups) can fail a replay that is actually fine, or pass one that is not.
- The safety gate matches English and Russian wording only (recipes/README.md). Android only.
- Python SDK only for now; there is no recipe command in the CLI.

**Compared with Appium and Maestro** (facts from docs/comparison.md, taken from their READMEs on 2026-12-09, not tested by us): Maestro (flows) and Appium (WebDriver) are built for repeatable tests; DroidPath is built for an agent driving a live device. Maestro supports Android, iOS and web, though its README says physical iOS devices are not yet supported; Appium lists many platforms through drivers. DroidPath is Android only. If you already have an Appium or Maestro suite, keep it. The idea here is narrower: an agent-made flow that becomes a checked replay. Mixing is fine: DroidPath for agent-driven work, Appium or Maestro for the regression suite.

Feedback I would like: what postconditions you would trust to detect drift, and which UI flakiness breaks replays first.
