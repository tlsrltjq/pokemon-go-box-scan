// The versions of the build's own tools, in one place. The Android plugin brings Kotlin for the app; the versions
// below choose which Kotlin. The Gradle version is in gradle/wrapper/gradle-wrapper.properties.
plugins {
    id("com.android.application") version "9.5.3" apply false
    id("org.jetbrains.kotlin.jvm") version "2.5.0" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.5.0" apply false
    id("org.jetbrains.kotlin.plugin.serialization") version "2.5.0" apply false
    id("com.chaquo.python") version "17.2.0" apply false  // puts Python into the app
}
