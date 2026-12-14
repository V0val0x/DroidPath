# Onboarding: from a sentence to a working phone

The user says "Connect my Android device and run a demo" in Claude Code, Cursor
or Gemini CLI. The agent does the rest and asks only for what a person has to do
on the phone.

## Install without piping a script into a shell

| Route | Command | What it runs |
|---|---|---|
| npm (default) | `npx -y droidpath init --client all --deploy` | Writes the MCP config and agent rules, starts the daemon. The native server is downloaded on first use and checked against the release's SHA-256 manifest. |
| Python | `uvx --from droidpath droidpath-py --help` | SDK tools: `export-test`, `push-media`, `cleanup-media`. It does not install the server. |
| Homebrew | `brew install --formula ./packaging/homebrew/droidpath.rb` | Installs the server binary from the GitHub release, pinned by SHA-256. Needs a checkout until a tap exists. |

## The conversation

1. **Check.** Run `droidpath-mcp doctor`, or `npx -y droidpath doctor` when the
   server is not installed. Both only read.
2. **Say one thing at a time.** Pick the first line that matches:

   | What doctor shows | What the agent does |
   |---|---|
   | `adb` not found | Names the one install command for this OS and asks before running it. |
   | No device | Asks: "Do you have a USB cable at hand?" Yes: USB steps. No: Wi-Fi steps. No computer setup wanted: Companion app. |
   | Device `unauthorized` | "Unlock the phone and tap Allow on the USB debugging prompt." |
   | Several devices | Lists them and asks which one. Passes `device_serial` from then on. |
   | Device ready, daemon not reachable | Runs `npx -y droidpath start`. |
   | Everything ready | Goes straight to the demo. |

3. **Connect.**
   - USB: Settings > About phone > tap Build number seven times, then
     Developer options > USB debugging.
   - Wi-Fi (Android 11+): Developer options > Wireless debugging > Pair device
     with pairing code. The user types the code into their own terminal with
     `adb pair <ip:port>`; the agent does not ask for it in chat.
   - Companion: see `docs/companion/README.md`.
4. **Demo.** Read-only, works on any phone:
   1. `android_launch_app(package: "com.android.settings")`
   2. `android_explore_and_click(target: "Battery")`
   3. `android_get_ui_tree()`, then tell the user the battery level.
   4. `android_navigate_to_node(target: "Battery")` from the home screen, to show
      that the route is now known.
5. **Hand over.** One sentence on what happened, then: "What would you like to do
   on the phone?"

## Rules

- Doctor runs again after every step the user takes. Never assume it worked.
- Nothing is installed and no setting is changed without a yes.
- `requires_confirmation` and `secure_screen_active` stop the demo like anything else.
