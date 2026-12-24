# Release process

Only the maintainer cuts releases (see [GOVERNANCE.md](../GOVERNANCE.md)). This page describes what [`scripts/release.sh`](../scripts/release.sh) and [`.github/workflows/release.yml`](../.github/workflows/release.yml) do. The short version is also in [CONTRIBUTING.md](../CONTRIBUTING.md).

Never edit version strings by hand. Use the script.

## 1. Bump

```bash
scripts/release.sh bump <version>
```

`<version>` must match `MAJOR.MINOR.PATCH`. The script rewrites these locations:

- `Cargo.toml` (`[workspace.package]`, inherited by all Rust crates)
- `packages/droidpath-cli/package.json`
- `apps/droidpath-desktop/package.json`
- `apps/droidpath-desktop/src-tauri/tauri.conf.json`
- `server.json` (version and the `checksumsUrl` tag pin)
- `android-daemon/build.gradle.kts`
- `packages/droidpath-sdk-python/pyproject.toml`
- `packages/droidpath-sdk-python/src/droidpath/__init__.py`
- `packages/droidpath-sdk-python/src/droidpath_computer_use/__init__.py`

## 2. Rebuild the bundled daemon (always, after the bump: the jar carries the version)

```bash
./android-daemon/scripts/build-dex.sh
npm --prefix packages/droidpath-cli run sync-daemon
```

## 3. Changelog and verify

Write the `## [<version>] - <date>` entry in `CHANGELOG.md` by hand. Then run:

```bash
scripts/release.sh verify
```

`verify` runs `cargo test -p droidpath-core --test version_consistency_tests`. This is the version drift guard. It fails if a version location, the `server.json` `checksumsUrl` tag pin, or the changelog entry does not match the compiled release version.

## 4. Commit, tag, publish

Commit the bump and the changelog. Then:

```bash
scripts/release.sh tag <version>
scripts/release.sh publish <version>
```

- `tag` needs a clean working tree. It refuses if `v<version>` already exists. It creates the annotated tag `v<version>`.
- `publish` needs the tag to exist. It pushes `main` and then the tag `v<version>` to `origin`.

## 5. What the tag triggers

Pushing a `v*` tag starts the **Release DroidPath** workflow. Its jobs:

- Build the single-DEX `android-daemon.jar`.
- Build `droidpath-mcp` for macOS (arm64, x86_64), Linux (x86_64, arm64) and Windows (x86_64, arm64).
- Build the Tauri Desktop HUD bundles for macOS, Linux (x86_64, arm64) and Windows.
- Build the Companion APK (signed when the keystore secret is set, otherwise unsigned).
- Gather the artifacts and the installer scripts, generate `checksums.txt` (SHA-256), verify it with `sha256sum -c`, and create the GitHub Release.

Check the workflow run and the release page after publishing. This page does not cover publishing to package registries; follow the workflow file for what it automates.
