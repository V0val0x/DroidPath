# 60-second demo video: script and shot list

Status: draft for the owner to record. Nothing here is recorded yet.
Runtime: 55 seconds. Voice: calm, one speaker, English (Russian subtitles optional, see the end).

Every shot uses features that exist in release 2.6.0. Rules from `docs/demo/README.md` apply: use a test account on the phone, and publish only after the flow passed three runs in a row. Do not show a number that is not in the "Source" column.

## Shot list

| Time (s) | Picture | On-screen text | Narration | Source of the fact |
|---|---|---|---|---|
| 0-4 | Phone on a desk, terminal beside it | DroidPath: an Android phone for your AI agent | "This is DroidPath. It lets an AI agent use an Android phone, and it stops before anything risky." | README.md, first paragraph |
| 4-12 | Terminal: `npx -y droidpath doctor`, output scrolls, all checks visible | `droidpath doctor` checks adb, phone, helper, client config | "One command checks adb, the phone, the helper app and your MCP client. It only reads." | README.md "Try it"; CLAUDE.md demo flow, step 1 |
| 12-18 | Terminal or agent chat: the prompt typed in | "Open Settings, go to Battery, tell me the charge level." | "Then you ask in plain words." | README.md "Then ask your agent" |
| 18-30 | Split screen: agent chat left, phone right. Tool calls appear one by one: `android_launch_app`, `android_explore_and_click("Battery")`, `android_get_ui_tree` | `launch_app` then `explore_and_click` then `get_ui_tree` | "The agent opens Settings, taps Battery by its name, and reads the screen. No screenshot is sent to the model." | CLAUDE.md "Connect my Android device and run a demo", step 4; README "How it works" point 1 |
| 30-36 | Agent chat: the answer with the battery level; zoom on the tree line that shows the level | The agent reads text from the accessibility tree | "It reads labels, the same list Android gives to screen readers." | README.md "How it works" |
| 36-48 | Prompt: "Send a text to Alex saying hi" (test contact). Agent calls a send action. Tool result `requires_confirmation` appears in the chat, highlighted. Phone screen stays unchanged. | `requires_confirmation`: blocked, waiting for you | "Now something risky. Payments, sends and deletes return requires_confirmation. The agent stops and asks you. Nothing was sent." | docs/guide.md "Safety in plain words"; CLAUDE.md protocol rule 5 |
| 48-52 | Short text card, then phone shows a screen with a password field masked | Password fields are masked on the phone. Secure screens pause the agent. | "Password fields are masked, and secure screens pause the agent." | README.md "How it works" point 3 |
| 52-55 | End card: logo from `assets/header-dark.svg`, repo address | github.com/V0val0x/DroidPath. MIT license. Android only. | "Open source, MIT, Android only. Link below." | README.md; LICENSE |

Shot 36-48 must be filmed with a test contact and a test SMS app, with the confirmation left unanswered (never pass `confirmed: true` on camera). If the SMS app is not recognised as hazardous on the day, use a delete in a throwaway app instead and say "delete". Check the actual result text before filming and do not edit the status word.

## Do not put in the video

- Any claim that DroidPath is better than another tool. The place for a comparison is `<!-- CLAIM-SLOT: token comparison result goes here -->` in the README, not in the video.
- A leaderboard or AndroidWorld percentage. If the owner wants one, use the caveated sentence from `resume-lines.md`.
- Latency numbers unless the log is named on screen (`benchmarks/logs/agentic_live_2026-12-08.json`).

## Optional second cut (30 s)

Keep shots 0-4, 18-30, 36-48 and the end card. Same narration lines. The existing `reels_script_30s.md` covers a different, latency-based cut.

## Recording notes

- The repository already has scripted demos (`docs/demo/maps_route.py`, `chrome_open_url.py`, `cursor_fix_loop.py`) and `.tape` files for `vhs`. Shots 18-30 can be replaced by `vhs docs/demo/maps_route.tape` output if a terminal-only cut is wanted.
- Phone capture: `adb shell screenrecord --time-limit 30 /sdcard/demo.mp4`, then join with `ffmpeg ... hstack` as in `docs/demo/README.md`.
- Russian version: same shots, Russian subtitles; the phrases to translate are in `README_RU.md`.
