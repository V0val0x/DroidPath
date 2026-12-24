# Recipe repair by a small local model

An experiment, not part of any release. A [verified recipe](recipes-benchmark.md) stops when an element it recorded is missing. With `--repair-with`, it asks a small model on the same computer which element on the screen could take the step. A run that then passes is saved as a proposal for a person to review.

Measured on 2026-12-24 and 25 on one Android emulator, with `qwen3:8b` and `gemma3:4b` in Ollama. No cloud model, no cost.

- **With the apps in German, most runs still failed.** 20 of 60 passed with qwen3:8b and 10 of 60 with gemma3:4b. Ten of each were the timer recipe, which passes without repair.
- **The taps were mostly right, the checks were not.** With qwen3:8b the goal was reached in 60 of 60 runs according to adb. In 40 of them the recipe still reported a failure, because its final checks look for English words such as `Wi-Fi=off`. Repair does not touch the checks.
- **A wrong repair did damage.** With a larger font, qwen3:8b put the phone number into the first name field in 3 of 3 runs, and the recipe went on to save the contact. The runs were reported as failed. Without repair the recipe stops before it saves anything.
- **It is fragile.** One small change after the first round took qwen3:8b on the German contact recipe from 10 of 10 to 0 of 10.
- No run in either round reported success while adb disagreed.

## Use

```bash
python -m droidpath run-recipe recipes/verified/contact_add.json --serial emulator-5554 \
  -p first_name=Ada -p last_name=Miller -p phone=+15550100 --repair-with qwen3:8b
```

`--repair-url` names another OpenAI-compatible server; the default is `http://localhost:11434/v1`. Only addresses of this computer are accepted, because the text of the screen is sent there.

What the model can and cannot do:

- It is asked only when the element of a step is missing or ambiguous on a fresh screen, once per step. It is not asked after a gated action or a protected screen.
- It sees the compact text of the screen, the failed step, the goal and the checks. These include the values of the run, such as a name.
- It picks one numbered element of the same kind: a switch for a switch, a text field for a text field. The number and the label must belong together, otherwise the answer is rejected and the run fails as before.
- The step then runs through the normal tools. `requires_confirmation` and `secure_screen_active` stop the run.
- The checks of the recipe decide, unchanged. A recipe without checks is refused.
- After a pass, `<name>.proposed.json` is written next to the recipe, with `repaired_by` (model, date, old and new element). Nothing is overwritten. A person has to compare the two files.

**The safety gate knows English and Russian words only.** On a German screen it may not recognise "Löschen" (delete) or "Bezahlen" (pay), and repair is most useful exactly when the language has changed. Watch such a run, and do not use it where a wrong tap costs something. No run here met the gate; that repaired steps stop there is covered by unit tests with a fake phone.

## First round

"Passed" means that the recipe and the check over adb both say so.

| Change | Model | Passed | 95% interval (Wilson) | Goal reached according to adb |
|---|---|---|---|---|
| Apps in German | none | 2 of 12 | 5 to 45% | 2 of 12 |
| Apps in German | qwen3:8b | 20 of 60 | 23 to 46% | 60 of 60 |
| Apps in German | gemma3:4b | 10 of 60 | 9 to 28% | 50 of 60 |
| Labels renamed | qwen3:8b | 20 of 30 | 49 to 81% | 20 of 30 |
| Labels renamed | gemma3:4b | 15 of 30 | 33 to 67% | 15 of 30 |
| Font size 1.3 | qwen3:8b | 15 of 18 | 61 to 94% | 15 of 18 |

By recipe, as passed / goal reached according to adb:

| Recipe | German, qwen3 (10 runs) | German, gemma3 (10) | Renamed, qwen3 (5) | Renamed, gemma3 (5) | Font, qwen3 (3) |
|---|---|---|---|---|---|
| Wi-Fi off | 0 / 10 | 0 / 10 | 0 / 0 | 5 / 5 | 3 / 3, no repair |
| Bluetooth off | 0 / 10 | 0 / 10 | 5 / 5 | 0 / 0 | 3 / 3, no repair |
| Brightness to minimum | 0 / 10 | 0 / 10 | 0 / 0 | 0 / 0 | 3 / 3, no repair |
| Timer | 10 / 10, no repair | 10 / 10, no repair | 5 / 5 | 5 / 5 | 3 / 3, no repair |
| Stopwatch | 0 / 10 | 0 / 10 | 5 / 5 | 5 / 5 | 3 / 3, no repair |
| Contact | 10 / 10 | 0 / 0 | 5 / 5 | 0 / 0 | 0 / 0 |

