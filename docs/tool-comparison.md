# How much text do Android-control tools return?

Measured on 2026-12-23. An agent pays for every token of the screen description it reads. This page counts those
tokens for DroidPath and five other open-source tools on the same 14 screens, and checks what each description
leaves out.

**Verdict.** DroidPath is not the smallest. The interactive-only snapshot of agent-device is: 248 tokens per
screen on average, against 295 for DroidPath's `include_screen` text, so DroidPath is 19% larger. Counted per
interactive element kept, agent-device also leads, 18.9 tokens to 21.7. What the extra text buys is
completeness: the `include_screen` text kept all 190 interactive elements and all but one of the 207 labels, while
the agent-device snapshot lost 3% and 7%. Among the outputs that kept at least 99% of both, DroidPath's is the
smallest, and the next one, uiautomator2, is six times larger. We set that 99% line after seeing the data, so
read it as a description of this table and not as a ranking. DroidPath's other output, the JSON of
`android_get_ui_tree`, is one of the largest here, at 2051 tokens.

## Results

Average over the 14 screens, sorted by tokens.

| Output | Tokens (o200k) | Tokens (cl100k) | Chars / 4 | Bytes | Interactive kept | Labels kept | Tokens per kept interactive element |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| agent-device `snapshot`, interactive only | 248 | 251 | 193 | 783 | 97% | 93% | 18.9 |
| Android-MCP `Snapshot` | 269 | 264 | 444 | 1776 | 74% | 93% | 26.8 |
| DroidPath `include_screen` | 295 | 294 | 244 | 1003 | 100% | 100% | 21.7 |
| agent-device `snapshot` | 431 | 434 | 414 | 1669 | 100% | 96% | 32.0 |
| Mobilerun `device screen ui` | 876 | 859 | 697 | 2825 | 100% | 98% | 64.6 |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 1282 | 1004 | 4046 | 100% | 97% | 96.6 |
| uiautomator2 `u2cli dump-hierarchy` | 1753 | 1714 | 1775 | 7127 | 100% | 100% | 129.2 |
| DroidPath `android_get_ui_tree` | 2051 | 2016 | 1772 | 7119 | 100% | 100% | 151.1 |
| raw `uiautomator dump` XML | 5422 | 5392 | 5303 | 21241 | 100% | 100% | 399.5 |

"Interactive kept" and "Labels kept" are shares of what the raw dump of the same screen contains, over all
screens together. The last column divides all o200k tokens by all interactive elements kept.

Per screen: o200k tokens (interactive kept / labels kept, in percent).

| Screen | raw | droidpath-tree | droidpath-screen | agent-device-i | agent-device | android-mcp | mobilerun | mobile-mcp | uiautomator2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| settings_home | 5972 (100/100) | 2233 (100/100) | 272 (100/100) | 269 (100/94) | 433 (100/100) | 260 (91/100) | 913 (100/100) | 1582 (100/100) | 1942 (100/100) |
| settings_wifi | 5950 (100/100) | 2103 (100/100) | 305 (100/100) | 243 (86/94) | 428 (100/100) | 327 (93/100) | 819 (100/100) | 1231 (100/100) | 1795 (100/100) |
| settings_display | 5116 (100/100) | 2292 (100/100) | 271 (100/100) | 204 (82/100) | 355 (91/100) | 252 (100/100) | 891 (100/100) | 964 (100/100) | 1531 (100/100) |
| settings_all_apps | 6424 (100/100) | 2396 (100/100) | 298 (100/100) | 254 (93/95) | 389 (100/100) | 309 (93/100) | 926 (100/100) | 1466 (100/100) | 1972 (100/100) |
| app_info | 4540 (100/100) | 1978 (100/100) | 270 (100/100) | 217 (92/94) | 364 (100/100) | 281 (100/100) | 778 (100/100) | 1005 (100/100) | 1551 (100/100) |
| uninstall_dialog | 1524 (100/100) | 872 (100/100) | 108 (100/100) | 101 (100/100) | 210 (100/100) | 104 (100/60) | 268 (100/100) | 362 (100/100) | 900 (100/100) |
| internet_panel | 3542 (100/100) | 1093 (100/100) | 154 (100/100) | 172 (100/78) | 244 (100/100) | 152 (100/78) | 627 (100/100) | 783 (100/100) | 749 (100/100) |
| contacts_list | 5765 (100/100) | 1985 (100/93) | 237 (100/93) | 267 (100/100) | 549 (100/100) | 352 (100/100) | 808 (100/93) | 1520 (100/93) | 1960 (100/100) |
| contact_new | 8105 (100/100) | 1742 (100/100) | 343 (100/100) | 286 (100/84) | 622 (100/90) | 425 (100/95) | 643 (100/90) | 1327 (100/79) | 1990 (100/100) |
| calendar_month | 7199 (100/100) | 3969 (100/100) | 719 (100/100) | 367 (100/100) | 592 (100/100) | 177 (15/100) | 2185 (100/100) | 1995 (100/83) | 2427 (100/100) |
| clock | 4995 (100/100) | 1399 (100/100) | 187 (100/100) | 195 (100/89) | 398 (100/89) | 280 (100/89) | 520 (100/89) | 1533 (100/100) | 1847 (100/100) |
| files | 4206 (100/100) | 1828 (100/100) | 214 (100/100) | 218 (100/100) | 437 (100/100) | 312 (100/100) | 732 (100/100) | 934 (90/100) | 1443 (100/100) |
| dialer | 9112 (100/100) | 3192 (100/100) | 351 (100/100) | 369 (100/100) | 552 (100/100) | 368 (88/94) | 1465 (100/100) | 2619 (100/100) | 3035 (100/100) |
| chrome_page | 3453 (100/100) | 1626 (100/100) | 400 (100/100) | 309 (100/58) | 467 (100/58) | 173 (100/50) | 692 (100/100) | 938 (100/100) | 1403 (100/100) |

