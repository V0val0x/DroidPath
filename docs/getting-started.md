# Getting started with DroidPath

DroidPath lets an AI agent control an Android phone through the phone's own
accessibility tree. No root, no cloud account. The adb path installs nothing on
the phone; an optional Companion APK enables standalone mode without a
computer or Shizuku.

You need a computer (macOS, Windows or Linux), an Android phone (Android 8 or
newer), and a USB cable. About ten minutes.

## 1. Prepare the phone

1. Open **Settings -> About phone** and tap **Build number** seven times.
2. Go to **Settings -> System -> Developer options** and turn on **USB debugging**.
3. Connect the phone by USB and accept **Allow USB debugging?** on the phone.

That is the only phone setup. DroidPath runs its daemon through `adb`; nothing
is installed from the Play Store.

## 2. Install on the computer

**macOS or Linux:**

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

**Windows (PowerShell):**

```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

The installer downloads the prebuilt binaries, optionally configures MCP
clients, and can deploy the Android daemon.

## 3. Check that everything works

```bash
droidpath-mcp doctor
```

You should see `adb` found, your phone in `devices`, the daemon JAR found, and
the daemon port reachable after deploy. If something is missing, the JSON report
names it.

## 4. Use it

**From an AI app that speaks MCP** (Claude Desktop, Cursor, Gemini CLI, or any MCP
client configured by the installer), just ask it to do something on the phone.

**From Python:**

```bash
pip install droidpath
```

```python
from droidpath import DroidPathClient

with DroidPathClient(deploy=True) as client:
    for node in client.get_ui_tree().nodes[:10]:
        print(node.get("text") or node.get("content_desc"))
```

**From the desktop HUD:** install a bundle from the
[releases page](https://github.com/V0val0x/DroidPath/releases) to watch the
Spatial Graph while an agent works.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `adb: no devices/emulators found` | Use a data cable, enable USB debugging, and check `adb devices` |
| `device unauthorized` | Accept the prompt on the phone; otherwise revoke USB authorizations in Developer options and reconnect |
| Daemon is not ready | Run `droidpath-mcp deploy` again with the phone unlocked |
| Port already in use | Run the server with `--daemon-port 0` to pick a free port |
| The agent cannot find an element | The screen may need scrolling: use `android_explore_and_click`, or inspect with `android_get_ui_tree` |
| An app shows nothing | Some apps expose little accessibility data; retry with `include_vision: true` |
| Phone locked or a biometric prompt | Unlock it. Navigation, explore, wait and direct input tools stop on `FLAG_SECURE` screens, and screenshots are blocked; safe keys (Home, Back, volume, power, recents, wake) still work |
| Nothing works after an update | `droidpath-mcp doctor` and `droidpath-mcp --version` |

## Privacy

- Screen data, the navigation graph and agent memory stay on your computer and
  phone by default. DroidPath does not upload them.
- The optional relay is self-hosted: the phone connects out to your relay, and
  only authenticated clients can read it.
- Password fields are masked on-device; card numbers and OTP codes are redacted
  before anything is persisted.

## FAQ

**Do I need to be a programmer?**
To install, you run one command. The desktop HUD is the graphical option; MCP
clients let you use plain language.

**Does it work with any app?**
Most apps that expose Android accessibility. Games and canvas-heavy apps may
need hybrid vision. Apps with `FLAG_SECURE` intentionally block screenshots.

**Is it free?**
Yes. MIT licensed, no account, no tiers.

**Several phones at once?**
Yes: pass `device_serial` per call, or run one server per phone with a
different `--daemon-port`.

**Does it need the internet?**
No. Only the optional relay needs a network.
