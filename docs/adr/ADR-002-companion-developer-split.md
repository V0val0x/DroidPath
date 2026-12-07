# ADR-002: Companion and developer tool split

- Status: Accepted
- Date: 2026-12-07
- Related: [ADR-001](ADR-001-droidpath-companion-architecture.md),
  [Companion roadmap](../companion/roadmap.md)

## 1. Context and personas

DroidPath serves two groups with almost nothing in common:

| | Developer persona | Consumer persona |
| --- | --- | --- |
| Has | A computer, adb, a terminal, MCP clients and agents | An Android phone |
| Wants | Scriptable device control for agents | Tap a button and have the phone do a thing |
| First run today | Install script, `droidpath-mcp doctor`, connect an agent | Not possible; there is no app |
| First run, target | Unchanged: install script, `doctor`, connect an agent | Install APK, pair Shizuku once, run a recipe |

The two first-run experiences must never contaminate each other. A consumer
should never see a port number; a developer should never see a recipe card.
The rest of this ADR defines the split as rules that can be checked rather than
as intent.

## 2. The eight rules

1. **CLI/MCP/SDK never require the Companion.** `droidpath-mcp doctor` must not
   warn when the app is absent; the adb deploy path stays a first-class flow.
   *Enforcement:* doctor test suite asserts no Companion dependency.
2. **No protocol forks.** The Companion speaks the same NDJSON daemon protocol
   on the same loopback endpoint, and the same MCP tool surface over the relay
   (Wi-Fi) as the adb-launched daemon. *Enforcement:* the app links against the
   same daemon sources (composite build, ADR-001 section 5); no private framing
   exists to fork.
3. **One core.** All routing in `droidpath-core`, all on-device behavior in
   `android-daemon`; the app contains UI only. *Enforcement:* review checklist
   rejects engine logic in `android-app/`.
4. **CI interop matrix is a gate.** Every protocol-touching PR runs a matrix of
   SDK against MCP server against daemon against Companion. *Enforcement:* CI
   job; red matrix blocks merge.
5. **Semver and deprecation policy.** Protocol-breaking changes require a major
   version bump, an explicit daemon protocol version bump in the same PR, and a
   one-release deprecation window. *Enforcement:* version fields and the
   compatibility matrix are reviewed together; a bump without a matrix update
   fails CI.
6. **Developer-mode bridge.** The app ships a Developer-mode screen (relay URL,
   device token, QR code) so one phone and a laptop are enough.
   *Enforcement:* shipped as part of the phase 2 definition of done.
7. **Separate release trains.** droidpath core/SDK/CLI releases and Companion
   releases are cut independently; each Companion release publishes the daemon
   and protocol versions it was tested against. *Enforcement:* release notes
   template includes the compatibility matrix row.
8. **No terminal UI in the app, no app UI in the CLI.** The Companion never
   renders a command line; the CLI never grows recipe cards or onboarding
   wizards. *Enforcement:* review checklist on both sides.

## 3. Documentation split

Target layout:

```
docs/            platform: architecture, ADRs, relay, benchmarks, security
docs/dev/        CLI, MCP server, SDK, computer-use adapter user guides
docs/companion/  Companion app: roadmap, setup, recipes, FAQ
```

- `docs/getting-started.md` and `docs/integrations.md` are developer guides
  and move under `docs/dev/` at the next landing-page rebuild; existing links
  keep resolving through redirects so nothing breaks for current readers.
- `docs/companion/` starts with the roadmap and gains setup and recipe pages
  as phases 1-2 land.
- The landing page (`docs/index.html`) gets two doors at the top: **For
  developers** (install script, MCP, SDK) and **For everyone** (Companion APK,
  Shizuku pairing, recipes). Two audiences, two visible paths, one repository.

## 4. Versioning

- **droidpath core, CLI, MCP server, and Python SDK share one release
  version**, read from the workspace `Cargo.toml`. Today that version is
  **2.4.0**. This does not change; the Companion does not join this train.
- **The Companion has its own version line**, starting at 1.0.0 at the phase 2
  MVP, and is pinned to a published compatibility matrix:

  | Companion | Daemon protocol | Tested with droidpath |
  | --- | --- | --- |
  | 1.0.0 | as shipped in phase 1 | 2.4.x |

  Each Companion release adds one row. A droidpath release that breaks the
  tested pairing is a major bump and comes with a Companion update in the same
  window; anything less is additive and needs no Companion release.

## 5. Consequences

- The developer experience is frozen as a guarantee, not frozen in place:
  CLI/MCP/SDK keep evolving on their own release train with the interop matrix
  as the only coupling.
- The compatibility matrix becomes release documentation that must be
  maintained per Companion release; the cost is one table row per release.
- The two-door landing page forces an explicit positioning decision (developer
  platform first, consumer app second) that future marketing must respect.