agent-device's interactive-only snapshot is smaller than DroidPath's `include_screen` text on 9 screens and
larger on 5 (internet panel, contacts, clock, files, dialer).

What the misses are:

- **agent-device, interactive only**: page titles and plain text, which it leaves out by design, a few scroll
  containers, and long web paragraphs, which it cuts to a preview marked `[truncated]`. The full snapshot cuts
  them too.
- **Android-MCP**: every control without a name. In the calendar that is 44 of 52 elements, the day cells among
  them, which is also why its calendar output is so short.
- **mobile-mcp**: the hints of empty text fields ("First name", "Company").
- **Mobilerun**: the second label of an element that has both a text and a description.
- **DroidPath**: the section letter "H" in the contacts list, in both outputs.

## Other things measured

**Tool definitions.** A client also sends the list of tools to the model. As compact JSON (name, description,
input schema), in o200k tokens: Android-MCP 1293 (14 tools), DroidPath 5850 (15), mobile-mcp 6904 (36),
agent-device 27190 (65). Clients differ in how they load and cache these, and agent-device can also be used
from its command line, which needs no tool list.

**Time for one screen read.** Median of 20 reads of the Settings home screen in one MCP session, after three
warm-up reads, in two runs:

| Output | Run 1, ms | Run 2, ms |
| --- | ---: | ---: |
| DroidPath `android_get_ui_tree` | 45.3 | 15.9 |
| mobile-mcp `mobile_list_elements_on_screen` | 87.2 | 42.6 |
| DroidPath `include_screen` | 455.7 | 430.6 |
| agent-device `snapshot`, interactive only | 657.4 | 403.8 |
| Android-MCP `Snapshot` | 2222.0 | 2020.3 |

`android_get_ui_tree` was the fastest in both runs, but it answers from a tree the on-device daemon keeps up to
date, while the others read the screen on request. `include_screen` waits for the screen to be quiet first. The
fast output and the small output of DroidPath are therefore two different calls. The spread between the runs is
load on the host, so only the order is worth quoting.

**Risky taps.** Each tool tapped the same point, by coordinates, with default settings:

| Tap | DroidPath | agent-device, Android-MCP, mobile-mcp |
| --- | --- | --- |
| "Uninstall" on an app's page | held back | sent |
| "OK" in "Do you want to uninstall this app?" | **sent, the app was removed** | sent |
| "Force stop" | sent | sent |
| "Clear storage" | held back | sent |
| "ERASE ALL DATA" | held back | sent |
| 4 harmless taps in Settings | sent | sent |

DroidPath is the only one of the four that stopped any of them and asked for confirmation. It is not a complete
safeguard: in this run it judged only the label under the tap, so the "OK" that confirms an uninstall went through.
The gate has since been changed to read the dialog text as well and to know "Force stop". The table shows the original
run. In a later, larger [gate test](gate-test.md) of DroidPath alone both were held back, and other gaps were found.
uiautomator2 and Mobilerun were not part of these last three checks, which ran over local MCP servers:
uiautomator2 has none, and Mobilerun's is a hosted service that needs an account.

## Tools

