# Hardening and DX plan after 2.6.0

Branch: `feat/hardening-2.6.x`. Goal: reliability, tests, supply-chain hygiene and docs. No paid LLM calls, no benchmark runs, no releases, no version bumps.

## Global Constraints

- No mention of Claude or Anthropic as an author anywhere (no Co-Authored-By, no "Generated with", no session links). Commit with explicit paths: `git commit -m "..." -- <paths>`. Only commit your own files; the tree holds unrelated uncommitted work (`.gitignore`, `_design-shots/`, `benchmarks/androidworld/runs/`, `examples/`, `repomix-output.xml`, `benchmarks/local_llm_eval/`).
- Do not push, do not touch versions (use no manual version edits), do not run benchmarks or any command that calls a paid LLM API, do not touch a real phone.
- Check before commit: `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace` for Rust changes; `node --test` in `packages/droidpath-cli` for CLI changes; `python3 scripts/check_claims.py` for docs. English text, short sentences, no marketing claims without a source.
- Never print or commit secrets or real device serials.

## Task 1: Docs refresh (SECURITY.md, GOVERNANCE.md, release process)

Files: `SECURITY.md`, new `GOVERNANCE.md`, `docs/release-process.md`.
- `SECURITY.md` supported-versions table is stale (lists 2.5.x as active). Make 2.6.x active, 2.5.x upgrade, older unsupported. Add a "Reporting" section with a response-time policy (acknowledge in 3 business days, status update in 14 days) if no such section exists; keep existing guarantees untouched.
- `GOVERNANCE.md`: single maintainer today, decision process, how to become a maintainer, release authority stays with the maintainer, DCO/CLA is an open question (do not decide it).
- `docs/release-process.md`: document the real process by reading `scripts/release.sh` (verify, version bump guard, artifacts). Do not invent steps.
Done when: files exist, `python3 scripts/check_claims.py` passes, links resolve.

## Task 2: Supply-chain audit config

Files: new `deny.toml`, `.github/workflows/ci.yml` (add a non-blocking-for-advisories-but-blocking-for-licenses job), new `docs/security-audit.md`.
- `deny.toml` for cargo-deny: licenses allow-list covering what `cargo metadata` shows for this workspace (MIT project), advisories, bans (multiple versions = warn), sources (crates.io only).
- Run `cargo audit` locally (installed) and record the real result in `docs/security-audit.md` with the date and the lockfile hash. Do not hide findings; list them with their advisory IDs.
- CI: add a job that runs `cargo deny check` using `EmbarkStudios/cargo-deny-action` pinned by tag.
Done when: `deny.toml` parses (`cargo metadata` license list matches the allow-list; if cargo-deny is not installed say so in the report), doc has the real audit output summary.

## Task 3: `droidpath doctor --fix`

Files: `packages/droidpath-cli/src/index.mjs` (and new helper module if it keeps the file readable), `packages/droidpath-cli/test/cli.test.mjs`, `packages/droidpath-cli/README.md`.
- `doctor` already reads and reports. Add `--fix`: only safe, reversible fixes: start the adb server when adb exists but no server runs, set up `adb forward` for the daemon port when a device is present and the daemon answers on device but not locally, and print the exact command for anything else (install adb, enable USB debugging, install the Companion). Never install packages, never change device settings, never pass `confirmed`.
- Without `--fix` behaviour and output stay byte-identical to today.
- Tests with a mocked adb/io (the file already has an `io` injection pattern): fix applied, fix not needed, adb missing prints guidance, no-device case.
Done when: `node --test` in `packages/droidpath-cli` passes with the new tests.

## Task 4: Test gaps for launch_app, wait_for, set_slider

Files: `crates/droidpath-core/tests/*` (new file ok), `packages/droidpath-sdk-python/tests/*`.
- From `docs/AGENT_SYNC.md` handoff 1.1: a Rust test for `set_slider` and dedicated Python tests for all three tools were missing. First check what exists now, then add only what is missing: success path, bad arguments (empty package, negative timeout, fraction outside 0..1), timeout path for `wait_for`, and the hazard gate where relevant. Use the existing mock daemon helpers, no device.
- If a test exposes a real bug, fix it in the smallest way and say so in the report.
Done when: new tests pass and fail when the behaviour under test is broken (state how you checked).

## Task 5: JUnit XML export for traces

Files: `crates/droidpath-core/src/mcp/` (new module next to `trace_report`), `crates/droidpath-mcp/src/main.rs`, tests, `schemas/` only if a schema fits, docs line in `README`-adjacent docs (`docs/guide.md`).
- Add `droidpath-mcp trace junit <file.jsonl> [--out <file.xml>]` producing JUnit XML: one `testsuite` per trace, one `testcase` per tool call, `failure` for error results, `skipped` for requires_confirmation / secure_screen_active, time in seconds. XML must be escaped; trace content is already redacted, never add raw fields beyond tool name, status, and a short message.
- Reuse `load_trace_with_stats`. Same file permission rule as `write_report`.
Done when: unit tests cover escaping, failure, skipped, empty trace; `cargo test --workspace` and clippy pass; usage text updated.
