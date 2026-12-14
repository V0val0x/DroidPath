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

## First run on a real device

These recipes have not been run on a device as part of this repository. Labels
differ per device, Android version, app version and language, so a first run
usually needs checking: if a step returns `needs_selection` or
`target_not_found`, read the current screen with `android_get_ui_tree` and pass
the exact label as a parameter. Nothing here proves that a recipe works on your
phone until you run it.
