# Governance

## Current model

DroidPath has a single maintainer today: [@V0val0x](https://github.com/V0val0x). The maintainer reviews and merges changes, triages issues and security reports, and owns the roadmap.

## Decision process

- Small changes (bug fixes, docs, tests) go through a pull request and the maintainer's review.
- Larger changes (new tools, protocol changes, new dependencies, changes to the security guarantees in [SECURITY.md](./SECURITY.md)) start as an issue or discussion. The maintainer decides after the discussion.
- Design decisions that are hard to reverse are recorded as an ADR in [`docs/adr`](./docs/adr).
- Contributors can disagree openly. If there is no agreement, the maintainer makes the final call and states the reason in the thread.
- All participants follow the [Code of Conduct](./CODE_OF_CONDUCT.md).

## Becoming a maintainer

There is no fixed quota. The maintainer may invite a contributor who has:

1. A record of merged, high-quality changes over time.
2. Good reviews of other people's work.
3. Shown care for the security and privacy guarantees of the project.

An invited maintainer gets write access after they accept. Maintainers can step down at any time. Access may be removed after long inactivity or a Code of Conduct violation.

## Release authority

Releases stay with the maintainer. Only the maintainer bumps versions, tags, and publishes. The steps are in [docs/release-process.md](./docs/release-process.md). This does not change when more maintainers join, unless this document is updated first.

## Contributor agreement (open question)

The project has no DCO sign-off and no CLA today. Whether to require one is not decided. Contributions are accepted under the repository [LICENSE](./LICENSE). Comments on this are welcome in an issue.

## Changes to this document

Changes to this document go through a pull request and need the maintainer's approval.
