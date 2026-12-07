// Root build file for the DroidPath companion app.
// Version pins:
//   - AGP 8.9.1: minimum stable release that supports compileSdk 36 and Gradle 8.11.1.
//   - Kotlin 2.0.21: matches the android-daemon project.
plugins {
    id("com.android.application") version "8.9.1" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.0.21" apply false
}
