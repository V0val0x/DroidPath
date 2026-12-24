# Recipes

Six ready-made macros for common Android flows. Each file is a versioned JSON
document in the format the Python SDK defines in
`packages/droidpath-sdk-python/src/droidpath/macros.py`: `schema_version` 1, a
fixed `id` such as `recipe-browser-open-and-find`, declared parameters and an
ordered list of DroidPath tool calls.

| File | What it does |
|---|---|
| `android_dev_debug_loop.json` | Launch a debug build, wait for a label, open a screen, assert the result label. |
| `maps_search_place.json` | Open a `geo:` URL with a query and wait for the result. |
| `browser_open_and_find.json` | Open a URL and wait for text. |
| `settings_toggle_check.json` | Open one Settings page and read it. Changes nothing. |
| `message_draft_hitl.json` | Open a chat, type a draft, then stop at Send for human approval. |
| `checkout_hitl.json` | Go to checkout, then stop at Pay for human approval. |

The last two are human-in-the-loop recipes. Their final step is a hazardous
action without approval, so the run stops with `requires_confirmation` and a
person has to decide what happens next.

The stop depends on DroidPath recognizing the button label. Only English and
Russian wording is covered in `crates/droidpath-core/src/spatial_graph/hazard.rs`.
With a label it does not know, the final step taps the button. Pass a label in a
language you have checked, or remove the last step.

An app that is still drawing its first screen can look like a secure screen and
stop a recipe with `secure_screen_active`. Check the phone. If nothing needs
unlocking, run the recipe again once the app is open.

## Parameters

Every placeholder such as `${url}` is declared in the file's `parameters`
array, with a description, `required`, a default (or `null`) and an `example`.
Labels that depend on the app or the device language are always parameters, for
example `send_label`, `pay_label` or `settings_page`. Package names are
parameters too when the recipe targets an app that is not part of Android.

`example` values are only examples. They are what the SDK tests use to plan a
recipe without a device.

## Run one from Python

```python
from droidpath import DroidPathClient, Macro

macro = Macro.load("recipes/browser_open_and_find.json")
with DroidPathClient() as client:
    run = client.run_macro(
        macro,
        {"url": "https://example.com", "expected_text": "Example Domain"},
    )
    print(run.success, run.stopped_reason)
```

`client.run_macro` replays the planned steps in order. It stops on an error or
on a blocked status such as `requires_confirmation` or `secure_screen_active`.
It never confirms anything for you.

To try a plan without touching a device, pass `dry_run=True`:

```python
run = client.run_macro(macro, {"url": "https://example.com", "expected_text": "Example Domain"}, dry_run=True)
```

## Export a recipe as a test

The SDK can turn a recipe into a standalone pytest file:

```bash
python -m droidpath export-test recipes/browser_open_and_find.json \
  -o test_browser_open_and_find.py \
  -p url=https://example.com -p expected_text="Example Domain"
```

`python -m droidpath export-test --help` lists all options. The generated test
needs a device, reads parameters from `DROIDPATH_PARAM_<NAME>` environment
variables, and fails instead of confirming a gated step.

## Verified recipes

`verified/` holds eleven recipes. Six were compiled from the tool calls of successful
agent runs on an emulator, five (`phone_*`) from scripted recordings on a Pixel 10a. Unlike the macros above they check their own result, look for each
recorded element on the live screen instead of tapping a fixed point, and stop at
the first step that does not fit.

| File | Goal | Check at the end |
|---|---|---|
| `verified/wifi_off.json` | Turn Wi-Fi off | The Wi-Fi switch and the stored setting are off |
| `verified/bluetooth_off.json` | Turn Bluetooth off | The Bluetooth switch and the stored setting are off |
| `verified/brightness_min.json` | Set the brightness to the minimum | The Display page shows 0% |
| `verified/timer_16m35s.json` | Enter a timer without starting it | The timer shows 00h 16m 35s |
| `verified/stopwatch_start.json` | Start the stopwatch | Pause and Reset are on screen |
| `verified/contact_add.json` | Create a contact (`first_name`, `last_name`, `phone`) | The contact page shows the name |
| `verified/phone_display_open.json` | Open the Display and touch page | The page shows "Brightness level" |
| `verified/phone_battery_open.json` | Open the Battery page | The page shows "Battery usage" |
| `verified/phone_calculator_12x12.json` | Enter 12 x 12 without pressing equals | The preview shows 144 |
| `verified/phone_timer_16m35s.json` | Enter a timer without starting it | "Timer for 16 minutes, 35 seconds" |
| `verified/phone_stopwatch_start_reset.json` | Start, stop and reset the stopwatch | 00:00.00 and no Reset button |

```bash
python -m droidpath run-recipe recipes/verified/contact_add.json --serial emulator-5554 \
  -p first_name=Ada -p last_name=Miller -p phone=+15550100 --on-failure home
```

Add `--deploy` when the on-device daemon is not running yet, and `--daemon-port`
with a free port when more than one device is connected.

Exit code 0 means passed, 1 failed and 3 stopped because a person has to decide.
On a failure the command names the step and suggests recording the task again.
`--on-failure back` or `home` presses that key once; it does not undo steps that
are already done. A gated action or a protected screen always stops the recipe,
and nothing is confirmed or pressed after that.

A check on a switch can name the stored setting behind it, because the screen can
show "off" for a while when Android restarts the service. Both must hold:

```json
{"kind": "element_state", "value": "Wi-Fi=off", "setting": {"key": "wifi_on", "expected": "off"}}
```

The keys are `wifi_on`, `bluetooth_on` and `airplane_mode_on`. A server without
`android_get_setting` (every release so far) or without adb leaves this part out,
and the run prints a note.

`--repair-with qwen3:8b` is an experiment and off by default: when an element is
missing, a small model on this computer proposes another one, and a run that passes is
saved as `<name>.proposed.json` for review. It failed often in our test, and in one setup it saved
wrong data. Read [the limits](../docs/recipe-repair.md) first.

`run-recipe` also takes the macros above with `--allow-unverified`, because they
have no check. `export-test` takes both kinds.

The short way to make your own is `python -m droidpath record`; see
[the five-minute guide](../docs/quickstart-recipes.md). To compile a trace of an
agent session instead, start the server with `--trace <dir>`, let every action return
its screen (`include_screen: true`), read the screen with
`android_get_ui_tree(format: "compact")` after typing, do the task once, then:

```bash
python -m droidpath compile-recipe trace.jsonl -o my_recipe.json \
  --name my_recipe --goal "What it does" --check "label_present=Done"
```

Traces redact typed text, so make each text a parameter, in typing order:
`-p first='***' -p last='***'`. Use
`--drop <seq>` to leave out a slip and its repair.

The first six were recorded on one emulator image (Android 13, English, stock
Google apps), the `phone_*` ones on one Pixel 10a (Android 17, English). They work
only where the same labels exist. The Clock recipes for the phone also need another
Clock tab to be open at the start, and the Settings recipes need the row to be on
screen, because a recorded tap does not scroll. The measurement and its
limits are in [docs/recipes-benchmark.md](../docs/recipes-benchmark.md).

## First run on a real device

The six macros in this folder have not been run on a device as part of this repository. Labels
differ per device, Android version, app version and language, so a first run
usually needs checking: if a step returns `needs_selection` or
`target_not_found`, read the current screen with `android_get_ui_tree` and pass
the exact label as a parameter. Nothing here proves that a recipe works on your
phone until you run it.
