//! Pre-release version consistency drift guard.
//!
//! Every release must keep the DroidPath version in sync across the Rust
//! workspace, the Node.js CLI, the Tauri v2 Desktop HUD, the MCP Registry
//! `server.json` manifest, and the Kotlin `android-daemon` build. These
//! locations are maintained by `scripts/release.sh bump <version>` and
//! verified fail-closed here so a forgotten bump can never reach a tagged
//! release.

use std::path::Path;

use serde_json::Value;

fn repo_root() -> &'static Path {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .parent()
        .unwrap()
}

fn read_file(rel: &str) -> String {
    let path = repo_root().join(rel);
    std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("Failed to read {}: {e}", path.display()))
}

/// Extracts the `"version": "X"` value from a JSON manifest.
fn json_version(rel: &str) -> String {
    let raw = read_file(rel);
    let parsed: Value =
        serde_json::from_str(&raw).unwrap_or_else(|e| panic!("{rel} is not valid JSON: {e}"));
    parsed["version"]
        .as_str()
        .unwrap_or_else(|| panic!("{rel} has no string \"version\" field"))
        .to_string()
}

/// Extracts the `version = "X"` value that follows `[workspace.package]` in the
/// root `Cargo.toml` without pulling a TOML parser dependency into the test.
fn workspace_cargo_version() -> String {
    let raw = read_file("Cargo.toml");
    let mut in_workspace_package = false;
    for line in raw.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with("[workspace.package]") {
            in_workspace_package = true;
            continue;
        }
        if in_workspace_package && trimmed.starts_with('[') {
            break;
        }
        if in_workspace_package {
            if let Some(rest) = trimmed.strip_prefix("version") {
                let rest = rest.trim_start();
                if let Some(value) = rest.strip_prefix('=') {
                    let value = value.trim().trim_matches('"');
                    if !value.is_empty() {
                        return value.to_string();
                    }
                }
            }
        }
    }
    panic!("Cargo.toml has no version under [workspace.package]");
}

/// Extracts the `version = "X"` project declaration from the Kotlin daemon
/// Gradle build script.
fn daemon_gradle_version() -> String {
    let raw = read_file("android-daemon/build.gradle.kts");
    for line in raw.lines() {
        let trimmed = line.trim();
        if let Some(rest) = trimmed.strip_prefix("version") {
            let rest = rest.trim_start();
            if let Some(value) = rest.strip_prefix('=') {
                let value = value.trim().trim_matches('"');
                if !value.is_empty() {
                    return value.to_string();
                }
            }
        }
    }
    panic!("android-daemon/build.gradle.kts has no version = \"...\" line");
}

/// Extracts the `version = "X"` project declaration from the Python SDK
/// `pyproject.toml` without pulling a TOML parser dependency into the test.
fn pyproject_version(rel: &str) -> String {
    let raw = read_file(rel);
    let mut in_project = false;
    for line in raw.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with("[project]") {
            in_project = true;
            continue;
        }
        if in_project && trimmed.starts_with('[') {
            break;
        }
        if in_project {
            if let Some(rest) = trimmed.strip_prefix("version") {
                let rest = rest.trim_start();
                if let Some(value) = rest.strip_prefix('=') {
                    let value = value.trim().trim_matches('"');
                    if !value.is_empty() {
                        return value.to_string();
                    }
                }
            }
        }
    }
    panic!("{rel} has no [project] version");
}

#[test]
fn test_all_release_version_locations_are_in_sync() {
    let expected = env!("CARGO_PKG_VERSION");
    assert_eq!(
        workspace_cargo_version(),
        expected,
        "Cargo.toml [workspace.package] version drifted from the compiled crate version"
    );

    let checks = [
        ("server.json", json_version("server.json")),
        (
            "apps/droidpath-desktop/package.json",
            json_version("apps/droidpath-desktop/package.json"),
        ),
        (
            "apps/droidpath-desktop/src-tauri/tauri.conf.json",
            json_version("apps/droidpath-desktop/src-tauri/tauri.conf.json"),
        ),
        (
            "packages/droidpath-cli/package.json",
            json_version("packages/droidpath-cli/package.json"),
        ),
        ("android-daemon/build.gradle.kts", daemon_gradle_version()),
        (
            "packages/droidpath-sdk-python/pyproject.toml",
            pyproject_version("packages/droidpath-sdk-python/pyproject.toml"),
        ),
        (
            "packages/computer-use-adapter/pyproject.toml",
            pyproject_version("packages/computer-use-adapter/pyproject.toml"),
        ),
    ];
    for (location, actual) in checks {
        assert_eq!(
            actual, expected,
            "Version drift detected: {location} reports {actual} while the release version is {expected}. \
             Run scripts/release.sh bump {expected} and retry."
        );
    }
}

#[test]
fn test_server_json_checksums_url_pins_current_release_tag() {
    let expected = env!("CARGO_PKG_VERSION");
    let raw = read_file("server.json");
    let parsed: Value = serde_json::from_str(&raw).expect("server.json is valid JSON");
    let checksums_url = parsed["_meta"]["io.modelcontextprotocol.registry/publisher-provided"]
        ["checksumsUrl"]
        .as_str()
        .unwrap_or_else(|| panic!("server.json is missing the publisher-provided checksumsUrl"));
    let pinned_tag = format!("/v{expected}/checksums.txt");
    assert!(
        checksums_url.ends_with(&pinned_tag),
        "server.json checksumsUrl ({checksums_url}) does not pin the current release tag ({pinned_tag})"
    );
}

#[test]
fn test_changelog_has_entry_for_current_version() {
    let expected = env!("CARGO_PKG_VERSION");
    let changelog = read_file("CHANGELOG.md");
    let heading = format!("## [{expected}]");
    assert!(
        changelog.contains(&heading),
        "CHANGELOG.md has no '## [{expected}]' entry; document the release before tagging"
    );
}

#[test]
fn test_python_runtime_version_markers_match_release() {
    let expected = env!("CARGO_PKG_VERSION");
    for (location, name) in [
        (
            "packages/droidpath-sdk-python/src/droidpath/__init__.py",
            "__version__",
        ),
        (
            "packages/computer-use-adapter/src/droidpath_computer_use/__init__.py",
            "__version__",
        ),
    ] {
        let raw = read_file(location);
        let needle = format!("{name} = \"{expected}\"");
        assert!(
            raw.contains(&needle),
            "{location} does not contain {needle}; release versions drifted"
        );
    }
}
