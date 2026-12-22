# Good first issues

Twelve small, self-contained tasks (those marked done are already merged). Comment on the issue before you start so
two people do not take the same one. Read CONTRIBUTING.md first.

Sizes: S is about 2 to 4 hours, M is about a day, L is two days or more.

## 1. CLI: clear error when adb is missing (done 2026-12-22)

**Goal:** When `adb` is not on PATH, `droidpath start` and `droidpath doctor`
should print an install hint and exit 1 instead of failing inside a subprocess.

**Files to touch:**
- packages/droidpath-cli/src/adb.mjs
- packages/droidpath-cli/test/cli.test.mjs

**Acceptance criteria:**
- A test runs the CLI with a PATH that has no `adb` and asserts the hint and exit code.
- The hint names `adb` and one install command per platform.
- Existing CLI tests still pass with `npm --prefix packages/droidpath-cli test`.

**Size:** S

## 2. CLI: document every doctor check (done 2026-12-22)

**Goal:** `droidpath doctor` checks several things. The README should list each
check, what it inspects and what a failure looks like.

**Files to touch:**
- packages/droidpath-cli/src/index.mjs
- packages/droidpath-cli/README.md

**Acceptance criteria:**
- Every check in the doctor command has one README row: name, input, pass, fail.
- No check is documented that the code does not run.
- Example failure text is copied from the code, not invented.

**Size:** S

## 3. SDK: add an android_wait_for example (done 2026-12-22)

**Goal:** Show how to wait for a label to appear and then disappear, instead of
sleeping or assuming the screen changed.

**Files to touch:**
- packages/droidpath-sdk-python/examples/basic.py
- packages/droidpath-sdk-python/README.md
- packages/droidpath-sdk-python/tests/test_unit.py

**Acceptance criteria:**
- The example calls `wait_for` with a label and a timeout.
- A unit test covers the example against the fake server.
- The README snippet matches the example file.

**Size:** S

## 4. SDK: test macro parameter validation (done 2026-12-22)

**Goal:** `MacroParameter` already rejects bad names. Add tests so the rules do
not regress.

**Files to touch:**
- packages/droidpath-sdk-python/src/droidpath/macros.py
- packages/droidpath-sdk-python/tests/test_macros.py

**Acceptance criteria:**
- Tests for a valid name, a name with a space, an empty name and a required
  parameter with a default.
- Each bad case asserts `MacroValidationError` and the message.
- `pytest packages/droidpath-sdk-python/tests/test_macros.py -q` passes.

**Size:** S

## 5. Core: deterministic A* tie-breaking (done 2026-12-22)

**Goal:** Two routes with the same cost should always return the same path.

**Files to touch:**
- crates/droidpath-core/src/router/astar.rs
- crates/droidpath-core/tests/layer3_tests.rs

**Acceptance criteria:**
- A diamond graph test runs the search 100 times and asserts one path.
- The tie-break rule is written in a comment next to the queue code.
- `cargo test -p droidpath-core` passes.

**Size:** M

## 6. Core: PII regression tests for redact_pii (done 2026-12-22)

**Goal:** Lock down card numbers and OTP codes at string edges, including
adjacent digits, separators and Unicode spaces.

**Files to touch:**
- crates/droidpath-core/src/spatial_graph/hasher.rs
- crates/droidpath-core/tests/privacy_explore_resilience_tests.rs

**Acceptance criteria:**
- Cases for a Luhn-valid card, a Luhn-invalid card-like number, a 6 digit OTP
  and an OTP with spaces.
- Expected output uses `<CARD>` and `<OTP>` exactly.
- No real card number in the fixtures.

**Size:** S

## 7. Benchmarks: record device metadata in the free benchmark (done 2026-12-22)

**Goal:** A free benchmark run should say what it ran on: device model, Android
version and adb version.

**Files to touch:**
- benchmarks/free/free_bench.py
- docs/benchmarks.md

**Acceptance criteria:**
- The JSON result gets `device_model`, `android_version` and `adb_version`.
- Missing adb metadata does not crash the run.
- docs/benchmarks.md lists the new fields and one example command.

**Size:** S

## 8. Claims check: add JSON output (done 2026-12-22)

**Goal:** CI and editors should be able to consume `check_claims.py` output as
JSON without parsing text.

**Files to touch:**
- scripts/check_claims.py
- scripts/test_check_claims.py

**Acceptance criteria:**
- `--json` prints a list of objects with path, line and message.
- Exit code 1 on violations, 0 on a clean run, same as today.
- Tests cover clean input, a forbidden phrase and a latency number without a log link.

**Size:** S

## 9. Schemas: test tool-name parity across the three files (done 2026-12-22)

**Goal:** The checked-in OpenAI, Anthropic and MCP schema files should expose
the same 15 tool names.

**Files to touch:**
- schemas/openai-tools.json
- schemas/anthropic-tools.json
- schemas/mcp-tools.json
- crates/droidpath-core/tests/bridge_mcp_tests.rs

**Acceptance criteria:**
- The test reads all three files, extracts the names and compares the sets.
- Removing one tool from one file makes the test fail with the missing name.
- `cargo test -p droidpath-core` passes on the current files.

**Size:** S

## 10. Companion: localized strings for the audit log

**Goal:** The audit log screen should use string resources in both locales,
not hardcoded English.

**Files to touch:**
- android-app/app/src/main/res/values/strings.xml
- android-app/app/src/main/res/values-ru/strings.xml
- android-app/app/src/main/java/com/droidpath/companion/recipe/AuditLog.kt

**Acceptance criteria:**
- Empty state, title and one action string exist in both locales.
- No user-facing literal remains in AuditLog.kt.
- `./android-app/gradlew :app:assembleDebug` passes.

**Size:** S

## 11. Desktop HUD: keyboard shortcut to fit the graph (done 2026-12-22)

**Goal:** Pressing F should fit the whole graph in the viewport.

**Files to touch:**
- apps/droidpath-desktop/src/graph-view.ts
- apps/droidpath-desktop/src/main.ts
- apps/droidpath-desktop/test/desktop-logic.test.ts

**Acceptance criteria:**
- The fit transform is a pure function and has a unit test.
- F works when no text input has focus.
- `npm --prefix apps/droidpath-desktop test` passes.

**Size:** M

## 12. Relay: reject a wrong device token with a clear error (done 2026-12-22)

**Goal:** A device that connects with the wrong token should get one clear
error, not a retry loop with no reason.

**Files to touch:**
- crates/droidpath-relay/src/lib.rs
- crates/droidpath-relay/src/main.rs
- docs/relay.md

**Acceptance criteria:**
- Token comparison does not short-circuit on the first differing byte.
- A unit test covers a wrong device token and a wrong client token.
- The error message names the token kind, not the expected value.
- docs/relay.md shows the error and the fix.

**Size:** M
