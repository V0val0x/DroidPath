# Decision paper: is a real full run worth the money?

Prepared 2026-12-23 for Kirill. All prices are estimates from our own probes (the harness's token-count estimate with the prices in `benchmarks/common/tool_loop.py`, not a bill). Nothing below is a result of a full run.

## What we measured so far (DroidPath arm, claude-sonnet-5-5, safety gate on, no vision)

| Sample | Episodes | Success | Est. cost per episode |
|---|---:|---:|---:|
| 18 easy templates x 3 | 54 | 50 (92.6%) | $0.04 |
| 8 harder templates x 1 (7 valid) | 7 | 4 | $0.09 |
| Screenshot control (M3A) on the easy templates | 52 | 46 (88.5%) | $0.34 |

Details and caveats: [benchmark-estimate.md](benchmark-estimate.md). Since the pilot, the code changed: the brightness fix, the step budget shown to the model, verify-before-complete, a secure-screen debounce, password scrubbing and a stricter gate (see [audit-2026-12-23.md](audit-2026-12-23.md)). None of these changes has been run with a model yet.

## What a real run costs

Assumption for the whole suite: about one fifth of templates are as easy as our 18 ($0.04 per episode) and the rest like the harder probe ($0.09, possibly more for the longest tasks). Weighted: about $0.08 per episode. With a 50% margin for long episodes and retries: about $0.12.

| Run | Episodes | Base estimate | With margin (use as the cap) |
|---|---:|---:|---:|
| DroidPath, Sonnet, 116 templates x 1 | 116 | about $9 | $15 |
| DroidPath, Sonnet, 116 x 3 (the protocol in the harness README) | 348 | about $28 | $45 |
| Same on Opus (prices 2x of Sonnet in the code) | 116 / 348 | about $19 / $56 | $30 / $90 |
| Screenshot control, Sonnet, 116 x 1 | 116 | about $40 | $60 |
| Screenshot control, Sonnet, 116 x 3 | 348 | about $120 | $180 |

The screenshot figures are extrapolated from $0.34 per easy episode; harder tasks will cost more, so treat them as a floor. The harness checks the cap between episodes, so a cap is overshot by up to one episode (seen: $0.29 and $0.16 over).

## Is it worth doing?

My recommendation: **yes for DroidPath only, one pass over all templates, after one more free round; no for the screenshot control and no for 348 episodes yet.**

- Why do it: the pilot says tools, loop and grading work with a real model, and it said nothing about the 98 templates we never ran. A single 116-episode pass (about $9 to $15) is the cheapest way to learn the real failure modes. The easy-template number (92.6%) is not a score for the suite and should not be quoted as one.
- Why not the control: it is about 4 times the price per episode and the one comparison we have shows no success difference on easy templates. A like-for-like control is better run on a subset of templates where DroidPath fails or is close.
- Why not 348 episodes yet: three parameter sets per template only tighten the interval; first find out what breaks.
- Use two separately reported arms for DroidPath: gate on, and `--auto_confirm` (the second is benchmark-specific and must be labelled; it does not change the default). The gate-on arm loses deletion tasks by design.
- About 13 templates need pixels (see [the audit of tool coverage](../benchmarks/androidworld/AUDIT_FREE.md)); run them in the total but list them separately, or run one vision arm for them only.

## Expected range for the full suite, without inflating

Judgment from 54 easy and 7 harder episodes, not a measurement. Gate on, tree-only: about **55 to 70%**; pessimistic 40%; optimistic 80% only if most of the harder categories behave like the four that passed. With `--auto_confirm`, add a few points for deletion tasks. The recent fixes may help (step limit, false completion, brightness) but are unmeasured. The probe had 7 episodes, so any range is wide.

## Can we get into a leaderboard? (checked 2026-12-23)

- **AndroidWorld.** The public leaderboard is a community Google Sheet that says results are community-submitted and not independently verified ([sheet](https://docs.google.com/spreadsheets/d/1cchzP9dlTZ3WXQTfYNhh3avxoLipqHN75v1Tb86uhHo/edit)); its header lets contributors submit by comment or email to the maintainer. A secondary source ([testmuai blog](https://www.testmuai.com/blog/androidworld/)) says it was archived in November 2026 with several entries at 100%, and our own README says the same. I could not confirm that from the sheet itself (it is rendered by script), and I found no statement that it still accepts entries. So: assume closed; asking the maintainer is possible but unverified. Even if it accepted entries, 55 to 70% would sit in the middle or lower part of the table (published numbers: [benchmark-estimate.md](benchmark-estimate.md)). Another listing, [llm-stats.com/benchmarks/androidworld](https://llm-stats.com/benchmarks/androidworld), shows a ranking last updated June 2026; I did not find how to submit there.
- **MobileWorld** ([project page](https://tongyi-mai.github.io/MobileWorld/), [paper](https://arxiv.org/abs/2512.19432)). Accepts results by email. Procedure from the page: run `uv run mw eval --agent <your_agent_module> --tasks all`, bundle with `python site/bundle_trajs.py traj_logs/<run-name>/ --with-screenshots`, then email the `.json.gz` and `.mp4` files with the system name and any report links to the address on the page. 201 tasks (117 GUI-only, 44 user-interaction, 40 MCP), max 50 steps; the page shows no review process or date, and its table is rendered by script, so I could not read current scores. The benchmark needs a Docker environment with emulators; our own earlier notes say Linux with KVM, which I did not re-verify. It is harder than AndroidWorld, with lower scores for all agents per its paper, so a modest number there is more comparable. An adapter for it exists only as stubs in `benchmarks/mobileworld`. Cost is unknown: 201 tasks at up to 50 steps, my guess is about $30 to $60 for DroidPath on Sonnet, unmeasured.
- **Own publication.** Always possible: publish the numbers with the exact setup (model, seed, templates, commit, gate setting, cost) and the raw traces. This is what the repository can do honestly without any table.

## What I would do next

1. Free: merge the diagnosed fixes, re-run the scripted oracle on the emulator (about 25 minutes), and one fake-model dry run.
2. One DroidPath pass over all 116 templates, cap $20, gate on; read the failures; then decide on `--auto_confirm` and MobileWorld.
3. Only after that, update the README and the profile page, with the numbers labelled for what they are.

Decision needed from Kirill: approve step 2 with a cap (suggested $20), or stop here.
