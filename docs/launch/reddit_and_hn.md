# Reddit and Hacker News

Separate texts. Technical, first person. Each one lists known limitations and
the feedback that would help.

## Show HN

**Title:** Show HN: DroidPath, Android control for agents through the accessibility tree

**Body:**

I built DroidPath, an Android control layer for AI agents. It has three parts:
a Kotlin daemon on the phone that streams accessibility diffs over loopback, a
Rust MCP server on the host that keeps a persistent graph of screens, and a
small Python SDK.

The A* router runs a known route as one tool call instead of one model turn per
tap. Measured on a Pixel 10a, android_get_ui_tree takes 37.68 ms as a full RPC
round trip. A raw PNG from adb screencap takes 704.4 ms in the same run. The
1 LLM call and 39 tokens versus 4.2 calls and 7,673 tokens comparison is
modeled from a replay and a cost model, not measured with a live LLM.

Known limitations: Android only, adb required, no iOS. The first AndroidWorld
pilot scored 0/20 and is not a valid result, the harness is still being
diagnosed. Fuzzy explore_and_click returns needs_selection on some unlabeled
controls. There is no live-LLM benchmark yet, only the modeled comparison and
the on-device latency and navigation runs.

Feedback I want: whether the tool surface is understandable to an agent, how to
make the AndroidWorld harness trustworthy, and which device or OEM quirks to
test. Code and logs: https://github.com/V0val0x/DroidPath

## r/LocalLLaMA

**Title:** DroidPath: fewer calls and a smaller context for Android agents, modeled

**Body:**

I built DroidPath for Android agents, and the part that matters here is call
count and context size for local models.

A warm A* route is one tool call. In the modeled comparison it uses 39 tokens
per task, against 7,673 tokens and 4.2 calls for a screenshot loop. Those
numbers are modeled from a replay and a cost model, not measured with a live
LLM. The measured number is the screen read: 37.68 ms full RPC on a Pixel 10a,
against 704.4 ms for a raw PNG over adb. Fewer turns and shorter prompts should
matter more on a small local model, but I have not tested that yet.

Known limitations: Android only, adb required, no iOS. The first AndroidWorld
pilot scored 0/20 and is not a valid result, the harness is still being
diagnosed. Fuzzy matching on unlabeled controls is weak. I have not run a local
model end to end.

Feedback I want: which local models and tool-calling formats to test, what
context budget matters for you, and whether the compact tree format needs a
smaller variant. https://github.com/V0val0x/DroidPath

## r/ClaudeAI

**Title:** DroidPath: an MCP server for controlling an Android phone from Claude

**Body:**

I built DroidPath, an MCP server for controlling an Android phone from an
agent. I use it from Claude with the stdio transport. Setup is the usual MCP
client config plus adb on the host.

The tool surface is 15 tools. The main ones are android_navigate_to_node,
android_explore_and_click and android_get_ui_tree. A known route runs as one
call because the A* router executes it on the host. Payments, transfers, sends
and deletes return requires_confirmation from the navigate and explore tools,
and taps, long presses and sliders return it too for hazardous targets,
including raw coordinates. All of them, plus swipes, typing and key presses,
stop on FLAG_SECURE screens until the phone is unlocked. Slide to pay
stops too, and so does ENTER while a Send or Pay button is on screen. Limit:
buttons drawn without a label cannot be recognized.

Known limitations: Android only, adb required, no iOS. Fuzzy matching can
return needs_selection on unlabeled controls. The token and call comparison
against a screenshot loop is modeled, not measured with a live LLM. The first
AndroidWorld pilot was 0/20 and is not a valid result.

Feedback I want: are the tool names and descriptions clear to Claude, what MCP
client setup trips people up, and which Android tasks would be a fair test.
https://github.com/V0val0x/DroidPath

## r/androiddev

**Title:** DroidPath: accessibility-tree control for Android agents, with a Companion APK

**Body:**

I built DroidPath, an Android control layer for AI agents. The on-device piece
is a Kotlin daemon built on UiAutomation that streams accessibility diffs over
loopback. The host is a Rust MCP server that keeps a spatial graph of screens in
shadow_graph.json. There is also a Companion APK with a standalone
AccessibilityService and an on-device A* router through JNI.

Measured on a Pixel 10a: android_get_ui_tree is 37.68 ms as a full RPC round
trip, against 704.4 ms for adb screencap of a raw PNG. The graph format is 100%
compatible with the AndOnMac project, with the same hashing and JSON layout.

Known limitations: Android only, adb required on the host unless you use the
Companion, no iOS. Fuzzy explore_and_click fails on some unlabeled controls.
OEM accessibility settings vary and I have only tested a Pixel 10a and an
emulator. The AndroidWorld pilot scored 0/20 and is not a valid result.

Feedback I want: device and OEM reports, accessibility edge cases (FLAG_SECURE,
overlays, IME), and whether the daemon packaging is easy to consume.
https://github.com/V0val0x/DroidPath
