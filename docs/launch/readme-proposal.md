# README improvement proposal (EN and RU)

Status: proposal only. `README.md` and `README_RU.md` are not edited here. The next step applies this outline. Every fact below names the file it comes from. `scripts/check_claims.py` runs on both READMEs: any `ms` number needs a link to `benchmarks/` or `docs/benchmarks.md` in the same paragraph, row or list item.

Hard rules for the editor:

- No "top", "best", "first" or "state of the art" anywhere. The comparison claim goes only into the slot in section 6, and only if the owner's session fills it with data.
- No AndroidWorld percentage without the caveat in section 7.
- The current READMEs are already honest and short. Keep the "What it is not good at" section; it is the strongest trust signal.

## Outline (same structure in both languages)

### 1. Opening screen (header, one sentence, badges, one image)

- Keep the header picture, the one-sentence promise and the badge row as they are.
- Sentence to keep: "Let your AI agent use an Android phone. ... stops before anything is paid, sent or deleted. No root, MIT license." (README.md, line under the title)
- Add one line under the badges naming the three parts: Rust server, Kotlin helper on the phone, Python SDK and CLI. Source: docs/guide.md, "What is in the box".
- Show the 60 second video link right under the first image (the release asset link already exists in the README nav). The recorded video is described in `docs/launch/video-script-60s.md`.

### 2. 30-second demo

- Keep `assets/demo-maps.gif` with its caption "Scripted run ... on an Android emulator" (README.md).
- Add the three-call text version next to it: `android_launch_app("com.android.settings")`, `android_explore_and_click("Battery")`, `android_get_ui_tree()`. Source: CLAUDE.md, "Connect my Android device and run a demo", step 4.
- Add the safety frame as a second image or a short block showing a `requires_confirmation` result (record it from the video, shot 36-48 in video-script-60s.md).

### 3. Install

- Keep the one-line installer, the "read it first" warning (it is a script piped into a shell) and the collapsed Windows, npm, Python and Companion options (README.md, "Try it").
- Keep the prompt "Open Settings on my phone, go to Battery and tell me the charge level" and the `npx -y droidpath doctor` / `doctor --fix` line.
- Add a one-line prerequisites list: adb, Android 8.0+, USB or wireless debugging, no root (docs/guide.md, Prerequisites).

### 4. Why DroidPath (three points, as now)

Use the three points from "How it works": names not pixels, remembered routes, stops when it matters (README.md). Facts to cite:

- Screen read 37.68 ms against 704.4 ms for a PNG screenshot over adb on a Pixel 10a, with the log link `benchmarks/logs/agentic_live_2026-12-08.json` and `docs/benchmarks.md` in the same paragraph (already how the README does it).
- Compact tree format: about 8 times smaller than JSON on 14 measured app screens (CHANGELOG.md, Unreleased). Add once released.
- 15 tools (docs/guide.md, "Standardized Agent Tool Surface").
- Routes: `shadow_graph.json` persists screens and edges (docs/comparison.md).
- Modeled cost comparison (1 call and 39 tokens against 4.2 calls and 7,673 tokens) only with the word "modeled" next to it and a link to docs/benchmarks.md section 4.

### 5. Safety

A short section of its own (today it is one bullet). Facts:

- Payments, transfers, sends and deletes return `requires_confirmation`, raw coordinates included; `confirmed: true` only after a person approves (docs/guide.md, "Safety in plain words").
- `FLAG_SECURE` screens return `secure_screen_active`; screenshots are blocked there.
- Password fields are masked on the device; card numbers and one-time codes are removed before saving (CLAUDE.md, rule 6; docs/guide.md trace section).
- Honest limits from the same guide: hazard words cover English and Russian only; buttons without a label cannot be recognised; coordinates cannot be judged without a fresh tree.
- Link the audit of open gaps: docs/audit-2026-12-23.md (open items O1, O5, O6).

### 6. Comparison (honest)

- Table with a short intro: "which layer you need, not which project is best" (docs/comparison.md). Use its rows for mobile-mcp, Droidrun, Maestro, Appium, with "Not verified" where the sources do not say.
- Keep "Pick another tool when" (iOS, test suites, existing Appium code, canvas apps) before "Pick DroidPath when". It builds trust.
- After the table put the slot, and nothing else until data exists:

<!-- CLAIM-SLOT: token comparison result goes here -->

### 7. Benchmarks, with caveats

Keep the current "Proof on a public benchmark" bullet (0 of 20, published, then found invalid). Add a small block under it:

- Pilot on the project's own harness, not the AndroidWorld leaderboard: 18 of the 116 task templates (the simpler ones that can be scripted), same model in both arms (claude-sonnet-5-5), one seed, one emulator image.
- DroidPath 50 of 54 episodes, screenshot agent (M3A) 46 of 52. Estimated cost per episode about $0.04 against about $0.34 (token-count estimates, not a bill). The success difference is not statistically distinguishable. Source: docs/benchmark-estimate.md.
- Scripted policies pass 53 of 54 on the emulator (54 of 54 earlier); this is not an agent score (benchmarks/androidworld/RESULTS_scripted.md, docs/benchmark-estimate.md).
- Harder probe: 4 of 7 valid episodes, one per template; too small to be a rate (docs/benchmark-estimate.md).
- Say plainly that the official AndroidWorld table is archived and that no placement is claimed (docs/real-run-decision.md).
- Do not put the expected full-suite range (55 to 70%) in the README; it is a judgment, not a result.
- Do not add the "Appium XML 735 times more expensive" figure from docs/benchmarks.md; it is a model output, and the page itself says so.

### 8. Roadmap

Only items already stated in the repository:

- A full AndroidWorld pass over all 116 templates, capped, gate on (docs/real-run-decision.md, "What I would do next"; subject to the owner's decision).
- MobileWorld adapter (stubs exist in `benchmarks/mobileworld`; docs/real-run-decision.md).
- Open audit items O1 to O13 (docs/audit-2026-12-23.md): ENTER blocked while the keyboard is open, typed text kept in `shadow_graph.json`, relay pings, and others.
- Slider value exposed by the daemon (docs/benchmark-estimate.md, addendum).
- Good first issues for contributors (docs/good_first_issues.md).

### 9. Footer

Keep "Help out", the star sentence (one, calm), CONTRIBUTING, security policy, MIT.

## Russian README

Same nine sections in the same order. Rules:

- Keep the current voice of `README_RU.md` (plain, no hype). Translate new blocks from the English text, do not rewrite the old ones.
- Decimal commas and the thin-space style used in the file: "37,68 мс", "704,4 мс". The `ms` rule applies to "мс" too, so the log link must sit in the same paragraph.
- Keep the same caveat sentence for the pilot: "на собственном стенде, 18 из 116 шаблонов, одна модель в обеих группах, это не таблица лидеров".

## Checks before merging

1. `python3 scripts/check_claims.py README.md README_RU.md`
2. Grep both files for the banned words: `grep -niE "top-?1|best|first place|state of the art|лучший|первое место" README.md README_RU.md` (a hit is allowed only in "good first issues" and similar fixed phrases).
3. Every number in the new text has a source in the "Source" lines above.
