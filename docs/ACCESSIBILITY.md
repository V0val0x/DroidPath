# Sharing the screen with other accessibility users

DroidPath's daemon reads the screen through Android's `UiAutomation` API, the
same mechanism `uiautomator` and test frameworks use. Android allows one
`UiAutomation` owner at a time, so the daemon and another tool cannot both
hold the screen. This page documents what breaks and how to get out of the
way on purpose.

## What conflicts

| Other user | What happens while the daemon runs |
| --- | --- |
| `adb shell uiautomator dump` | Fails or produces an empty dump while the daemon owns `UiAutomation` |
| AndroidWorld accessibility forwarder | Must be force-stopped before the daemon starts |
| Another automation or test app | It cannot connect its own `UiAutomation` |

The conflict is a property of the platform, not a DroidPath bug. The daemon
holds the connection for its whole lifetime, from startup until it exits.

## The release mode

The daemon can hand `UiAutomation` back on request. It is **off by default**
and only works when the daemon is started with the flag:

```bash
app_process / com.shadowgraph.daemon.DaemonMain \
  --port=27189 --allow-uiautomation-release
```

Then send the command over the NDJSON socket:

```json
{"cmd":"release_uiautomation"}
```

The daemon disconnects `UiAutomation` and answers with an error frame that is
really an acknowledgement:

```json
{"type":"error","code":"UIAUTOMATION_RELEASED","message":"UiAutomation released; restart the daemon to resume."}
```

Without the flag the command is refused:

```json
{"type":"error","code":"RELEASE_NOT_ALLOWED","message":"Start the daemon with --allow-uiautomation-release first."}
```

The release is **one-way**: the daemon keeps serving ping and error replies
but cannot read the screen again until it is restarted. That is deliberate,
because re-connecting `UiAutomation` while another tool holds it would just
fail, and a half-reconnected state is worse than a clear restart.

## When to use it

- Before a `uiautomator dump` you need for a golden file or a third-party
  checker, when stopping the daemon is inconvenient.
- When a test framework (AndroidWorld, Appium, Espresso) needs the
  accessibility service and you want the daemon to yield instead of being
  killed.

Do not enable it in a normal session. It is a debugging and benchmarking
escape hatch.

## Verified behaviour

On `emulator-5554` (Android 13, SDK 33):

- Daemon started with `--allow-uiautomation-release`, sent
  `{"cmd":"release_uiautomation"}`. The daemon answered
  `UIAUTOMATION_RELEASED`, and `adb shell uiautomator dump /sdcard/rel.xml`
  then wrote a 24 KB hierarchy file.
- Daemon started without the flag, same command. The daemon answered
  `RELEASE_NOT_ALLOWED` and kept `UiAutomation`.

## Defaults

`--allow-uiautomation-release` defaults to `false`. Nothing about the default
daemon behaviour changes; without the flag the daemon behaves exactly as
before.
