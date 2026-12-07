plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.droidpath.companion"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.droidpath.companion"
        minSdk = 29
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        aidl = true
        compose = true
    }
}

// The daemon DEX ships inside the APK so a phone can run DroidPath without
// a computer. The JAR is produced by the sibling android-daemon build.
val daemonJar = rootProject.file("../android-daemon/build/dist/android-daemon.jar")
val daemonAssetsDir = layout.buildDirectory.dir("generated/daemonAssets")

val copyDaemonJar = tasks.register<Copy>("copyDaemonJar") {
    doFirst {
        if (!daemonJar.isFile) {
            throw GradleException(
                "android-daemon.jar not found at ${daemonJar.absolutePath}. " +
                    "Build it first: (cd ../android-daemon && ./gradlew build)"
            )
        }
    }
    from(daemonJar)
    into(daemonAssetsDir.map { it.dir("daemon") })
    rename { "android-daemon.jar" }
}

android.sourceSets.getByName("main").assets.srcDir(daemonAssetsDir)
tasks.named("preBuild").configure { dependsOn(copyDaemonJar) }

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("dev.rikka.shizuku:api:13.1.5")
    implementation("dev.rikka.shizuku:provider:13.1.5")
    implementation("com.google.zxing:core:3.5.3")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation(platform("androidx.compose:compose-bom:2024.09.03"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")

    testImplementation(kotlin("test-junit"))
    testImplementation("junit:junit:4.13.2")
}
