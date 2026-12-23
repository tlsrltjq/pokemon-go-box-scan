// The same screen as :app without Python. Its file shows which bytes of an app are not Python's (apk_sizes.py).
plugins {
    id("com.android.application")
}

android {
    namespace = "app.boxscan.pyprobe.plain"
    compileSdk {
        version = release(37) {
            minorApiLevel = 1
        }
    }

    defaultConfig {
        applicationId = "app.boxscan.pyprobe.plain"
        minSdk = 30
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    // Not used here: :app carries it for its page, and so does this app, to differ from :app in Python only.
    implementation("androidx.webkit:webkit:1.18.0")
}
