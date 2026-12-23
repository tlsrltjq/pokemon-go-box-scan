pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "PyProbe"

// An experiment, apart from the Android app in android/: does this repository's Python run inside an Android app?
// app: a screen that starts Python (Chaquopy) and runs spike/pyphone/probe.py in it.
// plain: the same screen without Python, to see which bytes of the app's file are not Python's.
include(":app", ":plain")