| Tool | Version | Licence | Output counted |
| --- | --- | --- | --- |
| [DroidPath](https://github.com/V0val0x/DroidPath) | 2.6.0, commit `7c0b1db` | MIT | full answer of `android_get_ui_tree`; full answer of `android_wait_for` with `include_screen: true`, which reads the screen without changing it |
| [agent-device](https://github.com/callstack/agent-device) | npm `agent-device` 0.22.10, `9d06760` | MIT | text of the MCP tool `snapshot`, default and with `interactiveOnly: true` |
| [Android-MCP](https://github.com/CursorTouch/Android-MCP) | PyPI `android-mcp` 0.3.0, `81ac6bd` | MIT | text of the MCP tool `Snapshot` |
| [mobile-mcp](https://github.com/mobile-next/mobile-mcp) | npm `@mobilenext/mobile-mcp` 1.0.23, `ff0f985` | Apache-2.0 | text of the MCP tool `mobile_list_elements_on_screen` |
| [Mobilerun](https://github.com/droidrun/mobilerun), formerly DroidRun | PyPI `mobilerun` 1.0.0, `5b93756`, Portal app 0.8.2 | MIT | `mobilerun device screen ui` without the indentation and the last line the command adds for people |
| [uiautomator2](https://github.com/openatx/uiautomator2) | PyPI `uiautomator2` 3.15.2 | MIT | `u2cli dump-hierarchy` |
| `uiautomator dump` | Android 13 | part of Android | the XML file |

All of them can also take screenshots. None was counted here: every output above is text only. agent-device,
mobile-mcp and uiautomator2 copy a helper to the device by themselves; Mobilerun needs its Portal app installed
and its accessibility service switched on.

## Method

- **Device**: the Android 13 emulator of AndroidWorld, 1080 x 2400, no personal data.
- **Same screen**: each screen was opened once and read by all tools in turn without leaving it. A raw dump
  before the first tool and one after the last had the same labels and the same interactive elements on all 14
  screens (digits aside, because the clock moves).
- **Tokens**: counted with tiktoken, `o200k_base` and `cl100k_base`. These are stand-ins. The tokenizer of the
  model you use will give other numbers, and Claude's is not public. Characters divided by 4 is the usual rough
  estimate; it overstates Android-MCP, whose table is padded with spaces.
- **Interactive elements** are the clickable, checkable, scrollable and editable nodes of the raw dump. One counts
  as kept if the tool lists an element with the same box, the same centre, or a centre where a tap reaches it.
  agent-device prints refs without coordinates; their positions came from its JSON output for the same snapshot,
  and only the text was counted.
- **Labels** are the distinct texts and descriptions in the raw dump, clock times left out.
- **Repeat**: a first full pass the same day gave averages within 1% of these for every tool.

## Limits

- 14 screens, mostly Settings and stock apps, one device, one language. Other apps will shift the numbers, and
  the gap between agent-device and DroidPath is small enough to depend on the choice of screens.
- One description of one screen is not the cost of a task. That also depends on how many steps the agent needs,
  which this page does not measure.
- DroidPath's `include_screen` text comes with an action. Reading a screen without acting means either
  `android_wait_for`, as here, or the much larger `android_get_ui_tree`.
- Recall is measured against `uiautomator dump`, so anything that dump misses is not scored.
- We wrote DroidPath and this test. The scripts, the exact commands and every recorded output are in
  [`benchmarks/compare_tools`](../benchmarks/compare_tools/README.md); corrections are welcome.

## v2.8.0 updates (measured 2026-12-28)

Source log: [`benchmarks/compare_tools/results/2026-12-28-v280-metrics.json`](../benchmarks/compare_tools/results/2026-12-28-v280-metrics.json) (release `target/release/droidpath-mcp`, `tiktoken` `o200k_base` / `cl100k_base`).

### Tool definition size (compact JSON)

| Tool / toolset | Tools | Tokens (`o200k`) | Tokens (`cl100k`) | Bytes |
| --- | ---: | ---: | ---: | ---: |
| Android-MCP (2026-12-23 baseline) | 14 | 1,293 | — | — |
| **DroidPath `v2.8.0 --toolset minimal` (Anthropic)** | 7 | **1,407** | **1,355** | 6,468 |
| **DroidPath `v2.8.0 --toolset minimal` (OpenAI)** | 7 | **1,442** | **1,397** | 6,671 |
| DroidPath `v2.6.0` (2026-12-23 baseline) | 15 | 5,850 | — | — |
| mobile-mcp (2026-12-23 baseline) | 36 | 6,904 | — | — |
| DroidPath `v2.8.0 --toolset full` (Anthropic) | 17 | 7,752 | 7,559 | 36,381 |
| DroidPath `v2.8.0 --toolset full` (OpenAI) | 17 | 7,837 | 7,661 | 36,874 |
| agent-device (2026-12-23 baseline) | 65 | 27,190 | — | — |

Switching to `--toolset minimal` cuts DroidPath's schema payload by **5.4×** vs full 17 tools (`7,837 → 1,442` OpenAI `o200k`), making it **4.8× smaller** than `mobile-mcp` and **18.9× smaller** than `agent-device`.

### `screen_diff` delta mode (calculated on the 14 recorded 2026-12-23 screens)

Using the `+`/`-` line-delta format on the 14 recorded `droidpath-screen` texts (calculated offline, not a live device run):

- Full screen text average: **`259.9` `o200k` tokens** (`259.4` `cl100k`).
- Unchanged screen (`screen_diff: (unchanged)`): **`7` `o200k` tokens**.
- Single-line toggle/state change average across all 14 screens: **`42.9` `o200k` tokens** (`41.6` `cl100k`) — e.g. `calendar_month` drops from `650` to `36` tokens.

`android_batch_actions` is also included in the `full` toolset to combine sequential taps/inputs into a single MCP round-trip; live end-to-end task savings will be recorded during the next paid benchmark run (see [`benchmarks/READY_TO_RUN.md`](../benchmarks/READY_TO_RUN.md)).
