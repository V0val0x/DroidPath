# Output size of Android-control tools on the same screens

Results and their limits: [`docs/tool-comparison.md`](../../docs/tool-comparison.md).

| File | What it does |
| --- | --- |
| `compare.py` | `capture` opens 14 screens and reads each with every tool; `report` counts tokens and completeness |
| `behaviour.py` | time per screen read, size of the tool list, and whether a risky tap is held back |
| `setup_third_party.sh` | installs the other tools, pinned, outside the repository, and writes the wrapper that confines them |
| `results/` | the recorded output of every tool, and the figures made from it |

## Recount without a device

The recorded outputs are enough to repeat the counting:

```bash
python3 -m venv /tmp/measure && /tmp/measure/bin/pip install tiktoken==0.14.0
/tmp/measure/bin/python compare.py report results/2026-12-23 --json /tmp/r.json --markdown /tmp/r.md
```

tiktoken downloads its two vocabularies on first use. No model is called.

## Capture again

Use only an emulator you can throw away. `-read-only` discards everything the run changes, including the helper
apps the tools install and the apps that `behaviour.py taps` uninstalls. The AVD is the one AndroidWorld uses.

A private adb server that can see only the emulator, with USB access denied, so a phone on the same Mac stays
out of reach:

```bash
ADB=~/Library/Android/sdk/platform-tools/adb
sandbox-exec -p '(version 1)(allow default)(deny iokit-open*)' \
  $ADB -P 5099 --one-device emulator-5554 server nodaemon &
export ANDROID_ADB_SERVER_PORT=5099 ANDROID_SERIAL=emulator-5554
~/Library/Android/sdk/emulator/emulator -avd AndroidWorldAvd -read-only -no-snapshot -no-window -no-audio &
until [ "$($ADB shell getprop sys.boot_completed 2>/dev/null)" = 1 ]; do sleep 2; done
```

DroidPath and the raw dump need nothing else (Python 3.11 or later):

```bash
cargo build --release -p droidpath-mcp
python compare.py capture --out /tmp/run --binary ../../target/release/droidpath-mcp
```

With the other tools (macOS, Node 22.12 or later, uv):

```bash
sh setup_third_party.sh /tmp/tools
/tmp/tools/run.sh --net /tmp/tools/mobilerun/bin/mobilerun device setup emulator-5554 -y   # installs the Portal app
/tmp/tools/run.sh adb push /tmp/tools/uiautomator2/lib/python3.13/site-packages/uiautomator2/assets/u2.apk /data/local/tmp/u2.apk
python compare.py capture --out /tmp/run --binary ../../target/release/droidpath-mcp --third-party /tmp/tools
python behaviour.py latency --binary ../../target/release/droidpath-mcp --third-party /tmp/tools --json /tmp/latency.json
```

The `adb push` was needed because uiautomator2's own copy of that file failed on this emulator.

Pinned versions: `@mobilenext/mobile-mcp@1.0.23`, `agent-device@0.22.10` (both with `--ignore-scripts`),
`android-mcp==0.3.0`, `mobilerun==1.0.0`, `uiautomator2==3.15.2`. The Portal version is chosen by Mobilerun; it was
0.8.2. Dependencies of these packages are not locked.

Afterwards: `$ADB emu kill`, and stop the adb server and the background helpers the tools left on the host
(`pgrep -fl /tmp/tools`).

The recorded results come from the same commands run by hand. `setup_third_party.sh` was written from them
afterwards: its installation and confinement were tested, but no capture has been made with it yet.
