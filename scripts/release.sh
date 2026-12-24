#!/usr/bin/env bash
# DroidPath release helper.
#
# Keeps the release version in sync across every location it lives in and
# guards against drift, mirroring the checks enforced by
# crates/droidpath-core/tests/version_consistency_tests.rs:
#
#   Cargo.toml [workspace.package]      (inherited by all Rust crates)
#   packages/droidpath-cli/package.json (Node.js CLI)
#   apps/droidpath-desktop/package.json (Tauri v2 Desktop HUD frontend)
#   apps/droidpath-desktop/src-tauri/tauri.conf.json
#   server.json                         (MCP Registry manifest + checksumsUrl)
#   android-daemon/build.gradle.kts      (Kotlin daemon, feeds DaemonVersion)
#   packages/droidpath-sdk-python/pyproject.toml (Python SDK)
#   packages/droidpath-sdk-python/src/droidpath/__init__.py (Python SDK runtime)
#   packages/droidpath-sdk-python/src/droidpath_computer_use/__init__.py (computer-use runtime)
#
# Usage:
#   scripts/release.sh bump <version>   Rewrite all version locations.
#   scripts/release.sh verify            Run the version drift guard tests.
#   scripts/release.sh tag <version>     Create an annotated tag (requires a clean tree).
#   scripts/release.sh publish <version> Push main + tag, triggering the GitHub Release workflow.
#
# A CHANGELOG.md entry (## [<version>] - <date>) is required by `verify` and
# must be written by hand before tagging.

set -euo pipefail

die() { echo "release.sh: $*" >&2; exit 1; }

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
  exit 1
}

valid_version() {
  [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
}

# Portable in-place sed (BSD + GNU).
sed_i() {
  sed -i.bak "$1" "$2"
  rm -f "$2.bak"
}

require_clean_tree() {
  [[ -z "$(git status --porcelain)" ]] || die "working tree is not clean; commit or stash first"
}

root="$(git rev-parse --show-toplevel 2>/dev/null)" || die "not inside the DroidPath git repository"
cd "$root"

cmd="${1:-}"
version="${2:-}"

case "$cmd" in
  bump)
    valid_version "$version" || die "bump requires a semantic version like 2.4.0 (got: '$version')"
    [[ -f Cargo.toml ]] || die "Cargo.toml not found"

    sed_i '/^\[workspace\.package\]/,/^version =/ s/^version = ".*"/version = "'"$version"'"/' Cargo.toml
    sed_i 's/"version": "[0-9]*\.[0-9]*\.[0-9]*"/"version": "'"${version}"'"/' packages/droidpath-cli/package.json
    sed_i 's/"version": "[0-9]*\.[0-9]*\.[0-9]*"/"version": "'"${version}"'"/' apps/droidpath-desktop/package.json
    sed_i 's/"version": "[0-9]*\.[0-9]*\.[0-9]*"/"version": "'"${version}"'"/' apps/droidpath-desktop/src-tauri/tauri.conf.json
    sed_i 's/"version": "[0-9]*\.[0-9]*\.[0-9]*"/"version": "'"${version}"'"/' server.json
    sed_i 's#/releases/download/v[0-9.]*/checksums.txt#/releases/download/v'"${version}"'/checksums.txt#' server.json
    sed_i 's/^version = ".*"/version = "'"${version}"'"/' android-daemon/build.gradle.kts
    sed_i 's/^version = "[0-9]*\.[0-9]*\.[0-9]*"/version = "'"${version}"'"/' packages/droidpath-sdk-python/pyproject.toml
    sed_i 's/__version__ = "[0-9]*\.[0-9]*\.[0-9]*"/__version__ = "'"${version}"'"/' packages/droidpath-sdk-python/src/droidpath/__init__.py
    sed_i 's/__version__ = "[0-9]*\.[0-9]*\.[0-9]*"/__version__ = "'"${version}"'"/' packages/droidpath-sdk-python/src/droidpath_computer_use/__init__.py

    echo "Bumped all version locations to ${version}."
    echo "Next: add a '## [${version}] - <date>' entry to CHANGELOG.md, then run scripts/release.sh verify."
    ;;

  verify)
    cargo test -p droidpath-core --test version_consistency_tests
    # The jar bundled in the npm package must carry the release version: the server refuses to
    # deploy a daemon whose version differs. (2.7.0 shipped a 2.6.0 jar because it was built before the bump.)
    current="$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)"
    jar="packages/droidpath-cli/assets/android-daemon.jar"
    unzip -p "$jar" classes.dex | python3 -c 'import sys; v = sys.argv[1].encode(); sys.exit(0 if bytes([len(v)]) + v + b"\0" in sys.stdin.buffer.read() else 1)' "$current" \
      || die "$jar does not carry version $current; run android-daemon/scripts/build-dex.sh and npm --prefix packages/droidpath-cli run sync-daemon"
    echo "Version locations are in sync; CHANGELOG entry present; bundled daemon jar is $current."
    ;;

  tag)
    valid_version "$version" || die "tag requires a semantic version like 2.4.0 (got: '$version')"
    require_clean_tree
    ! git rev-parse -q --verify "refs/tags/v${version}" >/dev/null \
      || die "tag v${version} already exists"
    git tag -a "v${version}" -m "DroidPath v${version}"
    echo "Created annotated tag v${version}. Run scripts/release.sh publish ${version} to trigger the release."
    ;;

  publish)
    valid_version "$version" || die "publish requires a semantic version like 2.4.0 (got: '$version')"
    git rev-parse -q --verify "refs/tags/v${version}" >/dev/null \
      || die "tag v${version} does not exist; run scripts/release.sh tag ${version} first"
    git push origin main
    git push origin "v${version}"
    echo "Pushed main + v${version}. The Release DroidPath workflow is now building and publishing the GitHub Release."
    ;;

  *)
    usage
    ;;
esac
