# Reddit draft: r/LocalLLaMA

Status: draft. Not posted. Do not claim anything about local models: the repository has no run with a local model. The post asks for help instead.

## Title

DroidPath: Android control through the accessibility tree, built for small contexts (not yet tested with local models, help wanted)

## Body

I'm a student working on DroidPath, an open source MCP server that lets an agent use an Android phone. The relevant part for this sub: it hands the model a text tree instead of a screenshot, so it works with models that cannot see images, and the compact tree format was about 8 times smaller than JSON on 14 measured app screens (CHANGELOG).

What I measured, with a hosted model only:
Pilot on my own harness (not the AndroidWorld leaderboard): 18 of the 116 task templates, the simpler ones I could script, with the same model (claude-sonnet-5-5) in both arms. DroidPath solved 50 of 54 episodes, a screenshot agent (AndroidWorld M3A) solved 46 of 52. Estimated cost per episode: about $0.04 against about $0.34 (token-count estimates, not a bill). The difference in success is not statistically distinguishable; the difference in cost is large. Details and caveats: docs/benchmark-estimate.md.

What I did not do: I have not run a local model end to end. Tool calling quality on small models is the real open question, and a full tree can be about 2,900 tokens, so context size matters. Known routes run as a single tool call, which should help small models, but the "1 call, 39 tokens versus 4.2 calls, 7,673 tokens" figure is modeled from a replay, not measured.

<!-- CLAIM-SLOT: token comparison result goes here -->

Help I would like: which local models handle MCP tool calls well enough to try, what context budget you have, and whether a smaller tree variant would be useful. The benchmark harness (benchmarks/androidworld) can take other models if someone wants to run it.

Safety: payments, sends and deletes return `requires_confirmation` and stop; password fields are masked on the phone. Android only, needs adb, MIT license.

https://github.com/V0val0x/DroidPath
