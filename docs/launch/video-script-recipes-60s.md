# 60-second video: verified recipes (record once, replay many times)

Status: draft for the owner to record. Nothing is recorded. Runtime: 55 seconds, one calm speaker, English.

Audience: mobile testers, QA engineers and Android developers.

What is real today (checked in `packages/droidpath-sdk-python/src/droidpath/recipes.py`): `recipe_from_trace` compiles a JSONL trace into a recipe (reads, errors and drift steps dropped); `run_recipe` replays it through the client with no model, checks postconditions on the final screen, calls an optional `fallback(goal, screen)` at most once, and returns an audit list. It is a **prototype**, tested only with fake clients and hand-written traces, not validated on a real device. Do not film anything that has not run three times in a row on your own test phone or emulator.

## Shot list

| Time (s) | Picture | On-screen text | Narration | Source |
|---|---|---|---|---|
| 0-5 | Terminal and emulator side by side | Do it once. Replay it many times. | "You test the same flow again and again. What if the model only had to do it once?" | docs/strategy.md section 3 |
| 5-15 | Agent chat solves a short flow once (for example open Settings, go to Battery). Tool calls scroll by. Trace file name shown (`droidpath-mcp --trace <dir>`). | Run 1: the agent does it, DroidPath writes a trace | "The first run uses a model. DroidPath writes every tool call to a trace." | SDK README, "Verified recipes" |
| 15-22 | Python snippet: `recipe_from_trace(..., postconditions=[label_present("Battery")])`, then `recipe.save(...)` | Trace becomes a recipe with a postcondition | "You turn that trace into a recipe and say what must be on screen at the end." | SDK README |
| 22-31 | Terminal: `run_recipe(client, recipe, ...)` runs three times. Output: `success True`, `used_fallback False`. Emulator taps through by itself. | Run 2, 3, 4: no model calls<!-- CLAIM-SLOT: recipes benchmark numbers go here --> | "Every repeat replays the steps with no model, then reads the screen and checks the result." | recipes.py docstring |
| 31-42 | Same recipe, but the label is changed on purpose (rename the target in a test build, or pass a wrong expected label). Output: `success False`, failed check `label_present: Battery`, audit list. | Deliberate failure: caught by the postcondition | "Now I break it on purpose. The step may still tap something, but the check fails, and you get a report instead of a false pass." | recipes.py `run_recipe`, `RecipeResult.audit` |
| 42-50 | A recipe whose last step is Pay or Send. Result: `requires_confirmation`, replay stops, fallback not called. | `requires_confirmation`: replay stopped, waiting for you | "A payment or send stops the replay and waits for a person. A recipe never stores approval." | recipes.py docstring (safety rules); docs/guide.md |
| 50-55 | End card | github.com/V0val0x/DroidPath. MIT. Android only. Prototype. | "Open source, Android only, and the recipe feature is a prototype." | README.md |

Notes for filming:
- Shot 31-42: the failing check must really fail on camera; do not edit the output. If the replay instead hits an error on a step, say so and show that output.
- Shot 42-50: use `recipes/checkout_hitl.json`-style flow on a throwaway app. The stop depends on label recognition (English and Russian only, `recipes/README.md`). Check the real status text before filming; never pass `confirmed`.
- Compilation refuses traces that contain a confirmation or secure-screen stop, so the gated recipe is a hand-written macro for this shot, not a compiled trace. Say that in the description.

## Do not put in the video

- Any success rate, time or cost for repeat runs until `docs/recipes-benchmark.md` exists. Replace the slot comment above with the figure and its source then.
- Any claim of being better than, or replacing, another tool. Any AndroidWorld percentage.
- Ranking words such as "best" or "top".
