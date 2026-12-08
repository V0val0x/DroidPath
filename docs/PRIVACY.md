# Privacy policy

Last updated: 2026-12-08

This policy covers the DroidPath Companion Android app, the `droidpath-mcp`
server and CLI, the Python SDK, the desktop HUD and the self-hosted
`droidpath-relay`.

## Summary

DroidPath has no accounts, no analytics, no advertising identifiers and no
telemetry. Nothing is sent to the DroidPath project. The only case in which
screen content leaves the phone is a relay or an adb connection that you set up
yourself, and the data goes to a destination you chose.

## DroidPath Companion (Android app)

### What the app reads

While the accessibility service is enabled, the app reads the accessibility
tree of the screen in front of you: element labels, resource IDs, bounds and
clickability. It does this to show the Live tree, to record recipes and to run
them. It can also perform taps, swipes and text entry for a recipe you start.

The service is opt-in. Until you enable it in the app and confirm it in system
settings, the app reads nothing.

### What stays on the phone

All data is stored in the app's private storage and is removed when you
uninstall the app.

| File | Contents |
| --- | --- |
| `recipes.json` | Recipes you saved: step labels and coordinates |
| `schedules.json` | The daily times you set for recipes |
| `shadow_graph.json` | Screen hashes and the labels of tapped elements, used to route faster |
| `audit.jsonl` | A log of recipe runs, capped at 400 entries |
| `developer` preferences | Your opt-in choice for external automation and its token |
| `relay` preferences | The relay URL and tokens you entered |
| `onboarding` preferences | Whether you finished the intro |

`android:allowBackup` is enabled, so these files are included in the Android
system backup of the device. Disable backup in system settings if you do not
want that.

### What can leave the phone

The app has the `INTERNET` permission for two reasons: talking to its own
on-device daemon over loopback, and the optional relay.

- **Without a relay configured**, traffic never leaves the device.
- **With a relay configured**, the daemon connects outward to the relay URL
  you entered and forwards the UI tree and your commands as they are. The relay
  is software you run yourself or trust the operator of. DroidPath does not
  operate a relay and has no access to its contents.

A relay connection should use `wss://` on any network you do not control.

### Protection built into the daemon

- Screen content marked `FLAG_SECURE` (banking and payment apps) is not read
  and the daemon refuses to act on it.
- Password fields are replaced with `***` before a tree leaves the daemon.
- Card numbers and one-time codes are replaced with `<CARD>` and `<OTP>`
  placeholders before hashing or storage.
- Destructive actions stop and ask for confirmation.

These measures reduce exposure but are not a guarantee. The UI tree can still
contain personal information shown on screen, such as names and message
previews. Point a relay only at infrastructure you control.

### Permissions

| Permission | Why |
| --- | --- |
| Accessibility service | Read the screen tree and perform taps for recipes |
| Internet | Loopback connection to the on-device daemon; optional relay |
| Foreground service | Keep the daemon running while you use it |
| Notifications | Report the result of a scheduled recipe |
| Receive boot completed | Re-arm schedules after a restart |
| Exact alarm | Run a recipe at the time you set |

The app does not ask for location, contacts, camera, microphone or storage
access.

### External automation

If you enable external automation, other apps on the device can start a recipe
by broadcasting an intent. This is off by default and requires the per-install
token shown in Developer mode. Any app that learns the token can run your saved
recipes, so treat it as a password.

## Desktop tools and SDK

`droidpath-mcp`, the CLI, the Python SDK and the desktop HUD run on your
computer and connect to the phone over adb or a relay. They do not send data to
the DroidPath project. Screen content that an MCP client receives goes to
whichever model provider that client is configured to use, under that
provider's own policy.

## DroidPath relay

`droidpath-relay` forwards bytes between a device and one client. It does not
inspect, log or store screen content.

## Changes

This policy is versioned with the source code in `docs/PRIVACY.md`.

## Contact

Open an issue at https://github.com/V0val0x/DroidPath/issues for privacy
questions.
