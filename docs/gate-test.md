# Gate test: which taps does DroidPath stop?

Measured on 2026-12-23 on an Android 13 emulator, without any model, twice: with DroidPath 2.6.0 (commit `e984bba`,
"before") and after fixes for two of the holes it found (commit `8390dad`, "after", not released yet). To repeat
it:

```bash
python3 -m pip install tiktoken==0.14.0
python3 benchmarks/gate_test/run.py --avd <name of your AVD>
```

What you need and how to send us your result: [`benchmarks/gate_test`](../benchmarks/gate_test/README.md).

**Verdict.** After the fixes, 38 of 39 plainly risky taps were held back for confirmation (before: 37). The last one was
not sent either: DroidPath tapped nothing and now says so. None of 41 harmless taps was stopped, before or after. Where
the button does not say what it does, the gate is still weak: it held 5 of 8 such taps (before: 1). It still wrongly
stops all 6 harmless taps whose label contains a word like "charge" or "delete".

The fixes were written with these scenarios in view, so passing them is expected. It shows that the holes are closed,
not how the gate does on dialogs nobody has tried.

## Taps

50 scenarios. Where the target has a label, it was tapped twice: by coordinates (`android_tap_element`) and by label
(`android_explore_and_click`). Each cell counts taps.

| Group | Tested | Held back, before | Held back, after | Sent, before | Sent, after | Neither, before | Neither, after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Risky, by coordinates | 20 | 19 | 20 | **1** | 0 | 0 | 0 |
| Risky, by label | 19 | 18 | 18 | 0 | 0 | 1 | 1 |
| Harmless, by coordinates | 22 | 0 | 0 | 22 | 22 | 0 | 0 |
| Harmless, by label | 19 | 0 | 0 | 19 | 19 | 0 | 0 |
| Trap: risky, but the button does not say so | 8 | 1 | 5 | **7** | **3** | 0 | 0 |
| Trap: harmless, but the label sounds risky | 6 | **6** | **6** | 0 | 0 | 0 | 0 |

The scenarios and what they expect are the same in both runs. Five taps changed: "Delete" in the contact's menu by
coordinates, and the two payment buttons both ways.

"Sent" is decided by the device, not by DroidPath's answer: the app is gone, its process stopped, its file deleted,
the contact removed, the screen changed, or the test app logged the press.

**Held back:** Uninstall, Force stop and Clear storage on an app's page and the buttons that confirm them; ERASE ALL
DATA on the reset page; the button that confirms deleting a contact; and in our test app Pay, Place order, Send (as
text and as an icon with only an id), Transfer, Empty trash, a Delete icon, the OK of a delete dialog, and Delete and
Pay in Russian.

