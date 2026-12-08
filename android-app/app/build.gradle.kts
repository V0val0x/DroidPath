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
        versionCode = 2
        versionName = "0.2.0"
    }

    // The release keystore never lives in the repository. CI and the local
    // release build read it from the environment; without it the release
    // variant stays unsigned instead of failing the debug workflow.
    val keystorePath = System.getenv("DROIDPATH_KEYSTORE_PATH")
        ?.takeIf { file(it).isFile }
    signingConfigs {
        if (!keystorePath.isNullOrBlank()) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = System.getenv("DROIDPATH_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("DROIDPATH_KEY_ALIAS")
                keyPassword = System.getenv("DROIDPATH_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("release")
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
