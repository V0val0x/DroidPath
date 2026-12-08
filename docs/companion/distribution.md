# Companion distribution

The Companion APK is built by the release workflow on every `v*` tag and
attached to the GitHub Release as `droidpath-companion.apk`. It is an arm64
build (`arm64-v8a`); the native routing library is compiled for that ABI only.

## Channels

| Channel | Status | Signing key | Install source |
| --- | --- | --- | --- |
| GitHub Releases | active | release keystore | release assets |
| Obtainium | active | release keystore | `obtainium.json` at the repository root |
| F-Droid | proposed, not yet listed | F-Droid keys | F-Droid client |
| Google Play | not planned, see ADR-003 | Play App Signing | not available |

Installs from different channels are signed with different keys, so an install
cannot be upgraded in place from one channel to another. Switching means
uninstalling, which deletes recipes, schedules and the screen graph stored in
the app's private directory.

## GitHub Releases

Download `droidpath-companion.apk` from the release page and open it. Android
asks to allow installs from that source. The release is signed when the
`DROIDPATH_KEYSTORE_BASE64` repository secret is set; an asset named
`droidpath-companion-unsigned.apk` means the secret was missing and that build
is not installable without signing it yourself.

## Obtainium

Import `obtainium.json` (Obtainium menu, Import APPs) or add the repository URL
`https://github.com/V0val0x/DroidPath` manually. The app ID is
`com.droidpath.companion` and the asset filter selects
`droidpath-companion.apk`.

Obtainium verifies that the signing certificate stays the same between
updates. If the release key is ever rotated, users have to uninstall first.

## F-Droid

Not listed yet. The inclusion request has not been filed; the text prepared
for it is below. Before filing, the build has to be reproducible on the F-Droid
build server: the daemon JAR comes from the `android-daemon` Gradle build and
the native library from `scripts/build-android-native.sh`, which needs the
Android NDK and `cargo-ndk`. This recipe has not been tested there.

Prepared metadata (draft):

```yaml
Categories:
  - System
License: MIT
AuthorName: V0val0x
SourceCode: https://github.com/V0val0x/DroidPath
IssueTracker: https://github.com/V0val0x/DroidPath/issues
Changelog: https://github.com/V0val0x/DroidPath/blob/main/CHANGELOG.md
AutoName: DroidPath Companion
Description: |-
    Runs saved tap sequences on your own phone, on a schedule or from other
    apps. Reads the screen through the accessibility service. No accounts and
    no network use unless you configure a relay you run yourself.
RepoType: git
Repo: https://github.com/V0val0x/DroidPath.git
Builds:
  - versionName: 0.2.0
    versionCode: 2
    commit: TODO release tag
    subdir: android-app/app
    gradle:
      - yes
    # TODO prebuild steps for android-daemon JAR and the arm64 native library
```

Inclusion request text:

> **App name:** DroidPath Companion
> **Package ID:** com.droidpath.companion
> **Source code:** https://github.com/V0val0x/DroidPath
> **License:** MIT
> **Summary:** Runs saved tap sequences on the user's own phone, on a schedule
> or from Tasker and Home Assistant.
>
> The app uses the AccessibilityService API only for user-initiated automation
> of the user's own device. It has no analytics, no network use unless the
> user configures a self-hosted relay, and no anti-features. The source builds
> the APK with Gradle; the build recipe needs the Android NDK for the Rust
> routing library.

## What the maintainer still has to do

- Create the release keystore and add the four repository secrets
  (`DROIDPATH_KEYSTORE_BASE64`, `DROIDPATH_KEYSTORE_PASSWORD`,
  `DROIDPATH_KEY_ALIAS`, `DROIDPATH_KEY_PASSWORD`).
- File the F-Droid inclusion request once the build recipe works on their
  infrastructure.
- Check `obtainium.json` in the Obtainium app; it has not been tested there.
