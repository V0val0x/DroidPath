# Native core in the Companion (Phase 4)

The Companion embeds the Rust core as `libdroidpath_android.so` and reaches it
through JNI. This keeps one implementation of the A* router and the screen
hashing instead of a second Kotlin port.

## Layout

| Path | Purpose |
| --- | --- |
| `crates/droidpath-android/` | JNI bridge crate (`cdylib`), depends on `droidpath-core` |
| `android-app/app/src/main/java/com/droidpath/companion/native/NativeRouter.kt` | Kotlin facade with graceful fallback |
| `scripts/build-android-native.sh` | Cross-compiles for `arm64-v8a` and copies the `.so` into `jniLibs` |
| `android-app/app/src/main/jniLibs/` | Generated, git-ignored |

## Prerequisites

```bash
rustup target add aarch64-linux-android
sdkmanager "ndk;30.0.16248370"   # any recent NDK works
```

The `sdkmanager` command needs Java 17 (`JAVA_HOME=/opt/homebrew/opt/openjdk@17`
on this machine).

## Build

```bash
scripts/build-android-native.sh
```

The script locates the newest NDK under `$ANDROID_HOME/ndk` (or honors
`ANDROID_NDK_HOME`), points Cargo at the NDK clang linker for API 29, builds the
crate in release mode, and copies the library into `jniLibs/arm64-v8a`.

Then rebuild the APK:

```bash
cd android-app && ./gradlew assembleDebug
```

## Fallback behavior

`NativeRouter` calls `System.loadLibrary` inside `runCatching`. If the library
is absent (JVM unit tests, a developer build without the NDK), every method
returns a safe fallback so the app keeps working on the Kotlin-only path. The
Companion status card shows the native core version, or `unavailable`.

## Verification

```bash
# Compiles for the Android target without linking:
cargo check -p droidpath-android --target aarch64-linux-android

# On the device: the status card must show the native version, not "unavailable".
adb install -r android-app/app/build/outputs/apk/debug/app-debug.apk
```
