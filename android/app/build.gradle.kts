plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// The text engine: Google's ML Kit with its Korean model inside the app, so that nothing is fetched on the phone.
// Its version also goes into every scan file, where the computer shows which engine read it.
val textEngine = "16.0.1"

android {
    namespace = "app.boxscan.phone"
    // What the newest Compose asks for. This only chooses which Android the code is checked against.
    compileSdk {
        version = release(37) {
            minorApiLevel = 1
        }
    }

    defaultConfig {
        applicationId = "app.boxscan.phone"
        minSdk = 30  // Android 11: the window over the game and the screen's size are asked for in its way
        // The newest Android whose rules for apps the app was tried under. Newer ones run it by these rules.
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "RECOGNIZER", "\"mlkit-ko/$textEngine\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // The build check stops at an error, such as a call that Android 11 does not have, and prints the rest.
    lint {
        textReport = true
        explainIssues = false
        disable += "OldTargetApi"  // see targetSdk above
        disable += "MonochromeLauncherIcon"  // the icon is a drawn picture; a one-colour one is not made
        disable += "UseKtx"  // the phone's own calls, so that the app needs one library fewer
    }

    // The made-up cases that every copy of the reading rules answers, for the tests that run on a phone.
    sourceSets {
        getByName("androidTest") {
            assets.srcDir(rootDir.resolve("../phone"))
        }
    }
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("com.google.mlkit:text-recognition-korean:$textEngine")

    androidTestImplementation(project(":fixtures"))
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.4.1")
}
