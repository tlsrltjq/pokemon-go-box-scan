import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// The made-up screens that the core's tests draw into memory and the app's tests onto a phone's bitmap.
plugins {
    `java-library`
    id("org.jetbrains.kotlin.jvm")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    api(project(":core"))
}
