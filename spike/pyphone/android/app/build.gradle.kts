plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// Which Python goes into the app: 3.12 is the one this repository is written for. The Python that prepares the
// app's files on the build machine must be the same version:  -PpythonVersion=3.15 -PbuildPython=/path/to/python3.15
val pythonVersion = providers.gradleProperty("pythonVersion").getOrElse("3.12")
val buildPythonCommand = providers.gradleProperty("buildPython").orNull
// What pip puts into the app, with spaces between:  -Ppackages="openpyxl starlette fastapi". openpyxl is the only
// package the program needs apart from its web pages; starlette is tried as a web layer made of plain Python.
val packages = providers.gradleProperty("packages").getOrElse("openpyxl starlette")
    .split(" ").filter { it.isNotBlank() }

android {
    namespace = "app.boxscan.pyprobe"
    // The same as android/app. This only chooses which Android the code is checked against.
    compileSdk {
        version = release(37) {
            minorApiLevel = 1
        }
    }

    defaultConfig {
        applicationId = "app.boxscan.pyprobe"
        minSdk = 30  // Android 11, the oldest that android/app supports
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        ndk {
            // x86_64 runs on the workflow's emulator; arm64-v8a is what a real phone needs, and is here to be weighed.
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    // For the app's own page (src/main/assets/web): its files come out of the app's file under an address that
    // needs no network, and its questions reach the app as messages.
    implementation("androidx.webkit:webkit:1.18.0")
}

// Python's sources of the app are in src/main/python: bridge.py, which answers the app's own page, and boot.py,
// which the workflow copies from spike/pyphone/. The repository itself travels as a file
// (src/main/assets/repo.zip) that Python unpacks on the phone.
chaquopy {
    defaultConfig {
        version = pythonVersion
        buildPythonCommand?.let { buildPython(it) }
        pip {
            for (requirement in packages) {
                install(requirement)
            }
        }
    }
}