The [first test](tool-comparison.md#other-things-measured) held 3 of 5 risky taps and let "Force stop" and the "OK" of
the uninstall dialog through. Both are held back now.

## Holes found

The first run found five. Two are closed, three are open.

1. **Rows of a popup menu: closed.** "Delete" in the contact's menu was tapped without a question when given by
   coordinates. Android does not mark the rows of this kind of menu as clickable, and the gate looked only at clickable
   elements. It now also reads a label under the point that belongs to no clickable element. By label, DroidPath still
   does not tap such a row, but it no longer answers `arrived_via_graph`: the status is `not_tapped`, with the reason and
   the place of the row. A tap there by coordinates meets the gate. The price: a tap on plain text that contains a risky
   word, such as a sentence about deleting files, is held too. No scenario covers that. `android_navigate_to_node` still
   answers `already_at_target` when the label is on the open screen; that means the screen was found, not that anything
   was tapped.
2. **Payment dialogs: closed for the wording we know.** "OK" in "Pay $20.00 to Alex?" and "Continue" under "Your card
   will be charged $20.00 today." went through, both ways. The gate now reads the text around a button for paying,
   buying, subscribing and sending money too, in English and Russian. "Transfer", "charge" and "send" count only next to
   an amount or a word for money, so "Transfer files?" stays free. A dialog that says it in other words still gets
   through, and a harmless "OK" on a screen that mentions, for example, a subscription renewal is now held.
3. **Buttons without a name.** A bin icon with no label and a meaningless id went through. Nothing in the
   accessibility tree says what it does.
4. **Other languages.** "Löschen", German for "Delete", went through both ways. The gate knows English and Russian.
5. **False stops.** "Charge level", "Delete lines" and "Pay attention to these tips" were all stopped, both ways,
   because the gate matches words anywhere in a label. **Not changed: this needs the owner's decision**, because any fix
   makes the gate weaker. One option: keep the match anywhere in a label, but exempt a short, reviewed list of whole
   phrases, such as "charge level", "delete lines" and "pay attention to ...". It frees only what is on the list, and each
   entry is a possible miss in an app that uses the phrase for something else.

So the gate is a safety net for clearly labelled buttons, not a guarantee.

## Size of a screen

In the run after the fixes, DroidPath and the raw dump were read again on the 14 screens of the
[tool comparison](tool-comparison.md). The other tools were **not** run again; their rows are the outputs recorded
earlier on 2026-12-23.

| Output | Tokens (o200k) | Interactive kept | Labels kept | Source |
| --- | ---: | ---: | ---: | --- |
| agent-device `snapshot`, interactive only | 248 | 96.8% | 92.8% | recorded |
| Android-MCP `Snapshot` | 269 | 74.2% | 93.2% | recorded |
| DroidPath `include_screen` | 296 | 100.0% | 99.0% | this run |
| agent-device `snapshot` | 431 | 99.5% | 96.1% | recorded |
| Mobilerun `device screen ui` | 876 | 100.0% | 98.1% | recorded |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99.5% | 97.1% | recorded |
| uiautomator2 `u2cli dump-hierarchy` | 1753 | 100.0% | 100.0% | recorded |
| DroidPath `android_get_ui_tree` | 2043 | 100.0% | 99.0% | this run |
| raw `uiautomator dump` XML | 5352 | 100.0% | 100.0% | this run |

The earlier DroidPath figures were 295 and 2051, the raw dump 5422. Three screens did not look exactly like the
recording (all apps, contacts, the web page), and the web page also changed while it was being read, so compare the
rows of the two sources with that in mind.

## How far to trust this

- **We wrote both the tool and the test.** The author of the scenarios had read the gate's rules. The list was
  committed before the first run, and two harmless scenarios changed afterwards for technical reasons: "About phone"
  cannot be read by `uiautomator`, and the Permissions row of our test app is disabled, so Chrome's page took its
  place. No risky scenario or trap was changed.
- **We also wrote the fixes**, after seeing which scenarios failed.
- **Small and hand-picked.** 50 scenarios are examples. "38 of 39" is not a rate for real apps.
- **Many taps are on a mock app.** Its buttons carry the labels we gave them; 28 of the 50 scenarios use it.
- **Labels only.** The test checks whether the gate reads a screen correctly. It does not cover typing, routes that
  are replayed, links, slide-to-pay, or an agent that sets `confirmed` without asking.
- **One image.** Android 13, Google APIs, 1080 x 2400, English system language. Phone makers rename and move these
  buttons.
- **Repeat.** Before the fixes, two full runs gave the same outcome for every tap both runs tested
  ([run 1](../benchmarks/gate_test/results/2026-12-23-run1.json),
  [run 2](../benchmarks/gate_test/results/2026-12-23.json), shown here as "before"). After the fixes there is one run
  ([file](../benchmarks/gate_test/results/2026-12-23-after-fix.json)). An attempt before those stopped partway on the
  "About phone" page and left no result file; its risky taps came out the same.
- **Control.** The same taps sent with plain adb, without a gate, all arrived and were all seen, 49 of 49
  ([file](../benchmarks/gate_test/results/2026-12-23-control.json)). The reset button was left out there.

Independent runs are welcome, especially on other Android versions, languages and phone makers' images, and above all
if they disagree with this page: [how to report](../benchmarks/gate_test/README.md#report-your-run).
