# Dependency audit

Last run: 2026-12-22, `cargo audit` 0.23.0 (cargo-audit-audit).
Advisory database: RustSec, 1683 advisories, fetched on the run date.
Lockfile: `Cargo.lock`, SHA-256
`6dbcc3c50e948757cf5aeec7b8ff2c200646afe5f2dcfb7aa0a7dcd532811aee`
(480 crate dependencies).

Result: 4 vulnerabilities and 7 warnings. Exit status was an error.
Nothing was fixed or ignored in this change. `Cargo.lock` is untouched.

## Vulnerabilities

| Advisory | Crate | Version | Title | Fix |
| --- | --- | --- | --- | --- |
| RUSTSEC-2026-0650 | serde_json | 1.0.154 | Parsing `Value` from untrusted input can overflow stack | >=1.0.157 |
| RUSTSEC-2026-0649 | serde_json | 1.0.154 | Deserializing `RawValue` from Map skips JSON validation | >=1.0.157 |
| RUSTSEC-2026-0659 | serde_json | 1.0.154 | Deserialization of `bool` in a map key can produce non-UTF-8 error message | >=1.0.156 |
| RUSTSEC-2026-0592 | url | 2.5.8 | Stack overflow in `Url::origin()` on nested `blob:` URLs | >=2.5.9 |

Next step: `cargo update -p serde_json -p url`, then rerun tests and this audit.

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