"Renamed" is made up: the phone stays in English and the labels in the recipe are replaced by other words, for example "Connected devices" by "Paired devices". The words were chosen before the first run with a model. It shows what repair does when the checks can still hold.

### Answers of the models

| | qwen3:8b | gemma3:4b |
|---|---|---|
| Questions answered | 208 | 195 |
| Rejected: number and label do not belong together | 0 | 20 |
| "Nothing matches" | 5 | 0 |
| On the screen, but the wrong field | 3 | 8 |
| Median time per answer | 0.9 s | 1.0 s |
| Longest answer | 6.7 s | 5.3 s |

The time per answer is short, but a run with repairs took 20 to 45 s in the median for most recipes. Before each question the replay looks several times whether the element appears after all.

What went wrong:

- **Wrong field.** The recorded phone field was missing, or the model overlooked it, and it chose the first name field that the run had just filled. The rule "must be on the screen" does not catch this.
- **Contact with gemma3:4b.** Asked for the Save button, it named a value from the form together with the number of another button. All 15 such answers were rejected.
- **Bluetooth, renamed, gemma3:4b.** It gave the number of "Connected devices" with the label "Bluetooth". Rejected 5 times, although the number was right.
- **Wi-Fi, renamed, qwen3:8b.** It saw no match for "Wi-Fi settings" on a page with the row "Internet".
- **Brightness, renamed.** The search for "Screen settings" had already opened the Display page before it reported that it was not sure. The model then chose the next step's row, and the recipe was one step ahead of itself.

## Second round, after one change

Text fields that the run has already filled are no longer offered. Only the contact recipe was run again.

| Change | Model | First round | Second round | What happened |
|---|---|---|---|---|
| Font size 1.3 | none | not run | 0 of 3 | Stopped at the phone field, nothing saved |
| Font size 1.3 | qwen3:8b | 0 of 3, wrong contact saved | 0 of 5 | Answer rejected at the phone field, nothing saved |
| Font size 1.3 | gemma3:4b | not run | 0 of 5 | Answer rejected at the phone field, nothing saved |
| German | qwen3:8b | 10 of 10 | **0 of 10** | Right field, but labelled `Nachname (EditText)` instead of `Nachname`; rejected |
| German | gemma3:4b | 0 of 10 | 0 of 10 | Phone field now right 10 of 10 times, still fails at Save |
| Labels renamed | qwen3:8b | 5 of 5 | 5 of 5 | |
| Labels renamed | gemma3:4b | 0 of 5 | 0 of 5 | Still fails at Save |

qwen3:8b had the right field in the German runs; the strict comparison refused its spelling. We did not loosen it. With the larger font, 3 of the 5 rejected answers were `Company (EditText)`. A looser comparison would have accepted them and put the phone number into the company field. The recipe checks only the name of the contact, so it could then have reported a success that is wrong.

The first-round numbers above come from the version before this change. The current version was measured on the contact recipe only.

## Method

`benchmarks/repair/run_repair.py` resets the state and reads the result over adb in the same way as the [recipe benchmark](recipes-benchmark.md#method). German is set per app. The larger font is a font scale of 1.3. Language and font were set back after each series.

Setup: Android 13 emulator, Apple M2 Pro with 16 GB, Ollama 0.40.25, temperature 0, thinking switched off. First round at commit 14127d4, second at 71d4ab2. There were no infrastructure faults. A few trial runs before the first round are not counted.

Raw data with every question's outcome and the model's reply: [benchmarks/repair/results/](../benchmarks/repair/results/).

## Limits

- We wrote the tool, the recipes, the renamed labels and the test.
- Six recipes, one emulator, one other language, two models. No physical phone, no app that is laid out differently.
- At temperature 0 the repeats of one recipe give nearly the same answers. They are not independent, so the intervals are too narrow. 10 of 10 says little more than 1 of 1.
- "Goal reached" covers the goal only. It does not show whether a wrong tap changed something else on the way.
- Some repairs may not need a model: tabs and buttons in Clock and Contacts keep their resource id in every language. That was not compared.
- Repair does not scroll, and it does not handle sliders, waits or paths of several taps.
- The text on the screen could try to steer the model. The worst it can do is another visible element of the same kind, which can still be a wrong one.

## Open questions

- Checks that do not depend on the language, such as the stored setting alone, would let the Wi-Fi and Bluetooth recipes pass in German. Letting a model translate the checks would let it decide its own success, so this is left to a person.
- The gate needs words of a language before repair can be recommended for it.
- After a repair, steps that save or send should probably wait for a person.
