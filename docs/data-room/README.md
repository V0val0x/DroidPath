# Data room (template)

Purpose: have the evidence a buyer or investor asks for in one place, before anyone asks. Fill each item with a link or file; leave "TODO" where it does not exist yet. Never write a number here without its source.

## 1. Product
- [ ] README, architecture overview, tool schemas (`schemas/anthropic-tools.json`)
- [ ] Release history and changelog
- [ ] Verified benchmarks: raw logs and commands (see `benchmarks/`). Currently: Pixel 10a measurement 0.32 ms vs 2,423.9 ms (single device, self-measured). AndroidWorld: not yet run.

## 2. Usage (all TODO, fill from real data)
- [ ] GitHub stars, forks, clones, unique visitors (Insights, export monthly)
- [ ] npm / PyPI / registry downloads per week
- [ ] Number of external issues and PRs, median time to first response
- [ ] Known production users (with written permission) and testimonials

## 3. Legal
- [ ] LICENSE (MIT), third-party licenses list (`cargo deny`, `license-checker` output)
- [ ] Contributor policy (DCO or CLA decision), confirmation that all code is original or properly licensed
- [ ] Trademark and domain ownership, package-name ownership on each registry
- [ ] Privacy statement: what is collected (default: nothing), PII scrubbing behaviour

## 4. Security
- [ ] SECURITY.md and disclosure process
- [ ] Dependency audit output, threat model for the daemon and relay
- [ ] Description of the safety gates and their tests

## 5. Operations and bus factor
- [ ] Who can release, who holds registry and domain credentials (store in a password manager, never in the repo)
- [ ] Runbook: build, test, release, rotate keys
- [ ] Second maintainer or documented handover plan

## 6. Commercial (only if a paid layer exists)
- [ ] Pricing, customer list, revenue by month, churn, support load
- [ ] Hosted infrastructure cost per device-minute
