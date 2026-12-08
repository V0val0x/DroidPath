# Governance

DroidPath is MIT licensed and will stay that way. This file describes how decisions are made so that contributors and adopters know what to expect.

## Roles

- Maintainer: V0val0x. Final say on scope, releases and security reports.
- Contributors: anyone with a merged change. Listed in the git history.
- Additional maintainers: invited after sustained, reviewed contributions (suggested bar: five merged non-trivial PRs and a review track record). Having more than one maintainer is a stated goal, not yet a fact.

## Decisions

- Small changes: one maintainer approval.
- Public interface changes (MCP tool names, schemas, SDK API): an issue first, at least seven days for comment, documented in the changelog.
- Releases only through `scripts/release.sh`; versions follow semver.

## Commitments

- The core stays free: the nine MCP tools, local A* routing, Python SDK, computer-use adapter, self-host relay and Companion app remain MIT.
- Any future paid offering is a separate hosted service or add-on and does not remove existing free features.
- Security reports go through a private channel described in SECURITY.md; the safety gates (`requires_confirmation`, `secure_screen_active`) are not weakened for convenience.

## Conduct

Be respectful. Maintainers may remove comments or restrict participation for abuse.

## Changing this document

By pull request, with maintainer approval and seven days for comment.
