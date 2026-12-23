import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    `java-library`
    id("org.jetbrains.kotlin.jvm")
    id("org.jetbrains.kotlin.plugin.serialization")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    api("org.jetbrains.kotlinx:kotlinx-serialization-json:1.13.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation(project(":fixtures"))
}

tasks.test {
    useJUnit()
    // The made-up cases that the iPhone app's copy of the rules answers too (harness/phone_cases.py).
    systemProperty("boxscan.cases", rootDir.resolve("../phone/cases.json").path)
    systemProperty("java.awt.headless", "true")
    // Where a scan of made-up screens is left for tests/test_phone.py, which opens it with the computer's program.
    inputs.property("phoneFile", providers.environmentVariable("BOXSCAN_PHONE_FILE").orElse(""))
    testLogging {
        events("passed", "failed", "skipped")
        showStandardStreams = true
        exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL
    }
}
