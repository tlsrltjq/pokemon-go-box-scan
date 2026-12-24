// The versions of the build's own tools, in one place: the same as android/ uses, and Chaquopy, which puts Python
// into the app. The Gradle version is chosen where the build is started (.github/workflows/pyphone-android.yml).
plugins {
    id("com.android.application") version "9.5.3" apply false
    id("org.jetbrains.kotlin.jvm") version "2.5.0" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}
