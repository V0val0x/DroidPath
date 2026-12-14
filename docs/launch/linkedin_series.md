# LinkedIn series

Four short posts. One idea each. The link goes in the first comment, never in
the post body.

## Post 1: the screen read

An Android agent that looks at a PNG screenshot waits about 704 ms per look on
a Pixel 10a. DroidPath reads the accessibility tree in 37.68 ms. Both are
measured on the same device in the same run. The screenshot carries pixels
and no labels. The tree carries labels, bounds and roles. Faster reads do not
make an agent smarter. They make it wait less between decisions. Android only.
adb needed. No iOS.

**First comment:** https://github.com/V0val0x/DroidPath

## Post 2: one route, one call

A known route on DroidPath runs as one tool call. The A* router walks a saved
graph of screens in Rust on the host, so the model does not replan every tap.
In a replay and cost model, a task takes 1 LLM call and 39 tokens, against 4.2
calls and 7,673 tokens for a screenshot loop. Those figures are modeled, not
measured with a live LLM. The measured parts are the screen read and a 3/3
navigation suite on a Pixel 10a.

**First comment:** https://github.com/V0val0x/DroidPath

## Post 3: the safety gate

DroidPath stops on actions that can hurt. Payments, transfers, sends and deletes
return requires_confirmation from the navigate and explore tools, and taps,
long presses and sliders return it too when the target is hazardous, including
raw coordinates. All of them, plus swipes, typing and key presses, stop on
FLAG_SECURE screens until the phone is unlocked. This holds in both approval and
autopilot modes of the MCP client, because the gate is in the tool, not in the
prompt. Slide to pay stops too, and so does ENTER while a Send or Pay button is
on screen. Limit: buttons drawn without a label cannot be recognized. Android
only. MIT license.

**First comment:** https://github.com/V0val0x/DroidPath

## Post 4: what it is not

DroidPath is an Android control layer for AI agents. It is not an iOS tool and
not a test framework. The core is a Kotlin daemon on the phone, a Rust MCP
server on the host and a persistent spatial graph in shadow_graph.json. If you
need iOS, use mobile-mcp, Droidrun or Appium. If you need repeatable test suites,
Maestro or Appium fit better. The repo is MIT. The host needs adb. The Companion
APK is for running without a PC.

**First comment:** https://github.com/V0val0x/DroidPath
