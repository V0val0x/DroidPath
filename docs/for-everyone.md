# DroidPath for everyone

You do not have to be a developer to use DroidPath. Pick the path that matches you.

| I want to... | Use | Needs a computer? |
|---|---|---|
| Run saved tap sequences on my own phone, on a schedule or from Tasker / Home Assistant | **Companion app** | No |
| Let an AI assistant (Claude, Cursor, Gemini CLI, a local model) operate an Android phone | **DroidPath MCP server** | Yes, with `adb` |
| Call it from my own code | **Python SDK** (`pip install droidpath`) | Yes |

## Companion app: automation on the phone itself

The Companion records a sequence of taps once (a "recipe"), then replays it on demand or on a schedule.
It reads the screen through Android's accessibility service, which is the same mechanism screen readers use.

What it does today (from the project's Companion docs):
- Recipes you record, saved on the phone; schedules; a run history.
- Labels that look destructive or financial (payments, deletes and similar) are blocked until you confirm.
- Every step is written to a local audit log on the phone.
- No account, no analytics. Nothing leaves the phone unless you set up your own relay.

What you need:
- An Android 8.0+ phone with an **arm64** processor (the app is built for arm64 only).
- To allow the accessibility service when the app asks. You can turn it off again in Android settings at any time.

### Getting the app

| Channel | Status |
|---|---|
| GitHub Releases (`droidpath-companion.apk`) | Active, but the release must be signed. An asset named `droidpath-companion-unsigned.apk` cannot be installed. |
| Obtainium (`obtainium.json` in the repository) | Configured, not yet tested in the Obtainium app. |
| F-Droid | Not listed yet. |
| Google Play | Not planned (see ADR-003). |

Installs from different channels use different signing keys. Switching channel means uninstalling first, which deletes your recipes and schedules, so pick one and stay on it.

> Status note for the maintainer: until the release keystore and its four repository secrets are set,
> releases ship the unsigned APK and non-developers cannot install the Companion.
> See `docs/companion/distribution.md`, section "What the maintainer still has to do".

### Your first recipe

1. Install the app and open it; go through the first-run screens.
2. Allow the DroidPath accessibility service when asked.
3. Start from a saved recipe (for example Night Light) or record your own.
4. Run it once by hand and watch it. Add a schedule only after it works.

## An AI assistant operating a phone

If you use an AI client that supports MCP (Claude, Cursor, Gemini CLI and others), DroidPath gives it a live, labelled view of the screen
and a remembered map of how screens connect, so it can open a setting in one step instead of looping over screenshots.

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

You need `adb` and USB or wireless debugging turned on (Settings > Developer options). No root.
Read the install script before piping it to a shell; it is short and lives in `scripts/`.

Safety you can rely on: payments, transfers, sends and deletes stop at a confirmation step, and screens that block capture
(passwords, biometric prompts) pause the agent.

## What DroidPath is not

- It is not an AI assistant by itself. The Companion replays what you recorded; the MCP server gives an assistant a way to act.
- It does not bypass biometric or secure screens, and it should not be used on devices or accounts you do not own or have permission to automate.
- It cannot see the contents of apps that hide themselves from the accessibility service. Some games and canvases are drawn without labels.

## Getting help

Open an issue at https://github.com/V0val0x/DroidPath/issues. Please include your Android version and what the screen showed.
