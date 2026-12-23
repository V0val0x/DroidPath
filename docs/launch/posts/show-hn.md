# Show HN draft

Status: draft. Not posted. Post it from the owner's own account, and be present for the first hours of comments.

## Title (pick one, under 80 characters)

1. Show HN: DroidPath, an MCP server that lets AI agents use an Android phone
2. Show HN: Android control for agents via the accessibility tree, with a safety gate

## URL

https://github.com/V0val0x/DroidPath

## Opening comment (post it right after submitting)

Hi HN. I'm a student and DroidPath is my project. It is an MCP server (Rust core, Kotlin helper app on the phone, Python SDK, MIT license) that gives an agent the Android accessibility tree instead of screenshots. The agent gets labels like "Directions, button" and taps by name. It needs adb and no root; there are 15 tools.

Three things I tried to do properly:

1. **Reading the screen.** A screen read took 37.68 ms on a Pixel 10a against 704.4 ms for a PNG screenshot over adb in the same run ([log](https://github.com/V0val0x/DroidPath/blob/main/benchmarks/logs/agentic_live_2026-12-08.json), [method](https://github.com/V0val0x/DroidPath/blob/main/docs/benchmarks.md)). That is the time to get the data, not the time for a model to decide.
2. **Remembered routes.** Steps that led to a new screen are saved in a graph, and a known route runs as one tool call. The "1 call, 39 tokens versus 4.2 calls, 7,673 tokens" figure in the repo is modeled from a replay, not measured with a live model.
3. **A safety gate.** Payments, sends and deletes return `requires_confirmation` and the tool stops until a person approves. Password fields are masked on the phone and secure screens pause the agent.

Pilot on my own harness (not the AndroidWorld leaderboard): 18 of the 116 task templates, the simpler ones I could script, with the same model (claude-sonnet-5-5) in both arms. DroidPath solved 50 of 54 episodes, a screenshot agent (AndroidWorld M3A) solved 46 of 52. Estimated cost per episode: about $0.04 against about $0.34 (token-count estimates, not a bill). The difference in success is not statistically distinguishable; the difference in cost is large. Details and caveats: docs/benchmark-estimate.md.

<!-- CLAIM-SLOT: token comparison result goes here -->

**Limits, honestly:**
- Android only, no iOS.
- If an app draws its content without telling Android (games, maps, canvas), the tree does not have it. A full tree can be about 2,900 tokens, more than one screenshot; the saving comes from known routes and the compact format, not from every single screen.
- There is no valid AndroidWorld result yet. My first pilot scored 0 of 20 and I published it, then found faults in my own harness that made it invalid. A harder probe (8 templates, 7 valid, one episode each) passed 4; that is too small to be a rate.
- The safety gate matches words (English and Russian only) and can miss a send button with an unusual label. The open issues are listed in docs/audit-2026-12-23.md.

Feedback I would like: whether the tool surface is clear for an agent, which phones or Android skins break it, and where the safety gate fails. Happy to answer anything.
