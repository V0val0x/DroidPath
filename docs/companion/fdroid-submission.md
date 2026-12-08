# F-Droid submission kit for DroidPath Companion

Status: prepared, not filed. Nothing here has been built or run against F-Droid
infrastructure. The maintainer files the request; see "Where to submit".

Checked against the F-Droid
[Inclusion Policy](https://f-droid.org/docs/Inclusion_Policy/),
[Build Metadata Reference](https://f-droid.org/docs/Build_Metadata_Reference/),
[descriptions and graphics guide](https://f-droid.org/docs/All_About_Descriptions_Graphics_and_Screenshots/),
[Reproducible Builds](https://f-droid.org/docs/Reproducible_Builds/) and the
[Quick Start Guide](https://f-droid.org/docs/Submitting_to_F-Droid_Quick_Start_Guide/).

## What is already in the repository

| Path | Purpose |
| --- | --- |
| `fastlane/metadata/android/en-US/` | `title.txt` (19 chars), `short_description.txt` (74 of 80), `full_description.txt` (about 3200 of 4000), `changelogs/2.txt` |
| `fastlane/metadata/android/ru-RU/` | Russian translation of the same files |

`changelogs/2.txt` matches `versionCode = 2` in `android-app/app/build.gradle.kts`.
Every release that bumps `versionCode` needs a new `changelogs/<versionCode>.txt`
(limit 500 characters). F-Droid reads the fastlane files from the commit named in
the build entry, so they must exist in the tag that F-Droid builds.

No icon or screenshots are included. The app icon exists only as an adaptive
vector drawable, and `assets/companion.png` (540x1136, Companion home screen,
shows an older build with "Native A*: 2.4.0") is the only phone screenshot in
the repository. To publish screenshots, add current captures as
`fastlane/metadata/android/en-US/images/phoneScreenshots/1.png`, `2.png`, ...
and optionally `images/icon.png`. F-Droid takes screenshots only from the app
repository.

## Compliance audit

Method: read `android-app/` and `android-daemon/` Gradle files, the manifest,
`Cargo.toml`/`Cargo.lock`, and grepped sources for Google, analytics and
tracker names and for hard-coded URLs. License text for third-party artifacts
could not be fetched from Maven Central in the environment where this was
prepared, so those entries come from the projects' own repositories or general
knowledge and are marked.

### Passes

| Check | Result |
| --- | --- |
| Project license | MIT (`LICENSE`), FLOSS |
| Google proprietary libraries | None. No `play-services`, `firebase`, `gms`, billing or crashlytics in any Gradle file or source file |
| Trackers and analytics | None found. The only hard-coded URLs in `android-app/` and `android-daemon/` sources are in a unit test (`relay.example.com`) |
| Repositories used | `google()`, `mavenCentral()`, `gradlePluginPortal()` (plugins only); all allowed by the policy |
| App dependencies | `androidx.core:core-ktx 1.13.1`, `androidx.activity:activity-compose 1.9.2`, Compose BOM `2024.09.03` (`ui`, `foundation`), `kotlinx-coroutines-android 1.9.0`, `com.google.zxing:core 3.5.3`: Apache-2.0 (general knowledge, not re-verified). `dev.rikka.shizuku:api` and `provider 13.1.5`: MIT (Shizuku-API repository page). `junit 4.13.2` is test-only and not in the APK |
| Daemon dependencies | Kotlin stdlib only (Apache-2.0); the framework is compile-only stubs |
| Network use | `INTERNET` is used for the loopback daemon and an optional user-configured relay (`docs/PRIVACY.md`). This is not `NonFreeNet`, `Tracking` or `Ads` |
| Gradle wrapper | Official 8.11.1 wrapper, `gradle-wrapper.jar` sha256 `2db75c40782f5e8ba1fc278a5574bab070adccb2d21ca5a6e5ed840888448046` in both projects. Not compared against Gradle's published checksum from here |
| Release signing | The release signing config is created only if `DROIDPATH_KEYSTORE_PATH` is set, so F-Droid's build yields an unsigned APK as it expects |
| Anti-features | None proposed. Say so in the request |

### Blockers and risks

1. **Project age (policy risk).** The policy asks for at least three months of
   public development, with exceptions. The first commit is 2026-11-15 and the
   Companion code starts on 2026-12-07. Expect a reviewer to ask. The three
   months are reached around 2027-02-15.
2. **Application ID.** The policy rejects an ID that matches another party's
   domain name. `com.droidpath.companion` implies `droidpath.com`. I could not
   check who owns that domain. If the maintainer does not own it, the options
   are to justify the ID in the request or to change it to
   `io.github.v0val0x.droidpath.companion` (breaks upgrades for existing GitHub
   and Obtainium users, because the ID is the package identity).
3. **Prebuilt binary in the source tree.** `packages/droidpath-cli/assets/android-daemon.jar`
   is tracked in git. The F-Droid scanner flags prebuilt JARs. It is unrelated
   to the Companion, so the build entry removes it with `rm:`. Alternative:
   stop tracking it.
4. **Dependency metadata block.** `android-app/app/build.gradle.kts` does not
   set `dependenciesInfo`. AGP then embeds an encrypted dependency blob in the
   APK signing block, which F-Droid treats as an opaque non-free block and
   which also hurts reproducibility. Recommended fix before tagging:

   ```kotlin
   android {
       dependenciesInfo {
           includeInApk = false
           includeInBundle = false
       }
   }
   ```

   This changes the release APK, so it should be built and installed once
   before tagging. It is not applied in this branch because nothing could be
   built here.
5. **Multi-stage build.** The APK needs two generated inputs that Gradle does
   not produce by itself: `android-daemon/build/dist/android-daemon.jar`
   (daemon Gradle build, uses SDK `d8`) and `libdroidpath_android.so`
   (`scripts/build-android-native.sh`: Rust, `aarch64-linux-android` target,
   NDK). The recipe below runs both in `build:`. It is untested; the Rust
   toolchain install, the NDK version and `./gradlew` inside `build:` (the wrapper
   downloads Gradle itself) are the likely failure points.
6. **Rust toolchain and lockfile.** There is no `rust-toolchain.toml` and CI
   uses `stable`, so the toolchain floats. The script calls `cargo build`
   without `--locked`. Pin the toolchain used by CI and add `--locked`. The
   native library pulls 133 crates through `droidpath-core` (tokio, rustls,
   `ring`, `webpki-roots` and others) although the JNI surface is only hashing and
   A*. Their licenses were not checked (no `cargo` available); run
   `cargo deny check licenses` or `cargo license` on `droidpath-android`.
   `ring` and `webpki-roots` (CDLA-Permissive-2.0) are the ones a reviewer is
   most likely to ask about.
7. **Reproducibility.** F-Droid signs its own build, so the APK on F-Droid has a
   different signature from the GitHub one (ADR-003). A verified-reproducible
   listing (`Binaries:` plus `AllowedAPKSigningKeys`) would let both channels
   share one key, but needs a bit-identical APK across toolchains, including
   the NDK (CI uses NDK 30.0.16248370, the recipe below asks for r27c).
   Not attempted.
8. **Tags versus app version.** Release tags (`v2.5.1`) cover the whole
   repository; the Companion has its own `versionName 0.2.0` / `versionCode 2`.
   With `UpdateCheckMode: Tags`, F-Droid reads the version from the build file
   at each tag, so a new tag that does not bump `versionCode` produces no new
   F-Droid build. Bump `versionCode` and add a changelog file for every
   Companion release.
9. **Existing tags lack the new files.** `v2.5.1` does not contain the fastlane
   files or the fix from item 4. The first F-Droid build has to point at a tag
   created after this branch is merged. That is the only placeholder in the
   YAML below.
10. **Runtime code.** The daemon DEX ships as an asset and is started with
    elevated privileges through Shizuku. It is built from this repository, so it
    is not a downloaded binary, but expect the question. The request text covers it.

## Where to submit

- Preferred: a merge request to
  [fdroid/fdroiddata](https://gitlab.com/fdroid/fdroiddata) adding
  `metadata/com.droidpath.companion.yml` (steps in the Quick Start Guide: fork,
  branch named after the app ID, run `fdroid readmeta`, `rewritemeta`,
  `checkupdates --allow-dirty`, `lint`, `build` in the buildserver container,
  commit message `New App: com.droidpath.companion`).
- Alternative: a request in the queue at
  [fdroid/rfp](https://gitlab.com/fdroid/rfp/-/issues) (new issue:
  <https://gitlab.com/fdroid/rfp/-/issues/new>) and let F-Droid volunteers
  package it. Use the text at the end of this file.

The GitLab pages could not be opened from the preparation environment, so the
current issue and merge request templates were not checked; fill in whatever
the template asks for.

Do the following first: resolve items 2 to 4, merge this branch, bump
`versionCode`/`versionName` if you want a fresh release, tag, then put the
tag's full commit hash into `commit:`.

## `metadata/com.droidpath.companion.yml`

```yaml
Categories:
  - System
License: MIT
AuthorName: V0val0x
SourceCode: https://github.com/V0val0x/DroidPath
IssueTracker: https://github.com/V0val0x/DroidPath/issues
Changelog: https://github.com/V0val0x/DroidPath/blob/main/CHANGELOG.md

AutoName: DroidPath Companion

RepoType: git
Repo: https://github.com/V0val0x/DroidPath.git

Builds:
  - versionName: 0.2.0
    versionCode: 2
    commit: FULL_40_CHAR_HASH_OF_THE_RELEASE_TAG
    subdir: android-app/app
    sudo:
      - apt-get update
      - apt-get install -y curl
    rm:
      - packages/droidpath-cli/assets/android-daemon.jar
    ndk: r27c
    prebuild:
      - curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable
      - $HOME/.cargo/bin/rustup target add aarch64-linux-android
    build:
      - (cd ../../android-daemon && chmod +x gradlew && ./gradlew build)
      - export ANDROID_NDK_HOME=$$NDK$$ && export PATH=$HOME/.cargo/bin:$PATH && ../../scripts/build-android-native.sh
    gradle:
      - yes

AutoUpdateMode: Version
UpdateCheckMode: Tags ^v[0-9]+\.[0-9]+\.[0-9]+$
CurrentVersion: 0.2.0
CurrentVersionCode: 2
```

Notes:

- No `Name`, `Summary` or `Description` keys: the fastlane files in the repository
  supply them (F-Droid's metadata would override fastlane if both were set).
- `stable` must be replaced by the Rust version CI used before the recipe is
  reproducible. The `commit` value must be a full hash that contains
  `fastlane/` and `changelogs/<versionCode>.txt`.
- `fdroid rewritemeta` reorders keys and drops comments; run it before the
  merge request.
- `cargo` downloads crates from crates.io during `build`. If the build server
  refuses that, the crates have to be vendored instead.

## Request text (RFP or merge request description)

> **App name:** DroidPath Companion
> **Package ID:** com.droidpath.companion
> **Source code:** https://github.com/V0val0x/DroidPath (subdirectory `android-app/`)
> **License:** MIT
> **Category:** System
> **Anti-features:** none
>
> DroidPath Companion records tap sequences on the user's own phone and runs
> them manually, on a daily schedule or from Tasker and Home Assistant. It reads
> the screen through Android's AccessibilityService, which the user has to
> enable in system settings. The service is used only for user-started
> automation on the user's own device.
>
> - No accounts, analytics, ads or telemetry. Nothing is sent to the project.
>   `INTERNET` is used for a loopback connection to the app's own daemon and
>   for an optional relay URL that the user enters and hosts. Privacy policy:
>   `docs/PRIVACY.md`.
> - No Google Play services, Firebase or other proprietary libraries. Dependencies:
>   AndroidX, Jetpack Compose, kotlinx.coroutines, ZXing core and the Shizuku API.
> - Build: Gradle for the app, plus the app's daemon (Kotlin, built with the
>   Android SDK `d8`) and a small Rust JNI library for arm64 built with the
>   NDK. Both are built from this repository. The daemon DEX is bundled as an
>   asset and started by the app (optionally through Shizuku); nothing is
>   downloaded at runtime.
> - The native library is arm64 only; on other CPUs the app runs without it.
> - Fastlane metadata (English and Russian) is in
>   `fastlane/metadata/android/`.
> - F-Droid builds will be signed with F-Droid's keys, so they are not
>   interchangeable with the GitHub Releases or Obtainium builds
>   (`docs/adr/ADR-003-companion-play-store-distribution.md`).
> - Google Play: not planned.
