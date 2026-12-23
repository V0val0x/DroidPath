# Your first recipe in five minutes

**English** | [Русский](quickstart-recipes_ru.md)

A recipe is a phone task that you do once and then repeat with one command. It
needs no AI model, checks its own result, and says which step failed. This page
goes from nothing to a recipe that passes, one that fails, and a pytest file.

> The commands `quickstart`, `record` and `run-recipe` are newer than release
> 2.6.0. Until the next release, use [From source](#from-source) for step 2.

## 1. What you need

| | macOS | Linux (Debian, Ubuntu) | Windows |
|---|---|---|---|
| adb | `brew install --cask android-platform-tools` | `sudo apt install adb` | `winget install Google.PlatformTools` |
| Node.js 18+ | `brew install node` | [nodejs.org](https://nodejs.org) | `winget install OpenJS.NodeJS.LTS` |
| Python 3.9+ | `brew install python` | `sudo apt install python3 python3-venv` | `winget install Python.Python.3.12` |

You do not need a JDK, Android Studio or root. Open a new terminal after an
install, so that it finds the new programs.

And one device:

- **Emulator:** start it and wait for the home screen. A throwaway emulator is the
  best place for a first try.
- **Phone (Android 8+):** Settings > About phone, tap "Build number" seven times.
  Then System > Developer options > USB debugging. Connect the cable and accept
  the prompt on the phone.

## 2. Install and check

A virtual environment is needed on most systems, because `pip` refuses to install
into the system Python.

macOS and Linux:

```bash
mkdir my-recipes && cd my-recipes
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install droidpath
npx -y droidpath quickstart
```

Windows PowerShell:

```powershell
mkdir my-recipes; cd my-recipes
py -3 -m venv .venv
.venv\Scripts\activate
python -m pip install droidpath
npx -y droidpath quickstart
```

`quickstart` checks adb, the device, the server and the Python SDK. It downloads
the server when it is missing (the SHA-256 is checked), starts the helper on the
device, and prints the commands below with your device already filled in. When
something is missing, it prints what to type and stops. It does not install
packages or change device settings. With several devices attached it asks you to
name one.

In the examples below `python3` is `python` on Windows. Add the `--serial` and
`--daemon-port` that `quickstart` printed.

### From source

With [Rust](https://rustup.rs) installed, inside the active virtual environment:

```bash
git clone https://github.com/V0val0x/DroidPath.git
cargo build --release -p droidpath-mcp --manifest-path DroidPath/Cargo.toml
python3 -m pip install -e DroidPath/packages/droidpath-sdk-python
node DroidPath/packages/droidpath-cli/bin/droidpath.mjs quickstart
```

## 3. Record

```bash
python3 -m droidpath record battery.json --goal "Open the Battery page" \
  --do "launch com.android.settings" --do "tap Battery" --do "check Battery usage"
```

```text
  ok: launch com.android.settings
  ok: tap Battery
  ok: check Battery usage
wrote battery.json: 2 steps
  check label_present: Battery usage
  check package: com.android.settings
```

Use the words that your phone shows. If a label is not there, the command prints
the ones that are, and saves nothing.

Leave out all `--do` parts to go step by step: after each step you see what can be
tapped, and a mistake is not recorded. Longer tasks can also live in a text file
with one step per line (`--steps task.txt`).

| Step | What it does |
|---|---|
| `launch PACKAGE` | Opens an app on its first page. Its open pages are closed, and unsaved input there is lost. A wrong name lists the installed apps |
| `tap LABEL` | Taps the element with this label and scrolls to find it |
| `type NAME=TEXT` | Types into the focused field. `NAME` becomes a parameter; the text is not saved |
| `key NAME` | Presses a key such as `BACK`, `HOME` or `ENTER` |
| `wait LABEL` | Waits until the label is on screen |
| `open URL` | Opens a link without `?` or `#` |
| `check LABEL` | The run passes only if this label is on the last screen |

Without a `check` step the checks are guessed from the last screen. Read them: a
label such as "Charged" is true today and false tomorrow.

## 4. Run it

```bash
python3 -m droidpath run-recipe battery.json
```

```text
passed (verified), 2 tool calls
```

The exit code is 0 when it passed, 1 when it failed and 3 when a person has to
decide. For a recipe with typed text add the value: `-p NAME=TEXT`.

## 5. See it fail

Open `battery.json`, change `Battery usage` to `Battery usagee`, and run it again:

```text
failed: postcondition failed: label_present 'Battery usagee'
hint: the app, its language or its layout may have changed since the recording; do the task again and compile a new recipe
```

A step that no longer works is named the same way, and no later step is sent.

## 6. Put it into your tests

```bash
python3 -m droidpath export-test battery.json -o test_battery.py
python3 -m pip install pytest
python3 -m pytest test_battery.py
```

Set `ANDROID_SERIAL`, and `DROIDPATH_DAEMON_PORT` if `quickstart` printed a port.
See [JUnit reports in CI](ci-junit.md).

## What a recipe will not do

A step that pays, sends or deletes, or a protected screen, ends the recording with
exit code 3. Nothing is confirmed and nothing is saved. A recipe run stops in the
same way, and there is no option to skip this.

## Record a Python script instead

The same trace can come from your own code:

```python
from droidpath import DroidPathClient

with DroidPathClient(serial="emulator-5554", trace_dir="traces") as client:
    client.call_tool(
        "android_launch_app",
        {"package": "com.android.settings", "first_page": True, "include_screen": True},
    )
    client.call_tool("android_explore_and_click", {"target": "Battery", "include_screen": True})
```

```bash
python3 -m droidpath compile-recipe traces/<file>.jsonl -o battery.json \
  --name battery --goal "Open the Battery page" --check "label_present=Battery usage"
```

An agent session works too: start the server with `--trace traces`. A trace hides
typed text but keeps other labels that were on screen, so look at it before you
share it.

## When something is wrong

| You see | Do this |
|---|---|
| `adb: No such file` or `ADB executable not found` | Install adb (step 1) and open a new terminal |
| The device is `unauthorized` | Unlock the phone and accept the USB debugging prompt |
| `several devices are attached` | Add `--serial`, and give each device its own `--daemon-port` |
| `Port ... is in use` | `quickstart` chose another one; use the port it printed |
| `droidpath-mcp binary not found` | Run `npx -y droidpath quickstart`, or set `DROIDPATH_MCP_BIN` |
| `too old for recipes` | Update the named part; 2.6.0 has no recipes |
| `externally-managed-environment` from pip | Use the virtual environment from step 2 |
| `the screen could not be read` | Start the helper again: `npx -y droidpath start` with the same serial and port |
| Linux: `no permissions` | `sudo apt install android-sdk-platform-tools-common`, then reconnect the phone |

More about checks, parameters and the limits of recipes: [recipes](../recipes/README.md)
and [measured repeats](recipes-benchmark.md).
