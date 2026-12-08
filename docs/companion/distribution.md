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

`obtainium.json` is an Obtainium export file: a top-level `apps` array whose
entries carry `additionalSettings` as a JSON string. It describes one app:

| Field | Value |
| --- | --- |
| `id` | `com.droidpath.companion` |
| `url` | `https://github.com/V0val0x/DroidPath` (source: GitHub) |
| `apkFilterRegEx` | `^droidpath-companion\.apk$`, the asset name the release workflow publishes |
| `versionDetection` | `false` |

`versionDetection` is off on purpose. Release tags follow the whole repository
(`v2.5.1`) while the app reports its own version (`0.2.0`, versionCode 2).
With detection on, Obtainium compares the tag with the installed `versionName`
and would offer an update forever. With it off, Obtainium tracks the release tag
it installed. If the Companion version is ever aligned with the tags, switch it
back to `true`.

Obtainium verifies that the signing certificate stays the same between
updates. If the release key is ever rotated, users have to uninstall first.
A release without the signing secrets publishes `droidpath-companion-unsigned.apk`,
which the filter does not match, so Obtainium reports no matching asset instead
of offering an unsigned build.

### Owner check (needs a phone with Obtainium installed)

Not run yet; the file was checked against the release asset list, not in the app.

1. Confirm the latest release has the asset:
   `curl -s https://api.github.com/repos/V0val0x/DroidPath/releases/latest | grep '"name": "droidpath-companion'`
   must print `droidpath-companion.apk` (and no `-unsigned` variant).
2. Copy `obtainium.json` to the phone (for example the Downloads folder).
3. In Obtainium open Import/Export, choose Import from file, select the file.
   Expected: the app list shows "DroidPath Companion" without an error. If the
   import fails, add the app by URL instead (step 6) and report the error text,
   since the file format is the part not yet proven.
4. Open the app entry, run the update check. Expected: the latest release tag
   is shown and the APK listed is `droidpath-companion.apk`; nothing else.
5. Install it. Expected: Android asks to allow installs from Obtainium, then
   installs `com.droidpath.companion` (Android 10 or newer, arm64 phone).
6. Fallback path: in Obtainium choose Add App, paste
   `https://github.com/V0val0x/DroidPath`, open Additional Options and set
   "APK filter" to `^droidpath-companion\.apk$`, then add.
7. Check the update state: run "Check for updates" again right after the
   install. Expected: "up to date". If it shows an update for the same tag,
   `versionDetection` is wrong; turn it off in the app's settings and update
   `obtainium.json`.
8. Check updates across a release: after the next `v*` release, Obtainium must
   offer the new version and install over the old one without uninstalling. If
   Android refuses with a signature conflict, the new release was signed with a
   different key than the installed one.
9. Verify what was installed: download `droidpath-companion.apk` and
   `checksums.txt` from the release page and run `sha256sum -c --ignore-missing
   checksums.txt`; then `apksigner verify --print-certs droidpath-companion.apk`
   and keep the certificate SHA-256 to compare after later updates.

## F-Droid

Not listed, and the inclusion request has not been filed. The full submission
kit is in [fdroid-submission.md](fdroid-submission.md): the compliance audit with
the blockers found, the ready `metadata/com.droidpath.companion.yml`, where to
file it, and the request text. Store listing text lives in
`fastlane/metadata/android/` (English and Russian).

The recipe has not been built on F-Droid's buildserver. The daemon JAR comes
from the `android-daemon` Gradle build and the native library from
`scripts/build-android-native.sh` (Android NDK, Rust and the
`aarch64-linux-android` target).

## What the maintainer still has to do

- Create the release keystore and add the four repository secrets
  (`DROIDPATH_KEYSTORE_BASE64`, `DROIDPATH_KEYSTORE_PASSWORD`,
  `DROIDPATH_KEY_ALIAS`, `DROIDPATH_KEY_PASSWORD`).
- Resolve the blockers in [fdroid-submission.md](fdroid-submission.md), test the
  recipe with `fdroid build`, then file the F-Droid request.
- Run the Obtainium owner check above; `obtainium.json` has not been tested in
  the app.
