# Dependency audit

Last run: 2026-12-22, `cargo audit` 0.23.0.
Advisory database: RustSec, 1683 advisories, fetched on the run date.
Lockfile: `Cargo.lock`, SHA-256
`87d202ff982a021793997244da633af5c32caff8946ad1199fb647429f6ea85a`
(480 crate dependencies).

Result: 0 vulnerabilities and 7 warnings.

The first run (lockfile SHA-256 `6dbcc3c5...1aee`) found 4 vulnerabilities:
`serde_json` 1.0.154 (RUSTSEC-2026-0650, -0649, -0659) and `url` 2.5.8
(RUSTSEC-2026-0592). `cargo update -p serde_json -p url` moved them to
`serde_json` 1.0.157, `url` 2.5.9 and `form_urlencoded` 1.2.3. After that,
`cargo audit` reports no vulnerabilities, and `cargo test --workspace` passes.

## Warnings

| Advisory | Crate | Version | Kind | Fix |
| --- | --- | --- | --- | --- |
| RUSTSEC-2026-0543 | chrono | 0.4.45 | unmaintained | none available |
| RUSTSEC-2024-0370 | proc-macro-error | 1.0.4 | unmaintained | none available |
| RUSTSEC-2024-0429 | glib | 0.18.5 | unsound (`VariantStrIter`) | >=0.20.0 |
| none listed | pin-project-lite | 0.2.17 | yanked | |
| none listed | serde | 1.0.229 | yanked | |
| none listed | serde_core | 1.0.229 | yanked | |
| none listed | serde_derive | 1.0.229 | yanked | |

`glib` and `proc-macro-error` most likely come in through the Tauri desktop
HUD dependency tree. This was not traced.

## Policy and CI

`deny.toml` configures `cargo deny check`:

- Licenses: allow-list of permissive licenses plus MPL-2.0. The list was checked
  against `cargo metadata` for every crate in `Cargo.lock`. Every crate has at
  least one allowed alternative. LGPL appears only as an `OR` option.
- Bans: multiple versions of a crate are a warning.
- Sources: crates.io only, no git dependencies.
- Advisories: yanked crates warn.

The `cargo-deny` job in `.github/workflows/ci.yml` runs
`EmbarkStudios/cargo-deny-action@v2.1.5`. Licenses, bans and sources block the
build. Advisories run in a separate leg with `continue-on-error`, so they are
reported but do not block.

`cargo deny` was not installed on the machine that wrote this config, so the
config was validated only as TOML and by a manual license check, not by
`cargo deny` itself. The first CI run is the real check.

## Reproduce

```sh
cargo audit
shasum -a 256 Cargo.lock
```
